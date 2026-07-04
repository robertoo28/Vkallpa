from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from typing import Any

import mongomock
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from backend.app.auth.service import hash_password
from backend.app.core.constants import (
    COMPANY_STATUS_ACTIVE,
    ROLE_COMPANY_USER,
    USER_STATUS_ACTIVE,
)
from backend.app.core.mongo import (
    get_companies_collection,
    get_energy_data_collection,
    get_users_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.main import app
from backend.app.services.enedis_mock import LOAD_CURVE_MEASURE


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    old_username = settings.bootstrap_admin_username
    old_password_hash = settings.bootstrap_admin_password_hash
    old_jwt_secret = settings.jwt_secret
    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"

    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_prediction_test"])

    with TestClient(app) as test_client:
        yield test_client

    reset_database_state()
    settings.bootstrap_admin_username = old_username
    settings.bootstrap_admin_password_hash = old_password_hash
    settings.jwt_secret = old_jwt_secret


def login(client: TestClient, username: str, password: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def insert_company(tenant_id: str) -> ObjectId:
    now = datetime.now(timezone.utc)
    result = get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": tenant_id.title(),
            "slug": tenant_id,
            "status": COMPANY_STATUS_ACTIVE,
            "allowed_building_ids": ["building-a"],
            "user_quota": 25,
            "created_at": now,
            "updated_at": now,
        }
    )
    return result.inserted_id


def insert_company_user(company_id: ObjectId, username: str) -> None:
    now = datetime.now(timezone.utc)
    get_users_collection().insert_one(
        {
            "username": username,
            "full_name": "Prediction User",
            "password_hash": hash_password("secret1"),
            "role": ROLE_COMPANY_USER,
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "module_permissions": ["prediction"],
            "allowed_building_ids": ["building-a"],
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    )


def insert_energy_records(
    tenant_id: str,
    *,
    count: int = 96,
    building_id: str = "building-a",
    start_at: datetime | None = None,
) -> None:
    start = start_at or datetime(2024, 1, 1, tzinfo=timezone.utc)
    docs: list[dict[str, Any]] = []
    for index in range(count):
        timestamp = start + timedelta(hours=index)
        day_factor = 8 if timestamp.hour in range(8, 19) else 3
        weekly_factor = 2 if timestamp.weekday() < 5 else -1
        energy_kwh = 20 + day_factor + weekly_factor + (index % 5)
        docs.append(
            {
                "tenant_id": tenant_id,
                "timestamp": timestamp,
                "energy_kwh": float(energy_kwh),
                "power_kw": float(energy_kwh),
                "building_id": building_id,
                "building_label": "Campus A",
                "site_id": building_id,
                "site_label": "Campus A",
                "measure_type": LOAD_CURVE_MEASURE,
                "direction": "CONS",
            }
        )
    get_energy_data_collection().insert_many(docs)


def test_forecast_returns_historical_forecast_and_metrics(
    client: TestClient,
) -> None:
    insert_company("forecast-tenant")
    insert_energy_records("forecast-tenant")
    insert_company("other-tenant")
    insert_energy_records("other-tenant", count=120, building_id="building-b")
    admin = login(client, "admin", "admin")

    response = client.get(
        (
            "/api/v1/prediction/forecast?"
            "tenant_id=forecast-tenant&building_id=building-a&horizon_hours=12"
        ),
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tenant_id"] == "forecast-tenant"
    assert payload["filters"] == {
        "building_id": "building-a",
        "site_id": None,
        "horizon_hours": 12,
    }
    assert len(payload["historical"]) == 96
    assert len(payload["forecast"]) == 12
    assert payload["forecast"][0]["predicted_energy_kwh"] >= 0
    assert payload["metrics"]["validation_points"] >= 6
    assert payload["model_metadata"]["model_type"] == "random_forest_regressor"
    assert payload["model_metadata"]["raw_record_count"] == 96
    assert payload["model_metadata"]["building_count"] == 1


def test_forecast_rejects_cross_tenant_access(client: TestClient) -> None:
    company_id = insert_company("tenant-a")
    insert_company("tenant-b")
    insert_company_user(company_id, "prediction-user@example.com")
    insert_energy_records("tenant-a")
    insert_energy_records("tenant-b", building_id="building-b")
    session = login(client, "prediction-user@example.com", "secret1")
    headers = auth_headers(session["access_token"])

    own_response = client.get("/api/v1/prediction/forecast", headers=headers)
    forbidden = client.get(
        "/api/v1/prediction/forecast?tenant_id=tenant-b",
        headers=headers,
    )

    assert own_response.status_code == 200, own_response.text
    assert own_response.json()["tenant_id"] == "tenant-a"
    assert forbidden.status_code == 403


def test_forecast_rejects_tenant_without_enough_data(
    client: TestClient,
) -> None:
    insert_company("small-tenant")
    insert_energy_records("small-tenant", count=12)
    admin = login(client, "admin", "admin")

    response = client.get(
        "/api/v1/prediction/forecast?tenant_id=small-tenant",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "At least 48 valid hourly energy points are required to build a forecast"
    )


def test_forecast_rejects_invalid_horizon(client: TestClient) -> None:
    admin = login(client, "admin", "admin")

    response = client.get(
        "/api/v1/prediction/forecast?tenant_id=tenant-a&horizon_hours=0",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 422
