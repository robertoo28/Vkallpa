from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..auth.dependencies import get_current_user, require_module_access
from ..auth.service import CurrentUserContext
from ..services.alerts import (
    AlertChannel,
    AlertConditionType,
    AlertSeverity,
    create_alert_rule,
    evaluate_alert_event,
    list_alert_rules,
    update_alert_rule,
)

router = APIRouter(
    prefix="/alerts",
    tags=["alerts"],
    dependencies=[Depends(require_module_access("alerts"))],
)


class AlertRuleItem(BaseModel):
    """Tenant alert rule returned to the frontend."""

    id: str
    tenant_id: str
    name: str
    condition_type: AlertConditionType
    threshold: float | None = None
    severity: AlertSeverity | None = None
    channels: list[AlertChannel]
    recipients: list[str]
    active: bool
    trigger_count: int = 0
    last_triggered_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class AlertRuleListResponse(BaseModel):
    """Alert rules configured for a tenant."""

    tenant_id: str
    items: list[AlertRuleItem]


class AlertRuleRequest(BaseModel):
    """Payload used to create an alert rule."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    name: str
    condition_type: AlertConditionType
    threshold: float | None = Field(default=None, gt=0)
    severity: AlertSeverity | None = None
    channels: list[AlertChannel] = Field(default_factory=lambda: ["in_app"])
    recipients: list[str] = Field(default_factory=list)
    active: bool = True

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        """Trim the alert rule name."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Alert rule name is required")
        return stripped

    @field_validator("recipients")
    @classmethod
    def strip_recipients(cls, value: list[str]) -> list[str]:
        """Normalize recipient emails before service validation."""
        return [item.strip().lower() for item in value if item.strip()]

    @model_validator(mode="after")
    def validate_condition_fields(self) -> "AlertRuleRequest":
        """Ensure the selected condition has its required field."""
        if self.condition_type in {"consumption_threshold", "cost_threshold"}:
            if self.threshold is None:
                raise ValueError("Threshold is required")
            self.severity = None
        if self.condition_type == "anomaly_severity":
            self.threshold = None
            self.severity = self.severity or "high"
        return self


class AlertRuleUpdateRequest(BaseModel):
    """Payload used to update an alert rule."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    condition_type: AlertConditionType | None = None
    threshold: float | None = Field(default=None, gt=0)
    severity: AlertSeverity | None = None
    channels: list[AlertChannel] | None = None
    recipients: list[str] | None = None
    active: bool | None = None

    @field_validator("name")
    @classmethod
    def strip_optional_name(cls, value: str | None) -> str | None:
        """Trim an optional alert rule name."""
        if value is None:
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Alert rule name is required")
        return stripped

    @field_validator("recipients")
    @classmethod
    def strip_optional_recipients(
        cls,
        value: list[str] | None,
    ) -> list[str] | None:
        """Normalize optional recipient emails before service validation."""
        if value is None:
            return value
        return [item.strip().lower() for item in value if item.strip()]


class AlertEvaluationRequest(BaseModel):
    """Event payload evaluated against active alert rules."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    condition_type: AlertConditionType
    value: float | None = None
    severity: AlertSeverity | None = None
    event_key: str | None = None
    timestamp: str | None = None
    site_id: str | None = None
    site_label: str | None = None
    source_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AlertEvaluationResponse(BaseModel):
    """Summary returned after evaluating one alert event."""

    status: Literal["completed", "skipped"]
    tenant_id: str
    event_key: str | None = None
    matched_rules: int
    matched_rule_ids: list[str]
    notifications_created: int
    emails_queued: int
    actor_user_id: str | None = None
    reason: str | None = None


@router.get("", response_model=AlertRuleListResponse)
def get_alerts(
    tenant_id: str | None = None,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AlertRuleListResponse:
    """Return configured alert rules for the selected tenant."""
    return AlertRuleListResponse.model_validate(
        list_alert_rules(current_user, tenant_id)
    )


@router.post("", response_model=AlertRuleItem, status_code=status.HTTP_201_CREATED)
def post_alert(
    payload: AlertRuleRequest,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AlertRuleItem:
    """Create a new tenant alert rule."""
    return AlertRuleItem.model_validate(
        create_alert_rule(current_user, payload.model_dump())
    )


@router.patch("/{rule_id}", response_model=AlertRuleItem)
def patch_alert(
    rule_id: str,
    payload: AlertRuleUpdateRequest,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AlertRuleItem:
    """Update a tenant alert rule."""
    return AlertRuleItem.model_validate(
        update_alert_rule(
            current_user,
            rule_id,
            payload.model_dump(exclude_unset=True),
        )
    )


@router.post("/evaluate", response_model=AlertEvaluationResponse)
def post_alert_evaluation(
    payload: AlertEvaluationRequest,
    current_user: CurrentUserContext = Depends(get_current_user),
) -> AlertEvaluationResponse:
    """Evaluate a single event against active alert rules."""
    return AlertEvaluationResponse.model_validate(
        evaluate_alert_event(current_user, payload.model_dump())
    )
