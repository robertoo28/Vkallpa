from __future__ import annotations

import math
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from ..core.mongo import (
    get_data_sources_collection,
    get_enedis_authorizations_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
)
from ..data_sources.schemas import (
    AuthorizationStatus,
    EnedisSegment,
    EnedisUsagePointRequest,
    SyncFrequency,
)
from .enedis_mock import (
    ENEDIS_SOURCE_TYPE,
    calculate_next_sync,
    sync_enedis_mock_for_tenant,
    upsert_usage_points,
)
from .enedis_reference_population import (
    EnedisReferencePopulation,
    load_reference_population,
)
from .enedis_reference_profiles import select_reference_curve

ENEDIS_DEFAULT_FIELD_MAPPING = {
    "timestamp": "Date",
    "energy_kwh": "Energie_periode_kWh",
    "power_kw": "Puissance_moyenne_kW",
    "site": "Batiment",
    "energy_type": None,
    "location": None,
}
BUILDING_VARIANTS = (
    ("siege", "Siege"),
    ("campus", "Campus"),
    ("atelier", "Atelier"),
    ("entrepot", "Entrepot"),
    ("laboratoire", "Laboratoire"),
    ("centre-logistique", "Centre logistique"),
    ("showroom", "Showroom"),
    ("agence", "Agence"),
)
PREFERRED_ARCHETYPE_POWER_KVA = {
    "campus": 36.0,
    "industrial": 180.0,
    "laboratory": 120.0,
    "office": 72.0,
}
VARIANT_ARCHETYPES = {
    "agence": "office",
    "atelier": "industrial",
    "campus": "campus",
    "centre-logistique": "industrial",
    "entrepot": "industrial",
    "laboratoire": "laboratory",
    "showroom": "office",
    "siege": "office",
}
STREET_NAMES = (
    "Rue de l Energie",
    "Avenue des Reseaux",
    "Boulevard Ampere",
    "Rue du Compteur",
    "Avenue Volta",
    "Rue des Usages",
)
CITY_NAMES = (
    "Lyon",
    "Nantes",
    "Toulouse",
    "Bordeaux",
    "Lille",
    "Grenoble",
    "Rennes",
    "Marseille",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "tenant"


def _random_unit_interval() -> float:
    return (secrets.randbits(53) + 1) / float(2**53 + 1)


def _random_gaussian(mean: float, stddev: float) -> float:
    first = max(_random_unit_interval(), 1e-9)
    second = _random_unit_interval()
    z_score = math.sqrt(-2 * math.log(first)) * math.cos(math.tau * second)
    return mean + stddev * z_score


def _bounded_gaussian(mean: float, stddev: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, _random_gaussian(mean, stddev)))


def _segment_for_power(subscribed_power_kva: float) -> EnedisSegment:
    if subscribed_power_kva <= 36:
        return "C5"
    if subscribed_power_kva <= 250:
        return "C4"
    return "C3"


def _build_prm(seen: set[str]) -> str:
    number = 10_000_000_000_000 + secrets.randbelow(90_000_000_000_000)
    prm = f"{number:014d}"
    while prm in seen:
        number = 10_000_000_000_000 + secrets.randbelow(90_000_000_000_000)
        prm = f"{number % 100_000_000_000_000:014d}"
    seen.add(prm)
    return prm


def _reference_power_for_variant(
    variant_slug: str,
    tenant_id: str,
    index: int,
) -> tuple[float, EnedisSegment]:
    archetype = VARIANT_ARCHETYPES.get(variant_slug, "campus")
    preferred_power = PREFERRED_ARCHETYPE_POWER_KVA[archetype]
    random_token = secrets.token_hex(8)
    curve = select_reference_curve(
        archetype,
        preferred_power,
        tenant_id,
        str(index),
        random_token,
    )
    base_power = preferred_power if curve is None else curve.subscribed_power_kva
    noisy_power = base_power * _bounded_gaussian(1.0, 0.12, 0.72, 1.32)
    rounded_power = round(max(6.0, noisy_power), 1)
    return rounded_power, _segment_for_power(rounded_power)


def _profile_text(reference_profile: dict[str, Any], section: str, key: str) -> str:
    value = reference_profile.get(section, {})
    if not isinstance(value, dict):
        return ""
    raw = value.get(key)
    return str(raw).strip() if raw is not None else ""


def _variant_for_reference_profile(
    reference_profile: dict[str, Any] | None,
    fallback: tuple[str, str],
) -> tuple[str, str]:
    if reference_profile is None:
        return fallback

    sector = _profile_text(reference_profile, "consumption", "code_grand_secteur")
    primary_filiere = _profile_text(reference_profile, "production", "primary_filiere")
    if sector == "INDUSTRIE":
        return "atelier", "Atelier"
    if sector == "TERTIAIRE":
        return "siege", "Siege"
    if sector == "PETIT_PROFESSIONNEL":
        return "agence", "Agence"
    if sector == "AGRICULTURE":
        return "centre-logistique", "Centre logistique"
    if primary_filiere == "photovoltaique":
        return "campus", "Campus"
    return fallback


def _city_for_reference_profile(reference_profile: dict[str, Any] | None) -> str:
    if reference_profile is None:
        return CITY_NAMES[secrets.randbelow(len(CITY_NAMES))]
    city = _profile_text(reference_profile, "geo", "nom_commune")
    if city:
        return city
    city = _profile_text(reference_profile, "geo", "nom_epci")
    return city or CITY_NAMES[secrets.randbelow(len(CITY_NAMES))]


def _power_for_reference_profile(
    reference_profile: dict[str, Any] | None,
    variant_slug: str,
    tenant_id: str,
    index: int,
) -> tuple[float, EnedisSegment]:
    if reference_profile is None:
        return _reference_power_for_variant(variant_slug, tenant_id, index)

    contract = reference_profile.get("contract", {})
    if not isinstance(contract, dict):
        return _reference_power_for_variant(variant_slug, tenant_id, index)

    raw_power = contract.get("subscribed_power_kva")
    if raw_power is None:
        return _reference_power_for_variant(variant_slug, tenant_id, index)
    try:
        power = float(raw_power)
    except (TypeError, ValueError):
        return _reference_power_for_variant(variant_slug, tenant_id, index)
    if not math.isfinite(power) or power <= 0:
        return _reference_power_for_variant(variant_slug, tenant_id, index)
    return round(max(6.0, power), 1), _segment_for_power(power)


def _sample_reference_profile(
    population: EnedisReferencePopulation,
    tenant_id: str,
    company_name: str,
    index: int,
    used_fingerprints: set[str],
) -> dict[str, Any] | None:
    for _ in range(8):
        profile = population.sample_usage_point_profile(tenant_id, company_name, index)
        if profile is None:
            return None
        fingerprint = str(profile.get("generation_fingerprint") or "")
        if fingerprint and fingerprint not in used_fingerprints:
            used_fingerprints.add(fingerprint)
            return profile
    return None


def build_mock_usage_points(
    tenant_id: str,
    company_name: str,
    building_count: int,
    authorization_status: AuthorizationStatus,
) -> list[EnedisUsagePointRequest]:
    """Build varied Enedis mock usage points for a new tenant."""
    tenant_slug = _slugify(tenant_id)
    company_label = company_name.strip() or tenant_id
    offset = secrets.randbelow(len(BUILDING_VARIANTS))
    seen_prms: set[str] = set()
    used_fingerprints: set[str] = set()
    population = load_reference_population()
    usage_points: list[EnedisUsagePointRequest] = []

    for index in range(building_count):
        fallback_variant = BUILDING_VARIANTS[(offset + index) % len(BUILDING_VARIANTS)]
        reference_profile = _sample_reference_profile(
            population,
            tenant_id,
            company_name,
            index,
            used_fingerprints,
        )
        variant_slug, variant_label = _variant_for_reference_profile(
            reference_profile,
            fallback_variant,
        )
        city = _city_for_reference_profile(reference_profile)
        street = STREET_NAMES[secrets.randbelow(len(STREET_NAMES))]
        power, segment = _power_for_reference_profile(
            reference_profile,
            variant_slug,
            tenant_id,
            index,
        )
        building_suffix = index + 1
        building_id = f"{tenant_slug}-{variant_slug}-{building_suffix}"
        label = f"{company_label} {variant_label} {building_suffix}"
        usage_points.append(
            EnedisUsagePointRequest(
                prm=_build_prm(seen_prms),
                building_id=building_id,
                label=label,
                authorization_status=authorization_status,
                meter_type="Linky",
                segment=segment,
                subscribed_power_kva=power,
                address=f"{12 + secrets.randbelow(87)} {street}, {city}",
                reference_profile=reference_profile,
            )
        )

    return usage_points


def delete_enedis_onboarding_source(tenant_id: str) -> None:
    """Remove Enedis mock documents created during tenant onboarding."""
    get_data_sources_collection().delete_many(
        {"tenant_id": tenant_id, "source_type": ENEDIS_SOURCE_TYPE}
    )
    get_enedis_usage_points_collection().delete_many({"tenant_id": tenant_id})
    get_enedis_authorizations_collection().delete_many({"tenant_id": tenant_id})
    get_energy_data_collection().delete_many(
        {"tenant_id": tenant_id, "source": ENEDIS_SOURCE_TYPE}
    )
    get_ingestion_runs_collection().delete_many(
        {"tenant_id": tenant_id, "source_type": ENEDIS_SOURCE_TYPE}
    )


def create_enedis_onboarding_source(
    tenant_id: str,
    company_name: str,
    *,
    building_count: int,
    initial_sync_days: int,
    sync_frequency: SyncFrequency,
    authorization_status: AuthorizationStatus,
) -> dict[str, Any]:
    """Create a seeded Enedis mock source and optional initial consumption."""
    now = _utcnow()
    usage_points = build_mock_usage_points(
        tenant_id,
        company_name,
        building_count,
        authorization_status,
    )
    get_data_sources_collection().update_one(
        {"tenant_id": tenant_id},
        {
            "$set": {
                "tenant_id": tenant_id,
                "source_type": ENEDIS_SOURCE_TYPE,
                "name": "Enedis mock SGE",
                "container_name": None,
                "blob_prefix": None,
                "default_sheet_name": None,
                "field_mapping": ENEDIS_DEFAULT_FIELD_MAPPING,
                "sync_frequency": sync_frequency,
                "connection_status": "connected",
                "next_sync_at": calculate_next_sync(sync_frequency, now),
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    saved_points = upsert_usage_points(tenant_id, usage_points)
    sync_result: dict[str, Any] | None = None

    if initial_sync_days > 0 and authorization_status == "active":
        end_date = now.date() - timedelta(days=1)
        start_date = end_date - timedelta(days=initial_sync_days - 1)
        sync_result = sync_enedis_mock_for_tenant(
            tenant_id,
            start_date.isoformat(),
            end_date.isoformat(),
        )

    return {
        "source_type": ENEDIS_SOURCE_TYPE,
        "usage_point_count": len(saved_points),
        "building_ids": [point["building_id"] for point in saved_points],
        "initial_sync_days": initial_sync_days,
        "initial_records_loaded": int((sync_result or {}).get("records_loaded", 0)),
    }
