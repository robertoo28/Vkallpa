from __future__ import annotations

import hashlib
import re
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
    EnedisUsagePointRequest,
    SyncFrequency,
)
from .enedis_mock import (
    ENEDIS_SOURCE_TYPE,
    calculate_next_sync,
    sync_enedis_mock_for_tenant,
    upsert_usage_points,
)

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
SEGMENTS = ("C5", "C4", "C3")
SUBSCRIBED_POWER_KVA = (18, 24, 30, 36, 42, 60, 72, 90)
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


def _seed_int(*parts: str) -> int:
    raw = "|".join(parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "tenant"


def _build_prm(tenant_id: str, index: int, seen: set[str]) -> str:
    seed = _seed_int(tenant_id, str(index), "prm")
    number = 10_000_000_000_000 + seed % 90_000_000_000_000
    prm = f"{number:014d}"
    while prm in seen:
        number += 1
        prm = f"{number % 100_000_000_000_000:014d}"
    seen.add(prm)
    return prm


def build_mock_usage_points(
    tenant_id: str,
    company_name: str,
    building_count: int,
    authorization_status: AuthorizationStatus,
) -> list[EnedisUsagePointRequest]:
    """Build varied Enedis mock usage points for a new tenant."""
    tenant_slug = _slugify(tenant_id)
    company_label = company_name.strip() or tenant_id
    offset = _seed_int(tenant_id, company_name, "offset")
    seen_prms: set[str] = set()
    usage_points: list[EnedisUsagePointRequest] = []

    for index in range(building_count):
        variant_slug, variant_label = BUILDING_VARIANTS[
            (offset + index) % len(BUILDING_VARIANTS)
        ]
        city = CITY_NAMES[(offset + index * 3) % len(CITY_NAMES)]
        street = STREET_NAMES[(offset + index * 5) % len(STREET_NAMES)]
        power = SUBSCRIBED_POWER_KVA[(offset + index * 2) % len(SUBSCRIBED_POWER_KVA)]
        building_suffix = index + 1
        building_id = f"{tenant_slug}-{variant_slug}-{building_suffix}"
        label = f"{company_label} {variant_label} {building_suffix}"
        usage_points.append(
            EnedisUsagePointRequest(
                prm=_build_prm(tenant_id, index, seen_prms),
                building_id=building_id,
                label=label,
                authorization_status=authorization_status,
                meter_type="Linky",
                segment=SEGMENTS[(offset + index) % len(SEGMENTS)],
                subscribed_power_kva=float(power),
                address=f"{12 + (offset + index * 7) % 87} {street}, {city}",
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
