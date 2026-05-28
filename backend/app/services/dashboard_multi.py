from __future__ import annotations

import unicodedata
from typing import Dict, List, Protocol

import pandas as pd
from fastapi import HTTPException, status

from .dashboard_filters import (
    DashboardFilters,
    build_dashboard_filters,
    energy_type_matches,
    filter_allows_electricity,
)
from .data_repository import AzureDataError
from .pandas_helpers import as_any, numeric_sum
from .parent_mapping import build_parent_mapping


class DashboardDataRepository(Protocol):
    """Repository contract used by the Parc immobilier summary."""

    def list_blobs(self) -> list[str]:
        """Return available file-like building identifiers."""
        ...

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        """Return energy data for a file-like building source."""
        ...


def _normalize(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(normalized.lower().split())


def _should_load_blob(blob_name: str, is_enedis_repo: bool) -> bool:
    return is_enedis_repo or blob_name.lower().endswith(".xlsx")


def _resolve_building_name(repo: object, blob_name: str) -> str:
    label_getter = getattr(repo, "get_building_label", None)
    if callable(label_getter):
        return str(label_getter(blob_name))
    return blob_name.replace(".xlsx", "")


def _load_monthly_consumption(
    repo: DashboardDataRepository,
    is_enedis_repo: bool,
    filters: DashboardFilters,
) -> Dict[str, float]:
    file_data: Dict[str, float] = {}
    blobs = repo.list_blobs()
    if filters.site_id is not None and filters.site_id not in blobs:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    for blob in blobs:
        if not _should_load_blob(blob, is_enedis_repo):
            continue
        if not _matches_dashboard_filters(repo, blob, is_enedis_repo, filters):
            continue
        try:
            df_monthly = repo.load_excel(
                blob,
                sheet_name=_summary_sheet_name(filters),
            )
        except AzureDataError:
            continue
        if "Energie_periode_kWh" not in df_monthly.columns:
            continue
        filtered = _filter_dataframe_by_period(df_monthly, filters)
        annual = numeric_sum(filtered["Energie_periode_kWh"])
        file_data[blob] = annual
    return file_data


def _summary_sheet_name(filters: DashboardFilters) -> str:
    if filters.has_period:
        return "Donnees_Detaillees"
    return "Consommation_Mensuelle"


def _matches_dashboard_filters(
    repo: DashboardDataRepository,
    blob_name: str,
    is_enedis_repo: bool,
    filters: DashboardFilters,
) -> bool:
    if filters.site_id is not None and blob_name != filters.site_id:
        return False
    if is_enedis_repo:
        return filter_allows_electricity(filters.energy_type)

    classified = _classify_counter(repo, blob_name, is_enedis_repo)
    return energy_type_matches(filters.energy_type, str(classified["fluide"]))


def _filter_dataframe_by_period(
    df: pd.DataFrame,
    filters: DashboardFilters,
) -> pd.DataFrame:
    if not filters.has_period or "Date" not in df.columns:
        return df

    dates = pd.to_datetime(df["Date"], errors="coerce")
    valid_dates = dates.notna()
    filtered = df.loc[valid_dates].copy()
    filtered_dates = dates.loc[valid_dates]

    if filters.date_from is not None:
        mask = filtered_dates.dt.date >= filters.date_from
        filtered = filtered.loc[mask]
        filtered_dates = filtered_dates.loc[mask]
    if filters.date_to is not None:
        mask = filtered_dates.dt.date <= filters.date_to
        filtered = filtered.loc[mask]

    return filtered


def _classify_counter(
    repo: DashboardDataRepository,
    filename: str,
    is_enedis_repo: bool,
) -> Dict[str, object]:
    if is_enedis_repo:
        building_name = _resolve_building_name(repo, filename)
        return {
            "compteur": building_name,
            "batiment": building_name,
            "fluide": "Electricite",
            "usage": "Consommation generale",
        }

    compteur = filename.replace(".xlsx", "")
    batiment, fluide, usage = _classify_equipment(compteur)
    return {
        "compteur": compteur,
        "batiment": batiment,
        "fluide": fluide,
        "usage": usage,
    }


def _classify_equipment(name: str) -> tuple[str, str, str]:
    nom_lower = _normalize(name)

    if "mirail" in nom_lower:
        batiment = "Mirail"
    elif "agbt" in nom_lower:
        batiment = "AGBT (Bât. Principal)"
    elif "td r+1" in nom_lower:
        batiment = "Tour Direction R+1"
    elif "td r+2" in nom_lower:
        batiment = "Tour Direction R+2"
    elif "sous-station" in nom_lower or "thermique" in nom_lower:
        batiment = "Sous-station thermique"
    elif "centrale de mesure" in nom_lower:
        if "agbt" in nom_lower:
            batiment = "AGBT (Bât. Principal)"
        elif "td r+1" in nom_lower:
            batiment = "Tour Direction R+1"
        elif "td r+2" in nom_lower:
            batiment = "Tour Direction R+2"
        else:
            batiment = "Centrale de mesure"
    else:
        if "rdc" in nom_lower or "fictif" in nom_lower:
            batiment = "AGBT (Bât. Principal)"
        else:
            batiment = "Autres"

    if "energie thermique" in nom_lower or "thermique" in nom_lower:
        fluide = "Energie thermique"
    elif any(x in nom_lower for x in ["eau", "ecs", "sanitaire"]):
        fluide = "Eau"
    elif "gaz" in nom_lower:
        fluide = "Gaz"
    elif "electrique" in nom_lower or "compteur" in nom_lower:
        fluide = "Electricite"
    else:
        fluide = "Electricite"

    if any(
        x in nom_lower for x in ["cvc", "chauffage", "ventilation", "climatisation"]
    ):
        usage = "CVC"
    elif "eclairage" in nom_lower:
        usage = "Eclairage"
    elif any(x in nom_lower for x in ["pc", "pcfm"]):
        usage = "Prises de courant"
    elif "ecs" in nom_lower or "ballon" in nom_lower:
        usage = "ECS"
    elif "ascenseur" in nom_lower:
        usage = "Transport vertical"
    elif "photovoltaique" in nom_lower or "pv" in nom_lower:
        usage = "Production PV"
    else:
        usage = "Autres"

    return batiment, fluide, usage


def _get_main_counters_only(
    file_data: Dict[str, float], parent_mapping: Dict[str, str]
) -> Dict[str, float]:
    parent_mapping_norm = {
        _normalize(k): _normalize(v) for k, v in parent_mapping.items()
    }
    all_parents_norm = set(parent_mapping_norm.values())

    main_counters: Dict[str, float] = {}
    for filename, consumption in file_data.items():
        filename_norm = _normalize(filename)
        if filename_norm in all_parents_norm:
            main_counters[filename] = consumption
        elif (
            filename_norm not in parent_mapping_norm
            and filename_norm not in all_parents_norm
        ):
            main_counters[filename] = consumption

    return main_counters


def _simulate_university_usage_distribution(
    total_consumption: float,
) -> Dict[str, float]:
    usage_distribution = {
        "Chauffage": 0.35,
        "Eclairage": 0.20,
        "Equipements de recherche": 0.15,
        "Climatisation": 0.12,
        "Informatique/Serveurs": 0.10,
        "Autres": 0.08,
    }
    return {usage: total_consumption * pct for usage, pct in usage_distribution.items()}


def _order_batiments(batiments: List[str]) -> List[str]:
    ordered = []
    if "Mirail" in batiments:
        ordered.append("Mirail")
    for bat in batiments:
        if bat not in ["Mirail", "Autres"]:
            ordered.append(bat)
    if "Autres" in batiments:
        ordered.append("Autres")
    return ordered


def build_dashboard_multi_summary(
    repo: DashboardDataRepository,
    filters: DashboardFilters | None = None,
) -> Dict[str, object]:
    """Build the Parc immobilier dashboard summary for active filters."""
    dashboard_filters = filters or build_dashboard_filters()
    is_enedis_repo = bool(getattr(repo, "is_enedis_repo", False))
    file_data = _load_monthly_consumption(
        repo,
        is_enedis_repo,
        dashboard_filters,
    )
    if not file_data:
        return {
            "kpis": {},
            "charts": {},
            "table": [],
            "summary": {},
        }

    parent_mapping = build_parent_mapping()
    main_counters = (
        file_data
        if is_enedis_repo
        else _get_main_counters_only(file_data, parent_mapping)
    )

    data_analysis: List[Dict[str, object]] = []
    for filename, consumption in main_counters.items():
        classified = _classify_counter(repo, filename, is_enedis_repo)
        data_analysis.append(
            {
                **classified,
                "consommation_kwh": float(consumption),
            }
        )

    df = as_any(pd.DataFrame(data_analysis))

    total_kwh = float(df["consommation_kwh"].sum())
    total_electric = float(df[df["fluide"] == "Electricite"]["consommation_kwh"].sum())
    total_thermique = float(
        df[df["fluide"] == "Energie thermique"]["consommation_kwh"].sum()
    )
    total_eau = float(df[df["fluide"] == "Eau"]["consommation_kwh"].sum())
    total_gaz = float(df[df["fluide"] == "Gaz"]["consommation_kwh"].sum())
    nb_compteurs = int(len(df))

    par_batiment = df.groupby("batiment")["consommation_kwh"].sum()
    batiments_ordre = _order_batiments(list(par_batiment.index))
    par_batiment_ordonne = par_batiment.reindex(batiments_ordre)

    usage_distribution = (
        {"Consommation generale": total_kwh}
        if is_enedis_repo
        else _simulate_university_usage_distribution(total_kwh)
    )
    hours_distribution = {
        "Heures ouvrees": total_kwh * 0.65,
        "Hors heures": total_kwh * 0.35,
    }

    par_fluide = df.groupby("fluide")["consommation_kwh"].sum()
    par_fluide = par_fluide[par_fluide > 0]

    df_display = df.sort_values("consommation_kwh", ascending=False)

    return {
        "kpis": {
            "total_kwh": total_kwh,
            "total_electric_kwh": total_electric,
            "total_thermique_kwh": total_thermique,
            "total_eau_kwh": total_eau,
            "total_gaz_kwh": total_gaz,
            "nb_compteurs": nb_compteurs,
        },
        "charts": {
            "consumption_by_building": [
                {"batiment": idx, "kwh": float(val)}
                for idx, val in par_batiment_ordonne.items()
                if pd.notna(val)
            ],
            "usage_distribution": [
                {"usage": name, "kwh": float(val)}
                for name, val in usage_distribution.items()
            ],
            "hours_distribution": [
                {"label": name, "kwh": float(val)}
                for name, val in hours_distribution.items()
            ],
            "fluid_distribution": [
                {"fluide": name, "kwh": float(val)} for name, val in par_fluide.items()
            ],
        },
        "table": df_display.to_dict(orient="records"),
        "summary": {
            "batiments_count": int(len(par_batiment_ordonne.index)),
            "fluides_presents": list(par_fluide.index),
            "compteurs_principaux": nb_compteurs,
        },
    }
