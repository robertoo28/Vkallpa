from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from bson import ObjectId

from ..auth.service import hash_password
from ..core.constants import (
    COMPANY_ADMIN_MODULE_KEYS,
    COMPANY_STATUS_ACTIVE,
    DEFAULT_COMPANY_USER_MODULE_KEYS,
    ROLE_COMPANY_ADMIN,
    ROLE_COMPANY_USER,
    USER_STATUS_ACTIVE,
)
from ..core.mongo import (
    get_alert_rules_collection,
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_data_sources_collection,
    get_email_outbox_collection,
    get_enedis_authorizations_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
    get_notifications_collection,
    get_password_reset_tokens_collection,
    get_reports_collection,
    get_users_collection,
    serialize_mongo_id,
)
from ..data_sources.schemas import EnedisSegment, EnedisUsagePointRequest
from .enedis_mock import (
    DAILY_CONSUMPTION_MEASURE,
    ENEDIS_SOURCE_TYPE,
    LOAD_CURVE_MEASURE,
    MAX_POWER_MEASURE,
    upsert_usage_points,
)
from .enedis_onboarding import ENEDIS_DEFAULT_FIELD_MAPPING

DEMO_PASSWORD = "Demo2026!"
DEMO_START_DATE = date(2024, 1, 1)
DEMO_END_DATE = date(2024, 6, 30)
DEMO_INTERVAL_MINUTES = 1440
DEMO_BULK_CHUNK_SIZE = 1000
DEMO_USER_MODULE_KEYS = [
    *DEFAULT_COMPANY_USER_MODULE_KEYS,
    "parc-immobilier",
    "profils",
    "puissance-max",
    "comparaison-puissance",
    "comparaison-periode",
    "comparatif-batiments",
    "anomalies",
    "alerts",
    "reports",
    "nilm",
]


@dataclass(frozen=True)
class DemoSiteSpec:
    prm: str
    building_id: str
    label: str
    subscribed_power_kva: float
    segment: EnedisSegment
    address: str
    latitude: float
    longitude: float
    archetype: str


@dataclass(frozen=True)
class DemoTenantSpec:
    tenant_id: str
    name: str
    admin_username: str
    analyst_username: str
    sites: tuple[DemoSiteSpec, ...]


DEMO_TENANTS: tuple[DemoTenantSpec, ...] = (
    DemoTenantSpec(
        tenant_id="demo-andes-campus",
        name="Demo Andes Campus",
        admin_username="admin@andes-demo.local",
        analyst_username="analyst@andes-demo.local",
        sites=(
            DemoSiteSpec(
                prm="20000000000001",
                building_id="andes-campus-norte",
                label="Campus Norte",
                subscribed_power_kva=72,
                segment="C4",
                address="Av. de la Energia 100, Quito",
                latitude=-0.1807,
                longitude=-78.4678,
                archetype="campus",
            ),
            DemoSiteSpec(
                prm="20000000000002",
                building_id="andes-laboratorio",
                label="Laboratorio de Innovacion",
                subscribed_power_kva=120,
                segment="C4",
                address="Calle Volta 45, Quito",
                latitude=-0.1974,
                longitude=-78.4891,
                archetype="laboratory",
            ),
            DemoSiteSpec(
                prm="20000000000003",
                building_id="andes-oficinas",
                label="Oficinas Administrativas",
                subscribed_power_kva=54,
                segment="C4",
                address="Av. Amazonas 210, Quito",
                latitude=-0.1865,
                longitude=-78.4832,
                archetype="office",
            ),
        ),
    ),
    DemoTenantSpec(
        tenant_id="demo-pacific-energy",
        name="Demo Pacific Energy",
        admin_username="admin@pacific-demo.local",
        analyst_username="analyst@pacific-demo.local",
        sites=(
            DemoSiteSpec(
                prm="20000000000011",
                building_id="pacific-planta",
                label="Planta Industrial",
                subscribed_power_kva=180,
                segment="C4",
                address="Via a Daule Km 9, Guayaquil",
                latitude=-2.1296,
                longitude=-79.9349,
                archetype="industrial",
            ),
            DemoSiteSpec(
                prm="20000000000012",
                building_id="pacific-bodega",
                label="Centro Logistico",
                subscribed_power_kva=150,
                segment="C4",
                address="Av. Perimetral 72, Guayaquil",
                latitude=-2.1662,
                longitude=-79.9214,
                archetype="industrial",
            ),
            DemoSiteSpec(
                prm="20000000000013",
                building_id="pacific-showroom",
                label="Showroom Comercial",
                subscribed_power_kva=60,
                segment="C4",
                address="Malecon 2000, Guayaquil",
                latitude=-2.1901,
                longitude=-79.8823,
                archetype="office",
            ),
        ),
    ),
)


def seed_demo_dataset(
    start_date: date = DEMO_START_DATE,
    end_date: date = DEMO_END_DATE,
    *,
    include_users: bool = True,
) -> dict[str, Any]:
    """Seed demo data, optionally omitting accounts with shared credentials."""
    if end_date < start_date:
        raise ValueError("end_date must be greater than or equal to start_date")

    summaries = [
        _seed_tenant(tenant, start_date, end_date, include_users=include_users)
        for tenant in DEMO_TENANTS
    ]
    return {
        "tenant_count": len(summaries),
        "site_count": sum(item["site_count"] for item in summaries),
        "period_start": start_date.isoformat(),
        "period_end": end_date.isoformat(),
        "anomaly_count": sum(item["anomaly_count"] for item in summaries),
        "users_seeded": include_users,
        "tenants": summaries,
    }


def reset_demo_dataset() -> dict[str, int]:
    """Delete only the deterministic demo tenants and their related records."""
    tenant_ids = [tenant.tenant_id for tenant in DEMO_TENANTS]
    companies = get_companies_collection()
    company_ids = [
        company["_id"]
        for company in companies.find(
            {"tenant_id": {"$in": tenant_ids}},
            {"_id": 1},
        )
    ]
    users = get_users_collection()
    user_ids = [
        user["_id"]
        for user in users.find(
            {"company_id": {"$in": company_ids}},
            {"_id": 1},
        )
    ]
    deleted = {
        "anomalies": get_anomalies_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "alert_rules": get_alert_rules_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "audit_logs": get_audit_logs_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "data_sources": get_data_sources_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "email_outbox": get_email_outbox_collection()
        .delete_many({"metadata.tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "enedis_authorizations": get_enedis_authorizations_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "energy_data": get_energy_data_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "ingestion_runs": get_ingestion_runs_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "notifications": get_notifications_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "password_reset_tokens": get_password_reset_tokens_collection()
        .delete_many({"user_id": {"$in": user_ids}})
        .deleted_count,
        "reports": get_reports_collection()
        .delete_many({"tenant_id": {"$in": tenant_ids}})
        .deleted_count,
        "users": users.delete_many({"company_id": {"$in": company_ids}}).deleted_count,
        "companies": companies.delete_many(
            {"tenant_id": {"$in": tenant_ids}}
        ).deleted_count,
    }
    return {key: int(value) for key, value in deleted.items()}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _seed_tenant(
    tenant: DemoTenantSpec,
    start_date: date,
    end_date: date,
    *,
    include_users: bool,
) -> dict[str, Any]:
    company_id = _upsert_company(tenant)
    if include_users:
        _upsert_users(tenant, company_id)
    _upsert_data_source(tenant)
    upsert_usage_points(
        tenant.tenant_id,
        [_build_usage_point(site) for site in tenant.sites],
    )
    run_id = _upsert_ingestion_run(tenant.tenant_id, start_date, end_date)
    records_loaded = _seed_energy_records(tenant, start_date, end_date, run_id)
    anomaly_count = _inject_demo_anomalies(tenant, start_date, end_date)
    record_count = get_energy_data_collection().count_documents(
        {"tenant_id": tenant.tenant_id, "source": ENEDIS_SOURCE_TYPE}
    )
    summary = {
        "tenant_id": tenant.tenant_id,
        "name": tenant.name,
        "site_count": len(tenant.sites),
        "records_available": record_count,
        "records_loaded": records_loaded,
        "anomaly_count": anomaly_count,
    }
    if include_users:
        summary.update(
            {
                "admin_username": tenant.admin_username,
                "analyst_username": tenant.analyst_username,
                "password": DEMO_PASSWORD,
            }
        )
    return summary


def _upsert_company(tenant: DemoTenantSpec) -> ObjectId:
    now = _utcnow()
    building_ids = [site.building_id for site in tenant.sites]
    companies = get_companies_collection()
    companies.update_one(
        {"tenant_id": tenant.tenant_id},
        {
            "$set": {
                "tenant_id": tenant.tenant_id,
                "name": tenant.name,
                "slug": tenant.tenant_id,
                "status": COMPANY_STATUS_ACTIVE,
                "user_quota": 25,
                "allowed_building_ids": building_ids,
                "updated_at": now,
            },
            "$setOnInsert": {
                "created_at": now,
                "created_by_user_id": None,
            },
        },
        upsert=True,
    )
    company = companies.find_one({"tenant_id": tenant.tenant_id})
    if company is None:
        raise RuntimeError(f"Demo tenant was not saved: {tenant.tenant_id}")
    return company["_id"]


def _upsert_users(tenant: DemoTenantSpec, company_id: ObjectId) -> None:
    building_ids = [site.building_id for site in tenant.sites]
    _upsert_user(
        username=tenant.admin_username,
        full_name=f"{tenant.name} Admin",
        role=ROLE_COMPANY_ADMIN,
        company_id=company_id,
        module_permissions=COMPANY_ADMIN_MODULE_KEYS,
        building_ids=building_ids,
    )
    _upsert_user(
        username=tenant.analyst_username,
        full_name=f"{tenant.name} Analyst",
        role=ROLE_COMPANY_USER,
        company_id=company_id,
        module_permissions=DEMO_USER_MODULE_KEYS,
        building_ids=building_ids,
    )


def _upsert_user(
    *,
    username: str,
    full_name: str,
    role: str,
    company_id: ObjectId,
    module_permissions: list[str],
    building_ids: list[str],
) -> None:
    now = _utcnow()
    get_users_collection().update_one(
        {"username": username},
        {
            "$set": {
                "username": username,
                "full_name": full_name,
                "password_hash": hash_password(DEMO_PASSWORD),
                "role": role,
                "status": USER_STATUS_ACTIVE,
                "company_id": company_id,
                "module_permissions": module_permissions,
                "allowed_building_ids": building_ids,
                "updated_at": now,
                "deleted_at": None,
                "invitation_sent": True,
            },
            "$setOnInsert": {
                "created_by_user_id": None,
                "created_at": now,
            },
        },
        upsert=True,
    )


def _upsert_data_source(tenant: DemoTenantSpec) -> None:
    now = _utcnow()
    get_data_sources_collection().update_one(
        {"tenant_id": tenant.tenant_id},
        {
            "$set": {
                "tenant_id": tenant.tenant_id,
                "source_type": ENEDIS_SOURCE_TYPE,
                "name": "Enedis Demo",
                "container_name": None,
                "blob_prefix": None,
                "default_sheet_name": None,
                "field_mapping": ENEDIS_DEFAULT_FIELD_MAPPING,
                "sync_frequency": "manual",
                "connection_status": "connected",
                "next_sync_at": None,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )


def _upsert_ingestion_run(
    tenant_id: str,
    start_date: date,
    end_date: date,
) -> ObjectId:
    now = _utcnow()
    runs = get_ingestion_runs_collection()
    result = runs.update_one(
        {
            "tenant_id": tenant_id,
            "source_type": ENEDIS_SOURCE_TYPE,
            "trigger": "demo_seed",
            "period_start": start_date.isoformat(),
            "period_end": end_date.isoformat(),
        },
        {
            "$set": {
                "tenant_id": tenant_id,
                "source_type": ENEDIS_SOURCE_TYPE,
                "trigger": "demo_seed",
                "frequency": "manual",
                "period_start": start_date.isoformat(),
                "period_end": end_date.isoformat(),
                "status": "completed",
                "errors": [],
                "updated_at": now,
                "completed_at": now,
            },
            "$setOnInsert": {"created_at": now, "records_loaded": 0},
        },
        upsert=True,
    )
    run = runs.find_one(
        {
            "tenant_id": tenant_id,
            "source_type": ENEDIS_SOURCE_TYPE,
            "trigger": "demo_seed",
            "period_start": start_date.isoformat(),
            "period_end": end_date.isoformat(),
        }
    )
    if run is None:
        raise RuntimeError(f"Demo ingestion run was not saved: {tenant_id}")
    if result.upserted_id is not None:
        return result.upserted_id
    return run["_id"]


def _seed_energy_records(
    tenant: DemoTenantSpec,
    start_date: date,
    end_date: date,
    run_id: ObjectId,
) -> int:
    documents: list[dict[str, Any]] = []
    for site in tenant.sites:
        documents.extend(
            _site_energy_documents(tenant.tenant_id, site, run_id, start_date, end_date)
        )

    records_loaded = _replace_energy_records(
        tenant.tenant_id,
        start_date,
        end_date,
        documents,
    )
    get_ingestion_runs_collection().update_one(
        {"_id": run_id},
        {"$set": {"records_loaded": records_loaded, "updated_at": _utcnow()}},
    )
    get_data_sources_collection().update_one(
        {"tenant_id": tenant.tenant_id},
        {"$set": {"last_sync_at": _utcnow(), "updated_at": _utcnow()}},
    )
    return records_loaded


def _site_energy_documents(
    tenant_id: str,
    site: DemoSiteSpec,
    run_id: ObjectId,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    now = _utcnow()
    current = datetime.combine(start_date, time.min, timezone.utc)
    final = datetime.combine(end_date + timedelta(days=1), time.min, timezone.utc)
    step = timedelta(minutes=DEMO_INTERVAL_MINUTES)
    daily_rows: dict[date, list[dict[str, Any]]] = {}

    while current < final:
        profile_timestamp = current
        if DEMO_INTERVAL_MINUTES >= 1440:
            profile_timestamp = current + timedelta(hours=13)
        power_kw = _demo_power_kw(site, profile_timestamp)
        energy_kwh = round(power_kw * DEMO_INTERVAL_MINUTES / 60, 3)
        row = {
            "tenant_id": tenant_id,
            "building_id": site.building_id,
            "site_id": site.building_id,
            "building_label": site.label,
            "site_label": site.label,
            "meter_role": "main",
            "prm": site.prm,
            "source": ENEDIS_SOURCE_TYPE,
            "ingestion_run_id": run_id,
            "interval_minutes": DEMO_INTERVAL_MINUTES,
            "direction": "CONS",
            "timestamp": current,
            "measure_type": LOAD_CURVE_MEASURE,
            "energy_kwh": energy_kwh,
            "power_kw": power_kw,
            "updated_at": now,
        }
        documents.append(_with_energy_id(row))
        daily_rows.setdefault(current.date(), []).append(row)
        current += step

    for day, rows in daily_rows.items():
        timestamp = datetime.combine(day, time.min, timezone.utc)
        total_energy = round(sum(float(row["energy_kwh"]) for row in rows), 3)
        max_power = round(max(float(row["power_kw"]) for row in rows), 3)
        common = {
            "tenant_id": tenant_id,
            "building_id": site.building_id,
            "site_id": site.building_id,
            "building_label": site.label,
            "site_label": site.label,
            "meter_role": "main",
            "prm": site.prm,
            "source": ENEDIS_SOURCE_TYPE,
            "ingestion_run_id": run_id,
            "interval_minutes": DEMO_INTERVAL_MINUTES,
            "direction": "CONS",
            "timestamp": timestamp,
            "energy_kwh": total_energy,
            "power_kw": max_power,
            "updated_at": now,
        }
        documents.append(
            _with_energy_id({**common, "measure_type": DAILY_CONSUMPTION_MEASURE})
        )
        documents.append(_with_energy_id({**common, "measure_type": MAX_POWER_MEASURE}))

    return documents


def _with_energy_id(document: dict[str, Any]) -> dict[str, Any]:
    key = "|".join(
        (
            str(document["tenant_id"]),
            str(document["prm"]),
            document["timestamp"].isoformat(),
            str(document["measure_type"]),
        )
    )
    energy_id = ObjectId(hashlib.sha256(key.encode("utf-8")).hexdigest()[:24])
    return {**document, "_id": energy_id, "created_at": document["updated_at"]}


def _replace_energy_records(
    tenant_id: str,
    start_date: date,
    end_date: date,
    documents: list[dict[str, Any]],
) -> int:
    if not documents:
        return 0

    collection = get_energy_data_collection()
    period_start = datetime.combine(start_date, time.min, timezone.utc)
    period_end = datetime.combine(end_date + timedelta(days=1), time.min, timezone.utc)
    collection.delete_many(
        {
            "tenant_id": tenant_id,
            "source": ENEDIS_SOURCE_TYPE,
            "timestamp": {"$gte": period_start, "$lt": period_end},
            "measure_type": {
                "$in": [
                    LOAD_CURVE_MEASURE,
                    DAILY_CONSUMPTION_MEASURE,
                    MAX_POWER_MEASURE,
                ]
            },
        }
    )
    for start in range(0, len(documents), DEMO_BULK_CHUNK_SIZE):
        collection.insert_many(
            documents[start : start + DEMO_BULK_CHUNK_SIZE],
            ordered=False,
        )
    return len(documents)


def _demo_power_kw(site: DemoSiteSpec, timestamp: datetime) -> float:
    hour = timestamp.hour + timestamp.minute / 60
    workday = 1.0 if timestamp.weekday() < 5 else 0.62
    archetype_factor = {
        "campus": 0.48,
        "industrial": 0.62,
        "laboratory": 0.58,
        "office": 0.42,
    }.get(site.archetype, 0.46)
    shape = (
        0.18
        + 0.34 * _gaussian_peak(hour, 9.0, 2.2)
        + 0.28 * _gaussian_peak(hour, 15.0, 3.6)
        + 0.08 * _gaussian_peak(hour, 19.0, 1.8)
    )
    seasonal = 1.0 + 0.08 * math.cos(
        (timestamp.timetuple().tm_yday - 18) / 365 * math.tau
    )
    jitter = _stable_factor(site.prm, timestamp.date().isoformat(), timestamp.hour)
    power_kw = (
        site.subscribed_power_kva
        * archetype_factor
        * shape
        * workday
        * seasonal
        * (0.96 + jitter * 0.1)
    )
    return round(max(0.05, min(power_kw, site.subscribed_power_kva * 0.97)), 3)


def _gaussian_peak(hour: float, center: float, width: float) -> float:
    return math.exp(-((hour - center) ** 2) / (2 * width**2))


def _stable_factor(*parts: object) -> float:
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:12], 16) / float(16**12)


def _build_usage_point(site: DemoSiteSpec) -> EnedisUsagePointRequest:
    return EnedisUsagePointRequest(
        prm=site.prm,
        building_id=site.building_id,
        label=site.label,
        authorization_status="active",
        meter_type="Linky",
        segment=site.segment,
        subscribed_power_kva=site.subscribed_power_kva,
        address=site.address,
        latitude=site.latitude,
        longitude=site.longitude,
        reference_profile=_reference_profile(site),
    )


def _reference_profile(site: DemoSiteSpec) -> dict[str, Any]:
    sector = {
        "campus": "TERTIAIRE",
        "industrial": "INDUSTRIE",
        "laboratory": "TERTIAIRE",
        "office": "TERTIAIRE",
    }.get(site.archetype, "TERTIAIRE")
    return {
        "generation_id": f"demo-{site.building_id}",
        "consumption": {"code_grand_secteur": sector},
        "contract": {"subscribed_power_kva": site.subscribed_power_kva},
        "geo": {"nom_commune": site.address.split(",")[-1].strip()},
        "balance": {
            "consumption_month_factors": {
                "1": 1.08,
                "2": 1.04,
                "3": 1.0,
                "4": 0.96,
                "5": 0.92,
                "6": 0.9,
                "7": 0.94,
                "8": 0.98,
                "9": 1.02,
                "10": 1.06,
                "11": 1.08,
                "12": 1.1,
            }
        },
    }


def _inject_demo_anomalies(
    tenant: DemoTenantSpec,
    start_date: date,
    end_date: date,
) -> int:
    timestamps = _anomaly_timestamps(start_date, end_date)
    get_anomalies_collection().delete_many(
        {"tenant_id": tenant.tenant_id, "model_type": "demo_marker"}
    )
    saved = 0
    for index, site in enumerate(tenant.sites[:2]):
        timestamp = timestamps[index % len(timestamps)]
        severity = "high" if index == 0 else "medium"
        if _upsert_demo_anomaly(tenant.tenant_id, site, timestamp, severity):
            saved += 1
    return saved


def _anomaly_timestamps(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    days = (end_date - start_date).days + 1
    first_day = start_date.toordinal() + max(0, days // 3)
    second_day = start_date.toordinal() + max(0, (days * 2) // 3)
    return (
        datetime.combine(date.fromordinal(first_day), time.min, timezone.utc),
        datetime.combine(date.fromordinal(second_day), time.min, timezone.utc),
    )


def _upsert_demo_anomaly(
    tenant_id: str,
    site: DemoSiteSpec,
    timestamp: datetime,
    severity: str,
) -> bool:
    energy = get_energy_data_collection()
    query = {
        "tenant_id": tenant_id,
        "prm": site.prm,
        "timestamp": timestamp,
        "measure_type": LOAD_CURVE_MEASURE,
    }
    multiplier = 3.4 if severity == "high" else 2.3
    record = energy.find_one(query)
    if record is None:
        return False

    base_power = float(record.get("power_kw", site.subscribed_power_kva))
    power_kw = round(max(base_power * multiplier, site.subscribed_power_kva * 1.15), 3)
    energy_kwh = round(power_kw * DEMO_INTERVAL_MINUTES / 60, 3)
    energy.update_one(
        {"_id": record["_id"]},
        {
            "$set": {
                "power_kw": power_kw,
                "energy_kwh": energy_kwh,
                "demo_anomaly": True,
                "demo_anomaly_type": "consumption_spike",
                "updated_at": _utcnow(),
            }
        },
    )
    updated = energy.find_one({"_id": record["_id"]}) or record
    energy_data_id = serialize_mongo_id(updated.get("_id"))
    if energy_data_id is None:
        return False

    now = _utcnow()
    get_anomalies_collection().update_one(
        {"tenant_id": tenant_id, "energy_data_id": energy_data_id},
        {
            "$set": {
                "tenant_id": tenant_id,
                "energy_data_id": energy_data_id,
                "ingestion_run_id": serialize_mongo_id(updated.get("ingestion_run_id")),
                "timestamp": timestamp,
                "detected_at": now,
                "severity": severity,
                "status": "pending",
                "score": 0.18 if severity == "high" else 0.08,
                "model_type": "demo_marker",
                "model_version": 1,
                "site_id": site.building_id,
                "site_label": site.label,
                "building_id": site.building_id,
                "building_label": site.label,
                "energy_kwh": energy_kwh,
                "power_kw": power_kw,
                "updated_at": now,
            },
            "$setOnInsert": {
                "comments": [],
                "resolution_comment": None,
                "resolved_at": None,
                "created_at": now,
            },
        },
        upsert=True,
    )
    return True
