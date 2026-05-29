from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from backend.app.services import enedis_onboarding
from backend.app.services.enedis_onboarding import build_mock_usage_points
from backend.app.services.enedis_reference_population import (
    BILAN_FILE,
    CONSUMPTION_DEPARTMENT_FILE,
    CONSUMPTION_EPCI_FILE,
    CONSUMPTION_REGION_FILE,
    PRODUCTION_COMMUNE_FILE,
    PRODUCTION_EPCI_FILE,
    PRODUCTION_IRIS_FILE,
    load_reference_population,
)


class FakeReferencePopulation:
    """Population stub returning unique reference profiles."""

    def sample_usage_point_profile(
        self,
        tenant_id: str,
        company_name: str,
        index: int,
    ) -> dict[str, Any]:
        return {
            "generation_id": f"profile-{index}",
            "generation_fingerprint": f"fingerprint-{index}",
            "geo": {"nom_commune": "Lyon"},
            "consumption": {"code_grand_secteur": "TERTIAIRE"},
            "production": {
                "primary_filiere": "photovoltaique",
                "annual_production_mwh": 42.0 + index,
            },
            "contract": {"subscribed_power_kva": 84.0, "segment": "C4"},
            "balance": {
                "consumption_month_factors": {"1": 1.0},
                "production_month_factors": {"1": 1.0},
            },
        }


def write_reference_sources(source_dir: Path) -> None:
    """Write minimal Enedis-like source workbooks for population tests."""
    consumption_base = {
        "annee": "2016",
        "code_categorie_consommation": "ENT",
        "code_grand_secteur": "INDUSTRIE",
        "code_secteur_naf2": "10",
        "nb_sites": 12,
        "conso_totale_mwh": 2400.0,
        "conso_moyenne_mwh": 200.0,
        "nombre_de_mailles_secretisees": 0,
        "part_thermosensible": 0.2,
        "conso_totale_usages_thermosensibles_mwh": 480.0,
        "conso_totale_usages_non_thermosensibles_mwh": 1920.0,
        "thermosensibilite_totale_kwh_dju": 11.5,
        "dju_a_tr": 2210.0,
        "dju_a_tn": 160.0,
        "nombre_d_habitants": 50000,
        "taux_de_chauffage_electrique": 0.31,
    }
    region = {
        **consumption_base,
        "code_region": "84",
        "nom_region": "Auvergne-Rhone-Alpes",
    }
    department = {
        **region,
        "code_departement": "69",
        "nom_departement": "Rhone",
    }
    epci = {
        **department,
        "code_epci": "200000001",
        "nom_epci": "Metropole Test",
        "type_epci": "METRO",
    }
    production_base = {
        "annee": "2016",
        "nom_epci": "Metropole Test",
        "code_epci": "200000001",
        "type_epci": "METRO",
        "nom_departement": "Rhone",
        "code_departement": "69",
        "nom_region": "Auvergne-Rhone-Alpes",
        "code_region": "84",
        "domaine_de_tension": "BT > 36 kVA",
        "nb_sites_photovoltaique_enedis": 5,
        "energie_produite_annuelle_photovoltaique_enedis_mwh": 250.0,
        "nb_sites_eolien_enedis": 0,
        "energie_produite_annuelle_eolien_enedis_mwh": 0,
        "nb_sites_hydraulique_enedis": 0,
        "energie_produite_annuelle_hydraulique_enedis_mwh": 0,
        "nb_sites_bio_energie_enedis": 0,
        "energie_produite_annuelle_bio_energie_enedis_mwh": 0,
        "nb_sites_cogeneration_enedis": 0,
        "energie_produite_annuelle_cogeneration_enedis_mwh": 0,
        "nb_sites_autres_filieres_enedis": 0,
        "energie_produite_annuelle_autres_filieres_enedis_mwh": 0,
    }
    commune = {
        **production_base,
        "nom_commune": "Lyon",
        "code_commune": "69123",
    }
    iris = {
        **commune,
        "nom_iris": "Lyon Centre",
        "code_iris": "691230101",
        "type_iris": "H",
    }
    bilan_rows = [
        {
            "date": datetime(2023, month, 1),
            "injection_rte": 1000 + month,
            "injection_eld": 50,
            "production_telerelevee_a_courbe_de_charge": 300,
            "production_profilee_a_index": 25,
            "refoulement": 100,
            "soutirage_eld": 10,
            "pertes_bouclantes_normalisees": 5,
            "date_photo_des_donnees": "2026-05-09T06:07:02+00:00",
            "consommation_hta_segments_c1_c2_c3": 800 + month,
            "consommation_bt_36_segment_c4": 600,
            "consommation_bt_36_segment_c5": 400,
            "consommation_bt_36_segment_c5_profil_professionnel": 250,
            "consommation_bt_36_segment_c5_profil_residentiel": 150,
        }
        for month in range(1, 13)
    ]

    pd.DataFrame([department]).to_excel(
        source_dir / CONSUMPTION_DEPARTMENT_FILE,
        index=False,
    )
    pd.DataFrame([region]).to_excel(source_dir / CONSUMPTION_REGION_FILE, index=False)
    pd.DataFrame([epci]).to_excel(source_dir / CONSUMPTION_EPCI_FILE, index=False)
    pd.DataFrame(bilan_rows).to_excel(source_dir / BILAN_FILE, index=False)
    pd.DataFrame([iris]).to_excel(source_dir / PRODUCTION_IRIS_FILE, index=False)
    pd.DataFrame([commune]).to_excel(
        source_dir / PRODUCTION_COMMUNE_FILE,
        index=False,
    )
    pd.DataFrame([production_base]).to_excel(
        source_dir / PRODUCTION_EPCI_FILE,
        index=False,
    )


def test_reference_population_loads_schema_and_samples_coherent_profiles(
    tmp_path: Path,
) -> None:
    write_reference_sources(tmp_path)

    population = load_reference_population(tmp_path)
    first = population.sample_usage_point_profile("tenant-a", "Tenant A", 0)
    second = population.sample_usage_point_profile("tenant-a", "Tenant A", 1)

    assert population.is_available
    assert len(population.schema_manifest()) == 7
    assert first is not None
    assert second is not None
    assert first["generation_fingerprint"] != second["generation_fingerprint"]
    assert first["geo"]["code_region"] == "84"
    assert first["geo"]["code_departement"] == "69"
    assert first["geo"]["code_epci"] == "200000001"
    assert first["geo"]["code_commune"] == "69123"
    assert first["consumption"]["source_level"] == "epci"
    assert first["consumption"]["annual_consumption_mwh"] > 0
    assert first["production"]["annual_production_mwh"] > 0
    assert first["production"]["primary_filiere"] == "photovoltaique"
    assert first["contract"]["segment"] in {"C3", "C4", "C5"}


def test_reference_population_is_unavailable_when_sources_are_missing(
    tmp_path: Path,
) -> None:
    population = load_reference_population(tmp_path)

    assert not population.is_available
    assert population.sample_usage_point_profile("tenant-a", "Tenant A", 0) is None


def test_onboarding_attaches_excel_population_profile(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        enedis_onboarding,
        "load_reference_population",
        lambda: FakeReferencePopulation(),
    )

    points = build_mock_usage_points("tenant-a", "Tenant A", 2, "active")
    profiles = [point.reference_profile for point in points]

    assert len(points) == 2
    assert all(profile is not None for profile in profiles)
    assert {
        str(profile["generation_fingerprint"])
        for profile in profiles
        if profile is not None
    } == {
        "fingerprint-0",
        "fingerprint-1",
    }
    assert all(point.segment == "C4" for point in points)
    assert all(
        point.address is not None and "Lyon" in point.address for point in points
    )
