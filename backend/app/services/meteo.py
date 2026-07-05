from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from .analytics import EnergyRepository, build_energy_heatmap
from .dashboard_filters import build_dashboard_filters
from .tenant_scope import resolve_tenant_id

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_LATITUDE = 43.6047
DEFAULT_LONGITUDE = 1.4442
MAX_HOURLY_POINTS = 24
OPEN_METEO_TIMEOUT_SECONDS = 8


class WeatherClient(Protocol):
    """Client contract used to fetch public weather forecasts."""

    def get_forecast(self, latitude: float, longitude: float) -> dict[str, Any]:
        """Return a raw forecast payload for a coordinate pair."""
        ...


class WeatherFetchError(Exception):
    """Raised when the external weather provider cannot be reached."""


class OpenMeteoClient:
    """Small Open-Meteo HTTP client backed by the public forecast API."""

    def get_forecast(self, latitude: float, longitude: float) -> dict[str, Any]:
        """Fetch the current and hourly forecast for a coordinate pair."""
        params = urlencode(
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": ",".join(
                    [
                        "temperature_2m",
                        "relative_humidity_2m",
                        "precipitation",
                        "wind_speed_10m",
                        "weather_code",
                    ]
                ),
                "hourly": ",".join(
                    [
                        "temperature_2m",
                        "relative_humidity_2m",
                        "precipitation",
                        "wind_speed_10m",
                    ]
                ),
                "timezone": "auto",
                "forecast_days": 2,
            }
        )
        url = f"{OPEN_METEO_FORECAST_URL}?{params}"
        try:
            with urlopen(url, timeout=OPEN_METEO_TIMEOUT_SECONDS) as response:
                raw_payload = response.read()
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise WeatherFetchError("Open-Meteo request failed") from exc

        try:
            parsed = json.loads(raw_payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise WeatherFetchError("Open-Meteo returned invalid JSON") from exc
        if not isinstance(parsed, dict):
            raise WeatherFetchError("Open-Meteo returned an invalid payload")
        return parsed


def build_meteo_summary(
    actor: CurrentUserContext,
    repo: EnergyRepository,
    client: WeatherClient,
    tenant_id: str | None,
    *,
    site_id: str | None,
) -> dict[str, Any]:
    """Build a tenant-scoped weather summary from Open-Meteo."""
    resolved_tenant_id = resolve_tenant_id(actor, tenant_id)
    location = _resolve_location(actor, repo, resolved_tenant_id, site_id)

    try:
        raw_forecast = client.get_forecast(
            float(location["latitude"]),
            float(location["longitude"]),
        )
    except WeatherFetchError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Open-Meteo error",
        ) from exc

    hourly = _build_hourly_points(raw_forecast.get("hourly"))
    return {
        "tenant_id": resolved_tenant_id,
        "location": location,
        "current": _build_current_weather(raw_forecast.get("current")),
        "hourly": hourly,
        "daily": _build_daily_summaries(hourly),
        "source": {
            "provider": "Open-Meteo",
            "dataset": "Forecast API",
            "url": OPEN_METEO_FORECAST_URL,
        },
    }


def _resolve_location(
    actor: CurrentUserContext,
    repo: EnergyRepository,
    tenant_id: str,
    site_id: str | None,
) -> dict[str, Any]:
    filters = build_dashboard_filters(site_id=site_id, energy_type="electricity")
    heatmap = build_energy_heatmap(actor, repo, tenant_id=tenant_id, filters=filters)
    selected_site = _select_site(heatmap.get("sites", []), site_id)
    if selected_site is not None:
        return {
            "site_id": selected_site["id"],
            "label": selected_site["label"],
            "latitude": selected_site["latitude"],
            "longitude": selected_site["longitude"],
            "source": selected_site["location_source"],
        }
    return {
        "site_id": site_id,
        "label": site_id or "Tenant",
        "latitude": DEFAULT_LATITUDE,
        "longitude": DEFAULT_LONGITUDE,
        "source": "default",
    }


def _select_site(
    sites: list[dict[str, Any]],
    site_id: str | None,
) -> dict[str, Any] | None:
    if not sites:
        return None
    if site_id is None:
        return sites[0]
    for site in sites:
        if str(site.get("id")) == site_id:
            return site
    return None


def _build_current_weather(raw_current: Any) -> dict[str, Any]:
    current = raw_current if isinstance(raw_current, dict) else {}
    return {
        "time": _string_or_none(current.get("time")),
        "temperature_c": _round_or_none(current.get("temperature_2m")),
        "humidity_pct": _round_or_none(current.get("relative_humidity_2m")),
        "precipitation_mm": _round_or_none(current.get("precipitation")),
        "wind_speed_kmh": _round_or_none(current.get("wind_speed_10m")),
        "weather_code": _int_or_none(current.get("weather_code")),
    }


def _build_hourly_points(raw_hourly: Any) -> list[dict[str, Any]]:
    hourly = raw_hourly if isinstance(raw_hourly, dict) else {}
    times = _list_value(hourly.get("time"))
    temperature = _list_value(hourly.get("temperature_2m"))
    humidity = _list_value(hourly.get("relative_humidity_2m"))
    precipitation = _list_value(hourly.get("precipitation"))
    wind_speed = _list_value(hourly.get("wind_speed_10m"))

    points: list[dict[str, Any]] = []
    for index, timestamp in enumerate(times[:MAX_HOURLY_POINTS]):
        points.append(
            {
                "time": str(timestamp),
                "temperature_c": _round_or_none(_at(temperature, index)),
                "humidity_pct": _round_or_none(_at(humidity, index)),
                "precipitation_mm": _round_or_none(_at(precipitation, index)),
                "wind_speed_kmh": _round_or_none(_at(wind_speed, index)),
            }
        )
    return points


def _build_daily_summaries(hourly: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for point in hourly:
        day = str(point["time"])[:10]
        grouped[day].append(point)

    return [
        {
            "date": day,
            "avg_temperature_c": _average(item.get("temperature_c") for item in points),
            "min_temperature_c": _minimum(item.get("temperature_c") for item in points),
            "max_temperature_c": _maximum(item.get("temperature_c") for item in points),
            "precipitation_mm": _sum(item.get("precipitation_mm") for item in points),
            "max_wind_speed_kmh": _maximum(
                item.get("wind_speed_kmh") for item in points
            ),
        }
        for day, points in sorted(grouped.items())
    ]


def _list_value(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _at(values: list[Any], index: int) -> Any:
    if index >= len(values):
        return None
    return values[index]


def _round_or_none(value: Any, digits: int = 2) -> float | None:
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _numbers(values: Any) -> list[float]:
    return [float(value) for value in values if isinstance(value, int | float)]


def _average(values: Any) -> float | None:
    numbers = _numbers(values)
    if not numbers:
        return None
    return round(sum(numbers) / len(numbers), 2)


def _minimum(values: Any) -> float | None:
    numbers = _numbers(values)
    if not numbers:
        return None
    return round(min(numbers), 2)


def _maximum(values: Any) -> float | None:
    numbers = _numbers(values)
    if not numbers:
        return None
    return round(max(numbers), 2)


def _sum(values: Any) -> float:
    return round(sum(_numbers(values)), 2)
