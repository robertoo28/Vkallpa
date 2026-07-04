from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..auth.dependencies import get_current_user, require_module_access
from ..auth.service import CurrentUserContext
from ..services.prediction import build_energy_forecast

router = APIRouter(
    prefix="/prediction",
    tags=["prediction"],
    dependencies=[Depends(require_module_access("prediction"))],
)


class ForecastFilters(BaseModel):
    """Filters applied to the tenant forecast request."""

    building_id: str | None = None
    site_id: str | None = None
    horizon_hours: int


class HistoricalPoint(BaseModel):
    """Historical hourly energy point returned for chart context."""

    timestamp: str
    energy_kwh: float


class ForecastPoint(BaseModel):
    """Predicted hourly energy point with a basic uncertainty interval."""

    timestamp: str
    predicted_energy_kwh: float
    lower_bound_kwh: float
    upper_bound_kwh: float


class ForecastMetrics(BaseModel):
    """Validation metrics computed on the most recent historical window."""

    mae_kwh: float
    rmse_kwh: float
    mape_pct: float
    validation_points: int
    historical_points: int


class ForecastModelMetadata(BaseModel):
    """Metadata describing the forecasting model and training data."""

    model_type: str
    model_version: int
    trained_at: str
    interval: str
    feature_columns: list[str]
    training_points: int
    raw_record_count: int
    building_count: int
    site_count: int
    training_start: str
    training_end: str


class ForecastResponse(BaseModel):
    """Tenant forecast response used by the Prediction screen."""

    tenant_id: str
    filters: ForecastFilters
    historical: list[HistoricalPoint]
    forecast: list[ForecastPoint]
    metrics: ForecastMetrics
    model_metadata: ForecastModelMetadata


@router.get("/forecast", response_model=ForecastResponse)
def get_prediction_forecast(
    tenant_id: str | None = Query(default=None, max_length=120),
    building_id: str | None = Query(default=None, min_length=1, max_length=160),
    site_id: str | None = Query(default=None, min_length=1, max_length=160),
    horizon_hours: int = Query(default=24, ge=1, le=168),
    current_user: CurrentUserContext = Depends(get_current_user),
) -> ForecastResponse:
    """Return a tenant-scoped energy forecast from normalized energy history."""
    result: dict[str, Any] = build_energy_forecast(
        current_user,
        tenant_id,
        building_id=building_id,
        site_id=site_id,
        horizon_hours=horizon_hours,
    )
    return ForecastResponse.model_validate(result)
