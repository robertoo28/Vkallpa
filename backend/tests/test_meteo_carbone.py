from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any

import mongomock
import pandas as pd
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from backend.app.auth.dependencies import get_data_repository
from backend.app.auth.service import hash_password
from backend.app.core.constants import (
    COMPANY_STATUS_ACTIVE,
    ROLE_COMPANY_USER,
    USER_STATUS_ACTIVE,
)
from backend.app.core.mongo import (
    get_companies_collection,
    get_users_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.main import app
from backend.app.routers.meteo import get_weather_client


class FakeEnergyRepo:
    """Repository double with deterministic building consumption."""

    def __init__(self) -> None:
        timestamps = pd.date_range("2024-01-01", periods=48, freq="h")
        self._frame = pd.DataFrame(
            {
                "Date": timestamps,
                "Energie_periode_kWh": [10.0 + (index % 6) for index in range(48)],
                "Puissance_moyenne_kW": [5.0 + (index % 4) for index in range(48)],
                "Batiment": ["Campus A"] * 48,
                "latitude": [43.599] * 48,
                "longitude": [1.441] * 48,
            }
        )

    def list_blobs(self) -> list[str]:
        """Return the available building files."""
        return ["building-a.xlsx"]

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        """Return the deterministic detail sheet for the fake building."""
        if blob_name != "building-a.xlsx" or sheet_name != "Donnees_Detaillees":
            raise RuntimeError("Missing fixture")
        return self._frame.copy()


class FakeWeatherClient:
    """Weather client double used to avoid live Open-Meteo calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[float, float]] = []

    def get_forecast(self, latitude: float, longitude: float) -> dict[str, Any]:
        """Return deterministic weather payload for the requested coordinates."""
        self.calls.append((latitude, longitude))
        return {
            "current": {
                "time": "2024-01-01T10:00",
                "temperature_2m": 18.4,
                "relative_humidity_2m": 72,
                "precipitation": 0.2,
                "wind_speed_10m": 14.5,
                "weather_code": 3,
            },
            "hourly": {
                "time": [
                    "2024-01-01T10:00",
                    "2024-01-01T11:00",
                    "2024-01-02T10:00",
                ],
                "temperature_2m": [18.4, 19.1, 17.8],
                "relative_humidity_2m": [72, 70, 75],
                "precipitation": [0.2, 0.0, 1.4],
                "wind_speed_10m": [14.5, 12.2, 16.8],
            },
        }


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    """Create an isolated TestClient with fake data providers."""
    old_username = settings.bootstrap_admin_username
    old_password_hash = settings.bootstrap_admin_password_hash
    old_jwt_secret = settings.jwt_secret

    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"

    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_meteo_carbone_test"])

    fake_weather = FakeWeatherClient()
    app.dependency_overrides[get_data_repository] = lambda: FakeEnergyRepo()
    app.dependency_overrides[get_weather_client] = lambda: fake_weather

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    reset_database_state()
    settings.bootstrap_admin_username = old_username
    settings.bootstrap_admin_password_hash = old_password_hash
    settings.jwt_secret = old_jwt_secret


def login(client: TestClient, username: str, password: str) -> dict[str, Any]:
    """Login and return the auth payload."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict[str, str]:
    """Return bearer authorization headers for API tests."""
    return {"Authorization": f"Bearer {token}"}


def insert_company(tenant_id: str) -> ObjectId:
    """Insert a tenant company with energy and carbon configuration."""
    now = datetime.now(timezone.utc)
    result = get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": "Acme Energy",
            "slug": tenant_id,
            "status": COMPANY_STATUS_ACTIVE,
            "allowed_building_ids": ["building-a.xlsx"],
            "user_quota": 25,
            "config": {
                "energy": {
                    "tariff_per_kwh": 0.2,
                    "carbon_factor_kg_per_kwh": 0.35,
                    "energy_unit": "kWh",
                },
                "general": {"currency": "USD"},
            },
            "created_at": now,
            "updated_at": now,
        }
    )
    return result.inserted_id


def insert_company_user(
    company_id: ObjectId,
    username: str,
    modules: list[str],
) -> None:
    """Insert a company user with selected module permissions."""
    now = datetime.now(timezone.utc)
    get_users_collection().insert_one(
        {
            "username": username,
            "full_name": "Energy User",
            "password_hash": hash_password("secret1"),
            "role": ROLE_COMPANY_USER,
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "module_permissions": modules,
            "allowed_building_ids": ["building-a.xlsx"],
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    )


def test_meteo_summary_uses_site_coordinates_and_open_meteo_payload(
    client: TestClient,
) -> None:
    insert_company("acme-energy")
    admin = login(client, "admin", "admin")

    response = client.get(
        "/api/v1/meteo/summary?tenant_id=acme-energy&site_id=building-a.xlsx",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tenant_id"] == "acme-energy"
    assert payload["location"] == {
        "site_id": "building-a.xlsx",
        "label": "building-a",
        "latitude": 43.599,
        "longitude": 1.441,
        "source": "configured",
    }
    assert payload["current"]["temperature_c"] == 18.4
    assert payload["current"]["humidity_pct"] == 72.0
    assert len(payload["hourly"]) == 3
    assert payload["daily"][0]["date"] == "2024-01-01"
    assert payload["daily"][1]["precipitation_mm"] == 1.4
    assert payload["source"]["provider"] == "Open-Meteo"


def test_carbone_summary_calculates_emissions_from_energy_data(
    client: TestClient,
) -> None:
    company_id = insert_company("acme-energy")
    insert_company_user(company_id, "carbone-user@example.com", ["carbone"])
    session = login(client, "carbone-user@example.com", "secret1")

    response = client.get(
        "/api/v1/carbone/summary?date_from=2024-01-01&date_to=2024-01-02",
        headers=auth_headers(session["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tenant_id"] == "acme-energy"
    assert payload["period"] == {
        "start_date": "2024-01-01",
        "end_date": "2024-01-02",
    }
    assert payload["totals"]["energy_kwh"] == 600.0
    assert payload["totals"]["carbon_kg_co2e"] == 210.0
    assert payload["totals"]["carbon_tco2e"] == 0.21
    assert payload["emission_factor"]["kg_co2e_per_kwh"] == 0.35
    assert payload["sites"][0]["label"] == "building-a"
    assert payload["sites"][0]["carbon_kg_co2e"] == 210.0


def test_meteo_rejects_cross_tenant_access(client: TestClient) -> None:
    company_id = insert_company("tenant-a")
    insert_company("tenant-b")
    insert_company_user(company_id, "meteo-user@example.com", ["meteo"])
    session = login(client, "meteo-user@example.com", "secret1")

    response = client.get(
        "/api/v1/meteo/summary?tenant_id=tenant-b",
        headers=auth_headers(session["access_token"]),
    )

    assert response.status_code == 403
