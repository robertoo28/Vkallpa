from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth.dependencies import (
    get_current_user,
    get_scoped_data_repository,
    require_module_access,
)
from ..auth.service import CurrentUserContext
from ..services.analytics import (
    EnergyRepository,
    build_energy_heatmap,
    build_energy_kpis,
    build_energy_trends,
)
from ..services.data_repository import AzureDataError

router = APIRouter()


@router.get("/analytics/kpis")
def energy_kpis(
    tenant_id: str | None = Query(None, description="Tenant ID for Vkallpa admins"),
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository = Depends(get_scoped_data_repository),
    _: CurrentUserContext = Depends(require_module_access("parc-immobilier")),
) -> dict[str, Any]:
    """Return tenant-scoped dashboard KPIs for the selected analysis period."""
    try:
        return build_energy_kpis(
            current_user,
            repo,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
        )
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Azure error",
        )


@router.get("/analytics/trends")
def energy_trends(
    tenant_id: str | None = Query(None, description="Tenant ID for Vkallpa admins"),
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository = Depends(get_scoped_data_repository),
    _: CurrentUserContext = Depends(require_module_access("parc-immobilier")),
) -> dict[str, Any]:
    """Return tenant-scoped 24h and weekly energy trend series."""
    try:
        return build_energy_trends(
            current_user,
            repo,
            tenant_id=tenant_id,
        )
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Azure error",
        )


@router.get("/analytics/heatmap")
def energy_heatmap(
    tenant_id: str | None = Query(None, description="Tenant ID for Vkallpa admins"),
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository = Depends(get_scoped_data_repository),
    _: CurrentUserContext = Depends(require_module_access("parc-immobilier")),
) -> dict[str, Any]:
    """Return tenant-scoped site markers for the energy location heatmap."""
    try:
        return build_energy_heatmap(
            current_user,
            repo,
            start_date=start_date,
            end_date=end_date,
            tenant_id=tenant_id,
        )
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Azure error",
        )
