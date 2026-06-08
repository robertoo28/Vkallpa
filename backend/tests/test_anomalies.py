from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from typing import Any

import joblib
import mongomock
from bson import ObjectId
from fastapi.testclient import TestClient

from backend.app.auth.service import hash_password
from backend.app.core.constants import (
    COMPANY_STATUS_ACTIVE,
    ROLE_COMPANY_USER,
    USER_STATUS_ACTIVE,
)
from backend.app.core.mongo import (
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_energy_data_collection,
    get_users_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.main import app
from backend.app.services.anomalies import score_anomalies_for_sync
from backend.app.services.enedis_mock import LOAD_CURVE_MEASURE
from backend.app.services.ml_training import MODEL_BLOB_TEMPLATE


class ThresholdAnomalyModel:
    """Small model double that marks high energy records as anomalous."""

    def predict(self, features: Any) -> list[int]:
        return [-1 if float(value) > 100 else 1 for value in features["energy_kwh"]]

    def decision_function(self, features: Any) -> list[float]:
        return [
            -0.16 if float(value) > 130 else -0.06 if float(value) > 100 else 0.2
            for value in features["energy_kwh"]
        ]


class FakeModelStorage:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        self.blobs[blob_name] = data

    def download_bytes(self, blob_name: str) -> bytes:
        return self.blobs[blob_name]


def login(client: TestClient, username: str, password: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def setup_test_database() -> tuple[str, str, str]:
    old_username = settings.bootstrap_admin_username
    old_password_hash = settings.bootstrap_admin_password_hash
    old_jwt_secret = settings.jwt_secret
    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"

    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_anomalies_test"])
    return (old_username, old_password_hash, old_jwt_secret)


def restore_test_database(settings_snapshot: tuple[str, str, str]) -> None:
    reset_database_state()
    (
        settings.bootstrap_admin_username,
        settings.bootstrap_admin_password_hash,
        settings.jwt_secret,
    ) = settings_snapshot


def insert_company(tenant_id: str, name: str | None = None) -> ObjectId:
    now = datetime.now(timezone.utc)
    result = get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": name or tenant_id.title(),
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
            "full_name": "Anomaly User",
            "password_hash": hash_password("secret1"),
            "role": ROLE_COMPANY_USER,
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "module_permissions": ["anomalies"],
            "allowed_building_ids": ["building-a"],
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    )


def insert_energy_records(
    tenant_id: str,
    ingestion_run_id: str,
) -> None:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    docs = []
    for index, energy_kwh in enumerate([12.0, 14.0, 155.0, 13.0]):
        docs.append(
            {
                "tenant_id": tenant_id,
                "ingestion_run_id": ingestion_run_id,
                "timestamp": start + timedelta(minutes=30 * index),
                "energy_kwh": energy_kwh,
                "power_kw": energy_kwh * 2,
                "building_id": "building-a",
                "building_label": "Campus A",
                "site_id": "building-a",
                "site_label": "Campus A",
                "measure_type": LOAD_CURVE_MEASURE,
                "direction": "CONS",
            }
        )
    get_energy_data_collection().insert_many(docs)


def put_fake_model(storage: FakeModelStorage, tenant_id: str) -> None:
    buffer = io.BytesIO()
    joblib.dump(
        {
            "tenant_id": tenant_id,
            "model_type": "isolation_forest",
            "model_version": 1,
            "feature_columns": [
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
            ],
            "model": ThresholdAnomalyModel(),
        },
        buffer,
    )
    storage.upload_bytes(
        MODEL_BLOB_TEMPLATE.format(tenant_id=tenant_id),
        buffer.getvalue(),
    )


def test_score_anomalies_persists_detected_records() -> None:
    settings_snapshot = setup_test_database()
    try:
        insert_company("tenant-a")
        storage = FakeModelStorage()
        put_fake_model(storage, "tenant-a")
        insert_energy_records("tenant-a", "run-1")

        result = score_anomalies_for_sync("tenant-a", "run-1", storage)

        assert result == {
            "status": "completed",
            "tenant_id": "tenant-a",
            "ingestion_run_id": "run-1",
            "scored_records": 4,
            "anomalies_detected": 1,
        }
        saved = get_anomalies_collection().find_one({"tenant_id": "tenant-a"})
        assert saved is not None
        assert saved["severity"] == "high"
        assert saved["status"] == "pending"
        assert saved["site_label"] == "Campus A"
        assert saved["energy_kwh"] == 155.0
        assert get_audit_logs_collection().find_one(
            {"tenant_id": "tenant-a", "action": "ml.anomalies_scored"}
        )
    finally:
        restore_test_database(settings_snapshot)


def test_anomaly_panel_api_lists_and_updates_tenant_anomalies() -> None:
    settings_snapshot = setup_test_database()
    try:
        company_id = insert_company("tenant-a", "Tenant A")
        insert_company("tenant-b", "Tenant B")
        insert_company_user(company_id, "anomaly-user@example.com")

        with TestClient(app) as client:
            anomaly_id = (
                get_anomalies_collection()
                .insert_one(
                    {
                        "tenant_id": "tenant-a",
                        "energy_data_id": "energy-1",
                        "ingestion_run_id": "run-1",
                        "timestamp": datetime(2024, 1, 1, tzinfo=timezone.utc),
                        "detected_at": datetime(2024, 1, 2, tzinfo=timezone.utc),
                        "site_id": "building-a",
                        "site_label": "Campus A",
                        "building_id": "building-a",
                        "building_label": "Campus A",
                        "severity": "high",
                        "status": "pending",
                        "score": 0.16,
                        "energy_kwh": 155.0,
                        "power_kw": 310.0,
                        "model_type": "isolation_forest",
                        "model_version": 1,
                        "comments": [],
                        "resolution_comment": None,
                        "created_at": datetime.now(timezone.utc),
                        "updated_at": datetime.now(timezone.utc),
                    }
                )
                .inserted_id
            )
            get_anomalies_collection().insert_one(
                {
                    "tenant_id": "tenant-b",
                    "energy_data_id": "energy-2",
                    "timestamp": datetime(2024, 1, 1, tzinfo=timezone.utc),
                    "detected_at": datetime(2024, 1, 2, tzinfo=timezone.utc),
                    "site_label": "Other Site",
                    "severity": "high",
                    "status": "pending",
                    "score": 0.2,
                    "comments": [],
                    "created_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc),
                }
            )

            session = login(client, "anomaly-user@example.com", "secret1")
            headers = auth_headers(session["access_token"])
            listing = client.get("/api/v1/anomalies", headers=headers)
            forbidden = client.get(
                "/api/v1/anomalies?tenant_id=tenant-b",
                headers=headers,
            )
            update = client.patch(
                f"/api/v1/anomalies/{anomaly_id}/status",
                headers=headers,
                json={
                    "status": "resolved",
                    "resolution_comment": "Equipment schedule corrected",
                },
            )

        assert listing.status_code == 200, listing.text
        payload = listing.json()
        assert payload["tenant_id"] == "tenant-a"
        assert len(payload["items"]) == 1
        assert payload["summary"]["total"] == 1
        assert forbidden.status_code == 403
        assert update.status_code == 200, update.text
        updated_payload = update.json()
        assert updated_payload["status"] == "resolved"
        assert updated_payload["resolution_comment"] == "Equipment schedule corrected"
        assert updated_payload["comments"][0]["body"] == "Equipment schedule corrected"
    finally:
        restore_test_database(settings_snapshot)
