from __future__ import annotations

from datetime import datetime, timezone

import mongomock
import pytest
from bson import ObjectId
from fastapi import HTTPException

from backend.app.core.constants import COMPANY_STATUS_ACTIVE, USER_STATUS_ACTIVE
from backend.app.core.mongo import (
    get_anomalies_collection,
    get_companies_collection,
    get_email_outbox_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
    get_notifications_collection,
    get_users_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.services.live_model_demo import run_live_model_demo


class MemoryModelStorage:
    """Keep model payloads in memory for the live demo regression test."""

    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        """Save model bytes under their blob name."""
        self.blobs[blob_name] = data

    def download_bytes(self, blob_name: str) -> bytes:
        """Return saved model bytes."""
        return self.blobs[blob_name]


@pytest.fixture(autouse=True)
def isolated_database():
    """Use an isolated Mongo database for every live demo test."""
    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_live_demo_test"])
    yield
    reset_database_state()


def _insert_tenant(tenant_id: str) -> ObjectId:
    now = datetime.now(timezone.utc)
    company_id = (
        get_companies_collection()
        .insert_one(
            {
                "tenant_id": tenant_id,
                "name": "Demo Company",
                "slug": tenant_id,
                "status": COMPANY_STATUS_ACTIVE,
                "allowed_building_ids": ["building-a"],
                "created_at": now,
                "updated_at": now,
            }
        )
        .inserted_id
    )
    get_users_collection().insert_one(
        {
            "username": "admin@demo.test",
            "full_name": "Demo Admin",
            "role": "company_admin",
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "deleted_at": None,
            "created_at": now,
            "updated_at": now,
        }
    )
    return company_id


def test_live_demo_runs_etl_anomaly_notification_and_forecast() -> None:
    """A tenant without history gets a complete observable model demo."""
    _insert_tenant("tenant-live")
    storage = MemoryModelStorage()
    events: list[tuple[str, dict[str, object]]] = []

    result = run_live_model_demo(
        "tenant-live",
        storage,
        horizon_hours=6,
        emit=lambda stage, details: events.append((stage, details)),
        now=datetime(2026, 7, 14, 15, 0, tzinfo=timezone.utc),
    )

    assert result["tenant_id"] == "tenant-live"
    assert result["baseline"]["created"] is True
    assert result["training"]["records_trained"] == 672
    assert result["anomaly"]["severity"] in {"low", "medium", "high"}
    assert result["delivery"] == {
        "recipient": "admin@demo.test",
        "in_app_notifications": 1,
        "emails_queued": 1,
        "emails_sent": 0,
        "email_statuses": ["queued"],
    }
    assert len(result["forecast"]["points"]) == 6
    assert [stage for stage, _ in events] == [
        "tenant_resolved",
        "baseline_created",
        "anomaly_model_trained",
        "alert_rule_ready",
        "etl_extract",
        "etl_transform",
        "etl_load",
        "anomaly_scored",
        "notification_delivered",
        "forecast_generated",
    ]
    run_id = ObjectId(result["ingestion_run_id"])
    ingestion_run = get_ingestion_runs_collection().find_one({"_id": run_id})
    assert ingestion_run is not None
    assert ingestion_run["status"] == "completed"
    assert (
        get_energy_data_collection().count_documents(
            {"tenant_id": "tenant-live", "ingestion_run_id": run_id}
        )
        == 1
    )
    assert (
        get_anomalies_collection().count_documents(
            {"tenant_id": "tenant-live", "ingestion_run_id": str(run_id)}
        )
        == 1
    )
    assert get_notifications_collection().count_documents({}) == 1
    assert get_email_outbox_collection().count_documents({}) == 1


def test_live_demo_rejects_unknown_tenant() -> None:
    """The command must not create data for an unknown tenant id."""
    with pytest.raises(HTTPException, match="Tenant not found"):
        run_live_model_demo("missing", MemoryModelStorage())
