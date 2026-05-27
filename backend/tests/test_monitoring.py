from __future__ import annotations

from typing import cast

import pandas as pd

from backend.app.services.data_repository import DataRepository
from backend.app.services.monitoring import (
    build_monitoring_boxplots,
    build_monitoring_calendar,
)


class FakeMonitoringRepo:
    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame

    def load_excel(self, blob_name: str, sheet_name: str | None = None) -> pd.DataFrame:
        return self.frame.copy()


def monitoring_frame_with_datetime_metadata() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Date": pd.to_datetime(
                [
                    "2024-01-01 00:00:00",
                    "2024-01-01 01:00:00",
                    "2024-01-02 00:00:00",
                ]
            ),
            "Energie_periode_kWh": [1.5, 2.5, 3.0],
            "Puissance_moyenne_kW": [1.0, 1.2, 0.9],
            "metadata_datetime": pd.to_datetime(
                ["2024-02-01", "2024-02-02", "2024-02-03"]
            ),
        }
    )


def test_monitoring_calendar_sums_energy_with_datetime_metadata() -> None:
    repo = cast(
        DataRepository,
        FakeMonitoringRepo(monitoring_frame_with_datetime_metadata()),
    )

    result = build_monitoring_calendar(
        repo,
        "building.xlsx",
        "2024-01-01",
        "2024-01-02",
    )

    assert result["daily"] == [
        {"date": "2024-01-01", "value": 4.0},
        {"date": "2024-01-02", "value": 3.0},
    ]
    assert result["stats"] == {
        "days": 2,
        "mean": 3.5,
        "max": 4.0,
        "min": 3.0,
    }


def test_monitoring_boxplots_sums_energy_with_datetime_metadata() -> None:
    repo = cast(
        DataRepository,
        FakeMonitoringRepo(monitoring_frame_with_datetime_metadata()),
    )

    result = build_monitoring_boxplots(
        repo,
        "building.xlsx",
        "2024-01-01",
        "2024-01-02",
    )
    series = cast(dict[str, list[float]], result["series"])
    stats = cast(dict[str, dict[str, object]], result["stats"])

    assert series["Lundi"] == [4.0]
    assert series["Mardi"] == [3.0]
    assert stats["Lundi"]["count"] == 1
    assert stats["Mardi"]["count"] == 1
