from __future__ import annotations

import unicodedata
from typing import Any, Dict, List, Protocol

from ..auth.service import DEFAULT_TENANT_CONFIG
from .data_repository import AzureDataError, DataRepository
from .pandas_helpers import as_any, numeric_sum
from .parent_mapping import build_parent_mapping

TenantConfig = dict[str, dict[str, Any]]


class SummaryRepository(Protocol):
    """Repository contract used by the Accueil summary."""

    def list_blobs(self) -> list[str]:
        """Return available file-like energy identifiers."""
        ...

    def load_excel(self, blob_name: str, sheet_name: str) -> object:
        """Return energy rows for an identifier."""
        ...


def _normalize(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(normalized.lower().split())


def _resolve_parent(
    file_name: str,
    parent_mapping: Dict[str, str],
    parent_mapping_norm: Dict[str, str],
    norm_to_actual: Dict[str, str],
) -> str | None:
    if file_name in parent_mapping:
        return parent_mapping[file_name]

    normalized = _normalize(file_name)
    parent_norm = parent_mapping_norm.get(normalized)
    if not parent_norm:
        return None

    return norm_to_actual.get(parent_norm, parent_norm)


def _format_building_name(file_name: str) -> str:
    return file_name.split(".")[0].replace("_", " ").title()


def _should_load_blob(blob_name: str, is_enedis_repo: bool) -> bool:
    return is_enedis_repo or blob_name.lower().endswith(".xlsx")


def _resolve_building_name(repo: object, blob_name: str) -> str:
    label_getter = getattr(repo, "get_building_label", None)
    if callable(label_getter):
        return str(label_getter(blob_name))
    return _format_building_name(blob_name)


def _list_summary_blobs(repo: SummaryRepository) -> list[str]:
    summary_lister = getattr(repo, "list_summary_blobs", None)
    if callable(summary_lister):
        return list(summary_lister())
    return list(repo.list_blobs())


def _build_parent_mapping(repo: object) -> dict[str, str]:
    parent_mapping = build_parent_mapping()
    repo_mapping_getter = getattr(repo, "get_parent_mapping", None)
    if callable(repo_mapping_getter):
        parent_mapping.update(repo_mapping_getter())
    return parent_mapping


def _resolve_tariff_per_kwh(config: TenantConfig | dict[str, Any] | None) -> float:
    default_tariff = float(DEFAULT_TENANT_CONFIG["energy"]["tariff_per_kwh"])
    if not config:
        return default_tariff

    energy_config = config.get("energy")
    if not isinstance(energy_config, dict):
        return default_tariff

    tariff = energy_config.get("tariff_per_kwh")
    if tariff is None:
        return default_tariff
    return float(tariff)


def build_accueil_summary(
    repo: DataRepository,
    config: TenantConfig | dict[str, Any] | None = None,
) -> Dict[str, object]:
    """Build the energy summary shown on the Accueil page."""
    try:
        blobs = _list_summary_blobs(repo)
    except AzureDataError:
        raise

    is_enedis_repo = bool(getattr(repo, "is_enedis_repo", False))
    file_data: Dict[str, float] = {}
    for blob in blobs:
        if not _should_load_blob(blob, is_enedis_repo):
            continue
        try:
            df_monthly = repo.load_excel(blob, sheet_name="Consommation_Mensuelle")
        except AzureDataError:
            continue

        if "Energie_periode_kWh" not in df_monthly.columns:
            continue

        annual_consumption = numeric_sum(df_monthly["Energie_periode_kWh"])
        file_data[blob] = annual_consumption

    if not file_data:
        return {
            "total_annual_kwh": 0.0,
            "monthly_avg_kwh": 0.0,
            "daily_avg_kwh": 0.0,
            "estimated_cost_eur": 0.0,
            "ranking": [],
            "table": [],
        }

    parent_mapping = _build_parent_mapping(repo)
    parent_mapping_norm = {
        _normalize(k): _normalize(v) for k, v in parent_mapping.items()
    }
    norm_to_actual = {_normalize(name): name for name in file_data.keys()}

    parents: Dict[str, Dict[str, object]] = {}
    for file_name, consumption in file_data.items():
        parent_file = _resolve_parent(
            file_name,
            parent_mapping,
            parent_mapping_norm,
            norm_to_actual,
        )

        if parent_file:
            if parent_file not in parents:
                parents[parent_file] = {
                    "consumption": float(file_data.get(parent_file, 0.0)),
                    "children": as_any([]),
                }
            as_any(parents[parent_file]["children"]).append(
                {
                    "building": _resolve_building_name(repo, file_name),
                    "consumption_kwh": float(consumption),
                }
            )
        else:
            if file_name not in parents:
                parents[file_name] = {
                    "consumption": float(consumption),
                    "children": as_any([]),
                }

    sorted_parents = sorted(
        parents.items(),
        key=lambda x: float(as_any(x[1])["consumption"]),
        reverse=True,
    )
    total_annual = float(
        sum(
            float(as_any(parent_info)["consumption"])
            for _, parent_info in sorted_parents
        )
    )
    tariff_per_kwh = _resolve_tariff_per_kwh(config)

    ranking: List[Dict[str, object]] = []
    table: List[Dict[str, object]] = []
    for parent_file, parent_info in sorted_parents:
        parent_name = _resolve_building_name(repo, parent_file)
        parent_info = as_any(parent_info)
        children = sorted(
            parent_info["children"],
            key=lambda x: -x["consumption_kwh"],
        )

        ranking.append(
            {
                "parent_file": parent_file,
                "parent_name": parent_name,
                "consumption_kwh": float(parent_info["consumption"]),
                "children": children,
            }
        )

        table.append(
            {
                "building": parent_name,
                "consumption_kwh": float(parent_info["consumption"]),
                "level": 0,
                "type": "parent",
            }
        )
        for child in children:
            table.append(
                {
                    "building": child["building"],
                    "consumption_kwh": float(child["consumption_kwh"]),
                    "level": 1,
                    "type": "child",
                }
            )

    return {
        "total_annual_kwh": total_annual,
        "monthly_avg_kwh": total_annual / 12.0,
        "daily_avg_kwh": total_annual / 365.0,
        "estimated_cost_eur": total_annual * tariff_per_kwh,
        "ranking": ranking,
        "table": table,
    }
