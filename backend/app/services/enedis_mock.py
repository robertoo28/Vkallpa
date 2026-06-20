from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal

import pandas as pd
from bson import ObjectId
from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_COMPANY_ADMIN, ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_companies_collection,
    get_data_sources_collection,
    get_enedis_authorizations_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
    get_users_collection,
    serialize_mongo_id,
)
from ..data_sources.schemas import EnedisUsagePointRequest, SyncFrequency
from .data_repository import AzureDataError, BuildingAccessError
from .enedis_reference_profiles import get_reference_load_ratio

ENEDIS_SOURCE_TYPE = "enedis_mock"
LOAD_CURVE_MEASURE = "load_curve"
DAILY_CONSUMPTION_MEASURE = "daily_consumption"
MAX_POWER_MEASURE = "max_power"
PRODUCTION_LOAD_CURVE_MEASURE = "production_load_curve"
DAILY_PRODUCTION_MEASURE = "daily_production"
MAX_PRODUCTION_POWER_MEASURE = "max_production_power"
SUBMETER_LOAD_CURVE_MEASURE_PREFIX = "submeter_load_curve"
DEFAULT_INTERVAL_MINUTES = 30
MIN_POWER_KW = 0.05
MAX_SUBSCRIBED_POWER_RATIO = 0.97
SyncTrigger = Literal["manual", "scheduled"]

SUBMETER_PROFILES: tuple[dict[str, str | float], ...] = (
    {"slug": "cvc", "label": "Compteur CVC", "share": 0.34},
    {"slug": "eclairage", "label": "Compteur eclairage", "share": 0.18},
    {"slug": "prises", "label": "Zone prises de courant", "share": 0.16},
    {"slug": "ventilation", "label": "Compteur ventilation", "share": 0.14},
    {"slug": "auxiliaires", "label": "Zone auxiliaires", "share": 0.08},
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def calculate_next_sync(
    frequency: SyncFrequency,
    from_dt: datetime | None = None,
) -> datetime | None:
    """Return the next mock SGE publication time for a tenant frequency."""
    base = from_dt or _utcnow()
    if frequency == "manual":
        return None
    if frequency == "daily":
        return base + timedelta(days=1)
    if frequency == "weekly":
        return base + timedelta(days=7)
    return base + timedelta(days=30)


def tenant_uses_enedis(tenant_id: str | None) -> bool:
    """Return whether a tenant has Enedis mock as its active data source."""
    if not tenant_id:
        return False
    config = get_data_sources_collection().find_one({"tenant_id": tenant_id})
    return bool(config and config.get("source_type") == ENEDIS_SOURCE_TYPE)


def serialize_usage_point(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize an Enedis usage point Mongo document."""
    return {
        "id": serialize_mongo_id(doc.get("_id")),
        "tenant_id": doc["tenant_id"],
        "prm": doc["prm"],
        "building_id": doc["building_id"],
        "label": doc["label"],
        "authorization_status": doc.get("authorization_status", "active"),
        "meter_type": doc.get("meter_type", "Linky"),
        "segment": doc.get("segment", "C5"),
        "subscribed_power_kva": float(doc.get("subscribed_power_kva", 36)),
        "address": doc.get("address"),
        "latitude": doc.get("latitude"),
        "longitude": doc.get("longitude"),
        "reference_profile": doc.get("reference_profile"),
        "created_at": _serialize_datetime(doc.get("created_at")),
        "updated_at": _serialize_datetime(doc.get("updated_at")),
    }


def list_usage_points(tenant_id: str) -> list[dict[str, Any]]:
    """Return all Enedis usage points configured for a tenant."""
    usage_points = get_enedis_usage_points_collection()
    docs = usage_points.find({"tenant_id": tenant_id}).sort("label", 1)
    return [serialize_usage_point(doc) for doc in docs]


def _active_usage_point_docs(tenant_id: str) -> list[dict[str, Any]]:
    usage_points = get_enedis_usage_points_collection()
    return list(
        usage_points.find(
            {
                "tenant_id": tenant_id,
                "authorization_status": "active",
            }
        ).sort("label", 1)
    )


def _sync_company_buildings(tenant_id: str, building_ids: list[str]) -> None:
    if not building_ids:
        return

    companies = get_companies_collection()
    company = companies.find_one({"tenant_id": tenant_id})
    if company is None:
        return

    current = list(company.get("allowed_building_ids", []))
    updated = [*current]
    for building_id in building_ids:
        if building_id not in updated:
            updated.append(building_id)

    if updated == current:
        return

    now = _utcnow()
    companies.update_one(
        {"_id": company["_id"]},
        {"$set": {"allowed_building_ids": updated, "updated_at": now}},
    )
    get_users_collection().update_many(
        {"company_id": company["_id"], "role": ROLE_COMPANY_ADMIN, "deleted_at": None},
        {"$set": {"allowed_building_ids": updated, "updated_at": now}},
    )


def upsert_usage_points(
    tenant_id: str,
    payload_usage_points: list[EnedisUsagePointRequest],
) -> list[dict[str, Any]]:
    """Persist Enedis mock usage points and matching authorizations."""
    usage_points = get_enedis_usage_points_collection()
    authorizations = get_enedis_authorizations_collection()
    now = _utcnow()
    seen_prms: set[str] = set()
    building_ids: list[str] = []

    for payload in payload_usage_points:
        if payload.prm in seen_prms:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicated PRM: {payload.prm}",
            )
        seen_prms.add(payload.prm)
        if payload.building_id not in building_ids:
            building_ids.append(payload.building_id)

        existing = usage_points.find_one({"tenant_id": tenant_id, "prm": payload.prm})
        reference_profile = payload.reference_profile
        if reference_profile is None and existing is not None:
            reference_profile = existing.get("reference_profile")

        usage_doc = {
            "tenant_id": tenant_id,
            "prm": payload.prm,
            "building_id": payload.building_id,
            "label": payload.label,
            "authorization_status": payload.authorization_status,
            "meter_type": payload.meter_type,
            "segment": payload.segment,
            "subscribed_power_kva": payload.subscribed_power_kva,
            "address": payload.address,
            "latitude": payload.latitude,
            "longitude": payload.longitude,
            "reference_profile": reference_profile,
            "updated_at": now,
        }
        usage_points.update_one(
            {"tenant_id": tenant_id, "prm": payload.prm},
            {"$set": usage_doc, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )

        authorization_doc = {
            "tenant_id": tenant_id,
            "prm": payload.prm,
            "status": payload.authorization_status,
            "scopes": [
                "daily_consumption",
                "load_curve",
                "max_power",
                "production",
                "contract",
                "address",
            ],
            "consent_started_at": now
            if payload.authorization_status == "active"
            else None,
            "consent_expires_at": now + timedelta(days=365)
            if payload.authorization_status == "active"
            else None,
            "updated_at": now,
        }
        authorizations.update_one(
            {"tenant_id": tenant_id, "prm": payload.prm},
            {"$set": authorization_doc, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )

    if seen_prms:
        usage_points.delete_many(
            {"tenant_id": tenant_id, "prm": {"$nin": list(seen_prms)}}
        )
        authorizations.delete_many(
            {"tenant_id": tenant_id, "prm": {"$nin": list(seen_prms)}}
        )
    else:
        usage_points.delete_many({"tenant_id": tenant_id})
        authorizations.delete_many({"tenant_id": tenant_id})

    _sync_company_buildings(tenant_id, building_ids)
    return list_usage_points(tenant_id)


def _resolve_tenant_id(
    actor: CurrentUserContext,
    requested_tenant_id: str | None = None,
) -> str:
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = get_companies_collection().find_one(
            {"tenant_id": requested_tenant_id}
        )
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        return requested_tenant_id

    if actor.company_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id and requested_tenant_id != actor.company_tenant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return actor.company_tenant_id


def _parse_date(value: str | None, fallback: date) -> date:
    if value is None:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dates must use YYYY-MM-DD format",
        ) from exc


def _stable_unit_interval(*parts: object) -> float:
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:12], 16) / float(16**12)


def _stable_factor(*parts: object, lower: float, upper: float) -> float:
    return lower + (upper - lower) * _stable_unit_interval(*parts)


def _stable_gaussian(*parts: object, mean: float = 0.0, stddev: float = 1.0) -> float:
    first = max(_stable_unit_interval(*parts, "gaussian-a"), 1e-9)
    second = _stable_unit_interval(*parts, "gaussian-b")
    z_score = math.sqrt(-2 * math.log(first)) * math.cos(math.tau * second)
    return mean + stddev * z_score


def _gaussian_peak(hour: float, center: float, width: float) -> float:
    return math.exp(-((hour - center) ** 2) / (2 * width**2))


def _usage_profile(point: dict[str, Any]) -> str:
    descriptor = f"{point.get('building_id', '')} {point.get('label', '')}".lower()
    if any(term in descriptor for term in ("atelier", "entrepot", "logistique")):
        return "industrial"
    if "laboratoire" in descriptor:
        return "laboratory"
    if any(term in descriptor for term in ("showroom", "agence", "siege")):
        return "office"
    return "campus"


def _submeter_measure_type(slug: str) -> str:
    return f"{SUBMETER_LOAD_CURVE_MEASURE_PREFIX}:{slug}"


def _submeter_id(building_id: str, slug: str) -> str:
    return f"{building_id}__{slug}"


def _submeter_definitions(point: dict[str, Any]) -> list[dict[str, Any]]:
    building_id = str(point["building_id"])
    building_label = str(point.get("label") or building_id)
    return [
        {
            "id": _submeter_id(building_id, str(profile["slug"])),
            "parent_id": building_id,
            "slug": str(profile["slug"]),
            "label": f"{building_label} - {profile['label']}",
            "share": float(profile["share"]),
            "measure_type": _submeter_measure_type(str(profile["slug"])),
        }
        for profile in SUBMETER_PROFILES
    ]


def _submeter_time_factor(slug: str, timestamp: datetime) -> float:
    hour = timestamp.hour + timestamp.minute / 60
    workday = 1.0 if timestamp.weekday() < 5 else 0.62
    if slug == "cvc":
        return workday * (
            0.78
            + 0.26 * _gaussian_peak(hour, 8.0, 2.0)
            + 0.20 * _gaussian_peak(hour, 15.0, 3.8)
        )
    if slug == "eclairage":
        return workday * (
            0.48
            + 0.30 * _gaussian_peak(hour, 7.5, 1.4)
            + 0.24 * _gaussian_peak(hour, 18.0, 1.8)
        )
    if slug == "prises":
        return workday * (
            0.58
            + 0.22 * _gaussian_peak(hour, 10.0, 2.6)
            + 0.18 * _gaussian_peak(hour, 15.0, 2.8)
        )
    if slug == "ventilation":
        return workday * (
            0.70
            + 0.18 * _gaussian_peak(hour, 9.0, 3.0)
            + 0.14 * _gaussian_peak(hour, 14.5, 3.0)
        )
    return 0.72 + 0.16 * _gaussian_peak(hour, 12.0, 5.0)


def _iter_submeter_curve_rows(
    point: dict[str, Any],
    parent_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    definitions = _submeter_definitions(point)
    for parent_row in parent_rows:
        timestamp = parent_row["timestamp"]
        date_key = timestamp.date().isoformat()
        weighted_definitions: list[tuple[dict[str, Any], float]] = []
        for definition in definitions:
            slug = str(definition["slug"])
            jitter = _stable_factor(
                point["prm"],
                slug,
                date_key,
                "submeter-jitter",
                lower=0.92,
                upper=1.08,
            )
            weight = float(definition["share"]) * _submeter_time_factor(
                slug,
                timestamp,
            )
            weighted_definitions.append((definition, weight * jitter))

        total_weight = sum(weight for _, weight in weighted_definitions)
        if total_weight <= 0:
            continue

        metered_share = _stable_factor(
            point["prm"],
            date_key,
            "submeter-metered-share",
            lower=0.72,
            upper=0.90,
        )
        parent_power_kw = float(parent_row["power_kw"])
        for definition, weight in weighted_definitions:
            power_kw = parent_power_kw * metered_share * weight / total_weight
            rows.append(
                {
                    "timestamp": timestamp,
                    "energy_kwh": round(power_kw * DEFAULT_INTERVAL_MINUTES / 60, 3),
                    "power_kw": round(max(0.0, power_kw), 3),
                    "site_id": definition["id"],
                    "site_label": definition["label"],
                    "measure_type": definition["measure_type"],
                }
            )
    return rows


def _daily_load_ratio(point: dict[str, Any], hour: float) -> float:
    profile = _usage_profile(point)
    if profile == "industrial":
        return (
            0.24
            + 0.20 * _gaussian_peak(hour, 7.5, 1.4)
            + 0.24 * _gaussian_peak(hour, 13.0, 5.0)
        )
    if profile == "laboratory":
        return (
            0.29
            + 0.18 * _gaussian_peak(hour, 9.0, 2.0)
            + 0.16 * _gaussian_peak(hour, 15.0, 3.2)
        )
    if profile == "office":
        return (
            0.15
            + 0.24 * _gaussian_peak(hour, 8.5, 2.0)
            + 0.22 * _gaussian_peak(hour, 13.5, 4.0)
            + 0.08 * _gaussian_peak(hour, 18.0, 2.0)
        )
    return (
        0.18
        + 0.20 * _gaussian_peak(hour, 8.0, 2.2)
        + 0.22 * _gaussian_peak(hour, 13.5, 4.5)
        + 0.10 * _gaussian_peak(hour, 18.5, 2.3)
    )


def _blended_load_ratio(point: dict[str, Any], timestamp: datetime) -> float:
    hour = timestamp.hour + timestamp.minute / 60
    synthetic_ratio = _daily_load_ratio(point, hour)
    reference_ratio = get_reference_load_ratio(
        point,
        timestamp,
        _usage_profile(point),
    )
    if reference_ratio is None:
        return synthetic_ratio
    return 0.68 * reference_ratio + 0.32 * synthetic_ratio


def _calendar_factor(timestamp: datetime) -> float:
    weekday = timestamp.weekday()
    if weekday < 5:
        return 1.04
    if weekday == 5:
        return 0.74
    return 0.58


def _seasonal_factor(timestamp: datetime) -> float:
    day_of_year = timestamp.timetuple().tm_yday
    winter_angle = (day_of_year - 15) / 365.2425 * math.tau
    summer_angle = (day_of_year - 205) / 365.2425 * math.tau
    return (
        1.0
        + 0.10 * math.cos(winter_angle)
        + 0.035
        * max(
            0.0,
            math.cos(summer_angle),
        )
    )


def _daily_weather_factor(point: dict[str, Any], timestamp: datetime) -> float:
    date_key = timestamp.date().isoformat()
    jitter = _stable_gaussian(point["prm"], date_key, "weather", stddev=0.055)
    return max(0.88, min(1.14, 1.0 + jitter))


def _intra_day_noise_factor(point: dict[str, Any], timestamp: datetime) -> float:
    hour = timestamp.hour + timestamp.minute / 60
    hour_angle = hour / 24 * math.tau
    date_key = timestamp.date().isoformat()
    phase_a = _stable_factor(point["prm"], date_key, "phase-a", lower=0, upper=math.tau)
    phase_b = _stable_factor(point["prm"], date_key, "phase-b", lower=0, upper=math.tau)
    wave = (
        1.0
        + 0.035 * math.sin(hour_angle * 3 + phase_a)
        + 0.020 * math.sin(hour_angle * 9 + phase_b)
    )
    jitter = _stable_gaussian(
        point["prm"],
        timestamp.isoformat(),
        "jitter",
        stddev=0.027,
    )
    return max(0.88, min(1.12, wave + jitter))


def _event_factor(point: dict[str, Any], timestamp: datetime) -> float:
    if timestamp.weekday() >= 5:
        return 1.0

    date_key = timestamp.date().isoformat()
    score = _stable_unit_interval(point["prm"], date_key, "event")
    if score < 0.82:
        return 1.0

    hour = timestamp.hour + timestamp.minute / 60
    center = _stable_factor(point["prm"], date_key, "event-center", lower=7, upper=18)
    width = _stable_factor(point["prm"], date_key, "event-width", lower=0.4, upper=1.2)
    intensity = _stable_factor(
        point["prm"],
        date_key,
        "event-intensity",
        lower=0.04,
        upper=0.16,
    )
    return 1.0 + intensity * _gaussian_peak(hour, center, width)


def _mock_power_kw(point: dict[str, Any], timestamp: datetime) -> float:
    subscribed = max(float(point.get("subscribed_power_kva") or 36), MIN_POWER_KW)
    site_factor = _stable_factor(
        point["prm"],
        point.get("building_id", ""),
        "site-factor",
        lower=0.88,
        upper=1.14,
    )
    power_kw = (
        subscribed
        * site_factor
        * _blended_load_ratio(point, timestamp)
        * _calendar_factor(timestamp)
        * _seasonal_factor(timestamp)
        * _profile_month_factor(point, timestamp, "consumption")
        * _daily_weather_factor(point, timestamp)
        * _intra_day_noise_factor(point, timestamp)
        * _event_factor(point, timestamp)
    )
    capped_power = min(power_kw, subscribed * MAX_SUBSCRIBED_POWER_RATIO)
    return round(max(MIN_POWER_KW, capped_power), 3)


def _reference_profile(point: dict[str, Any]) -> dict[str, Any]:
    raw_profile = point.get("reference_profile")
    return raw_profile if isinstance(raw_profile, dict) else {}


def _profile_section(point: dict[str, Any], section: str) -> dict[str, Any]:
    raw_section = _reference_profile(point).get(section)
    return raw_section if isinstance(raw_section, dict) else {}


def _profile_float(
    point: dict[str, Any],
    section: str,
    key: str,
    default: float = 0.0,
) -> float:
    raw_value = _profile_section(point, section).get(key)
    if raw_value is None:
        return default
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value):
        return default
    return value


def _profile_month_factor(
    point: dict[str, Any],
    timestamp: datetime,
    factor_type: str,
) -> float:
    balance = _profile_section(point, "balance")
    raw_factors = balance.get(f"{factor_type}_month_factors")
    if not isinstance(raw_factors, dict):
        return 1.0

    raw_value = raw_factors.get(str(timestamp.month))
    if raw_value is None:
        return 1.0
    try:
        factor = float(raw_value)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(factor):
        return 1.0
    return max(0.35, min(1.85, factor))


def _production_primary_filiere(point: dict[str, Any]) -> str:
    production = _profile_section(point, "production")
    primary = production.get("primary_filiere")
    if isinstance(primary, str) and primary:
        return primary
    return "autres_filieres"


def _production_shape(
    point: dict[str, Any],
    timestamp: datetime,
) -> float:
    primary = _production_primary_filiere(point)
    hour = timestamp.hour + timestamp.minute / 60
    date_key = timestamp.date().isoformat()
    day_of_year = timestamp.timetuple().tm_yday
    summer_angle = (day_of_year - 190) / 365.2425 * math.tau

    if primary == "photovoltaique":
        if hour < 5.5 or hour > 21:
            return 0.0
        daylight = _gaussian_peak(hour, 13.0, 3.3)
        season = 0.78 + 0.42 * max(0.0, math.cos(summer_angle))
        return 3.1 * daylight * season

    if primary == "eolien":
        phase = _stable_factor(
            point["prm"], date_key, "wind-phase", lower=0, upper=math.tau
        )
        gust = _stable_gaussian(point["prm"], date_key, "wind", stddev=0.12)
        return max(0.18, 1.0 + 0.22 * math.sin(hour / 24 * math.tau + phase) + gust)

    if primary == "hydraulique":
        spring_angle = (day_of_year - 105) / 365.2425 * math.tau
        return max(0.4, 1.0 + 0.22 * math.cos(spring_angle))

    if primary in {"bio_energie", "cogeneration"}:
        jitter = _stable_gaussian(point["prm"], date_key, primary, stddev=0.035)
        return max(0.72, min(1.24, 1.0 + jitter))

    jitter = _stable_gaussian(point["prm"], date_key, "other-production", stddev=0.08)
    return max(0.35, min(1.45, 1.0 + jitter))


def _mock_production_power_kw(point: dict[str, Any], timestamp: datetime) -> float:
    annual_mwh = _profile_float(point, "production", "annual_production_mwh")
    if annual_mwh <= 0:
        return 0.0

    average_kw = annual_mwh * 1000 / 8760
    shape = _production_shape(point, timestamp)
    if shape <= 0:
        return 0.0

    jitter = _stable_gaussian(
        point["prm"],
        timestamp.isoformat(),
        "production-jitter",
        stddev=0.035,
    )
    power_kw = (
        average_kw
        * shape
        * _profile_month_factor(point, timestamp, "production")
        * max(0.82, min(1.18, 1.0 + jitter))
    )
    return round(max(0.0, min(power_kw, average_kw * 8.0)), 3)


def _iter_load_curve_rows(
    point: dict[str, Any],
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    current = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    final = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=timezone.utc
    )
    step = timedelta(minutes=DEFAULT_INTERVAL_MINUTES)

    while current < final:
        power_kw = _mock_power_kw(point, current)
        rows.append(
            {
                "timestamp": current,
                "energy_kwh": round(power_kw * DEFAULT_INTERVAL_MINUTES / 60, 3),
                "power_kw": power_kw,
            }
        )
        current += step
    return rows


def _iter_production_curve_rows(
    point: dict[str, Any],
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if _profile_float(point, "production", "annual_production_mwh") <= 0:
        return rows

    current = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    final = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=timezone.utc
    )
    step = timedelta(minutes=DEFAULT_INTERVAL_MINUTES)

    while current < final:
        power_kw = _mock_production_power_kw(point, current)
        rows.append(
            {
                "timestamp": current,
                "energy_kwh": round(power_kw * DEFAULT_INTERVAL_MINUTES / 60, 3),
                "power_kw": power_kw,
            }
        )
        current += step
    return rows


def _upsert_energy_doc(doc: dict[str, Any]) -> bool:
    result = get_energy_data_collection().update_one(
        {
            "tenant_id": doc["tenant_id"],
            "prm": doc["prm"],
            "timestamp": doc["timestamp"],
            "measure_type": doc["measure_type"],
        },
        {"$set": doc, "$setOnInsert": {"created_at": doc["updated_at"]}},
        upsert=True,
    )
    if result.upserted_id is None:
        return False

    from .alerts import evaluate_energy_record_alerts_non_blocking

    evaluate_energy_record_alerts_non_blocking(
        str(doc["tenant_id"]),
        {**doc, "_id": result.upserted_id},
    )
    return True


def _write_usage_point_energy(
    tenant_id: str,
    point: dict[str, Any],
    start_date: date,
    end_date: date,
    run_id: ObjectId,
) -> int:
    records_loaded = 0
    now = _utcnow()
    rows = _iter_load_curve_rows(point, start_date, end_date)
    common = {
        "tenant_id": tenant_id,
        "building_id": point["building_id"],
        "site_id": point["building_id"],
        "building_label": point["label"],
        "site_label": point["label"],
        "meter_role": "main",
        "prm": point["prm"],
        "source": ENEDIS_SOURCE_TYPE,
        "ingestion_run_id": run_id,
        "interval_minutes": DEFAULT_INTERVAL_MINUTES,
        "updated_at": now,
    }
    consumption_common = {**common, "direction": "CONS"}

    for row in rows:
        if _upsert_energy_doc(
            {**consumption_common, **row, "measure_type": LOAD_CURVE_MEASURE}
        ):
            records_loaded += 1

    for row in _iter_submeter_curve_rows(point, rows):
        if _upsert_energy_doc(
            {
                **common,
                **row,
                "direction": "CONS",
                "meter_role": "submeter",
            }
        ):
            records_loaded += 1

    by_day: dict[date, list[dict[str, Any]]] = {}
    for row in rows:
        by_day.setdefault(row["timestamp"].date(), []).append(row)

    for day, day_rows in by_day.items():
        timestamp = datetime.combine(day, time.min, tzinfo=timezone.utc)
        total_energy = sum(float(row["energy_kwh"]) for row in day_rows)
        max_power = max(float(row["power_kw"]) for row in day_rows)
        if _upsert_energy_doc(
            {
                **consumption_common,
                "timestamp": timestamp,
                "measure_type": DAILY_CONSUMPTION_MEASURE,
                "energy_kwh": total_energy,
                "power_kw": max_power,
            }
        ):
            records_loaded += 1
        if _upsert_energy_doc(
            {
                **consumption_common,
                "timestamp": timestamp,
                "measure_type": MAX_POWER_MEASURE,
                "energy_kwh": total_energy,
                "power_kw": max_power,
            }
        ):
            records_loaded += 1

    production_rows = _iter_production_curve_rows(point, start_date, end_date)
    if not production_rows:
        return records_loaded

    production_common = {**common, "direction": "PROD"}
    for row in production_rows:
        if _upsert_energy_doc(
            {
                **production_common,
                **row,
                "measure_type": PRODUCTION_LOAD_CURVE_MEASURE,
            }
        ):
            records_loaded += 1

    production_by_day: dict[date, list[dict[str, Any]]] = {}
    for row in production_rows:
        production_by_day.setdefault(row["timestamp"].date(), []).append(row)

    for day, day_rows in production_by_day.items():
        timestamp = datetime.combine(day, time.min, tzinfo=timezone.utc)
        total_energy = sum(float(row["energy_kwh"]) for row in day_rows)
        max_power = max(float(row["power_kw"]) for row in day_rows)
        if _upsert_energy_doc(
            {
                **production_common,
                "timestamp": timestamp,
                "measure_type": DAILY_PRODUCTION_MEASURE,
                "energy_kwh": total_energy,
                "power_kw": max_power,
            }
        ):
            records_loaded += 1
        if _upsert_energy_doc(
            {
                **production_common,
                "timestamp": timestamp,
                "measure_type": MAX_PRODUCTION_POWER_MEASURE,
                "energy_kwh": total_energy,
                "power_kw": max_power,
            }
        ):
            records_loaded += 1

    return records_loaded


def _build_sync_period(
    start_date: str | None,
    end_date: str | None,
) -> tuple[date, date]:
    yesterday = _utcnow().date() - timedelta(days=1)
    period_start = _parse_date(start_date, yesterday)
    period_end = _parse_date(end_date, period_start)
    if period_end < period_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must be greater than or equal to start_date",
        )
    if period_start > yesterday:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enedis mock data is available up to yesterday",
        )
    if period_end > yesterday:
        period_end = yesterday
    return period_start, period_end


def _insert_sync_run(
    tenant_id: str,
    config: dict[str, Any],
    period_start: date,
    period_end: date,
    trigger: SyncTrigger,
) -> ObjectId:
    now = _utcnow()
    run_doc = {
        "tenant_id": tenant_id,
        "source_type": ENEDIS_SOURCE_TYPE,
        "trigger": trigger,
        "frequency": config.get("sync_frequency", "daily"),
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "status": "running",
        "records_loaded": 0,
        "errors": [],
        "created_at": now,
        "updated_at": now,
    }
    return get_ingestion_runs_collection().insert_one(run_doc).inserted_id


def _update_source_schedule(
    tenant_id: str,
    frequency: SyncFrequency,
    updated_at: datetime,
    *,
    last_sync_at: datetime | None = None,
) -> datetime | None:
    next_sync_at = calculate_next_sync(frequency, updated_at)
    update_doc: dict[str, Any] = {
        "next_sync_at": next_sync_at,
        "updated_at": updated_at,
    }
    if last_sync_at is not None:
        update_doc["last_sync_at"] = last_sync_at

    get_data_sources_collection().update_one(
        {"tenant_id": tenant_id},
        {"$set": update_doc},
    )
    return next_sync_at


def _record_failed_sync_run(
    tenant_id: str,
    config: dict[str, Any],
    period_start: date,
    period_end: date,
    trigger: SyncTrigger,
    error: str,
) -> None:
    now = _utcnow()
    frequency = config.get("sync_frequency", "daily")
    get_ingestion_runs_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "source_type": ENEDIS_SOURCE_TYPE,
            "trigger": trigger,
            "frequency": frequency,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "status": "failed",
            "records_loaded": 0,
            "errors": [error],
            "created_at": now,
            "updated_at": now,
            "completed_at": now,
        }
    )
    _update_source_schedule(tenant_id, frequency, now)


def _score_completed_sync(tenant_id: str, run_id: ObjectId) -> dict[str, Any]:
    from .anomalies import score_sync_anomalies_non_blocking

    return score_sync_anomalies_non_blocking(tenant_id, serialize_mongo_id(run_id))


def sync_enedis_mock_for_tenant(
    tenant_id: str,
    start_date: str | None,
    end_date: str | None,
    trigger: SyncTrigger = "manual",
) -> dict[str, Any]:
    """Run an Enedis mock ingestion for one tenant."""
    config = get_data_sources_collection().find_one({"tenant_id": tenant_id})
    if not config or config.get("source_type") != ENEDIS_SOURCE_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant does not use Enedis mock",
        )

    period_start, period_end = _build_sync_period(start_date, end_date)
    if config.get("connection_status") != "connected":
        detail = "Enedis mock source is not connected"
        _record_failed_sync_run(
            tenant_id,
            config,
            period_start,
            period_end,
            trigger,
            detail,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    points = _active_usage_point_docs(tenant_id)
    if not points:
        detail = "At least one active Enedis authorization is required"
        _record_failed_sync_run(
            tenant_id,
            config,
            period_start,
            period_end,
            trigger,
            detail,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    frequency = config.get("sync_frequency", "daily")
    runs = get_ingestion_runs_collection()
    run_id = _insert_sync_run(tenant_id, config, period_start, period_end, trigger)

    try:
        records_loaded = sum(
            _write_usage_point_energy(
                tenant_id, point, period_start, period_end, run_id
            )
            for point in points
        )
    except Exception as exc:
        completed_at = _utcnow()
        runs.update_one(
            {"_id": run_id},
            {
                "$set": {
                    "status": "failed",
                    "errors": [str(exc)],
                    "updated_at": completed_at,
                    "completed_at": completed_at,
                }
            },
        )
        _update_source_schedule(tenant_id, frequency, completed_at)
        raise

    completed_at = _utcnow()
    runs.update_one(
        {"_id": run_id},
        {
            "$set": {
                "status": "completed",
                "records_loaded": records_loaded,
                "updated_at": completed_at,
                "completed_at": completed_at,
            }
        },
    )
    next_sync_at = _update_source_schedule(
        tenant_id,
        frequency,
        completed_at,
        last_sync_at=completed_at,
    )
    anomaly_scoring = _score_completed_sync(tenant_id, run_id)

    return {
        "ingestion_run_id": serialize_mongo_id(run_id),
        "tenant_id": tenant_id,
        "status": "completed",
        "records_loaded": records_loaded,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "next_sync_at": _serialize_datetime(next_sync_at),
        "anomaly_scoring": anomaly_scoring,
    }


def sync_enedis_mock(
    actor: CurrentUserContext,
    requested_tenant_id: str | None,
    start_date: str | None,
    end_date: str | None,
) -> dict[str, Any]:
    """Run a manual Enedis mock ingestion for one tenant."""
    if actor.role not in {ROLE_VKALLPA_ADMIN, ROLE_COMPANY_ADMIN}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    tenant_id = _resolve_tenant_id(actor, requested_tenant_id)
    return sync_enedis_mock_for_tenant(tenant_id, start_date, end_date)


class EnedisMongoRepository:
    """Repository adapter exposing Enedis Mongo data through the Excel interface."""

    is_enedis_repo = True

    def __init__(self, tenant_id: str, allowed_buildings: list[str] | None) -> None:
        self._tenant_id = tenant_id
        self._allowed_buildings = (
            None if allowed_buildings is None else set(allowed_buildings)
        )

    def _assert_access(self, building_id: str) -> None:
        if self._allowed_buildings is None:
            return
        parent_id = self._parent_id_for_submeter(building_id)
        if building_id not in self._allowed_buildings and (
            parent_id is None or parent_id not in self._allowed_buildings
        ):
            raise BuildingAccessError(f"Access denied for building {building_id}")

    def _building_docs(self) -> list[dict[str, Any]]:
        docs = _active_usage_point_docs(self._tenant_id)
        if self._allowed_buildings is None:
            return docs
        return [doc for doc in docs if doc["building_id"] in self._allowed_buildings]

    def list_blobs(self) -> list[str]:
        buildings: list[str] = []
        for doc in self._building_docs():
            building_id = doc["building_id"]
            if building_id not in buildings:
                buildings.append(building_id)
        return buildings

    def list_summary_blobs(self) -> list[str]:
        """Return parent buildings and generated submeter identifiers."""
        blobs: list[str] = []
        seen: set[str] = set()
        for doc in self._building_docs():
            building_id = doc["building_id"]
            if building_id not in seen:
                blobs.append(building_id)
                seen.add(building_id)
            for definition in _submeter_definitions(doc):
                submeter_id = str(definition["id"])
                if submeter_id not in seen and self._has_submeter_data(definition):
                    blobs.append(submeter_id)
                    seen.add(submeter_id)
        return blobs

    def get_parent_mapping(self) -> dict[str, str]:
        """Return generated submeter to parent building relationships."""
        mapping: dict[str, str] = {}
        for doc in self._building_docs():
            for definition in _submeter_definitions(doc):
                mapping[str(definition["id"])] = str(definition["parent_id"])
        return mapping

    def _has_submeter_data(self, definition: dict[str, Any]) -> bool:
        return (
            get_energy_data_collection().find_one(
                {
                    "tenant_id": self._tenant_id,
                    "building_id": definition["parent_id"],
                    "site_id": definition["id"],
                    "measure_type": definition["measure_type"],
                }
            )
            is not None
        )

    def _parent_id_for_submeter(self, site_id: str) -> str | None:
        for doc in _active_usage_point_docs(self._tenant_id):
            for definition in _submeter_definitions(doc):
                if definition["id"] == site_id:
                    return str(definition["parent_id"])
        return None

    def _submeter_definition(self, site_id: str) -> dict[str, Any] | None:
        for doc in _active_usage_point_docs(self._tenant_id):
            for definition in _submeter_definitions(doc):
                if definition["id"] == site_id:
                    return definition
        return None

    def get_building_label(self, building_id: str) -> str:
        submeter = self._submeter_definition(building_id)
        if submeter is not None:
            return str(submeter["label"])
        doc = get_enedis_usage_points_collection().find_one(
            {"tenant_id": self._tenant_id, "building_id": building_id}
        )
        if doc is None:
            return building_id
        return str(doc.get("label") or building_id)

    def download_blob_bytes(self, blob_name: str) -> bytes:
        raise AzureDataError(f"Enedis mock does not expose blob {blob_name}")

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        self._assert_access(blob_name)
        submeter = self._submeter_definition(blob_name)
        if submeter is None:
            query = {
                "tenant_id": self._tenant_id,
                "building_id": blob_name,
                "site_id": blob_name,
                "measure_type": LOAD_CURVE_MEASURE,
            }
        else:
            query = {
                "tenant_id": self._tenant_id,
                "building_id": submeter["parent_id"],
                "site_id": blob_name,
                "measure_type": submeter["measure_type"],
            }
        docs = list(get_energy_data_collection().find(query).sort("timestamp", 1))
        rows = [
            {
                "Date": doc["timestamp"],
                "Energie_periode_kWh": float(doc.get("energy_kwh", 0)),
                "Puissance_moyenne_kW": float(doc.get("power_kw", 0)),
                "Batiment": doc.get("site_label")
                or doc.get("building_label")
                or blob_name,
            }
            for doc in docs
        ]
        return pd.DataFrame(
            rows,
            columns=[
                "Date",
                "Energie_periode_kWh",
                "Puissance_moyenne_kW",
                "Batiment",
            ],
        )

    def get_date_range(self, blob_name: str) -> tuple[str, str]:
        self._assert_access(blob_name)
        collection = get_energy_data_collection()
        submeter = self._submeter_definition(blob_name)
        if submeter is None:
            query = {
                "tenant_id": self._tenant_id,
                "building_id": blob_name,
                "site_id": blob_name,
                "measure_type": LOAD_CURVE_MEASURE,
            }
        else:
            query = {
                "tenant_id": self._tenant_id,
                "building_id": submeter["parent_id"],
                "site_id": blob_name,
                "measure_type": submeter["measure_type"],
            }
        first = collection.find_one(query, sort=[("timestamp", 1)])
        last = collection.find_one(query, sort=[("timestamp", -1)])
        if first is None or last is None:
            raise AzureDataError("No Enedis mock data loaded for building")
        return (
            first["timestamp"].date().isoformat(),
            last["timestamp"].date().isoformat(),
        )
