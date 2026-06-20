from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..auth.dependencies import get_current_user
from ..auth.service import CurrentUserContext
from ..services.alerts import (
    list_notifications,
    mark_notification_read,
    summarize_notifications,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationItem(BaseModel):
    """Visible in-app notification returned to the current user."""

    id: str
    tenant_id: str
    alert_rule_id: str | None = None
    alert_rule_name: str | None = None
    condition_type: str | None = None
    recipient: str | None = None
    title: str | None = None
    body: str | None = None
    event_key: str | None = None
    event_timestamp: str | None = None
    event_value: float | None = None
    event_severity: str | None = None
    site_id: str | None = None
    site_label: str | None = None
    read_at: str | None = None
    created_at: str | None = None


class NotificationSummary(BaseModel):
    """Notification counters for the current user."""

    unread_count: int
    total_count: int


class NotificationListResponse(BaseModel):
    """Paginated notification list plus counters."""

    items: list[NotificationItem]
    summary: NotificationSummary


@router.get("", response_model=NotificationListResponse)
def get_notifications(
    tenant_id: str | None = None,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: CurrentUserContext = Depends(get_current_user),
) -> NotificationListResponse:
    """Return visible in-app notifications for the current user."""
    return NotificationListResponse.model_validate(
        list_notifications(
            current_user,
            tenant_id,
            unread_only=unread_only,
            limit=limit,
        )
    )


@router.get("/summary", response_model=NotificationSummary)
def get_notification_summary(
    tenant_id: str | None = None,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> NotificationSummary:
    """Return unread and total notification counters for the current user."""
    return NotificationSummary.model_validate(
        summarize_notifications(current_user, tenant_id)
    )


@router.patch("/{notification_id}/read", response_model=NotificationItem)
def patch_notification_read(
    notification_id: str,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> NotificationItem:
    """Mark a notification as read for the current user."""
    return NotificationItem.model_validate(
        mark_notification_read(current_user, notification_id)
    )
