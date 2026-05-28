from __future__ import annotations

from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import get_companies_collection
from .data_repository import DataRepository, ScopedDataRepository
from .enedis_mock import EnedisMongoRepository, tenant_uses_enedis

DashboardRepository = DataRepository | ScopedDataRepository | EnedisMongoRepository


def resolve_dashboard_repository(
    current_user: CurrentUserContext,
    tenant_id: str | None,
    default_repo: DataRepository,
    scoped_repo: DashboardRepository,
) -> DashboardRepository:
    """Return the repository matching the current dashboard tenant scope."""
    if current_user.role == ROLE_VKALLPA_ADMIN:
        if tenant_id is None:
            return default_repo

        company = get_companies_collection().find_one({"tenant_id": tenant_id})
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        if tenant_uses_enedis(tenant_id):
            allowed_buildings = list(company.get("allowed_building_ids", []))
            return EnedisMongoRepository(tenant_id, allowed_buildings or None)
        return default_repo

    if tenant_id is not None and tenant_id != current_user.company_tenant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return scoped_repo
