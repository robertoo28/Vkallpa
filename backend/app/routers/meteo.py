from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..auth.dependencies import (
    get_current_user,
    get_scoped_data_repository,
    require_module_access,
)
from ..auth.service import CurrentUserContext
from ..services.analytics import EnergyRepository
from ..services.data_repository import DataRepository, ScopedDataRepository
from ..services.enedis_mock import EnedisMongoRepository
from ..services.meteo import OpenMeteoClient, WeatherClient, build_meteo_summary

router = APIRouter(
    prefix="/meteo",
    tags=["meteo"],
    dependencies=[Depends(require_module_access("meteo"))],
)


class MeteoLocation(BaseModel):
    """Location used to request the weather forecast."""

    site_id: str | None = None
    label: str
    latitude: float
    longitude: float
    source: str


class MeteoCurrent(BaseModel):
    """Current weather values returned by Open-Meteo."""

    time: str | None = None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None
    weather_code: int | None = None


class MeteoHourlyPoint(BaseModel):
    """Hourly forecast point used by the Meteo screen."""

    time: str
    temperature_c: float | None = None
    humidity_pct: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None


class MeteoDailySummary(BaseModel):
    """Daily aggregate derived from the hourly forecast."""

    date: str
    avg_temperature_c: float | None = None
    min_temperature_c: float | None = None
    max_temperature_c: float | None = None
    precipitation_mm: float
    max_wind_speed_kmh: float | None = None


class MeteoSource(BaseModel):
    """External public weather source metadata."""

    provider: str
    dataset: str
    url: str


class MeteoSummaryResponse(BaseModel):
    """Tenant-scoped Meteo response."""

    tenant_id: str
    location: MeteoLocation
    current: MeteoCurrent
    hourly: list[MeteoHourlyPoint]
    daily: list[MeteoDailySummary]
    source: MeteoSource


def get_weather_client() -> WeatherClient:
    """Return the public weather client used by the Meteo module."""
    return OpenMeteoClient()


@router.get("/summary", response_model=MeteoSummaryResponse)
def get_meteo_summary(
    tenant_id: str | None = Query(default=None, max_length=120),
    site_id: str | None = Query(default=None, min_length=1, max_length=160),
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository
    | DataRepository
    | ScopedDataRepository
    | EnedisMongoRepository = Depends(get_scoped_data_repository),
    weather_client: WeatherClient = Depends(get_weather_client),
) -> MeteoSummaryResponse:
    """Return current weather and hourly forecast for the selected tenant/site."""
    return MeteoSummaryResponse.model_validate(
        build_meteo_summary(
            current_user,
            repo,
            weather_client,
            tenant_id,
            site_id=site_id,
        )
    )
