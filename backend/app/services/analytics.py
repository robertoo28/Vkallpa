from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any, Protocol

import pandas as pd
from fastapi import HTTPException, status

from ..auth.service import DEFAULT_TENANT_CONFIG, CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_companies_collection,
    get_data_sources_collection,
    get_energy_data_collection,
)
from .data_repository import AzureDataError
from .enedis_mock import DAILY_CONSUMPTION_MEASURE, ENEDIS_SOURCE_TYPE


class EnergyRepository(Protocol):
    """Repository contract used to read tenant-scoped energy data."""

    def list_blobs(self) -> list[str]:
        """Return the available energy data files or building identifiers."""
        ...

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        """Return energy data for a file-like building source."""
        ...


TenantConfig = dict[str, dict[str, Any]]


def build_energy_kpis(
    current_user: CurrentUserContext,
    repo: EnergyRepository,
    start_date: str | None = None,
    end_date: str | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Build tenant-scoped energy KPIs for the dashboard."""
    period_start = _parse_date(start_date, "start_date")
    period_end = _parse_date(end_date, "end_date")
    _validate_period(period_start, period_end)

    tenant_scope = _resolve_tenant_scope(current_user, tenant_id)
    if _tenant_uses_enedis(tenant_scope["tenant_id"]):
        totals = _aggregate_mongo_energy(
            tenant_scope["tenant_id"],
            tenant_scope["allowed_building_ids"],
            period_start,
            period_end,
        )
        return _build_kpi_payload(
            totals,
            tenant_scope["config"],
            period_start,
            period_end,
            source="enedis_mock",
        )

    totals = _aggregate_repository_energy(
        repo,
        tenant_scope["allowed_building_ids"],
        period_start,
        period_end,
    )
    return _build_kpi_payload(
        totals,
        tenant_scope["config"],
        period_start,
        period_end,
        source="repository",
    )


def _parse_date(value: str | None, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must use YYYY-MM-DD format",
        ) from exc


def _validate_period(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must be greater than or equal to start_date",
        )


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
    start_date: date | None,
    end_date: date | None,
) -> dict[str, datetime]:
    timestamp_filter: dict[str, datetime] = {}
    if start_date is not None:
        timestamp_filter["$gte"] = _to_utc_start(start_date)
    if end_date is not None:
        timestamp_filter["$lte"] = _to_utc_exclusive_end(end_date)
    return timestamp_filter


def _aggregate_mongo_energy(
    tenant_id: str,
    allowed_building_ids: list[str] | None,
    start_date: date | None,
    end_date: date | None,
) -> dict[str, Any]:
    if allowed_building_ids is not None and not allowed_building_ids:
        return _empty_totals()

    match: dict[str, Any] = {
        "tenant_id": tenant_id,
        "measure_type": DAILY_CONSUMPTION_MEASURE,
    }
    if allowed_building_ids is not None:
        match["building_id"] = {"$in": allowed_building_ids}

    timestamp_filter = _build_timestamp_filter(start_date, end_date)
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


def _aggregate_repository_energy(
    repo: EnergyRepository,
    allowed_building_ids: list[str] | None,
    start_date: date | None,
    end_date: date | None,
) -> dict[str, Any]:
    if allowed_building_ids is not None and not allowed_building_ids:
        return _empty_totals()

    try:
        blob_names = repo.list_blobs()
    except AzureDataError:
        raise

    allowed_set = set(allowed_building_ids) if allowed_building_ids else None
    total_kwh = 0.0
    first_date: date | None = None
    last_date: date | None = None
    building_count = 0

    for blob_name in blob_names:
        if allowed_set is not None and blob_name not in allowed_set:
            continue
        if not blob_name.lower().endswith((".xls", ".xlsx")):
            continue

        building_total, building_first, building_last = _load_repository_total(
            repo,
            blob_name,
            start_date,
            end_date,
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


def _load_repository_total(
    repo: EnergyRepository,
    blob_name: str,
    start_date: date | None,
    end_date: date | None,
) -> tuple[float, date | None, date | None]:
    try:
        df = repo.load_excel(blob_name, sheet_name="Donnees_Detaillees")
    except AzureDataError:
        return 0.0, None, None

    if "Energie_periode_kWh" not in df.columns:
        return 0.0, None, None

    filtered, first_date, last_date = _filter_dataframe_by_period(
        df,
        start_date,
        end_date,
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
