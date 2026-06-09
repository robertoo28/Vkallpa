from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..auth.dependencies import get_current_user, require_module_access
from ..auth.service import CurrentUserContext
from ..services.anomalies import list_anomalies, update_anomaly_status

router = APIRouter(
    prefix="/anomalies",
    tags=["anomalies"],
    dependencies=[Depends(require_module_access("anomalies"))],
)

AnomalySeverity = Literal["low", "medium", "high"]
AnomalyStatus = Literal["pending", "in_review", "resolved"]


class AnomalyCommentItem(BaseModel):
    """Comment left while changing an anomaly status."""

    body: str
    status: str
    actor_user_id: str | None = None
    created_at: str | None = None


class AnomalyItem(BaseModel):
    """Detected anomaly shown in the anomaly panel."""

    id: str
    tenant_id: str
    energy_data_id: str | None = None
    ingestion_run_id: str | None = None
    timestamp: str | None = None
    detected_at: str | None = None
    site_id: str | None = None
    site_label: str | None = None
    building_id: str | None = None
    building_label: str | None = None
    severity: AnomalySeverity
    status: AnomalyStatus
    score: float
    energy_kwh: float | None = None
    power_kw: float | None = None
    model_type: str | None = None
    model_version: int | None = None
    resolution_comment: str | None = None
    resolved_at: str | None = None
    comments: list[AnomalyCommentItem] = Field(default_factory=list)


class AnomalySummary(BaseModel):
    """Aggregated anomaly counters for the current tenant."""

    total: int
    by_status: dict[str, int]
    by_severity: dict[str, int]


class AnomalyListResponse(BaseModel):
    """List of detected anomalies for a tenant."""

    tenant_id: str
    items: list[AnomalyItem]
    summary: AnomalySummary


class UpdateAnomalyStatusRequest(BaseModel):
    """Payload used to change an anomaly workflow status."""

    model_config = ConfigDict(extra="forbid")

    status: AnomalyStatus
    resolution_comment: str | None = None

    @field_validator("resolution_comment", mode="before")
    @classmethod
    def strip_comment(cls, value: object) -> object:
        """Trim optional resolution comments."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


@router.get("", response_model=AnomalyListResponse)
def get_anomalies(
    tenant_id: str | None = None,
    severity: AnomalySeverity | None = None,
    status_filter: AnomalyStatus | None = Query(default=None, alias="status"),
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=100, ge=1, le=250),
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AnomalyListResponse:
    """Return tenant-scoped anomalies with optional filters."""
    return AnomalyListResponse.model_validate(
        list_anomalies(
            current_user,
            tenant_id,
            severity=severity,
            anomaly_status=status_filter,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
    )


@router.patch("/{anomaly_id}/status", response_model=AnomalyItem)
def patch_anomaly_status(
    anomaly_id: str,
    payload: UpdateAnomalyStatusRequest,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AnomalyItem:
    """Update a detected anomaly status and optional comment."""
    return AnomalyItem.model_validate(
        update_anomaly_status(
            current_user,
            anomaly_id,
            payload.status,
            payload.resolution_comment,
        )
    )
