from datetime import datetime, timezone
from typing import Any

from backend.app.services import enedis_onboarding
from backend.app.services.enedis_onboarding import build_mock_usage_points
from backend.app.services.enedis_reference_profiles import (
    get_reference_load_ratio,
    load_reference_curves,
    select_reference_curve,
)


def test_reference_curves_load_from_downloaded_excel_samples() -> None:
    curves = load_reference_curves()

    assert len(curves) >= 20
    assert {"campus", "industrial", "office"}.issubset(
        {curve.archetype for curve in curves}
    )
    assert {
        "conso_inf36_sample.xlsx",
        "conso_sup36_sample.xlsx",
    }.issubset({curve.source_file for curve in curves})
    assert all(len(curve.load_ratios) == 48 for curve in curves)
    assert all(0 < ratio < 1 for curve in curves for ratio in curve.load_ratios)


def test_reference_curve_selection_is_stable_for_same_building() -> None:
    first = select_reference_curve(
        "industrial",
        180,
        "tenant-a",
        "building-a",
    )
    second = select_reference_curve(
        "industrial",
        180,
        "tenant-a",
        "building-a",
    )

    assert first == second
    assert first is not None
    assert first.archetype == "industrial"
    assert first.segment in {"C3", "C4", "C5"}


def test_reference_load_ratio_uses_half_hour_slot() -> None:
    point = {
        "prm": "12345678901234",
        "building_id": "tenant-atelier-1",
        "subscribed_power_kva": 180,
    }

    midnight = get_reference_load_ratio(
        point,
        datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
        "industrial",
    )
    workday = get_reference_load_ratio(
        point,
        datetime(2024, 1, 1, 12, 30, tzinfo=timezone.utc),
        "industrial",
    )

    assert midnight is not None
    assert workday is not None
    assert midnight != workday


class EmptyReferencePopulation:
    """Population stub that keeps this test focused on curve fixtures."""

    def sample_usage_point_profile(
        self,
        tenant_id: str,
        company_name: str,
        index: int,
    ) -> None:
        return None


def test_onboarding_usage_points_are_randomized_from_reference_profiles(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        enedis_onboarding,
        "load_reference_population",
        lambda: EmptyReferencePopulation(),
    )

    first_points = build_mock_usage_points(
        "random-company",
        "Random Company",
        4,
        "active",
    )
    second_points = build_mock_usage_points(
        "random-company",
        "Random Company",
        4,
        "active",
    )

    assert [point.prm for point in first_points] != [
        point.prm for point in second_points
    ]
    assert {point.subscribed_power_kva for point in first_points} != {
        point.subscribed_power_kva for point in second_points
    }
    assert all(point.subscribed_power_kva >= 6 for point in first_points)
    assert any(point.segment in {"C3", "C4"} for point in first_points)
