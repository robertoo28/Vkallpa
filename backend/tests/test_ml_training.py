from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from typing import Any

import joblib
import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.app.auth.dependencies import get_data_repository
from backend.app.core.constants import COMPANY_STATUS_ACTIVE
from backend.app.core.mongo import (
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_energy_data_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.main import app
from backend.app.services.anomalies import score_anomalies_for_sync
from backend.app.services.enedis_mock import LOAD_CURVE_MEASURE
from backend.app.services.ml_training import get_model_storage


class FakeRepo:
    def list_blobs(self) -> list[str]:
        return ["building-a.xlsx"]


class FakeModelStorage:
    def __init__(self) -> None:
        self.uploads: dict[str, bytes] = {}

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        self.uploads[blob_name] = data

    def download_bytes(self, blob_name: str) -> bytes:
        return self.uploads[blob_name]


@pytest.fixture
def fake_storage() -> FakeModelStorage:
    return FakeModelStorage()


@pytest.fixture
def client(fake_storage: FakeModelStorage):
    database = mongomock.MongoClient()["vkallpa_ml_test"]
    old_username = settings.bootstrap_admin_username
    old_password_hash = settings.bootstrap_admin_password_hash
    old_jwt_secret = settings.jwt_secret

    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"

    reset_database_state()
    set_test_database(database)
    app.dependency_overrides[get_data_repository] = lambda: FakeRepo()
    app.dependency_overrides[get_model_storage] = lambda: fake_storage

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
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


def insert_company(tenant_id: str) -> None:
    get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": tenant_id.title(),
            "slug": tenant_id,
            "status": COMPANY_STATUS_ACTIVE,
            "allowed_building_ids": ["building-a"],
            "user_quota": 25,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )


def insert_energy_records(
    tenant_id: str,
    count: int = 48,
    building_id: str = "building-a",
    ingestion_run_id: str | None = None,
    energy_values: list[float] | None = None,
    start_at: datetime | None = None,
) -> None:
    start = start_at or datetime(2024, 1, 1, tzinfo=timezone.utc)
    docs = []
    values = energy_values or [10 + (index % 8) for index in range(count)]
    for index, energy_kwh in enumerate(values):
        timestamp = start + timedelta(minutes=30 * index)
        doc = {
            "tenant_id": tenant_id,
            "timestamp": timestamp,
            "energy_kwh": float(energy_kwh),
            "power_kw": float(energy_kwh) * 2,
            "building_id": building_id,
            "building_label": building_id,
            "site_id": building_id,
            "site_label": building_id,
            "measure_type": LOAD_CURVE_MEASURE,
            "direction": "CONS",
        }
        if ingestion_run_id is not None:
            doc["ingestion_run_id"] = ingestion_run_id
        docs.append(doc)
    get_energy_data_collection().insert_many(docs)


def test_train_model_uses_only_requested_tenant_data(
    client: TestClient,
    fake_storage: FakeModelStorage,
) -> None:
    insert_company("train-tenant")
    insert_company("other-tenant")
    insert_energy_records("train-tenant", 48)
    insert_energy_records("other-tenant", 96, building_id="other-building")
    admin = login(client, "admin", "admin")

    response = client.post(
        "/api/v1/ml/train/train-tenant",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tenant_id"] == "train-tenant"
    assert payload["model_blob_path"] == "models/train-tenant/isolation_forest.joblib"
    assert payload["records_trained"] == 48
    assert payload["building_count"] == 1
    assert payload["feature_columns"] == [
        "energy_kwh",
        "power_kw",
        "hour_sin",
        "hour_cos",
        "weekday_sin",
        "weekday_cos",
        "month_sin",
        "month_cos",
        "is_weekend",
        "site_index",
    ]

    uploaded = fake_storage.uploads[payload["model_blob_path"]]
    model_payload = joblib.load(io.BytesIO(uploaded))
    assert model_payload["tenant_id"] == "train-tenant"
    assert model_payload["records_trained"] == 48
    assert model_payload["model_type"] == "isolation_forest"
    assert "model" in model_payload

    audit_log = get_audit_logs_collection().find_one(
        {"tenant_id": "train-tenant", "action": "ml.model_trained"}
    )
    assert audit_log is not None
    assert audit_log["details"]["records_trained"] == 48


def test_train_model_rejects_tenant_without_enough_data(
    client: TestClient,
    fake_storage: FakeModelStorage,
) -> None:
    insert_company("small-tenant")
    insert_energy_records("small-tenant", 8)
    admin = login(client, "admin", "admin")

    response = client.post(
        "/api/v1/ml/train/small-tenant",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "At least 24 valid energy records are required to train the model"
    )
    assert fake_storage.uploads == {}


def test_company_admin_trains_only_own_tenant_model(
    client: TestClient,
    fake_storage: FakeModelStorage,
) -> None:
    insert_energy_records("own-tenant", 48, building_id="building-a.xlsx")
    insert_energy_records("other-tenant", 48, building_id="building-a.xlsx")
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    own_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "own-tenant",
            "name": "Own Tenant",
            "allowed_building_ids": ["building-a.xlsx"],
            "admin_username": "own-admin@example.com",
            "admin_full_name": "Own Admin",
            "admin_password": "secret1",
        },
    )
    assert own_tenant.status_code == 201, own_tenant.text

    other_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "other-tenant",
            "name": "Other Tenant",
            "allowed_building_ids": ["building-a.xlsx"],
            "admin_username": "other-admin@example.com",
            "admin_full_name": "Other Admin",
            "admin_password": "secret1",
        },
    )
    assert other_tenant.status_code == 201, other_tenant.text

    own_admin = login(client, "own-admin@example.com", "secret1")
    own_headers = auth_headers(own_admin["access_token"])
    own_response = client.post("/api/v1/ml/train/own-tenant", headers=own_headers)
    forbidden = client.post("/api/v1/ml/train/other-tenant", headers=own_headers)

    assert own_response.status_code == 200, own_response.text
    assert forbidden.status_code == 403
    assert "models/own-tenant/isolation_forest.joblib" in fake_storage.uploads


def test_trained_model_scores_new_run_anomalies_by_tenant(
    client: TestClient,
    fake_storage: FakeModelStorage,
) -> None:
    insert_company("pipeline-tenant")
    insert_company("other-tenant")
    insert_energy_records("pipeline-tenant", 96, ingestion_run_id="training-run")
    insert_energy_records("other-tenant", 96, building_id="other-building")
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    training = client.post(
        "/api/v1/ml/train/pipeline-tenant",
        headers=admin_headers,
    )
    assert training.status_code == 200, training.text

    insert_energy_records(
        "pipeline-tenant",
        building_id="building-a",
        ingestion_run_id="scoring-run",
        energy_values=[10000.0, 12000.0, 15000.0, 20000.0],
        start_at=datetime(2024, 1, 4, tzinfo=timezone.utc),
    )
    insert_energy_records(
        "other-tenant",
        building_id="other-building",
        ingestion_run_id="scoring-run",
        energy_values=[400.0],
        start_at=datetime(2024, 1, 4, tzinfo=timezone.utc),
    )

    result = score_anomalies_for_sync(
        "pipeline-tenant",
        "scoring-run",
        fake_storage,
    )

    assert result["status"] == "completed"
    assert result["tenant_id"] == "pipeline-tenant"
    assert result["scored_records"] == 4
    assert result["anomalies_detected"] >= 1

    anomalies = list(
        get_anomalies_collection().find(
            {
                "tenant_id": "pipeline-tenant",
                "ingestion_run_id": "scoring-run",
            }
        )
    )
    assert len(anomalies) == result["anomalies_detected"]
    assert all(item["tenant_id"] == "pipeline-tenant" for item in anomalies)
    assert all(item["status"] == "pending" for item in anomalies)
    assert (
        get_anomalies_collection().count_documents({"tenant_id": "other-tenant"}) == 0
    )
