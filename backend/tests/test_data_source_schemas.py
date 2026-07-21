from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.app.data_sources.schemas import (
    DataSourceConfigRequest,
    DataSourceFieldMapping,
    SyncFrequency,
    SyncRunItem,
)
from backend.app.services.enedis_mock import calculate_next_sync


def make_mapping() -> DataSourceFieldMapping:
    return DataSourceFieldMapping(
        timestamp="Date",
        energy_kwh="Energie_periode_kWh",
        power_kw="Puissance_moyenne_kW",
        site="Batiment",
    )


@pytest.mark.parametrize(
    ("frequency", "expected"),
    [
        ("manual", None),
        ("daily", datetime(2024, 1, 2, 10, 30, tzinfo=timezone.utc)),
        ("weekly", datetime(2024, 1, 8, 10, 30, tzinfo=timezone.utc)),
        ("monthly", datetime(2024, 1, 31, 10, 30, tzinfo=timezone.utc)),
    ],
)
def test_calculate_next_sync_uses_frequency_offsets(
    frequency: SyncFrequency,
    expected: datetime | None,
) -> None:
    now = datetime(2024, 1, 1, 10, 30, tzinfo=timezone.utc)

    assert calculate_next_sync(frequency, now) == expected


def test_field_mapping_trims_columns_and_collapses_optional_blanks() -> None:
    mapping = DataSourceFieldMapping(
        timestamp=" Date ",
        energy_kwh=" Energie ",
        power_kw=" ",
        site=" Batiment ",
        energy_type="",
        location=None,
    )

    assert mapping.timestamp == "Date"
    assert mapping.energy_kwh == "Energie"
    assert mapping.power_kw is None
    assert mapping.site == "Batiment"
    assert mapping.energy_type is None
    assert mapping.location is None


def test_field_mapping_rejects_empty_required_columns() -> None:
    with pytest.raises(ValidationError, match="timestamp"):
        DataSourceFieldMapping(timestamp=" ", energy_kwh="Energie")


def test_azure_source_requires_container_but_enedis_does_not() -> None:
    with pytest.raises(ValidationError, match="container_name"):
        DataSourceConfigRequest(
            source_type="azure_blob",
            field_mapping=make_mapping(),
        )

    config = DataSourceConfigRequest(
        source_type="enedis_mock",
        name=" Enedis ",
        field_mapping=make_mapping(),
    )

    assert config.name == "Enedis"
    assert config.container_name is None


def test_sync_history_accepts_demo_seed_trigger() -> None:
    """Seeded ingestion runs remain visible in the data-source history UI."""
    item = SyncRunItem(
        id="run-1",
        tenant_id="demo-andes-campus",
        source_type="enedis_mock",
        trigger="demo_seed",
        frequency="manual",
        status="completed",
    )

    assert item.trigger == "demo_seed"
