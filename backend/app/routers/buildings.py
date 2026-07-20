import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth.dependencies import (
    get_current_user,
    get_data_repository,
    get_scoped_data_repository,
)
from ..auth.service import CurrentUserContext
from ..core.mongo import get_enedis_usage_points_collection
from ..services.dashboard_scope import resolve_dashboard_repository
from ..services.data_repository import (
    AzureDataError,
    DataRepository,
    ScopedDataRepository,
)
from ..services.enedis_mock import EnedisMongoRepository
from ..services.file_storage import get_local_storage_root

router = APIRouter()


@router.get("/buildings")
def list_buildings(
    tenant_id: str | None = Query(None, description="Tenant ID for Vkallpa admins"),
    current_user: CurrentUserContext = Depends(get_current_user),
    default_repo: DataRepository = Depends(get_data_repository),
    scoped_repo: DataRepository | ScopedDataRepository | EnedisMongoRepository = (
        Depends(get_scoped_data_repository)
    ),
) -> dict:
    repo = resolve_dashboard_repository(
        current_user,
        tenant_id,
        default_repo,
        scoped_repo,
    )
    try:
        blobs = repo.list_blobs()
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Azure error"
        )

    if get_local_storage_root() is not None and repo is default_repo:
        return {"items": _list_local_building_items()}

    items = []
    is_enedis_repo = bool(getattr(repo, "is_enedis_repo", False))
    for name in blobs:
        if not is_enedis_repo and not name.lower().endswith((".xlsx", ".xls")):
            continue
        label = name.rsplit(".", 1)[0]
        label_getter = getattr(repo, "get_building_label", None)
        if is_enedis_repo and callable(label_getter):
            label = str(label_getter(name))
        items.append({"id": name, "label": label})

    return {"items": items}


def _list_local_building_items() -> list[dict[str, str]]:
    usage_points = get_enedis_usage_points_collection()
    labels: dict[str, str] = {}
    for point in usage_points.find({}, {"building_id": 1, "label": 1}):
        building_id = str(point.get("building_id") or "").strip()
        if not building_id:
            continue
        labels[building_id] = str(point.get("label") or building_id)
    return [
        {"id": building_id, "label": labels[building_id]}
        for building_id in sorted(labels)
    ]


@router.get("/buildings/{blob_id:path}/range")
def get_range(
    blob_id: str,
    repo: DataRepository | ScopedDataRepository | EnedisMongoRepository = Depends(
        get_scoped_data_repository
    ),
) -> dict:
    try:
        min_date, max_date = repo.get_date_range(blob_id)
    except AzureDataError:
        logging.exception("Azure error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Azure error"
        )

    return {"min_date": min_date, "max_date": max_date}
