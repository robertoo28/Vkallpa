from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..auth.dependencies import require_roles
from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_COMPANY_ADMIN, ROLE_VKALLPA_ADMIN
from ..services.ml_training import (
    AzureModelStorage,
    ModelStorage,
    train_isolation_forest_model,
)

router = APIRouter()


class TrainModelResponse(BaseModel):
    """Response returned after training a tenant anomaly model."""

    tenant_id: str
    model_type: str
    model_version: int
    model_blob_path: str
    records_trained: int
    building_count: int
    site_count: int
    feature_columns: list[str]
    start_timestamp: str
    end_timestamp: str
    trained_at: str


def get_model_storage() -> ModelStorage:
    """Return the storage adapter used for serialized ML models."""
    return AzureModelStorage()


@router.post("/ml/train/{tenant_id}", response_model=TrainModelResponse)
def train_tenant_model(
    tenant_id: str,
    current_user: CurrentUserContext = Depends(
        require_roles(ROLE_VKALLPA_ADMIN, ROLE_COMPANY_ADMIN)
    ),
    storage: ModelStorage = Depends(get_model_storage),
) -> TrainModelResponse:
    """Train an Isolation Forest model for a tenant."""
    return TrainModelResponse.model_validate(
        train_isolation_forest_model(current_user, tenant_id, storage)
    )
