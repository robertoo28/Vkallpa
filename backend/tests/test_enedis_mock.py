from collections.abc import Generator
from datetime import datetime, timezone

import mongomock
import pytest
from pymongo.database import Database

from backend.app.core.mongo import (
    get_data_sources_collection,
    get_energy_data_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.data_sources.schemas import EnedisUsagePointRequest
from backend.app.services.enedis_mock import (
    DAILY_CONSUMPTION_MEASURE,
    DAILY_PRODUCTION_MEASURE,
    ENEDIS_SOURCE_TYPE,
    LOAD_CURVE_MEASURE,
    MAX_SUBSCRIBED_POWER_RATIO,
    PRODUCTION_LOAD_CURVE_MEASURE,
    SUBMETER_LOAD_CURVE_MEASURE_PREFIX,
    sync_enedis_mock_for_tenant,
    upsert_usage_points,
)


@pytest.fixture
def enedis_database() -> Generator[Database, None, None]:
    database = mongomock.MongoClient()["vkallpa_enedis_mock_test"]
    reset_database_state()
    set_test_database(database)
    yield database
    reset_database_state()


def seed_mock_source(tenant_id: str) -> None:
    now = datetime(2024, 1, 1, tzinfo=timezone.utc)
    get_data_sources_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "source_type": ENEDIS_SOURCE_TYPE,
            "sync_frequency": "daily",
            "connection_status": "connected",
            "created_at": now,
            "updated_at": now,
        }
    )


def seed_usage_point(tenant_id: str) -> None:
    upsert_usage_points(
        tenant_id,
        [
            EnedisUsagePointRequest(
                prm="12345678901234",
                building_id="campus-noise",
                label="Campus Noise",
                authorization_status="active",
                meter_type="Linky",
                segment="C5",
                subscribed_power_kva=36,
                address="1 Rue du Test",
            )
        ],
    )


def daily_energy_values(tenant_id: str) -> list[float]:
    docs = get_energy_data_collection().find(
        {
            "tenant_id": tenant_id,
            "measure_type": DAILY_CONSUMPTION_MEASURE,
        }
    )
    return [float(doc["energy_kwh"]) for doc in docs.sort("timestamp", 1)]


def load_curve_power_values(tenant_id: str) -> list[float]:
    docs = get_energy_data_collection().find(
        {
            "tenant_id": tenant_id,
            "measure_type": LOAD_CURVE_MEASURE,
        }
    )
    return [float(doc["power_kw"]) for doc in docs.sort("timestamp", 1)]


def submeter_load_curve_docs(tenant_id: str) -> list[dict]:
    docs = get_energy_data_collection().find({"tenant_id": tenant_id})
    return [
        doc
        for doc in docs
        if str(doc.get("measure_type", "")).startswith(
            f"{SUBMETER_LOAD_CURVE_MEASURE_PREFIX}:"
        )
    ]


def test_enedis_sync_generates_repeatable_realistic_noise(
    enedis_database: Database,
) -> None:
    tenant_id = "noisy-tenant"
    seed_mock_source(tenant_id)
    seed_usage_point(tenant_id)

    first_result = sync_enedis_mock_for_tenant(
        tenant_id,
        "2024-01-01",
        "2024-01-05",
    )

    assert first_result["records_loaded"] == 1450
    first_daily_values = daily_energy_values(tenant_id)
    assert len(first_daily_values) == 5
    mean_daily = sum(first_daily_values) / len(first_daily_values)
    assert max(first_daily_values) - min(first_daily_values) > mean_daily * 0.03

    power_values = load_curve_power_values(tenant_id)
    assert len(power_values) == 5 * 48
    assert max(power_values) <= 36 * MAX_SUBSCRIBED_POWER_RATIO
    assert len({round(value, 2) for value in power_values}) > 24
    submeter_docs = submeter_load_curve_docs(tenant_id)
    assert len(submeter_docs) == 5 * 48 * 5
    assert {doc["meter_role"] for doc in submeter_docs} == {"submeter"}
    assert {doc["building_id"] for doc in submeter_docs} == {"campus-noise"}
    assert len({doc["site_id"] for doc in submeter_docs}) == 5

    second_result = sync_enedis_mock_for_tenant(
        tenant_id,
        "2024-01-01",
        "2024-01-05",
    )

    assert second_result["records_loaded"] == 0
    assert daily_energy_values(tenant_id) == first_daily_values


def test_enedis_sync_writes_reference_profile_production_separately(
    enedis_database: Database,
) -> None:
    tenant_id = "producer-tenant"
    seed_mock_source(tenant_id)
    upsert_usage_points(
        tenant_id,
        [
            EnedisUsagePointRequest(
                prm="12345678901234",
                building_id="producer-campus",
                label="Producer Campus",
                authorization_status="active",
                meter_type="Linky",
                segment="C4",
                subscribed_power_kva=72,
                address="1 Rue du Test",
                reference_profile={
                    "generation_id": "abc123",
                    "production": {
                        "primary_filiere": "photovoltaique",
                        "annual_production_mwh": 48.0,
                    },
                    "balance": {
                        "consumption_month_factors": {"1": 1.0},
                        "production_month_factors": {"1": 1.0},
                    },
                },
            )
        ],
    )

    result = sync_enedis_mock_for_tenant(
        tenant_id,
        "2024-01-01",
        "2024-01-01",
    )

    assert result["records_loaded"] == 340
    consumption_docs = get_energy_data_collection().count_documents(
        {
            "tenant_id": tenant_id,
            "measure_type": LOAD_CURVE_MEASURE,
            "direction": "CONS",
        }
    )
    production_docs = get_energy_data_collection().count_documents(
        {
            "tenant_id": tenant_id,
            "measure_type": PRODUCTION_LOAD_CURVE_MEASURE,
            "direction": "PROD",
        }
    )
    daily_production = get_energy_data_collection().find_one(
        {
            "tenant_id": tenant_id,
            "measure_type": DAILY_PRODUCTION_MEASURE,
            "direction": "PROD",
        }
    )
    assert consumption_docs == 48
    assert production_docs == 48
    assert len(submeter_load_curve_docs(tenant_id)) == 48 * 5
    assert daily_production is not None
    assert float(daily_production["energy_kwh"]) > 0
