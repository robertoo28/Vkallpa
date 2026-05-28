from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Protocol

import pandas as pd
from fastapi import HTTPException, status

from ..auth.service import DEFAULT_TENANT_CONFIG, CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_companies_collection,
    get_data_sources_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
)
from .dashboard_filters import (
    DashboardFilters,
    build_dashboard_filters,
    energy_type_matches,
    filter_allows_electricity,
)
from .data_repository import AzureDataError
from .enedis_mock import (
    DAILY_CONSUMPTION_MEASURE,
    ENEDIS_SOURCE_TYPE,
    LOAD_CURVE_MEASURE,
)


class EnergyRepository(Protocol):
    """Repository contract used to read tenant-scoped energy data."""

    def list_blobs(self) -> list[str]:
        """Return the available energy data files or building identifiers."""
        ...

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        """Return energy data for a file-like building source."""
        ...


TenantConfig = dict[str, dict[str, Any]]
EnergyReading = tuple[datetime, float]
TimeBucket = dict[datetime | date, float]
WEEKDAY_LABELS = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]
HEATMAP_DEFAULT_LATITUDE = 43.6047
HEATMAP_DEFAULT_LONGITUDE = 1.4442
HEATMAP_GREEN_THRESHOLD = 0.4
HEATMAP_RED_THRESHOLD = 0.75


def build_energy_kpis(
    current_user: CurrentUserContext,
    repo: EnergyRepository,
    start_date: str | None = None,
    end_date: str | None = None,
    tenant_id: str | None = None,
    filters: DashboardFilters | None = None,
) -> dict[str, Any]:
    """Build tenant-scoped energy KPIs for the dashboard."""
    dashboard_filters = filters or build_dashboard_filters(
        date_from=start_date,
        date_to=end_date,
    )

    tenant_scope = _resolve_tenant_scope(current_user, tenant_id)
    if _tenant_uses_enedis(tenant_scope["tenant_id"]):
        totals = _aggregate_mongo_energy(
            tenant_scope["tenant_id"],
            tenant_scope["allowed_building_ids"],
            dashboard_filters,
        )
        return _build_kpi_payload(
            totals,
            tenant_scope["config"],
            dashboard_filters.date_from,
            dashboard_filters.date_to,
            source="enedis_mock",
        )

    totals = _aggregate_repository_energy(
        repo,
        tenant_scope["allowed_building_ids"],
        dashboard_filters,
    )
    return _build_kpi_payload(
        totals,
        tenant_scope["config"],
        dashboard_filters.date_from,
        dashboard_filters.date_to,
        source="repository",
    )


def build_energy_trends(
    current_user: CurrentUserContext,
    repo: EnergyRepository,
    tenant_id: str | None = None,
    filters: DashboardFilters | None = None,
) -> dict[str, Any]:
    """Build tenant-scoped 24h and weekly energy trend series."""
    dashboard_filters = filters or build_dashboard_filters()
    tenant_scope = _resolve_tenant_scope(current_user, tenant_id)
    if _tenant_uses_enedis(tenant_scope["tenant_id"]):
        readings = _load_mongo_trend_readings(
            tenant_scope["tenant_id"],
            tenant_scope["allowed_building_ids"],
            dashboard_filters,
        )
        return _build_trend_payload(
            readings,
            tenant_scope["config"],
            source="enedis_mock",
        )

    readings = _load_repository_trend_readings(
        repo,
        tenant_scope["allowed_building_ids"],
        dashboard_filters,
    )
    return _build_trend_payload(
        readings,
        tenant_scope["config"],
        source="repository",
    )


def build_energy_heatmap(
    current_user: CurrentUserContext,
    repo: EnergyRepository,
    start_date: str | None = None,
    end_date: str | None = None,
    tenant_id: str | None = None,
    filters: DashboardFilters | None = None,
) -> dict[str, Any]:
    """Build tenant-scoped site consumption markers for the location heatmap."""
    dashboard_filters = filters or build_dashboard_filters(
        date_from=start_date,
        date_to=end_date,
    )

    tenant_scope = _resolve_tenant_scope(current_user, tenant_id)
    energy_unit = str(tenant_scope["config"]["energy"].get("energy_unit") or "kWh")
    if _tenant_uses_enedis(tenant_scope["tenant_id"]):
        raw_sites = _aggregate_mongo_heatmap(
            tenant_scope["tenant_id"],
            tenant_scope["allowed_building_ids"],
            dashboard_filters,
        )
        source = "enedis_mock"
    else:
        raw_sites = _aggregate_repository_heatmap(
            repo,
            tenant_scope["allowed_building_ids"],
            dashboard_filters,
        )
        source = "repository"

    sites = _rank_heatmap_sites(raw_sites, energy_unit)
    first_date = _sites_min_date(raw_sites)
    last_date = _sites_max_date(raw_sites)

    return {
        "period": {
            "start_date": _format_period_date(
                dashboard_filters.date_from,
                first_date,
            ),
            "end_date": _format_period_date(
                dashboard_filters.date_to,
                last_date,
            ),
        },
        "source": source,
        "energy_unit": energy_unit,
        "total_consumption_kwh": sum(
            float(site["total_consumption_kwh"]) for site in sites
        ),
        "site_count": len(sites),
        "center": _build_heatmap_center(sites),
        "sites": sites,
    }


def _merge_config(raw_config: dict[str, Any] | None) -> TenantConfig:
    config: TenantConfig = {
        category: dict(values) for category, values in DEFAULT_TENANT_CONFIG.items()
    }
    if raw_config is None:
        return config

    for category, values in raw_config.items():
        if category not in config or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key in config[category]:
                config[category][key] = value
    return config


def _resolve_tenant_scope(
    current_user: CurrentUserContext,
    requested_tenant_id: str | None,
) -> dict[str, Any]:
    if current_user.role == ROLE_VKALLPA_ADMIN:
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
        allowed_buildings = list(company.get("allowed_building_ids", []))
        return {
            "tenant_id": company.get("tenant_id") or company["slug"],
            "allowed_building_ids": allowed_buildings or None,
            "config": _merge_config(company.get("config")),
        }

    if current_user.company_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id and requested_tenant_id != current_user.company_tenant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return {
        "tenant_id": current_user.company_tenant_id,
        "allowed_building_ids": list(current_user.effective_building_ids or []),
        "config": _merge_config(current_user.company_config),
    }


def _tenant_uses_enedis(tenant_id: str) -> bool:
    config = get_data_sources_collection().find_one({"tenant_id": tenant_id})
    return bool(config and config.get("source_type") == ENEDIS_SOURCE_TYPE)


def _to_utc_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def _to_utc_exclusive_end(day: date) -> datetime:
    return datetime.combine(day, time.max, tzinfo=timezone.utc)


def _build_timestamp_filter(
    date_from: date | None,
    date_to: date | None,
) -> dict[str, datetime]:
    timestamp_filter: dict[str, datetime] = {}
    if date_from is not None:
        timestamp_filter["$gte"] = _to_utc_start(date_from)
    if date_to is not None:
        timestamp_filter["$lte"] = _to_utc_exclusive_end(date_to)
    return timestamp_filter


def _build_energy_match(
    tenant_id: str,
    allowed_building_ids: list[str] | None,
    measure_type: str,
) -> dict[str, Any] | None:
    if allowed_building_ids is not None and not allowed_building_ids:
        return None

    match: dict[str, Any] = {
        "tenant_id": tenant_id,
        "measure_type": measure_type,
    }
    if allowed_building_ids is not None:
        match["building_id"] = {"$in": allowed_building_ids}
    return match


def _aggregate_mongo_energy(
    tenant_id: str,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> dict[str, Any]:
    if not filter_allows_electricity(filters.energy_type):
        return _empty_totals()

    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    match = _build_energy_match(
        tenant_id,
        filtered_building_ids,
        DAILY_CONSUMPTION_MEASURE,
    )
    if match is None:
        return _empty_totals()

    timestamp_filter = _build_timestamp_filter(filters.date_from, filters.date_to)
    if timestamp_filter:
        match["timestamp"] = timestamp_filter

    result = list(
        get_energy_data_collection().aggregate(
            [
                {"$match": match},
                {
                    "$group": {
                        "_id": None,
                        "total_kwh": {"$sum": "$energy_kwh"},
                        "building_ids": {"$addToSet": "$building_id"},
                        "first_timestamp": {"$min": "$timestamp"},
                        "last_timestamp": {"$max": "$timestamp"},
                    }
                },
            ]
        )
    )
    if not result:
        return _empty_totals()

    row = result[0]
    return {
        "total_kwh": float(row.get("total_kwh") or 0),
        "building_count": len(row.get("building_ids") or []),
        "first_date": _date_from_datetime(row.get("first_timestamp")),
        "last_date": _date_from_datetime(row.get("last_timestamp")),
    }


def _date_from_datetime(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return None


def _empty_totals() -> dict[str, Any]:
    return {
        "total_kwh": 0.0,
        "building_count": 0,
        "first_date": None,
        "last_date": None,
    }


def _resolve_filtered_building_ids(
    allowed_building_ids: list[str] | None,
    site_id: str | None,
) -> list[str] | None:
    if site_id is None:
        return allowed_building_ids
    if allowed_building_ids is not None and site_id not in allowed_building_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return [site_id]


def _repository_blob_energy_type(blob_name: str) -> str | None:
    normalized = blob_name.lower()
    if "gaz" in normalized or "gas" in normalized:
        return "gas"
    if "eau" in normalized or "thermique" in normalized:
        return None
    return "electricity"


def _aggregate_repository_energy(
    repo: EnergyRepository,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> dict[str, Any]:
    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    if filtered_building_ids is not None and not filtered_building_ids:
        return _empty_totals()

    try:
        blob_names = repo.list_blobs()
    except AzureDataError:
        raise

    allowed_set = set(filtered_building_ids) if filtered_building_ids else None
    total_kwh = 0.0
    first_date: date | None = None
    last_date: date | None = None
    building_count = 0

    for blob_name in blob_names:
        if allowed_set is not None and blob_name not in allowed_set:
            continue
        if not blob_name.lower().endswith((".xls", ".xlsx")):
            continue
        if not energy_type_matches(
            filters.energy_type,
            _repository_blob_energy_type(blob_name),
        ):
            continue

        building_total, building_first, building_last = _load_repository_total(
            repo,
            blob_name,
            filters,
        )
        if building_total <= 0:
            continue

        total_kwh += building_total
        building_count += 1
        first_date = _min_date(first_date, building_first)
        last_date = _max_date(last_date, building_last)

    return {
        "total_kwh": total_kwh,
        "building_count": building_count,
        "first_date": first_date,
        "last_date": last_date,
    }


def _aggregate_mongo_heatmap(
    tenant_id: str,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> list[dict[str, Any]]:
    if not filter_allows_electricity(filters.energy_type):
        return []

    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    match = _build_energy_match(
        tenant_id,
        filtered_building_ids,
        DAILY_CONSUMPTION_MEASURE,
    )
    if match is None:
        return []

    timestamp_filter = _build_timestamp_filter(filters.date_from, filters.date_to)
    if timestamp_filter:
        match["timestamp"] = timestamp_filter

    rows = list(
        get_energy_data_collection().aggregate(
            [
                {"$match": match},
                {
                    "$group": {
                        "_id": "$building_id",
                        "label": {"$first": "$building_label"},
                        "total_kwh": {"$sum": "$energy_kwh"},
                        "first_timestamp": {"$min": "$timestamp"},
                        "last_timestamp": {"$max": "$timestamp"},
                    }
                },
            ]
        )
    )
    metadata_by_building = _load_usage_point_metadata(tenant_id)
    return [
        _build_mongo_heatmap_site(row, metadata_by_building, position)
        for position, row in enumerate(rows)
        if row.get("_id")
    ]


def _aggregate_repository_heatmap(
    repo: EnergyRepository,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> list[dict[str, Any]]:
    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    if filtered_building_ids is not None and not filtered_building_ids:
        return []

    allowed_set = set(filtered_building_ids) if filtered_building_ids else None
    sites: list[dict[str, Any]] = []
    for blob_name in repo.list_blobs():
        if allowed_set is not None and blob_name not in allowed_set:
            continue
        if not blob_name.lower().endswith((".xls", ".xlsx")):
            continue
        if not energy_type_matches(
            filters.energy_type,
            _repository_blob_energy_type(blob_name),
        ):
            continue
        site = _load_repository_heatmap_site(
            repo,
            blob_name,
            filters,
            len(sites),
        )
        if site is not None:
            sites.append(site)
    return sites


def _load_repository_heatmap_site(
    repo: EnergyRepository,
    blob_name: str,
    filters: DashboardFilters,
    position: int,
) -> dict[str, Any] | None:
    try:
        df = repo.load_excel(blob_name, sheet_name="Donnees_Detaillees")
    except AzureDataError:
        return None

    if "Energie_periode_kWh" not in df.columns:
        return None

    filtered, first_date, last_date = _filter_dataframe_by_period(
        df,
        filters.date_from,
        filters.date_to,
    )
    energy_values = pd.Series(
        pd.to_numeric(
            filtered["Energie_periode_kWh"],
            errors="coerce",
        )
    )
    latitude, longitude, location_source = _coordinates_from_dataframe(
        filtered,
        blob_name,
        position,
    )
    return {
        "id": blob_name,
        "label": _repository_site_label(repo, blob_name),
        "latitude": latitude,
        "longitude": longitude,
        "location_source": location_source,
        "total_consumption_kwh": float(energy_values.sum()),
        "first_date": first_date,
        "last_date": last_date,
    }


def _build_mongo_heatmap_site(
    row: dict[str, Any],
    metadata_by_building: dict[str, dict[str, Any]],
    position: int,
) -> dict[str, Any]:
    building_id = str(row["_id"])
    metadata = metadata_by_building.get(building_id, {})
    latitude, longitude, location_source = _coordinates_from_metadata(
        metadata,
        building_id,
        position,
    )
    label = str(row.get("label") or metadata.get("label") or building_id)
    return {
        "id": building_id,
        "label": label,
        "latitude": latitude,
        "longitude": longitude,
        "location_source": location_source,
        "total_consumption_kwh": float(row.get("total_kwh") or 0),
        "first_date": _date_from_datetime(row.get("first_timestamp")),
        "last_date": _date_from_datetime(row.get("last_timestamp")),
    }


def _rank_heatmap_sites(
    raw_sites: list[dict[str, Any]],
    energy_unit: str,
) -> list[dict[str, Any]]:
    sorted_sites = sorted(
        raw_sites,
        key=lambda site: (-float(site["total_consumption_kwh"]), str(site["label"])),
    )
    max_consumption = max(
        (float(site["total_consumption_kwh"]) for site in sorted_sites),
        default=0.0,
    )
    total_consumption = sum(
        float(site["total_consumption_kwh"]) for site in sorted_sites
    )

    ranked_sites: list[dict[str, Any]] = []
    for site in sorted_sites:
        total_kwh = float(site["total_consumption_kwh"])
        relative_consumption = (
            total_kwh / max_consumption if max_consumption > 0 else 0.0
        )
        ranked_sites.append(
            {
                "id": site["id"],
                "label": site["label"],
                "latitude": site["latitude"],
                "longitude": site["longitude"],
                "location_source": site["location_source"],
                "level": _heatmap_level(relative_consumption),
                "relative_consumption": relative_consumption,
                "share_of_total": total_kwh / total_consumption
                if total_consumption > 0
                else 0.0,
                "total_consumption_kwh": total_kwh,
                "display_consumption": _display_consumption(total_kwh, energy_unit),
                "period": {
                    "start_date": _format_period_date(None, site.get("first_date")),
                    "end_date": _format_period_date(None, site.get("last_date")),
                },
            }
        )
    return ranked_sites


def _heatmap_level(relative_consumption: float) -> str:
    if relative_consumption >= HEATMAP_RED_THRESHOLD:
        return "red"
    if relative_consumption >= HEATMAP_GREEN_THRESHOLD:
        return "yellow"
    return "green"


def _load_usage_point_metadata(tenant_id: str) -> dict[str, dict[str, Any]]:
    docs = get_enedis_usage_points_collection().find({"tenant_id": tenant_id})
    return {str(doc["building_id"]): doc for doc in docs if doc.get("building_id")}


def _repository_site_label(repo: EnergyRepository, blob_name: str) -> str:
    label_getter = getattr(repo, "get_building_label", None)
    if callable(label_getter):
        return str(label_getter(blob_name))
    return blob_name.rsplit(".", 1)[0]


def _coordinates_from_metadata(
    metadata: dict[str, Any],
    site_id: str,
    position: int,
) -> tuple[float, float, str]:
    configured = _configured_coordinates(metadata)
    if configured is not None:
        return configured[0], configured[1], "configured"
    latitude, longitude = _fallback_coordinates(site_id, position)
    return latitude, longitude, "estimated"


def _coordinates_from_dataframe(
    df: pd.DataFrame,
    site_id: str,
    position: int,
) -> tuple[float, float, str]:
    configured = _configured_coordinates(_first_coordinate_row(df))
    if configured is not None:
        return configured[0], configured[1], "configured"
    latitude, longitude = _fallback_coordinates(site_id, position)
    return latitude, longitude, "estimated"


def _first_coordinate_row(df: pd.DataFrame) -> dict[str, Any]:
    column_lookup = {str(column).lower(): column for column in df.columns}
    latitude_column = _first_existing_column(
        column_lookup,
        ["latitude", "lat", "y"],
    )
    longitude_column = _first_existing_column(
        column_lookup,
        ["longitude", "lon", "lng", "long", "x"],
    )
    if latitude_column is None or longitude_column is None:
        return {}

    coordinates = df[[latitude_column, longitude_column]].dropna()
    if coordinates.empty:
        return {}
    first_row = coordinates.iloc[0]
    return {
        "latitude": first_row[latitude_column],
        "longitude": first_row[longitude_column],
    }


def _first_existing_column(
    column_lookup: dict[str, Any],
    candidates: list[str],
) -> Any | None:
    for candidate in candidates:
        if candidate in column_lookup:
            return column_lookup[candidate]
    return None


def _configured_coordinates(metadata: dict[str, Any]) -> tuple[float, float] | None:
    latitude = _float_or_none(metadata.get("latitude"))
    longitude = _float_or_none(metadata.get("longitude"))
    if latitude is None or longitude is None:
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return round(latitude, 6), round(longitude, 6)


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fallback_coordinates(site_id: str, position: int) -> tuple[float, float]:
    angle = _stable_unit_interval(site_id, "angle") * math.tau
    radius = 0.012 + (_stable_unit_interval(site_id, "radius") * 0.04)
    offset = position * 0.002
    latitude = HEATMAP_DEFAULT_LATITUDE + math.cos(angle) * (radius + offset)
    longitude = HEATMAP_DEFAULT_LONGITUDE + math.sin(angle) * (radius + offset)
    return round(latitude, 6), round(longitude, 6)


def _stable_unit_interval(site_id: str, salt: str) -> float:
    raw = f"{site_id}|{salt}".encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:12], 16) / float(16**12)


def _build_heatmap_center(sites: list[dict[str, Any]]) -> dict[str, float]:
    if not sites:
        return {
            "latitude": HEATMAP_DEFAULT_LATITUDE,
            "longitude": HEATMAP_DEFAULT_LONGITUDE,
        }
    return {
        "latitude": round(
            sum(float(site["latitude"]) for site in sites) / len(sites),
            6,
        ),
        "longitude": round(
            sum(float(site["longitude"]) for site in sites) / len(sites),
            6,
        ),
    }


def _sites_min_date(sites: list[dict[str, Any]]) -> date | None:
    value: date | None = None
    for site in sites:
        value = _min_date(value, site.get("first_date"))
    return value


def _sites_max_date(sites: list[dict[str, Any]]) -> date | None:
    value: date | None = None
    for site in sites:
        value = _max_date(value, site.get("last_date"))
    return value


def _load_repository_total(
    repo: EnergyRepository,
    blob_name: str,
    filters: DashboardFilters,
) -> tuple[float, date | None, date | None]:
    try:
        df = repo.load_excel(blob_name, sheet_name="Donnees_Detaillees")
    except AzureDataError:
        return 0.0, None, None

    if "Energie_periode_kWh" not in df.columns:
        return 0.0, None, None

    filtered, first_date, last_date = _filter_dataframe_by_period(
        df,
        filters.date_from,
        filters.date_to,
    )
    energy_values = pd.Series(
        pd.to_numeric(
            filtered["Energie_periode_kWh"],
            errors="coerce",
        )
    )
    total_kwh = float(energy_values.sum())
    return total_kwh, first_date, last_date


def _filter_dataframe_by_period(
    df: pd.DataFrame,
    start_date: date | None,
    end_date: date | None,
) -> tuple[pd.DataFrame, date | None, date | None]:
    if "Date" not in df.columns:
        return df, None, None

    date_values = pd.to_datetime(df["Date"], errors="coerce")
    valid_dates = date_values.notna()
    filtered = df.loc[valid_dates].copy()
    filtered_dates = date_values.loc[valid_dates]

    if start_date is not None:
        mask = filtered_dates.dt.date >= start_date
        filtered = filtered.loc[mask]
        filtered_dates = filtered_dates.loc[mask]
    if end_date is not None:
        mask = filtered_dates.dt.date <= end_date
        filtered = filtered.loc[mask]
        filtered_dates = filtered_dates.loc[mask]

    if filtered_dates.empty:
        return filtered, None, None
    return (
        filtered,
        filtered_dates.min().date(),
        filtered_dates.max().date(),
    )


def _min_date(current: date | None, candidate: date | None) -> date | None:
    if current is None:
        return candidate
    if candidate is None:
        return current
    return min(current, candidate)


def _max_date(current: date | None, candidate: date | None) -> date | None:
    if current is None:
        return candidate
    if candidate is None:
        return current
    return max(current, candidate)


def _build_kpi_payload(
    totals: dict[str, Any],
    config: TenantConfig,
    start_date: date | None,
    end_date: date | None,
    source: str,
) -> dict[str, Any]:
    energy_config = config["energy"]
    general_config = config["general"]
    total_kwh = float(totals["total_kwh"])
    tariff_per_kwh = float(energy_config.get("tariff_per_kwh") or 0)
    carbon_factor = float(energy_config.get("carbon_factor_kg_per_kwh") or 0)
    energy_unit = str(energy_config.get("energy_unit") or "kWh")
    display_consumption = total_kwh / 1000 if energy_unit == "MWh" else total_kwh
    carbon_kg = total_kwh * carbon_factor

    return {
        "period": {
            "start_date": _format_period_date(start_date, totals["first_date"]),
            "end_date": _format_period_date(end_date, totals["last_date"]),
        },
        "source": source,
        "energy_unit": energy_unit,
        "currency": str(general_config.get("currency") or "USD"),
        "total_consumption_kwh": total_kwh,
        "display_consumption": display_consumption,
        "estimated_cost": total_kwh * tariff_per_kwh,
        "carbon_kg_co2e": carbon_kg,
        "carbon_tco2e": carbon_kg / 1000,
        "tariff_per_kwh": tariff_per_kwh,
        "carbon_factor_kg_per_kwh": carbon_factor,
        "building_count": int(totals["building_count"]),
    }


def _format_period_date(
    requested_date: date | None,
    data_date: date | None,
) -> str | None:
    value = requested_date or data_date
    if value is None:
        return None
    return value.isoformat()


def _load_mongo_trend_readings(
    tenant_id: str,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> list[EnergyReading]:
    if not filter_allows_electricity(filters.energy_type):
        return []

    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    match = _build_energy_match(
        tenant_id,
        filtered_building_ids,
        LOAD_CURVE_MEASURE,
    )
    if match is None:
        return []

    timestamp_filter = _build_timestamp_filter(filters.date_from, filters.date_to)
    if timestamp_filter:
        match["timestamp"] = timestamp_filter

    collection = get_energy_data_collection()
    latest = collection.find_one(match, sort=[("timestamp", -1)])
    if latest is None:
        return []

    reference = _normalize_timestamp(latest.get("timestamp"))
    if reference is None:
        return []

    window_start = _trend_query_start(reference)
    window_timestamp_filter = dict(timestamp_filter)
    requested_start = window_timestamp_filter.get("$gte")
    if requested_start is None:
        window_timestamp_filter["$gte"] = window_start
    else:
        window_timestamp_filter["$gte"] = max(requested_start, window_start)
    window_match = {**match, "timestamp": window_timestamp_filter}
    docs = collection.find(window_match).sort("timestamp", 1)
    return [
        reading
        for doc in docs
        if (
            reading := _reading_from_record(doc.get("timestamp"), doc.get("energy_kwh"))
        )
        is not None
    ]


def _load_repository_trend_readings(
    repo: EnergyRepository,
    allowed_building_ids: list[str] | None,
    filters: DashboardFilters,
) -> list[EnergyReading]:
    filtered_building_ids = _resolve_filtered_building_ids(
        allowed_building_ids,
        filters.site_id,
    )
    if filtered_building_ids is not None and not filtered_building_ids:
        return []

    allowed_set = set(filtered_building_ids) if filtered_building_ids else None
    readings: list[EnergyReading] = []
    for blob_name in repo.list_blobs():
        if allowed_set is not None and blob_name not in allowed_set:
            continue
        if not blob_name.lower().endswith((".xls", ".xlsx")):
            continue
        if not energy_type_matches(
            filters.energy_type,
            _repository_blob_energy_type(blob_name),
        ):
            continue
        readings.extend(_load_repository_blob_readings(repo, blob_name))
    return _filter_readings_by_period(readings, filters)


def _load_repository_blob_readings(
    repo: EnergyRepository,
    blob_name: str,
) -> list[EnergyReading]:
    try:
        df = repo.load_excel(blob_name, sheet_name="Donnees_Detaillees")
    except AzureDataError:
        return []

    if "Date" not in df.columns or "Energie_periode_kWh" not in df.columns:
        return []

    timestamps = pd.Series(pd.to_datetime(df["Date"], errors="coerce", utc=True))
    energy_values = pd.Series(pd.to_numeric(df["Energie_periode_kWh"], errors="coerce"))
    valid_rows = timestamps.notna() & energy_values.notna()
    return [
        (timestamp.to_pydatetime(), float(energy_kwh))
        for timestamp, energy_kwh in zip(
            timestamps.loc[valid_rows],
            energy_values.loc[valid_rows],
            strict=False,
        )
    ]


def _reading_from_record(timestamp: Any, energy_kwh: Any) -> EnergyReading | None:
    parsed_timestamp = _normalize_timestamp(timestamp)
    if parsed_timestamp is None:
        return None
    try:
        return parsed_timestamp, float(energy_kwh or 0)
    except (TypeError, ValueError):
        return None


def _filter_readings_by_period(
    readings: list[EnergyReading],
    filters: DashboardFilters,
) -> list[EnergyReading]:
    if not filters.has_period:
        return readings

    return [
        (timestamp, energy_kwh)
        for timestamp, energy_kwh in readings
        if _timestamp_matches_period(timestamp, filters)
    ]


def _timestamp_matches_period(
    timestamp: datetime,
    filters: DashboardFilters,
) -> bool:
    timestamp_date = timestamp.date()
    if filters.date_from is not None and timestamp_date < filters.date_from:
        return False
    if filters.date_to is not None and timestamp_date > filters.date_to:
        return False
    return True


def _normalize_timestamp(value: Any) -> datetime | None:
    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None
    if isinstance(parsed, pd.Timestamp):
        return parsed.to_pydatetime()
    if isinstance(parsed, datetime):
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def _trend_query_start(reference: datetime) -> datetime:
    reference_day = reference.date()
    week_start = reference_day - timedelta(days=reference_day.weekday())
    previous_week_start = week_start - timedelta(days=7)
    hourly_start = _floor_hour(reference) - timedelta(hours=23)
    weekly_start = datetime.combine(
        previous_week_start,
        time.min,
        tzinfo=timezone.utc,
    )
    return min(hourly_start, weekly_start)


def _build_trend_payload(
    readings: list[EnergyReading],
    config: TenantConfig,
    source: str,
) -> dict[str, Any]:
    energy_unit = str(config["energy"].get("energy_unit") or "kWh")
    if not readings:
        return {
            "source": source,
            "energy_unit": energy_unit,
            "reference_timestamp": None,
            "last_24h": {
                "start_timestamp": None,
                "end_timestamp": None,
                "points": [],
            },
            "weekly": {
                "current_week_start": None,
                "current_week_end": None,
                "previous_week_start": None,
                "previous_week_end": None,
                "points": [],
            },
        }

    reference = max(timestamp for timestamp, _ in readings)
    return {
        "source": source,
        "energy_unit": energy_unit,
        "reference_timestamp": _format_timestamp(reference),
        "last_24h": _build_last_24h_trend(readings, reference, energy_unit),
        "weekly": _build_weekly_trend(readings, reference, energy_unit),
    }


def _build_last_24h_trend(
    readings: list[EnergyReading],
    reference: datetime,
    energy_unit: str,
) -> dict[str, Any]:
    end_hour = _floor_hour(reference)
    start_hour = end_hour - timedelta(hours=23)
    exclusive_end = end_hour + timedelta(hours=1)
    buckets: TimeBucket = {}

    for timestamp, energy_kwh in readings:
        if start_hour <= timestamp < exclusive_end:
            bucket = _floor_hour(timestamp)
            buckets[bucket] = buckets.get(bucket, 0.0) + energy_kwh

    points = [
        _build_hourly_point(
            start_hour + timedelta(hours=offset),
            buckets,
            energy_unit,
        )
        for offset in range(24)
    ]
    return {
        "start_timestamp": _format_timestamp(start_hour),
        "end_timestamp": _format_timestamp(end_hour),
        "points": points,
    }


def _build_weekly_trend(
    readings: list[EnergyReading],
    reference: datetime,
    energy_unit: str,
) -> dict[str, Any]:
    current_week_start = reference.date() - timedelta(days=reference.date().weekday())
    current_week_end = current_week_start + timedelta(days=6)
    previous_week_start = current_week_start - timedelta(days=7)
    previous_week_end = current_week_start - timedelta(days=1)
    buckets: TimeBucket = {}

    for timestamp, energy_kwh in readings:
        reading_day = timestamp.date()
        if previous_week_start <= reading_day <= current_week_end:
            buckets[reading_day] = buckets.get(reading_day, 0.0) + energy_kwh

    points = [
        _build_weekly_point(
            offset,
            current_week_start,
            previous_week_start,
            reference.date(),
            buckets,
            energy_unit,
        )
        for offset in range(7)
    ]
    return {
        "current_week_start": current_week_start.isoformat(),
        "current_week_end": current_week_end.isoformat(),
        "previous_week_start": previous_week_start.isoformat(),
        "previous_week_end": previous_week_end.isoformat(),
        "points": points,
    }


def _build_hourly_point(
    bucket: datetime,
    buckets: TimeBucket,
    energy_unit: str,
) -> dict[str, Any]:
    consumption_kwh = _bucket_value(buckets, bucket)
    return {
        "timestamp": _format_timestamp(bucket),
        "label": bucket.strftime("%H:%M"),
        "consumption_kwh": consumption_kwh,
        "display_consumption": _display_consumption(consumption_kwh, energy_unit),
    }


def _build_weekly_point(
    offset: int,
    current_week_start: date,
    previous_week_start: date,
    reference_day: date,
    buckets: TimeBucket,
    energy_unit: str,
) -> dict[str, Any]:
    current_day = current_week_start + timedelta(days=offset)
    previous_day = previous_week_start + timedelta(days=offset)
    current_consumption = (
        _bucket_value(buckets, current_day) if current_day <= reference_day else None
    )
    previous_consumption = _bucket_value(buckets, previous_day)

    return {
        "weekday": offset,
        "label": WEEKDAY_LABELS[offset],
        "current_date": current_day.isoformat(),
        "previous_date": previous_day.isoformat(),
        "current_consumption_kwh": current_consumption,
        "previous_consumption_kwh": previous_consumption,
        "current_display_consumption": _display_consumption(
            current_consumption,
            energy_unit,
        ),
        "previous_display_consumption": _display_consumption(
            previous_consumption,
            energy_unit,
        ),
    }


def _floor_hour(value: datetime) -> datetime:
    return value.replace(minute=0, second=0, microsecond=0)


def _bucket_value(buckets: TimeBucket, key: datetime | date) -> float | None:
    if key not in buckets:
        return None
    return buckets[key]


def _display_consumption(
    consumption_kwh: float | None,
    energy_unit: str,
) -> float | None:
    if consumption_kwh is None:
        return None
    if energy_unit == "MWh":
        return consumption_kwh / 1000
    return consumption_kwh


def _format_timestamp(value: datetime) -> str:
    return value.isoformat()
