from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

import pandas as pd

PopulationLevel = Literal["region", "department", "epci", "commune", "iris"]

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SOURCE_DIR_CANDIDATES = (
    PROJECT_ROOT / "Documentation",
    PROJECT_ROOT / "documentation",
)

CONSUMPTION_DEPARTMENT_FILE = (
    "consommation-electrique-par-secteur-dactivite-departement.xlsx"
)
CONSUMPTION_REGION_FILE = "consommation-electrique-par-secteur-dactivite-region.xlsx"
CONSUMPTION_EPCI_FILE = "consommation-electrique-par-secteur-dactivite-epci.xlsx"
BILAN_FILE = "bilan-electrique.xlsx"
PRODUCTION_IRIS_FILE = "production-electrique-par-filiere-a-la-maille-iris.xlsx"
PRODUCTION_COMMUNE_FILE = "production-electrique-par-filiere-a-la-maille-commune.xlsx"
PRODUCTION_EPCI_FILE = "production-electrique-par-filiere-a-la-maille-epci.xlsx"

REFERENCE_FILES = (
    CONSUMPTION_DEPARTMENT_FILE,
    CONSUMPTION_REGION_FILE,
    CONSUMPTION_EPCI_FILE,
    BILAN_FILE,
    PRODUCTION_IRIS_FILE,
    PRODUCTION_COMMUNE_FILE,
    PRODUCTION_EPCI_FILE,
)

BASE_CONSUMPTION_COLUMNS = (
    "annee",
    "code_categorie_consommation",
    "code_grand_secteur",
    "code_secteur_naf2",
    "nb_sites",
    "conso_totale_mwh",
    "conso_moyenne_mwh",
    "nombre_de_mailles_secretisees",
    "part_thermosensible",
    "conso_totale_usages_thermosensibles_mwh",
    "conso_totale_usages_non_thermosensibles_mwh",
    "thermosensibilite_totale_kwh_dju",
    "dju_a_tr",
    "dju_a_tn",
    "nombre_d_habitants",
    "taux_de_chauffage_electrique",
)
REGION_COLUMNS = ("code_region", "nom_region")
DEPARTMENT_COLUMNS = (
    "code_departement",
    "nom_departement",
    "code_region",
    "nom_region",
)
EPCI_COLUMNS = (
    "code_epci",
    "nom_epci",
    "type_epci",
    "code_departement",
    "nom_departement",
    "code_region",
    "nom_region",
)
IRIS_COLUMNS = (
    "nom_iris",
    "code_iris",
    "type_iris",
    "nom_commune",
    "code_commune",
    "nom_epci",
    "code_epci",
    "type_epci",
    "nom_departement",
    "code_departement",
    "nom_region",
    "code_region",
)
COMMUNE_COLUMNS = (
    "nom_commune",
    "code_commune",
    "nom_epci",
    "code_epci",
    "type_epci",
    "nom_departement",
    "code_departement",
    "nom_region",
    "code_region",
)
PRODUCTION_FILIERES = (
    "photovoltaique",
    "eolien",
    "hydraulique",
    "bio_energie",
    "cogeneration",
    "autres_filieres",
)
PRODUCTION_COLUMNS = (
    "annee",
    "domaine_de_tension",
    "nb_sites_photovoltaique_enedis",
    "energie_produite_annuelle_photovoltaique_enedis_mwh",
    "nb_sites_eolien_enedis",
    "energie_produite_annuelle_eolien_enedis_mwh",
    "nb_sites_hydraulique_enedis",
    "energie_produite_annuelle_hydraulique_enedis_mwh",
    "nb_sites_bio_energie_enedis",
    "energie_produite_annuelle_bio_energie_enedis_mwh",
    "nb_sites_cogeneration_enedis",
    "energie_produite_annuelle_cogeneration_enedis_mwh",
    "nb_sites_autres_filieres_enedis",
    "energie_produite_annuelle_autres_filieres_enedis_mwh",
)
BILAN_COLUMNS = (
    "date",
    "injection_rte",
    "injection_eld",
    "production_telerelevee_a_courbe_de_charge",
    "production_profilee_a_index",
    "refoulement",
    "soutirage_eld",
    "pertes_bouclantes_normalisees",
    "date_photo_des_donnees",
    "consommation_hta_segments_c1_c2_c3",
    "consommation_bt_36_segment_c4",
    "consommation_bt_36_segment_c5",
    "consommation_bt_36_segment_c5_profil_professionnel",
    "consommation_bt_36_segment_c5_profil_residentiel",
)
TEXT_COLUMNS = {
    "annee",
    "code_region",
    "nom_region",
    "code_departement",
    "nom_departement",
    "code_epci",
    "nom_epci",
    "type_epci",
    "code_commune",
    "nom_commune",
    "code_iris",
    "nom_iris",
    "type_iris",
    "code_categorie_consommation",
    "code_grand_secteur",
    "code_secteur_naf2",
    "domaine_de_tension",
}
INVALID_CODES = {"", "0", "nan", "none", "nd", "zzzzzzzzz"}
DEFAULT_MONTH_FACTORS = {str(month): 1.0 for month in range(1, 13)}


@dataclass(frozen=True)
class SourceSchema:
    """Real worksheet schema detected from an Enedis source workbook."""

    file_name: str
    sheet_name: str
    row_count: int
    columns: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable representation of the detected schema."""
        return {
            "file_name": self.file_name,
            "sheet_name": self.sheet_name,
            "row_count": self.row_count,
            "columns": list(self.columns),
        }


@dataclass(frozen=True)
class SourceFrame:
    """Loaded subset of a workbook plus the full detected schema."""

    schema: SourceSchema
    frame: pd.DataFrame


@dataclass(frozen=True)
class EnedisReferencePopulation:
    """In-memory statistical population built from real Enedis Excel files."""

    source_dir: Path | None
    schemas: tuple[SourceSchema, ...]
    missing_files: tuple[str, ...]
    consumption_region: pd.DataFrame
    consumption_department: pd.DataFrame
    consumption_epci: pd.DataFrame
    production_epci: pd.DataFrame
    production_commune: pd.DataFrame
    production_iris: pd.DataFrame
    consumption_month_factors: dict[str, float]
    production_month_factors: dict[str, float]

    @property
    def is_available(self) -> bool:
        """Return whether all expected source workbooks were loaded."""
        return not self.missing_files and bool(self.schemas)

    def schema_manifest(self) -> list[dict[str, Any]]:
        """Return the real schemas detected from the source workbooks."""
        return [schema.to_dict() for schema in self.schemas]

    def sample_usage_point_profile(
        self,
        tenant_id: str,
        company_name: str,
        index: int,
    ) -> dict[str, Any] | None:
        """Sample one coherent consumption and production profile."""
        if not self.is_available:
            return None

        for _ in range(12):
            generation_id = secrets.token_hex(16)
            production_level, production_row = self._sample_production_anchor()
            if production_row is None:
                return None

            consumption_level, consumption_row = self._sample_consumption_match(
                production_row
            )
            if consumption_row is None:
                continue

            profile = self._build_profile(
                tenant_id,
                company_name,
                index,
                generation_id,
                consumption_level,
                consumption_row,
                production_level,
                production_row,
            )
            if profile is not None:
                return profile

        return None

    def _sample_production_anchor(
        self,
    ) -> tuple[PopulationLevel, pd.Series | None]:
        candidates: tuple[tuple[PopulationLevel, pd.DataFrame], ...] = (
            ("iris", self.production_iris),
            ("commune", self.production_commune),
            ("epci", self.production_epci),
        )
        for level, frame in candidates:
            if frame.empty or "_production_total_mwh" not in frame:
                continue
            positive = cast(
                pd.DataFrame,
                frame[frame["_production_total_mwh"] > 0],
            )
            source = positive if not positive.empty else frame
            return level, _sample_row(source)
        return "epci", None

    def _sample_consumption_match(
        self,
        production_row: pd.Series,
    ) -> tuple[PopulationLevel, pd.Series | None]:
        year = _text_value(production_row.get("annee"))
        attempts: tuple[tuple[PopulationLevel, pd.DataFrame, str], ...] = (
            ("epci", self.consumption_epci, "code_epci"),
            ("department", self.consumption_department, "code_departement"),
            ("region", self.consumption_region, "code_region"),
        )

        for level, frame, key in attempts:
            code = _text_value(production_row.get(key))
            if frame.empty or not _is_valid_code(code):
                continue
            subset = cast(
                pd.DataFrame,
                frame[
                    (frame[key] == code)
                    & (frame["annee"] == year)
                    & (frame["conso_moyenne_mwh"] > 0)
                ],
            )
            if not subset.empty:
                return level, _sample_row(subset)

        for level, frame, key in attempts:
            code = _text_value(production_row.get(key))
            if frame.empty or not _is_valid_code(code):
                continue
            subset = cast(
                pd.DataFrame,
                frame[(frame[key] == code) & (frame["conso_moyenne_mwh"] > 0)],
            )
            if not subset.empty:
                return level, _sample_row(subset)

        fallback = cast(
            pd.DataFrame,
            self.consumption_region[self.consumption_region["conso_moyenne_mwh"] > 0],
        )
        if fallback.empty:
            return "region", None
        return "region", _sample_row(fallback)

    def _build_profile(
        self,
        tenant_id: str,
        company_name: str,
        index: int,
        generation_id: str,
        consumption_level: PopulationLevel,
        consumption_row: pd.Series,
        production_level: PopulationLevel,
        production_row: pd.Series,
    ) -> dict[str, Any] | None:
        annual_consumption = _annual_consumption_mwh(consumption_row)
        if annual_consumption <= 0:
            return None

        noisy_consumption = _bounded_noise(annual_consumption, 0.08, 0.65, 1.45)
        noisy_consumption = round(max(0.05, noisy_consumption), 3)
        sector = _text_value(consumption_row.get("code_grand_secteur"))
        subscribed_power = _subscribed_power_from_consumption(
            noisy_consumption,
            sector,
            generation_id,
        )
        production = _build_production_profile(
            production_row,
            noisy_consumption,
            generation_id,
        )
        geo = _build_geo_profile(production_row, consumption_row)
        consumption = _build_consumption_profile(
            consumption_row,
            consumption_level,
            noisy_consumption,
        )
        profile = {
            "version": 1,
            "source": "enedis_excel_population",
            "generation_id": generation_id,
            "tenant_id": tenant_id,
            "company_name": company_name.strip() or tenant_id,
            "building_index": index,
            "geo": geo,
            "consumption": consumption,
            "production": {
                **production,
                "source_level": production_level,
                "annee": _text_value(production_row.get("annee")),
                "domaine_de_tension": _text_value(
                    production_row.get("domaine_de_tension")
                ),
            },
            "contract": {
                "subscribed_power_kva": round(subscribed_power, 1),
                "segment": _segment_for_power(subscribed_power),
            },
            "balance": {
                "consumption_month_factors": self.consumption_month_factors,
                "production_month_factors": self.production_month_factors,
            },
        }
        profile["generation_fingerprint"] = _fingerprint(profile)
        return profile


def load_reference_population(
    source_dir: Path | None = None,
) -> EnedisReferencePopulation:
    """Load the Enedis statistical population from local Excel workbooks."""
    if source_dir is not None:
        return _load_reference_population(source_dir)
    return _load_default_reference_population()


def get_reference_population_schema() -> list[dict[str, Any]]:
    """Return the detected schema manifest for the default population."""
    return load_reference_population().schema_manifest()


def _resolve_default_source_dir() -> Path | None:
    for source_dir in SOURCE_DIR_CANDIDATES:
        if source_dir.exists():
            return source_dir
    return None


@lru_cache(maxsize=1)
def _load_default_reference_population() -> EnedisReferencePopulation:
    source_dir = _resolve_default_source_dir()
    if source_dir is None:
        return _empty_population(None, REFERENCE_FILES)
    return _load_reference_population(source_dir)


def _load_reference_population(source_dir: Path) -> EnedisReferencePopulation:
    missing = tuple(
        file_name
        for file_name in REFERENCE_FILES
        if not (source_dir / file_name).exists()
    )
    if missing:
        return _empty_population(source_dir, missing)

    region = _read_source_frame(
        source_dir / CONSUMPTION_REGION_FILE,
        (*REGION_COLUMNS, *BASE_CONSUMPTION_COLUMNS),
    )
    department = _read_source_frame(
        source_dir / CONSUMPTION_DEPARTMENT_FILE,
        (*DEPARTMENT_COLUMNS, *BASE_CONSUMPTION_COLUMNS),
    )
    epci_consumption = _read_source_frame(
        source_dir / CONSUMPTION_EPCI_FILE,
        (*EPCI_COLUMNS, *BASE_CONSUMPTION_COLUMNS),
    )
    bilan = _read_source_frame(source_dir / BILAN_FILE, BILAN_COLUMNS)
    production_epci = _read_source_frame(
        source_dir / PRODUCTION_EPCI_FILE,
        (*EPCI_COLUMNS, *PRODUCTION_COLUMNS),
    )
    production_commune = _read_source_frame(
        source_dir / PRODUCTION_COMMUNE_FILE,
        (*COMMUNE_COLUMNS, *PRODUCTION_COLUMNS),
    )
    production_iris = _read_source_frame(
        source_dir / PRODUCTION_IRIS_FILE,
        (*IRIS_COLUMNS, *PRODUCTION_COLUMNS),
    )
    schemas = (
        department.schema,
        region.schema,
        epci_consumption.schema,
        bilan.schema,
        production_iris.schema,
        production_commune.schema,
        production_epci.schema,
    )
    consumption_factors, production_factors = _build_month_factors(bilan.frame)
    return EnedisReferencePopulation(
        source_dir=source_dir,
        schemas=schemas,
        missing_files=(),
        consumption_region=_prepare_consumption_frame(region.frame),
        consumption_department=_prepare_consumption_frame(department.frame),
        consumption_epci=_prepare_consumption_frame(epci_consumption.frame),
        production_epci=_prepare_production_frame(production_epci.frame),
        production_commune=_prepare_production_frame(production_commune.frame),
        production_iris=_prepare_production_frame(production_iris.frame),
        consumption_month_factors=consumption_factors,
        production_month_factors=production_factors,
    )


def _empty_population(
    source_dir: Path | None,
    missing_files: tuple[str, ...],
) -> EnedisReferencePopulation:
    return EnedisReferencePopulation(
        source_dir=source_dir,
        schemas=(),
        missing_files=missing_files,
        consumption_region=pd.DataFrame(),
        consumption_department=pd.DataFrame(),
        consumption_epci=pd.DataFrame(),
        production_epci=pd.DataFrame(),
        production_commune=pd.DataFrame(),
        production_iris=pd.DataFrame(),
        consumption_month_factors=dict(DEFAULT_MONTH_FACTORS),
        production_month_factors=dict(DEFAULT_MONTH_FACTORS),
    )


def _read_source_frame(path: Path, wanted_columns: tuple[str, ...]) -> SourceFrame:
    with pd.ExcelFile(path) as workbook:
        sheet_name = workbook.sheet_names[0]
        header = pd.read_excel(workbook, sheet_name=sheet_name, nrows=0)
        actual_columns = tuple(str(column) for column in header.columns)
        selected_columns = _select_existing_columns(actual_columns, wanted_columns)
        frame = pd.read_excel(
            workbook,
            sheet_name=sheet_name,
            usecols=list(selected_columns),
        )

    schema = SourceSchema(
        file_name=path.name,
        sheet_name=sheet_name,
        row_count=len(frame),
        columns=actual_columns,
    )
    return SourceFrame(schema=schema, frame=frame)


def _select_existing_columns(
    actual_columns: tuple[str, ...],
    wanted_columns: tuple[str, ...],
) -> tuple[str, ...]:
    normalized_actual = {_normalize_label(column): column for column in actual_columns}
    selected: list[str] = []
    for wanted in wanted_columns:
        actual = normalized_actual.get(_normalize_label(wanted))
        if actual is not None and actual not in selected:
            selected.append(actual)
    return tuple(selected)


def _prepare_consumption_frame(frame: pd.DataFrame) -> pd.DataFrame:
    prepared = frame.copy()
    _normalize_text_columns(prepared)
    for column in prepared.columns:
        if column not in TEXT_COLUMNS:
            prepared[column] = pd.to_numeric(prepared[column], errors="coerce")
    if "conso_moyenne_mwh" not in prepared:
        prepared["conso_moyenne_mwh"] = 0.0
    if "conso_totale_mwh" not in prepared:
        prepared["conso_totale_mwh"] = 0.0
    if "nb_sites" not in prepared:
        prepared["nb_sites"] = 0.0
    return prepared


def _prepare_production_frame(frame: pd.DataFrame) -> pd.DataFrame:
    prepared = frame.copy()
    _normalize_text_columns(prepared)
    for column in prepared.columns:
        if column not in TEXT_COLUMNS:
            prepared[column] = pd.to_numeric(prepared[column], errors="coerce")

    site_columns = []
    energy_columns = []
    for filiere in PRODUCTION_FILIERES:
        site_column = _production_site_column(filiere)
        energy_column = _production_energy_column(filiere)
        if site_column not in prepared:
            prepared[site_column] = 0.0
        if energy_column not in prepared:
            prepared[energy_column] = 0.0
        site_columns.append(site_column)
        energy_columns.append(energy_column)

    prepared["_production_site_count"] = prepared[site_columns].fillna(0).sum(axis=1)
    prepared["_production_total_mwh"] = prepared[energy_columns].fillna(0).sum(axis=1)
    valid_mask = (
        prepared.apply(_has_valid_geography, axis=1)
        & prepared["_production_total_mwh"].notna()
    )
    return cast(pd.DataFrame, prepared[valid_mask])


def _normalize_text_columns(frame: pd.DataFrame) -> None:
    for column in frame.columns:
        if column in TEXT_COLUMNS:
            frame[column] = frame[column].astype("string").fillna("").str.strip()


def _has_valid_geography(row: pd.Series) -> bool:
    return any(
        _is_valid_code(_text_value(row.get(column)))
        for column in ("code_iris", "code_commune", "code_epci", "code_departement")
    )


def _build_month_factors(
    frame: pd.DataFrame,
) -> tuple[dict[str, float], dict[str, float]]:
    if frame.empty or "date" not in frame:
        return dict(DEFAULT_MONTH_FACTORS), dict(DEFAULT_MONTH_FACTORS)

    prepared = frame.copy()
    prepared["date"] = pd.to_datetime(prepared["date"], errors="coerce")
    prepared["month"] = prepared["date"].dt.month
    numeric_columns = [
        column for column in prepared.columns if column not in TEXT_COLUMNS
    ]
    for column in numeric_columns:
        if column not in {"date", "month", "date_photo_des_donnees"}:
            prepared[column] = pd.to_numeric(prepared[column], errors="coerce")

    consumption_columns = [
        column for column in prepared.columns if column.startswith("consommation_")
    ]
    production_columns = [
        column
        for column in (
            "injection_rte",
            "injection_eld",
            "production_telerelevee_a_courbe_de_charge",
            "production_profilee_a_index",
        )
        if column in prepared
    ]
    return (
        _factor_by_month(prepared, consumption_columns),
        _factor_by_month(prepared, production_columns),
    )


def _factor_by_month(frame: pd.DataFrame, columns: list[str]) -> dict[str, float]:
    if not columns:
        return dict(DEFAULT_MONTH_FACTORS)

    monthly_frame = cast(pd.DataFrame, frame.groupby("month")[columns].sum())
    grouped = cast(pd.Series, monthly_frame.sum(axis=1))
    average = float(grouped.mean()) if not grouped.empty else 0.0
    if average <= 0:
        return dict(DEFAULT_MONTH_FACTORS)

    factors = dict(DEFAULT_MONTH_FACTORS)
    for month, value in grouped.items():
        try:
            month_number = int(str(month))
            month_value = float(value)
        except (TypeError, ValueError):
            continue
        factor = max(0.35, min(1.85, month_value / average))
        factors[str(month_number)] = round(factor, 4)
    return factors


def _sample_row(frame: pd.DataFrame) -> pd.Series:
    return frame.iloc[secrets.randbelow(len(frame))]


def _build_geo_profile(
    production_row: pd.Series,
    consumption_row: pd.Series,
) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    for column in (
        "code_region",
        "nom_region",
        "code_departement",
        "nom_departement",
        "code_epci",
        "nom_epci",
        "type_epci",
        "code_commune",
        "nom_commune",
        "code_iris",
        "nom_iris",
        "type_iris",
    ):
        value = _text_value(production_row.get(column))
        if not value:
            value = _text_value(consumption_row.get(column))
        values[column] = value or None
    return values


def _build_consumption_profile(
    row: pd.Series,
    level: PopulationLevel,
    annual_consumption_mwh: float,
) -> dict[str, Any]:
    nb_sites = _noisy_int(_safe_float(row.get("nb_sites")), 0.06)
    secretized = _noisy_int(_safe_float(row.get("nombre_de_mailles_secretisees")), 0.04)
    return {
        "source_level": level,
        "annee": _text_value(row.get("annee")),
        "code_categorie_consommation": _text_value(
            row.get("code_categorie_consommation")
        ),
        "code_grand_secteur": _text_value(row.get("code_grand_secteur")),
        "code_secteur_naf2": _text_value(row.get("code_secteur_naf2")) or None,
        "annual_consumption_mwh": annual_consumption_mwh,
        "aggregate_total_mwh": round(
            max(0.0, _bounded_noise(_safe_float(row.get("conso_totale_mwh")), 0.06)),
            3,
        ),
        "reference_site_count": nb_sites,
        "secretized_mesh_count": secretized,
        "thermosensitive_share": _noisy_ratio(row.get("part_thermosensible")),
        "heating_degree_days_reference": round(
            max(0.0, _bounded_noise(_safe_float(row.get("dju_a_tr")), 0.03)),
            3,
        ),
        "electric_heating_rate": _noisy_ratio(row.get("taux_de_chauffage_electrique")),
    }


def _build_production_profile(
    row: pd.Series,
    annual_consumption_mwh: float,
    generation_id: str,
) -> dict[str, Any]:
    filieres: dict[str, dict[str, float | int]] = {}
    total = 0.0
    primary = "autres_filieres"
    primary_energy = -1.0

    for filiere in PRODUCTION_FILIERES:
        sites = _safe_float(row.get(_production_site_column(filiere)))
        energy = _safe_float(row.get(_production_energy_column(filiere)))
        site_count = max(0, int(round(sites or 0)))
        per_site_mwh = 0.0
        if site_count > 0 and energy > 0:
            per_site_mwh = energy / site_count
        noisy_mwh = round(max(0.0, _bounded_noise(per_site_mwh, 0.09)), 3)
        filieres[filiere] = {
            "site_count": _noisy_int(site_count, 0.05),
            "annual_mwh_per_site": noisy_mwh,
        }
        total += noisy_mwh
        if noisy_mwh > primary_energy:
            primary = filiere
            primary_energy = noisy_mwh

    max_plausible = max(annual_consumption_mwh * 2.5, 0.1)
    total = min(total, max_plausible)
    if total > 0:
        total = _stable_adjusted_total(total, generation_id)

    return {
        "primary_filiere": primary,
        "annual_production_mwh": round(max(0.0, total), 3),
        "filieres": filieres,
    }


def _annual_consumption_mwh(row: pd.Series) -> float:
    average = _safe_float(row.get("conso_moyenne_mwh"))
    if average > 0:
        return average

    total = _safe_float(row.get("conso_totale_mwh"))
    sites = _safe_float(row.get("nb_sites"))
    if total > 0 and sites > 0:
        return total / sites
    return 0.0


def _subscribed_power_from_consumption(
    annual_consumption_mwh: float,
    sector: str,
    generation_id: str,
) -> float:
    average_kw = annual_consumption_mwh * 1000 / 8760
    load_factor = _sector_load_factor(sector)
    base_power = average_kw / max(load_factor, 0.05)
    adjusted = _bounded_noise(base_power, 0.11, 0.72, 1.32)

    sector_minimums = {
        "AGRICULTURE": 18.0,
        "INDUSTRIE": 72.0,
        "TERTIAIRE": 42.0,
        "PETIT_PROFESSIONNEL": 12.0,
        "RESIDENTIEL": 3.0,
    }
    minimum = sector_minimums.get(sector.upper(), 6.0)
    entropy = 0.94 + (int(generation_id[:6], 16) % 1200) / 10000
    return max(minimum, min(3000.0, adjusted * entropy))


def _sector_load_factor(sector: str) -> float:
    normalized = sector.upper()
    if normalized == "INDUSTRIE":
        return 0.42
    if normalized == "TERTIAIRE":
        return 0.28
    if normalized == "AGRICULTURE":
        return 0.32
    if normalized == "PETIT_PROFESSIONNEL":
        return 0.22
    if normalized == "RESIDENTIEL":
        return 0.18
    return 0.25


def _segment_for_power(subscribed_power_kva: float) -> str:
    if subscribed_power_kva <= 36:
        return "C5"
    if subscribed_power_kva <= 250:
        return "C4"
    return "C3"


def _production_site_column(filiere: str) -> str:
    return f"nb_sites_{filiere}_enedis"


def _production_energy_column(filiere: str) -> str:
    return f"energie_produite_annuelle_{filiere}_enedis_mwh"


def _bounded_noise(
    value: float | int | None,
    sigma: float,
    lower_factor: float = 0.0,
    upper_factor: float = 2.5,
) -> float:
    base = _safe_float(value)
    if base <= 0:
        return 0.0

    factor = 1 + _random_gaussian(0.0, sigma)
    lower = max(0.0, base * lower_factor)
    upper = max(lower, base * upper_factor)
    return max(lower, min(upper, base * factor))


def _stable_adjusted_total(value: float, generation_id: str) -> float:
    if value <= 0:
        return 0.0
    adjustment = 0.965 + (int(generation_id[-6:], 16) % 700) / 10000
    return max(0.0, value * adjustment)


def _noisy_int(value: float | int | None, sigma: float) -> int:
    base = _safe_float(value)
    if base <= 0:
        return 0
    noisy = _bounded_noise(base, sigma, 0.5, 1.5)
    return max(1, int(round(noisy)))


def _noisy_ratio(value: Any) -> float | None:
    base = _safe_float(value)
    if base <= 0:
        return None
    return round(max(0.0, min(1.0, _bounded_noise(base, 0.04, 0.75, 1.25))), 4)


def _random_unit_interval() -> float:
    return (secrets.randbits(53) + 1) / float(2**53 + 1)


def _random_gaussian(mean: float, stddev: float) -> float:
    first = max(_random_unit_interval(), 1e-9)
    second = _random_unit_interval()
    z_score = math.sqrt(-2 * math.log(first)) * math.cos(math.tau * second)
    return mean + stddev * z_score


def _fingerprint(profile: dict[str, Any]) -> str:
    raw = json.dumps(profile, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _safe_float(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(result):
        return 0.0
    return result


def _text_value(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _is_valid_code(value: str) -> bool:
    normalized = _normalize_label(value)
    return normalized not in INVALID_CODES and bool(normalized)


def _normalize_label(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_value.lower()).strip("_")
