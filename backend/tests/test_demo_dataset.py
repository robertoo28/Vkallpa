from __future__ import annotations

from collections.abc import Generator
from datetime import date

import mongomock
import pytest
from pymongo.database import Database

from backend.app.core.mongo import (
    get_anomalies_collection,
    get_companies_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_users_collection,
    initialize_database,
    reset_database_state,
    set_test_database,
)
from backend.app.services.demo_dataset import seed_demo_dataset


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
