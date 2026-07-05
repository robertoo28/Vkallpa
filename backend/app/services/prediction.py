from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, cast

import numpy as np
import pandas as pd
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status
from sklearn.ensemble import RandomForestRegressor

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import get_companies_collection, get_energy_data_collection
from .enedis_mock import LOAD_CURVE_MEASURE

MODEL_TYPE = "random_forest_regressor"
MODEL_VERSION = 1
MIN_HOURLY_POINTS = 48
MIN_SUPERVISED_ROWS = 24
MAX_HISTORY_POINTS = 168
MAX_HORIZON_HOURS = 168
FORECAST_INTERVAL = "1h"
FEATURE_COLUMNS = [
    "hour",
    "day_of_week",
    "month",
    "is_weekend",
    "lag_1",
    "lag_24",
    "rolling_6_mean",
    "rolling_24_mean",
]


@dataclass(frozen=True)
class ForecastDataset:
    """Prepared hourly energy series and feature matrix for forecasting."""

    history: pd.Series
    features: pd.DataFrame
    target: pd.Series
    raw_record_count: int
    building_count: int
    site_count: int
    start_timestamp: datetime
    end_timestamp: datetime


def build_energy_forecast(
    actor: CurrentUserContext,
    tenant_id: str | None,
    *,
    building_id: str | None,
    site_id: str | None,
    horizon_hours: int,
) -> dict[str, Any]:
    """Build a tenant-scoped energy forecast from normalized energy data."""
    if horizon_hours < 1 or horizon_hours > MAX_HORIZON_HOURS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"horizon_hours must be between 1 and {MAX_HORIZON_HOURS}",
        )

    resolved_tenant_id = resolve_prediction_tenant(actor, tenant_id)
    records = _load_forecast_records(
        actor,
        resolved_tenant_id,
        building_id=building_id,
        site_id=site_id,
    )
    dataset = _build_dataset(records)
    validation_metrics = _validate_model(dataset.features, dataset.target)
    model = _fit_model(dataset.features, dataset.target)
    forecast = _forecast_future(
        model,
        dataset.history,
        horizon_hours,
        validation_metrics["rmse_kwh"],
    )

    trained_at = datetime.now(timezone.utc).isoformat()
    return {
        "tenant_id": resolved_tenant_id,
        "filters": {
            "building_id": building_id,
            "site_id": site_id,
            "horizon_hours": horizon_hours,
        },
        "historical": _serialize_history(dataset.history),
        "forecast": forecast,
        "metrics": validation_metrics,
        "model_metadata": {
            "model_type": MODEL_TYPE,
            "model_version": MODEL_VERSION,
            "trained_at": trained_at,
            "interval": FORECAST_INTERVAL,
            "feature_columns": FEATURE_COLUMNS,
            "training_points": int(len(dataset.target)),
            "raw_record_count": dataset.raw_record_count,
            "building_count": dataset.building_count,
            "site_count": dataset.site_count,
            "training_start": dataset.start_timestamp.isoformat(),
            "training_end": dataset.end_timestamp.isoformat(),
        },
    }


def resolve_prediction_tenant(
    actor: CurrentUserContext,
    requested_tenant_id: str | None,
) -> str:
    """Resolve and authorize the tenant used by prediction operations."""
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = _get_company_by_identifier(requested_tenant_id)
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        return str(company.get("tenant_id") or company["slug"])

    actor_tenant_id = actor.company_tenant_id
    if actor_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id in {
        None,
        actor_tenant_id,
        actor.company_id,
        actor.company_slug,
    }:
        return actor_tenant_id
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def _fit_model(features: pd.DataFrame, target: pd.Series) -> RandomForestRegressor:
    model = RandomForestRegressor(
        n_estimators=80,
        min_samples_leaf=2,
        random_state=42,
        n_jobs=1,
    )
    model.fit(features, target)
    return model


def _validate_model(features: pd.DataFrame, target: pd.Series) -> dict[str, Any]:
    validation_size = max(6, min(24, len(target) // 5))
    if len(target) <= validation_size:
        _raise_not_enough_data()

    train_features = features.iloc[:-validation_size]
    train_target = target.iloc[:-validation_size]
    validation_features = features.iloc[-validation_size:]
    validation_target = target.iloc[-validation_size:]

    model = _fit_model(train_features, train_target)
    predicted = np.asarray(cast(Any, model.predict(validation_features)), dtype=float)
    actual = np.asarray(validation_target, dtype=float)
    residuals = actual - predicted
    mae = float(np.mean(np.abs(residuals)))
    rmse = float(np.sqrt(np.mean(np.square(residuals))))
    non_zero = np.where(np.abs(actual) > 0.001, actual, np.nan)
    mape_values = np.abs((actual - predicted) / non_zero)
    valid_mape_values = mape_values[~np.isnan(mape_values)]
    mape = float(np.mean(valid_mape_values) * 100) if valid_mape_values.size else 0.0

    return {
        "mae_kwh": round(mae, 3),
        "rmse_kwh": round(rmse, 3),
        "mape_pct": round(mape, 2),
        "validation_points": int(validation_size),
        "historical_points": int(len(target)),
    }


def _load_forecast_records(
    actor: CurrentUserContext,
    tenant_id: str,
    *,
    building_id: str | None,
    site_id: str | None,
) -> list[dict[str, Any]]:
    query = _build_record_query(actor, tenant_id, building_id, site_id)
    projection = {
        "_id": 0,
        "timestamp": 1,
        "energy_kwh": 1,
        "building_id": 1,
        "site_id": 1,
        "measure_type": 1,
        "direction": 1,
    }
    return list(
        get_energy_data_collection().find(query, projection).sort("timestamp", 1)
    )


def _build_record_query(
    actor: CurrentUserContext,
    tenant_id: str,
    building_id: str | None,
    site_id: str | None,
) -> dict[str, Any]:
    query: dict[str, Any] = {
        "tenant_id": tenant_id,
        "$and": [
            {
                "$or": [
                    {"measure_type": LOAD_CURVE_MEASURE},
                    {"measure_type": {"$exists": False}},
                ]
            },
            {
                "$or": [
                    {"direction": "CONS"},
                    {"direction": {"$exists": False}},
                ]
            },
        ],
    }
    allowed_buildings = _allowed_buildings(actor)
    if building_id:
        _assert_building_access(building_id, allowed_buildings)
        query["building_id"] = building_id
    elif allowed_buildings is not None:
        if not allowed_buildings:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden",
            )
        query["building_id"] = {"$in": allowed_buildings}

    if site_id:
        query["site_id"] = site_id
    return query


def _allowed_buildings(actor: CurrentUserContext) -> list[str] | None:
    if actor.role == ROLE_VKALLPA_ADMIN:
        return None
    return list(actor.effective_building_ids or [])


def _assert_building_access(
    building_id: str,
    allowed_buildings: list[str] | None,
) -> None:
    if allowed_buildings is None or building_id in allowed_buildings:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def _build_dataset(records: list[dict[str, Any]]) -> ForecastDataset:
    if not records:
        _raise_not_enough_data()

    frame = pd.DataFrame.from_records(records)
    timestamps = pd.Series(
        pd.to_datetime(frame["timestamp"], errors="coerce", utc=True)
    )
    energy_values = pd.Series(pd.to_numeric(frame["energy_kwh"], errors="coerce"))
    valid_rows = timestamps.notna() & energy_values.notna()
    frame = frame.loc[valid_rows].copy()
    timestamps = timestamps.loc[valid_rows]
    energy_values = energy_values.loc[valid_rows]

    if len(frame) < MIN_HOURLY_POINTS:
        _raise_not_enough_data()

    hourly = _build_hourly_history(timestamps, energy_values)
    supervised = _build_supervised_frame(hourly)
    if len(supervised) < MIN_SUPERVISED_ROWS:
        _raise_not_enough_data()

    features = cast(pd.DataFrame, supervised.loc[:, FEATURE_COLUMNS].astype(float))
    target = cast(pd.Series, supervised.loc[:, "target"].astype(float))
    return ForecastDataset(
        history=hourly,
        features=features,
        target=target,
        raw_record_count=len(frame),
        building_count=_unique_count(frame, "building_id"),
        site_count=_unique_count(frame, "site_id"),
        start_timestamp=_to_datetime(hourly.index.min()),
        end_timestamp=_to_datetime(hourly.index.max()),
    )


def _build_hourly_history(
    timestamps: pd.Series,
    energy_values: pd.Series,
) -> pd.Series:
    indexed = pd.DataFrame(
        {"energy_kwh": energy_values.astype(float).to_numpy()},
        index=pd.DatetimeIndex(timestamps),
    ).sort_index()
    hourly = indexed["energy_kwh"].resample(FORECAST_INTERVAL).sum(min_count=1)
    hourly = hourly.asfreq(FORECAST_INTERVAL)
    if hourly.isna().any():
        hourly = hourly.interpolate(limit_direction="both").ffill().bfill()
    hourly = hourly.dropna().astype(float)
    if len(hourly) < MIN_HOURLY_POINTS:
        _raise_not_enough_data()
    return hourly


def _build_supervised_frame(history: pd.Series) -> pd.DataFrame:
    frame = pd.DataFrame({"target": history.astype(float)})
    timestamps = pd.Series(pd.DatetimeIndex(frame.index), index=frame.index)
    frame["hour"] = timestamps.dt.hour.astype(float)
    frame["day_of_week"] = timestamps.dt.dayofweek.astype(float)
    frame["month"] = timestamps.dt.month.astype(float)
    frame["is_weekend"] = (timestamps.dt.dayofweek >= 5).astype(float)
    frame["lag_1"] = frame["target"].shift(1)
    frame["lag_24"] = frame["target"].shift(24)
    shifted = frame["target"].shift(1)
    frame["rolling_6_mean"] = shifted.rolling(6, min_periods=3).mean()
    frame["rolling_24_mean"] = shifted.rolling(24, min_periods=6).mean()
    return frame.dropna()


def _forecast_future(
    model: RandomForestRegressor,
    history: pd.Series,
    horizon_hours: int,
    rmse_kwh: float,
) -> list[dict[str, Any]]:
    mutable_history = history.copy()
    current_timestamp = _to_timestamp(cast(Any, mutable_history.index.max()))
    points: list[dict[str, Any]] = []

    for offset in range(1, horizon_hours + 1):
        timestamp = cast(
            pd.Timestamp,
            current_timestamp + pd.Timedelta(hours=offset),
        )
        features = _build_future_features(timestamp, mutable_history)
        prediction = max(0.0, float(cast(Any, model.predict(features))[0]))
        mutable_history = pd.concat(
            [mutable_history, pd.Series([prediction], index=[timestamp])]
        )
        interval = max(rmse_kwh, prediction * 0.08)
        points.append(
            {
                "timestamp": _serialize_timestamp(timestamp),
                "predicted_energy_kwh": round(prediction, 3),
                "lower_bound_kwh": round(max(0.0, prediction - interval), 3),
                "upper_bound_kwh": round(prediction + interval, 3),
            }
        )

    return points


def _build_future_features(
    timestamp: pd.Timestamp,
    history: pd.Series,
) -> pd.DataFrame:
    row = {
        "hour": float(timestamp.hour),
        "day_of_week": float(timestamp.dayofweek),
        "month": float(timestamp.month),
        "is_weekend": float(timestamp.dayofweek >= 5),
        "lag_1": float(history.iloc[-1]),
        "lag_24": float(history.iloc[-24])
        if len(history) >= 24
        else float(history.mean()),
        "rolling_6_mean": float(history.tail(6).mean()),
        "rolling_24_mean": float(history.tail(24).mean()),
    }
    return pd.DataFrame([row], columns=FEATURE_COLUMNS).astype(float)


def _serialize_history(history: pd.Series) -> list[dict[str, Any]]:
    return [
        {
            "timestamp": _serialize_timestamp(timestamp),
            "energy_kwh": round(float(value), 3),
        }
        for timestamp, value in history.tail(MAX_HISTORY_POINTS).items()
    ]


def _serialize_timestamp(value: Any) -> str:
    return _to_timestamp(value).isoformat()


def _to_timestamp(value: Any) -> pd.Timestamp:
    parsed = pd.Timestamp(value)
    if pd.isna(parsed):
        raise ValueError("Invalid timestamp")
    if parsed.tzinfo is None:
        return cast(pd.Timestamp, parsed.tz_localize(timezone.utc))
    return cast(pd.Timestamp, parsed.tz_convert(timezone.utc))


def _to_datetime(value: Any) -> datetime:
    timestamp = _to_timestamp(value)
    return timestamp.to_pydatetime()


def _unique_count(frame: pd.DataFrame, column: str) -> int:
    if column not in frame:
        return 0
    return int(cast(Any, frame[column].dropna().astype(str).nunique()))


def _parse_object_id(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except InvalidId:
        return None


def _get_company_by_identifier(identifier: str) -> dict[str, Any] | None:
    companies = get_companies_collection()
    object_id = _parse_object_id(identifier)
    if object_id is not None:
        company = companies.find_one({"_id": object_id})
        if company is not None:
            return company
    company = companies.find_one({"tenant_id": identifier})
    if company is not None:
        return company
    return companies.find_one({"slug": identifier})


def _raise_not_enough_data() -> None:
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"At least {MIN_HOURLY_POINTS} valid hourly energy points are "
            "required to build a forecast"
        ),
    )
