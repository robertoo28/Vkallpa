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
    get_alert_rules_collection,
    get_companies_collection,
    get_email_outbox_collection,
    get_energy_data_collection,
    get_notifications_collection,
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
    """Model double that flags high consumption rows as anomalies."""

    def predict(self, features: Any) -> list[int]:
        """Return anomaly predictions for the provided feature matrix."""
        return [-1 if float(value) > 100 else 1 for value in features["energy_kwh"]]

    def decision_function(self, features: Any) -> list[float]:
        """Return a stable anomaly score for the provided feature matrix."""
        return [
            -0.16 if float(value) > 100 else 0.2 for value in features["energy_kwh"]
        ]


class FakeModelStorage:
    """In-memory model storage used by anomaly alert tests."""

    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        """Persist model bytes in memory."""
        self.blobs[blob_name] = data

    def download_bytes(self, blob_name: str) -> bytes:
        """Return previously stored model bytes."""
        return self.blobs[blob_name]


def auth_headers(token: str) -> dict[str, str]:
    """Return bearer authorization headers for API tests."""
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient, username: str, password: str) -> dict[str, Any]:
    """Login and return the auth payload."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def setup_test_database() -> tuple[str, str, str, bool]:
    """Create an isolated Mongo database and deterministic auth settings."""
    snapshot = (
        settings.bootstrap_admin_username,
        settings.bootstrap_admin_password_hash,
        settings.jwt_secret,
        settings.smtp_enabled,
    )
    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"
    settings.smtp_enabled = False

    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_alerts_test"])
    return snapshot


def restore_test_database(snapshot: tuple[str, str, str, bool]) -> None:
    """Restore settings and clear database globals after a test."""
    reset_database_state()
    (
        settings.bootstrap_admin_username,
        settings.bootstrap_admin_password_hash,
        settings.jwt_secret,
        settings.smtp_enabled,
    ) = snapshot


def insert_company(tenant_id: str, name: str | None = None) -> ObjectId:
    """Insert a tenant company for alert tests."""
    now = datetime.now(timezone.utc)
    result = get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": name or tenant_id.title(),
            "slug": tenant_id,
            "status": COMPANY_STATUS_ACTIVE,
            "allowed_building_ids": ["building-a"],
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


def insert_company_user(company_id: ObjectId, username: str) -> None:
    """Insert an alerts-enabled company user."""
    now = datetime.now(timezone.utc)
    get_users_collection().insert_one(
        {
            "username": username,
            "full_name": "Alert User",
            "password_hash": hash_password("secret1"),
            "role": ROLE_COMPANY_USER,
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "module_permissions": ["alerts"],
            "allowed_building_ids": ["building-a"],
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    )


def insert_alert_rule(
    tenant_id: str,
    *,
    condition_type: str,
    threshold: float | None = None,
    severity: str | None = None,
) -> ObjectId:
    """Insert an active alert rule directly for service tests."""
    now = datetime.now(timezone.utc)
    result = get_alert_rules_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": "Critical alert",
            "condition_type": condition_type,
            "threshold": threshold,
            "severity": severity,
            "channels": ["in_app"],
            "recipients": ["ops@acme.test"],
            "active": True,
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "last_triggered_at": None,
            "trigger_count": 0,
        }
    )
    return result.inserted_id


def put_fake_model(storage: FakeModelStorage, tenant_id: str) -> None:
    """Store a fake Isolation Forest payload for scoring tests."""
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


def insert_energy_records(tenant_id: str, ingestion_run_id: str) -> None:
    """Insert energy records used by the anomaly scoring test."""
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    docs = []
    for index, energy_kwh in enumerate([12.0, 155.0]):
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


def test_alert_rule_api_evaluates_and_deduplicates_notifications() -> None:
    """A fulfilled threshold rule creates in-app and email notifications once."""
    snapshot = setup_test_database()
    try:
        company_id = insert_company("acme-energy", "Acme Energy")
        insert_company_user(company_id, "alert-user@example.com")

        with TestClient(app) as client:
            session = login(client, "alert-user@example.com", "secret1")
            headers = auth_headers(session["access_token"])
            created = client.post(
                "/api/v1/alerts",
                headers=headers,
                json={
                    "name": "Consumo critico",
                    "condition_type": "consumption_threshold",
                    "threshold": 100,
                    "channels": ["in_app", "email"],
                    "recipients": ["alert-user@example.com"],
                },
            )
            first_eval = client.post(
                "/api/v1/alerts/evaluate",
                headers=headers,
                json={
                    "condition_type": "consumption_threshold",
                    "value": 125,
                    "event_key": "manual-consumption-1",
                    "site_id": "building-a",
                    "site_label": "Campus A",
                },
            )
            second_eval = client.post(
                "/api/v1/alerts/evaluate",
                headers=headers,
                json={
                    "condition_type": "consumption_threshold",
                    "value": 125,
                    "event_key": "manual-consumption-1",
                    "site_id": "building-a",
                    "site_label": "Campus A",
                },
            )
            notifications = client.get("/api/v1/notifications", headers=headers)
            read = client.patch(
                f"/api/v1/notifications/{notifications.json()['items'][0]['id']}/read",
                headers=headers,
            )
            notification_count = get_notifications_collection().count_documents({})
            email_count = get_email_outbox_collection().count_documents({})

        assert created.status_code == 201, created.text
        assert created.json()["tenant_id"] == "acme-energy"
        assert first_eval.status_code == 200, first_eval.text
        assert first_eval.json()["matched_rules"] == 1
        assert first_eval.json()["notifications_created"] == 1
        assert first_eval.json()["emails_queued"] == 1
        assert second_eval.status_code == 200, second_eval.text
        assert second_eval.json()["matched_rules"] == 1
        assert second_eval.json()["notifications_created"] == 0
        assert second_eval.json()["emails_queued"] == 0
        assert notification_count == 1
        assert email_count == 1
        assert notifications.status_code == 200, notifications.text
        assert notifications.json()["summary"]["unread_count"] == 1
        assert read.status_code == 200, read.text
        assert read.json()["read_at"] is not None
    finally:
        restore_test_database(snapshot)


def test_anomaly_scoring_triggers_severity_alert_rule() -> None:
    """Persisted anomalies evaluate severity alert rules automatically."""
    snapshot = setup_test_database()
    try:
        insert_company("acme-energy", "Acme Energy")
        insert_alert_rule(
            "acme-energy",
            condition_type="anomaly_severity",
            severity="high",
        )
        storage = FakeModelStorage()
        put_fake_model(storage, "acme-energy")
        insert_energy_records("acme-energy", "run-alerts-1")

        result = score_anomalies_for_sync("acme-energy", "run-alerts-1", storage)

        assert result["anomalies_detected"] == 1
        notification = get_notifications_collection().find_one(
            {"tenant_id": "acme-energy", "recipient": "ops@acme.test"}
        )
        assert notification is not None
        assert notification["condition_type"] == "anomaly_severity"
        assert notification["event_severity"] == "high"
    finally:
        restore_test_database(snapshot)


def test_company_user_cannot_manage_other_tenant_alerts() -> None:
    """Tenant users cannot list alert rules for another tenant."""
    snapshot = setup_test_database()
    try:
        company_id = insert_company("acme-energy", "Acme Energy")
        insert_company("other-energy", "Other Energy")
        insert_company_user(company_id, "alert-user@example.com")

        with TestClient(app) as client:
            session = login(client, "alert-user@example.com", "secret1")
            response = client.get(
                "/api/v1/alerts?tenant_id=other-energy",
                headers=auth_headers(session["access_token"]),
            )

        assert response.status_code == 403
    finally:
        restore_test_database(snapshot)
