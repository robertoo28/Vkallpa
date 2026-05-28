from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException, status

ENERGY_TYPE_ELECTRICITY = "electricity"
ENERGY_TYPE_GAS = "gas"
ENERGY_TYPE_ALIASES = {
    "electricity": ENERGY_TYPE_ELECTRICITY,
    "electricite": ENERGY_TYPE_ELECTRICITY,
    "electricidad": ENERGY_TYPE_ELECTRICITY,
    "elec": ENERGY_TYPE_ELECTRICITY,
    "electric": ENERGY_TYPE_ELECTRICITY,
    "gas": ENERGY_TYPE_GAS,
    "gaz": ENERGY_TYPE_GAS,
}


@dataclass(frozen=True)
class DashboardFilters:
    """Normalized filters shared by dashboard analytics endpoints."""

    site_id: str | None = None
    energy_type: str | None = None
    date_from: date | None = None
    date_to: date | None = None

    @property
    def has_period(self) -> bool:
        """Return whether a start or end date is active."""
        return self.date_from is not None or self.date_to is not None


def build_dashboard_filters(
    *,
    site_id: str | None = None,
    energy_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> DashboardFilters:
    """Normalize raw query params into validated dashboard filters."""
    normalized_date_from = _parse_date(
        _first_non_blank(date_from, start_date), "date_from"
    )
    normalized_date_to = _parse_date(_first_non_blank(date_to, end_date), "date_to")
    if (
        normalized_date_from is not None
        and normalized_date_to is not None
        and normalized_date_to < normalized_date_from
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_to must be greater than or equal to date_from",
        )

    return DashboardFilters(
        site_id=_clean(site_id),
        energy_type=_normalize_energy_type(energy_type),
        date_from=normalized_date_from,
        date_to=normalized_date_to,
    )


def energy_type_matches(
    selected_energy_type: str | None,
    candidate_energy_type: str | None,
) -> bool:
    """Return whether a candidate energy bucket matches the selected filter."""
    if selected_energy_type is None:
        return True
    return _normalize_energy_type(candidate_energy_type) == selected_energy_type


def filter_allows_electricity(selected_energy_type: str | None) -> bool:
    """Return whether electricity-only data should be included."""
    return selected_energy_type in {None, ENERGY_TYPE_ELECTRICITY}


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _first_non_blank(primary: str | None, fallback: str | None) -> str | None:
    return _clean(primary) or _clean(fallback)


def _parse_date(value: str | None, field_name: str) -> date | None:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must use YYYY-MM-DD format",
        ) from exc


def _normalize_energy_type(value: str | None) -> str | None:
    cleaned = _clean(value)
    if cleaned is None or cleaned.lower() == "all":
        return None

    normalized = ENERGY_TYPE_ALIASES.get(cleaned.lower())
    if normalized is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="energy_type must be one of: electricity, gas",
        )
    return normalized
