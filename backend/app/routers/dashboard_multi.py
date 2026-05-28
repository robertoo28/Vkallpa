import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth.dependencies import (
    get_current_user,
    get_data_repository,
    get_scoped_data_repository,
    require_module_access,
)
from ..auth.service import CurrentUserContext
from ..services.dashboard_filters import build_dashboard_filters
from ..services.dashboard_multi import build_dashboard_multi_summary
from ..services.dashboard_scope import resolve_dashboard_repository
from ..services.data_repository import AzureDataError, DataRepository

router = APIRouter()


@router.get("/dashboard-multi/summary")
def dashboard_multi_summary(
    tenant_id: str | None = Query(None, description="Tenant ID for Vkallpa admins"),
    site_id: str | None = Query(None, description="Building/site identifier"),
    energy_type: str | None = Query(None, description="electricity or gas"),
    date_from: str | None = Query(None, description="YYYY-MM-DD"),
    date_to: str | None = Query(None, description="YYYY-MM-DD"),
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    current_user: CurrentUserContext = Depends(get_current_user),
    default_repo: DataRepository = Depends(get_data_repository),
    scoped_repo=Depends(get_scoped_data_repository),
    _=Depends(require_module_access("parc-immobilier")),
) -> dict:
    try:
        repo = resolve_dashboard_repository(
            current_user,
            tenant_id,
            default_repo,
            scoped_repo,
        )
        return build_dashboard_multi_summary(
            repo,
            build_dashboard_filters(
                site_id=site_id,
                energy_type=energy_type,
                date_from=date_from,
                date_to=date_to,
                start_date=start_date,
                end_date=end_date,
            ),
        )
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Azure error"
        )
