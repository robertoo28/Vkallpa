from __future__ import annotations

from collections.abc import Generator
from datetime import date

import mongomock
import pytest
from pymongo.database import Database

from backend.app.core.mongo import (
    get_alert_rules_collection,
    get_anomalies_collection,
    get_companies_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_users_collection,
    initialize_database,
    reset_database_state,
    set_test_database,
    sync_bootstrap_admin,
)
from backend.app.core.security import hash_password, verify_password
from backend.app.core.settings import settings
from backend.app.services.demo_dataset import reset_demo_dataset, seed_demo_dataset


@pytest.fixture
def demo_database() -> Generator[Database, None, None]:
    database = mongomock.MongoClient()["vkallpa_demo_dataset_test"]
    reset_database_state()
    set_test_database(database)
    initialize_database()
    yield database
    reset_database_state()


def test_seed_demo_dataset_creates_idempotent_demo_records(
    demo_database: Database,
) -> None:
    summary = seed_demo_dataset(date(2024, 1, 1), date(2024, 1, 2))

    assert summary["tenant_count"] == 2
    assert summary["site_count"] == 6
    assert summary["anomaly_count"] == 4
    assert get_companies_collection().count_documents({}) == 2
    assert get_users_collection().count_documents({"deleted_at": None}) == 5
    assert get_enedis_usage_points_collection().count_documents({}) == 6
    assert get_energy_data_collection().count_documents({"demo_anomaly": True}) == 4
    assert (
        get_anomalies_collection().count_documents({"model_type": "demo_marker"}) == 4
    )

    record_count = get_energy_data_collection().count_documents({})
    second_summary = seed_demo_dataset(date(2024, 1, 1), date(2024, 1, 2))

    assert second_summary["anomaly_count"] == 4
    assert get_energy_data_collection().count_documents({}) == record_count
    assert (
        get_anomalies_collection().count_documents({"model_type": "demo_marker"}) == 4
    )


def test_seed_demo_dataset_data_only_does_not_create_demo_users(
    demo_database: Database,
) -> None:
    summary = seed_demo_dataset(
        date(2024, 1, 1),
        date(2024, 1, 2),
        include_users=False,
    )

    assert summary["users_seeded"] is False
    assert get_users_collection().count_documents({"deleted_at": None}) == 1
    assert all("password" not in tenant for tenant in summary["tenants"])
    assert get_companies_collection().count_documents({}) == 2
    assert get_energy_data_collection().count_documents({}) > 0


def test_reset_demo_dataset_removes_only_demo_tenants(
    demo_database: Database,
) -> None:
    """The explicit reset leaves non-demo tenant data untouched."""
    seed_demo_dataset(date(2024, 1, 1), date(2024, 1, 2))
    get_companies_collection().insert_one(
        {
            "tenant_id": "customer-production",
            "slug": "customer-production",
            "name": "Customer Production",
        }
    )
    get_alert_rules_collection().insert_one(
        {"tenant_id": "demo-andes-campus", "name": "Rehearsal alert"}
    )

    summary = reset_demo_dataset()

    assert summary["companies"] == 2
    assert summary["users"] == 4
    assert summary["alert_rules"] == 1
    assert get_companies_collection().count_documents({}) == 1
    assert (
        get_companies_collection().count_documents({"tenant_id": "customer-production"})
        == 1
    )
    assert get_energy_data_collection().count_documents({}) == 0


def test_sync_bootstrap_admin_rotates_existing_password(
    demo_database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rotated_password = "rotated-test-password"
    monkeypatch.setattr(
        settings,
        "bootstrap_admin_password_hash",
        hash_password(rotated_password),
    )

    sync_bootstrap_admin()

    users = get_users_collection()
    admin = users.find_one({"username": settings.bootstrap_admin_username})
    assert admin is not None
    assert verify_password(rotated_password, admin["password_hash"])
    assert users.count_documents({"deleted_at": None}) == 1
