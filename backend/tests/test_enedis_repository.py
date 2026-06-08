from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any, cast

import mongomock
import pytest
from pymongo.database import Database

from backend.app.core.mongo import (
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.services.accueil import build_accueil_summary
from backend.app.services.dashboard_filters import DashboardFilters
from backend.app.services.dashboard_multi import build_dashboard_multi_summary
from backend.app.services.data_repository import (
    AzureDataError,
    BuildingAccessError,
    DataRepository,
)
from backend.app.services.enedis_mock import (
    LOAD_CURVE_MEASURE,
    SUBMETER_LOAD_CURVE_MEASURE_PREFIX,
    EnedisMongoRepository,
)


@pytest.fixture
def enedis_database() -> Generator[Database, None, None]:
    database = mongomock.MongoClient()["vkallpa_enedis_test"]
    reset_database_state()
    set_test_database(database)
    yield database
    reset_database_state()


def insert_usage_point(
    tenant_id: str,
    building_id: str,
    label: str,
    status: str = "active",
) -> None:
    get_enedis_usage_points_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "prm": f"1234567890{len(building_id):04d}",
            "building_id": building_id,
            "label": label,
            "authorization_status": status,
            "subscribed_power_kva": 36,
        }
    )


def insert_load_curve(
    tenant_id: str,
    building_id: str,
    timestamp: datetime,
    energy_kwh: float,
    power_kw: float,
) -> None:
    get_energy_data_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "building_id": building_id,
            "site_id": building_id,
            "building_label": "Campus A",
            "site_label": "Campus A",
            "meter_role": "main",
            "prm": "12345678901234",
            "timestamp": timestamp,
            "measure_type": LOAD_CURVE_MEASURE,
            "energy_kwh": energy_kwh,
            "power_kw": power_kw,
        }
    )


def insert_submeter_load_curve(
    tenant_id: str,
    building_id: str,
    site_id: str,
    site_label: str,
    timestamp: datetime,
    energy_kwh: float,
    power_kw: float,
) -> None:
    slug = site_id.rsplit("__", 1)[-1]
    get_energy_data_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "building_id": building_id,
            "site_id": site_id,
            "building_label": "Campus A",
            "site_label": site_label,
            "meter_role": "submeter",
            "prm": "12345678901234",
            "timestamp": timestamp,
            "measure_type": f"{SUBMETER_LOAD_CURVE_MEASURE_PREFIX}:{slug}",
            "energy_kwh": energy_kwh,
            "power_kw": power_kw,
        }
    )


def test_repository_lists_only_active_allowed_buildings(
    enedis_database: Database,
) -> None:
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_usage_point("tenant-a", "campus-b", "Campus B")
    insert_usage_point("tenant-a", "pending-campus", "Pending", status="pending")
    insert_usage_point("tenant-b", "other-campus", "Other")

    repository = EnedisMongoRepository("tenant-a", allowed_buildings=["campus-a"])

    assert repository.list_blobs() == ["campus-a"]
    assert repository.get_building_label("campus-a") == "Campus A"


def test_repository_loads_energy_dataframe_and_date_range(
    enedis_database: Database,
) -> None:
    first = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    second = datetime(2024, 1, 2, 0, 0, tzinfo=timezone.utc)
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_load_curve("tenant-a", "campus-a", first, 12.5, 25.0)
    insert_load_curve("tenant-a", "campus-a", second, 10.0, 20.0)

    repository = EnedisMongoRepository("tenant-a", allowed_buildings=["campus-a"])

    frame = repository.load_excel("campus-a", "Donnees_Detaillees")

    assert list(frame["Energie_periode_kWh"]) == [12.5, 10.0]
    assert list(frame["Puissance_moyenne_kW"]) == [25.0, 20.0]
    assert list(frame["Batiment"]) == ["Campus A", "Campus A"]
    assert repository.get_date_range("campus-a") == ("2024-01-01", "2024-01-02")


def test_accueil_summary_loads_enedis_buildings_without_excel_extension(
    enedis_database: Database,
) -> None:
    first = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    second = datetime(2024, 1, 1, 0, 30, tzinfo=timezone.utc)
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_load_curve("tenant-a", "campus-a", first, 12.5, 25.0)
    insert_load_curve("tenant-a", "campus-a", second, 10.0, 20.0)

    repository = EnedisMongoRepository("tenant-a", allowed_buildings=["campus-a"])

    summary = build_accueil_summary(cast(DataRepository, repository))

    assert summary["total_annual_kwh"] == 22.5
    assert summary["monthly_avg_kwh"] == pytest.approx(22.5 / 12.0)
    assert summary["table"] == [
        {
            "building": "Campus A",
            "consumption_kwh": 22.5,
            "level": 0,
            "type": "parent",
        }
    ]


def test_accueil_summary_groups_enedis_submeters_under_parent(
    enedis_database: Database,
) -> None:
    timestamp = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_load_curve("tenant-a", "campus-a", timestamp, 20.0, 40.0)
    insert_submeter_load_curve(
        "tenant-a",
        "campus-a",
        "campus-a__cvc",
        "Campus A - Compteur CVC",
        timestamp,
        8.0,
        16.0,
    )
    insert_submeter_load_curve(
        "tenant-a",
        "campus-a",
        "campus-a__eclairage",
        "Campus A - Compteur eclairage",
        timestamp,
        4.0,
        8.0,
    )

    repository = EnedisMongoRepository("tenant-a", allowed_buildings=["campus-a"])

    assert repository.list_blobs() == ["campus-a"]
    assert "campus-a__cvc" in repository.list_summary_blobs()
    assert repository.get_parent_mapping()["campus-a__cvc"] == "campus-a"

    summary = build_accueil_summary(cast(DataRepository, repository))
    table = cast(list[dict[str, object]], summary["table"])

    assert summary["total_annual_kwh"] == 20.0
    assert table[:3] == [
        {
            "building": "Campus A",
            "consumption_kwh": 20.0,
            "level": 0,
            "type": "parent",
        },
        {
            "building": "Campus A - Compteur CVC",
            "consumption_kwh": 8.0,
            "level": 1,
            "type": "child",
        },
        {
            "building": "Campus A - Compteur eclairage",
            "consumption_kwh": 4.0,
            "level": 1,
            "type": "child",
        },
    ]


def test_dashboard_multi_summary_loads_enedis_buildings_without_excel_extension(
    enedis_database: Database,
) -> None:
    timestamp = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_usage_point("tenant-a", "campus-b", "Campus B")
    insert_load_curve("tenant-a", "campus-a", timestamp, 12.5, 25.0)
    insert_load_curve("tenant-a", "campus-b", timestamp, 30.0, 40.0)

    repository = EnedisMongoRepository(
        "tenant-a",
        allowed_buildings=["campus-a", "campus-b"],
    )

    summary = cast(
        dict[str, Any],
        build_dashboard_multi_summary(cast(DataRepository, repository)),
    )

    assert summary["kpis"]["total_kwh"] == 42.5
    assert summary["charts"]["consumption_by_building"] == [
        {"batiment": "Campus A", "kwh": 12.5},
        {"batiment": "Campus B", "kwh": 30.0},
    ]
    assert summary["charts"]["usage_distribution"] == [
        {"usage": "Consommation generale", "kwh": 42.5}
    ]
    assert summary["charts"]["fluid_distribution"] == [
        {"fluide": "Electricite", "kwh": 42.5}
    ]
    assert summary["table"][0]["compteur"] == "Campus B"
    assert summary["table"][0]["consommation_kwh"] == 30.0


def test_dashboard_multi_summary_filters_enedis_site_energy_and_period(
    enedis_database: Database,
) -> None:
    first = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    second = datetime(2024, 1, 2, 0, 0, tzinfo=timezone.utc)
    insert_usage_point("tenant-a", "campus-a", "Campus A")
    insert_usage_point("tenant-a", "campus-b", "Campus B")
    insert_load_curve("tenant-a", "campus-a", first, 12.5, 25.0)
    insert_load_curve("tenant-a", "campus-a", second, 10.0, 20.0)
    insert_load_curve("tenant-a", "campus-b", first, 30.0, 40.0)

    repository = EnedisMongoRepository(
        "tenant-a",
        allowed_buildings=["campus-a", "campus-b"],
    )

    summary = cast(
        dict[str, Any],
        build_dashboard_multi_summary(
            cast(DataRepository, repository),
            DashboardFilters(
                site_id="campus-a",
                energy_type="electricity",
                date_from=first.date(),
                date_to=first.date(),
            ),
        ),
    )

    assert summary["kpis"]["total_kwh"] == 12.5
    assert summary["charts"]["consumption_by_building"] == [
        {"batiment": "Campus A", "kwh": 12.5}
    ]
    assert summary["table"] == [
        {
            "compteur": "Campus A",
            "batiment": "Campus A",
            "fluide": "Electricite",
            "usage": "Consommation generale",
            "consommation_kwh": 12.5,
        }
    ]

    gas_summary = cast(
        dict[str, Any],
        build_dashboard_multi_summary(
            cast(DataRepository, repository),
            DashboardFilters(energy_type="gas"),
        ),
    )

    assert gas_summary["kpis"] == {}
    assert gas_summary["table"] == []


def test_repository_rejects_forbidden_or_missing_building(
    enedis_database: Database,
) -> None:
    repository = EnedisMongoRepository("tenant-a", allowed_buildings=["campus-a"])

    with pytest.raises(BuildingAccessError):
        repository.load_excel("campus-b", "Donnees_Detaillees")

    with pytest.raises(AzureDataError):
        repository.get_date_range("campus-a")
