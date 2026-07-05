from __future__ import annotations

from typing import Any

from ..auth.service import CurrentUserContext
from .analytics import EnergyRepository, build_energy_heatmap, build_energy_kpis
from .dashboard_filters import build_dashboard_filters
from .tenant_scope import resolve_tenant_id

ADEME_BASE_CARBONE_URL = "https://data.ademe.fr/datasets/base-carboner"


def build_carbon_summary(
    actor: CurrentUserContext,
    repo: EnergyRepository,
    tenant_id: str | None,
    *,
    site_id: str | None,
    date_from: str | None,
    date_to: str | None,
) -> dict[str, Any]:
    """Build tenant-scoped carbon accounting from verified energy data."""
    resolved_tenant_id = resolve_tenant_id(actor, tenant_id)
    filters = build_dashboard_filters(
        site_id=site_id,
        energy_type="electricity",
        date_from=date_from,
        date_to=date_to,
    )
    kpis = build_energy_kpis(
        actor,
        repo,
        tenant_id=resolved_tenant_id,
        filters=filters,
    )
    heatmap = build_energy_heatmap(
        actor,
        repo,
        tenant_id=resolved_tenant_id,
        filters=filters,
    )
    factor = float(kpis.get("carbon_factor_kg_per_kwh") or 0)
    total_kwh = float(kpis.get("total_consumption_kwh") or 0)

    return {
        "tenant_id": resolved_tenant_id,
        "filters": {
            "site_id": filters.site_id,
            "date_from": _date_to_string(filters.date_from),
            "date_to": _date_to_string(filters.date_to),
        },
        "period": kpis["period"],
        "totals": {
            "energy_kwh": round(total_kwh, 3),
            "display_energy": _round_number(kpis.get("display_consumption")),
            "energy_unit": kpis["energy_unit"],
            "carbon_kg_co2e": round(float(kpis.get("carbon_kg_co2e") or 0), 3),
            "carbon_tco2e": round(float(kpis.get("carbon_tco2e") or 0), 3),
            "estimated_cost": _round_number(kpis.get("estimated_cost")),
            "currency": kpis["currency"],
            "building_count": int(kpis.get("building_count") or 0),
            "site_count": int(heatmap.get("site_count") or 0),
        },
        "emission_factor": {
            "kg_co2e_per_kwh": factor,
            "unit": "kgCO2e/kWh",
            "source": "tenant_config",
            "reference": "ADEME Base Carbone / Base Empreinte",
            "url": ADEME_BASE_CARBONE_URL,
        },
        "sites": _build_site_rows(heatmap.get("sites", []), factor),
        "source": {
            "energy": kpis.get("source"),
            "sites": heatmap.get("source"),
        },
    }


def _build_site_rows(
    sites: list[dict[str, Any]],
    factor: float,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for site in sites:
        energy_kwh = float(site.get("total_consumption_kwh") or 0)
        carbon_kg = energy_kwh * factor
        rows.append(
            {
                "id": site["id"],
                "label": site["label"],
                "energy_kwh": round(energy_kwh, 3),
                "share_of_total": round(float(site.get("share_of_total") or 0), 4),
                "carbon_kg_co2e": round(carbon_kg, 3),
                "carbon_tco2e": round(carbon_kg / 1000, 3),
            }
        )
    return rows


def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _round_number(value: Any) -> float:
    return round(float(value or 0), 3)
