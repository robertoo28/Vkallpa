from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Literal

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from ..auth.service import (
    DEFAULT_TENANT_CONFIG,
    CurrentUserContext,
)
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_alert_rules_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_email_outbox_collection,
    get_notifications_collection,
    serialize_mongo_id,
)
from .email_delivery import EMAIL_STATUS_QUEUED, deliver_email_if_enabled

AlertConditionType = Literal[
    "consumption_threshold",
    "cost_threshold",
    "anomaly_severity",
]
AlertChannel = Literal["email", "in_app"]
AlertSeverity = Literal["low", "medium", "high"]

ALERT_CONDITION_VALUES: set[str] = {
    "consumption_threshold",
    "cost_threshold",
    "anomaly_severity",
}
ALERT_CHANNEL_VALUES: set[str] = {"email", "in_app"}
ALERT_SEVERITY_VALUES: set[str] = {"low", "medium", "high"}
CONDITION_LABELS = {
    "consumption_threshold": "Consumo sobre umbral",
    "cost_threshold": "Costo sobre umbral",
    "anomaly_severity": "Anomalia detectada",
}
DAILY_CONSUMPTION_MEASURE = "daily_consumption"
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}
MAX_ALERT_RULES = 100

logger = logging.getLogger(__name__)


def list_alert_rules(
    actor: CurrentUserContext,
    tenant_id: str | None,
) -> dict[str, Any]:
    """Return alert rules for the authorized tenant."""
    resolved_tenant_id = resolve_alert_tenant(actor, tenant_id)
    docs = (
        get_alert_rules_collection()
        .find({"tenant_id": resolved_tenant_id})
        .sort("created_at", -1)
        .limit(MAX_ALERT_RULES)
    )
    return {
        "tenant_id": resolved_tenant_id,
        "items": [_serialize_alert_rule(doc) for doc in docs],
    }


def create_alert_rule(
    actor: CurrentUserContext,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Create one tenant alert rule."""
    tenant_id = resolve_alert_tenant(actor, payload.get("tenant_id"))
    normalized = _normalize_alert_rule_payload(payload)
    now = _utcnow()
    doc = {
        **normalized,
        "tenant_id": tenant_id,
        "created_by_user_id": _parse_object_id(actor.user_id),
        "created_at": now,
        "updated_at": now,
        "last_triggered_at": None,
        "trigger_count": 0,
    }
    result = get_alert_rules_collection().insert_one(doc)
    saved = get_alert_rules_collection().find_one({"_id": result.inserted_id}) or doc
    _record_audit_log(
        actor,
        tenant_id,
        "alerts.rule_created",
        serialize_mongo_id(result.inserted_id) or "",
        {
            "condition_type": doc["condition_type"],
            "channels": doc["channels"],
        },
    )
    return _serialize_alert_rule(saved)


def update_alert_rule(
    actor: CurrentUserContext,
    rule_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update one alert rule after checking tenant access."""
    rule = _get_alert_rule_or_404(rule_id)
    tenant_id = resolve_alert_tenant(actor, rule.get("tenant_id"))
    if tenant_id != rule.get("tenant_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    merged = {
        "name": rule.get("name"),
        "condition_type": rule.get("condition_type"),
        "threshold": rule.get("threshold"),
        "severity": rule.get("severity"),
        "channels": list(rule.get("channels", [])),
        "recipients": list(rule.get("recipients", [])),
        "active": bool(rule.get("active", True)),
        **payload,
    }
    normalized = _normalize_alert_rule_payload(merged)
    normalized["updated_at"] = _utcnow()
    get_alert_rules_collection().update_one(
        {"_id": rule["_id"]},
        {"$set": normalized},
    )
    saved = get_alert_rules_collection().find_one({"_id": rule["_id"]}) or rule
    _record_audit_log(
        actor,
        tenant_id,
        "alerts.rule_updated",
        rule_id,
        {"active": normalized["active"]},
    )
    return _serialize_alert_rule(saved)


def evaluate_alert_event(
    actor: CurrentUserContext,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate active alert rules against one explicit event payload."""
    tenant_id = resolve_alert_tenant(actor, payload.get("tenant_id"))
    condition_type = _validate_condition_type(payload.get("condition_type"))
    event = _build_alert_event(tenant_id, condition_type, payload)
    result = _evaluate_alert_event(event, actor=actor)
    _record_audit_log(
        actor,
        tenant_id,
        "alerts.event_evaluated",
        event["event_key"],
        {
            "condition_type": condition_type,
            "matched_rules": result["matched_rules"],
        },
    )
    return result


def evaluate_energy_record_alerts_non_blocking(
    tenant_id: str,
    record: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate threshold alerts for an energy record without failing sync."""
    if record.get("measure_type") != DAILY_CONSUMPTION_MEASURE:
        return _empty_evaluation_result(tenant_id)

    try:
        energy_kwh = _float_or_none(record.get("energy_kwh"))
        if energy_kwh is None:
            return _empty_evaluation_result(tenant_id)

        timestamp = record.get("timestamp")
        event_key = _energy_event_key(tenant_id, record, "consumption_threshold")
        consumption = _evaluate_alert_event(
            {
                "tenant_id": tenant_id,
                "condition_type": "consumption_threshold",
                "value": energy_kwh,
                "severity": None,
                "event_key": event_key,
                "timestamp": _serialize_datetime(timestamp),
                "site_id": record.get("site_id") or record.get("building_id"),
                "site_label": record.get("site_label") or record.get("building_label"),
                "source_id": serialize_mongo_id(record.get("_id")),
                "metadata": {
                    "energy_kwh": energy_kwh,
                    "measure_type": record.get("measure_type"),
                },
            },
            actor=None,
        )

        cost = energy_kwh * _tenant_tariff_per_kwh(tenant_id)
        cost_event_key = _energy_event_key(tenant_id, record, "cost_threshold")
        cost_result = _evaluate_alert_event(
            {
                "tenant_id": tenant_id,
                "condition_type": "cost_threshold",
                "value": cost,
                "severity": None,
                "event_key": cost_event_key,
                "timestamp": _serialize_datetime(timestamp),
                "site_id": record.get("site_id") or record.get("building_id"),
                "site_label": record.get("site_label") or record.get("building_label"),
                "source_id": serialize_mongo_id(record.get("_id")),
                "metadata": {
                    "energy_kwh": energy_kwh,
                    "estimated_cost": cost,
                    "measure_type": record.get("measure_type"),
                },
            },
            actor=None,
        )
        return _merge_evaluation_results(consumption, cost_result)
    except Exception:
        logger.exception("Energy alert evaluation failed for tenant %s", tenant_id)
        return {
            **_empty_evaluation_result(tenant_id),
            "status": "skipped",
            "reason": "Alert evaluation failed",
        }


def evaluate_anomaly_alerts_non_blocking(
    tenant_id: str,
    anomaly: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate anomaly alert rules without failing anomaly scoring."""
    try:
        severity = str(anomaly.get("severity") or "")
        if severity not in ALERT_SEVERITY_VALUES:
            return _empty_evaluation_result(tenant_id)

        event = {
            "tenant_id": tenant_id,
            "condition_type": "anomaly_severity",
            "value": None,
            "severity": severity,
            "event_key": _anomaly_event_key(tenant_id, anomaly),
            "timestamp": _serialize_datetime(anomaly.get("timestamp")),
            "site_id": anomaly.get("site_id") or anomaly.get("building_id"),
            "site_label": anomaly.get("site_label") or anomaly.get("building_label"),
            "source_id": serialize_mongo_id(anomaly.get("_id"))
            or str(anomaly.get("energy_data_id") or ""),
            "metadata": {
                "anomaly_id": serialize_mongo_id(anomaly.get("_id")),
                "energy_data_id": anomaly.get("energy_data_id"),
                "score": _float_or_none(anomaly.get("score")),
                "energy_kwh": _float_or_none(anomaly.get("energy_kwh")),
            },
        }
        return _evaluate_alert_event(event, actor=None)
    except Exception:
        logger.exception("Anomaly alert evaluation failed for tenant %s", tenant_id)
        return {
            **_empty_evaluation_result(tenant_id),
            "status": "skipped",
            "reason": "Alert evaluation failed",
        }


def list_notifications(
    actor: CurrentUserContext,
    tenant_id: str | None,
    *,
    unread_only: bool = False,
    limit: int = 50,
) -> dict[str, Any]:
    """Return visible in-app notifications for the current user."""
    query = _build_notification_query(actor, tenant_id)
    if unread_only:
        query["read_at"] = None

    bounded_limit = max(1, min(limit, 100))
    docs = (
        get_notifications_collection()
        .find(query)
        .sort("created_at", -1)
        .limit(bounded_limit)
    )
    return {
        "items": [_serialize_notification(doc) for doc in docs],
        "summary": summarize_notifications(actor, tenant_id),
    }


def summarize_notifications(
    actor: CurrentUserContext,
    tenant_id: str | None,
) -> dict[str, Any]:
    """Return unread and total notification counters for the current user."""
    query = _build_notification_query(actor, tenant_id)
    notifications = get_notifications_collection()
    unread_query = {**query, "read_at": None}
    return {
        "unread_count": notifications.count_documents(unread_query),
        "total_count": notifications.count_documents(query),
    }


def mark_notification_read(
    actor: CurrentUserContext,
    notification_id: str,
) -> dict[str, Any]:
    """Mark one visible in-app notification as read."""
    object_id = _parse_object_id(notification_id)
    if object_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    notifications = get_notifications_collection()
    doc = notifications.find_one(
        {
            "_id": object_id,
            "recipient": actor.username,
            "visible_in_app": True,
        }
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    now = _utcnow()
    notifications.update_one(
        {"_id": object_id},
        {"$set": {"read_at": now, "updated_at": now}},
    )
    saved = notifications.find_one({"_id": object_id}) or doc
    return _serialize_notification(saved)


def resolve_alert_tenant(
    actor: CurrentUserContext,
    requested_tenant_id: Any,
) -> str:
    """Resolve and authorize the tenant used by alert operations."""
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = _get_company_by_identifier(str(requested_tenant_id))
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        return str(company.get("tenant_id") or company["slug"])

    actor_tenant_id = actor.company_tenant_id
    if actor_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id in {None, actor_tenant_id, actor.company_id}:
        return actor_tenant_id
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_object_id(value: Any) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except (InvalidId, TypeError):
        return None


def _get_alert_rule_or_404(rule_id: str) -> dict[str, Any]:
    object_id = _parse_object_id(rule_id)
    if object_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert rule not found",
        )
    rule = get_alert_rules_collection().find_one({"_id": object_id})
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert rule not found",
        )
    return rule


def _get_company_by_identifier(identifier: str) -> dict[str, Any] | None:
    object_id = _parse_object_id(identifier)
    companies = get_companies_collection()
    if object_id is not None:
        company = companies.find_one({"_id": object_id})
        if company is not None:
            return company
    return companies.find_one({"tenant_id": identifier})


def _validate_condition_type(value: Any) -> str:
    condition_type = str(value or "")
    if condition_type not in ALERT_CONDITION_VALUES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid alert condition",
        )
    return condition_type


def _normalize_alert_rule_payload(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alert rule name is required",
        )

    condition_type = _validate_condition_type(payload.get("condition_type"))
    recipients = _normalize_recipients(payload.get("recipients"))
    channels = _normalize_channels(payload.get("channels"))
    active = bool(payload.get("active", True))

    threshold = _float_or_none(payload.get("threshold"))
    severity = _normalize_severity(payload.get("severity"))
    if condition_type in {"consumption_threshold", "cost_threshold"}:
        if threshold is None or threshold <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A positive threshold is required",
            )
        severity = None
    else:
        threshold = None
        severity = severity or "high"

    return {
        "name": name,
        "condition_type": condition_type,
        "threshold": threshold,
        "severity": severity,
        "channels": channels,
        "recipients": recipients,
        "active": active,
    }


def _normalize_recipients(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one recipient is required",
        )

    result: list[str] = []
    seen: set[str] = set()
    for raw_item in value:
        item = str(raw_item or "").strip().lower()
        if not item:
            continue
        if "@" not in item:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Recipients must be email addresses",
            )
        if item not in seen:
            seen.add(item)
            result.append(item)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one recipient is required",
        )
    return result


def _normalize_channels(value: Any) -> list[str]:
    if not isinstance(value, list):
        value = ["in_app"]

    result: list[str] = []
    for raw_item in value:
        item = str(raw_item or "")
        if item not in ALERT_CHANNEL_VALUES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid alert channel",
            )
        if item not in result:
            result.append(item)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one alert channel is required",
        )
    return result


def _normalize_severity(value: Any) -> str | None:
    if value is None:
        return None
    severity = str(value)
    if severity not in ALERT_SEVERITY_VALUES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid alert severity",
        )
    return severity


def _build_alert_event(
    tenant_id: str,
    condition_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    value = _float_or_none(payload.get("value"))
    severity = _normalize_severity(payload.get("severity"))
    if condition_type in {"consumption_threshold", "cost_threshold"} and value is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alert event value is required",
        )
    if condition_type == "anomaly_severity" and severity is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alert event severity is required",
        )

    timestamp = payload.get("timestamp")
    metadata = payload.get("metadata")
    return {
        "tenant_id": tenant_id,
        "condition_type": condition_type,
        "value": value,
        "severity": severity,
        "event_key": _manual_event_key(tenant_id, condition_type, payload),
        "timestamp": str(timestamp) if timestamp else None,
        "site_id": payload.get("site_id"),
        "site_label": payload.get("site_label") or payload.get("site_id"),
        "source_id": payload.get("source_id"),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }


def _manual_event_key(
    tenant_id: str,
    condition_type: str,
    payload: dict[str, Any],
) -> str:
    explicit_key = payload.get("event_key")
    if explicit_key:
        return str(explicit_key)
    parts = [
        "manual",
        tenant_id,
        condition_type,
        str(payload.get("site_id") or ""),
        str(payload.get("timestamp") or ""),
        str(payload.get("value") or payload.get("severity") or ""),
    ]
    return ":".join(parts)


def _energy_event_key(
    tenant_id: str,
    record: dict[str, Any],
    condition_type: str,
) -> str:
    timestamp = _serialize_datetime(record.get("timestamp")) or ""
    source = str(record.get("prm") or record.get("building_id") or "")
    return f"energy:{tenant_id}:{condition_type}:{source}:{timestamp}"


def _anomaly_event_key(tenant_id: str, anomaly: dict[str, Any]) -> str:
    source = anomaly.get("energy_data_id") or serialize_mongo_id(anomaly.get("_id"))
    return f"anomaly:{tenant_id}:{source or ''}"


def _evaluate_alert_event(
    event: dict[str, Any],
    *,
    actor: CurrentUserContext | None,
) -> dict[str, Any]:
    rules = _matching_rules(event)
    notifications_created = 0
    emails_queued = 0
    matched_rule_ids: list[str] = []

    for rule in rules:
        rule_id = serialize_mongo_id(rule.get("_id")) or ""
        matched_rule_ids.append(rule_id)
        rule_delivered = False
        for recipient in list(rule.get("recipients", [])):
            created = _record_alert_notification(rule, event, recipient)
            if not created:
                continue
            rule_delivered = True
            if "in_app" in rule.get("channels", []):
                notifications_created += 1
            if "email" in rule.get("channels", []):
                _queue_alert_email(rule, event, recipient)
                emails_queued += 1

        if rule_delivered:
            _mark_rule_triggered(rule)

    return {
        "status": "completed",
        "tenant_id": event["tenant_id"],
        "event_key": event["event_key"],
        "matched_rules": len(matched_rule_ids),
        "matched_rule_ids": matched_rule_ids,
        "notifications_created": notifications_created,
        "emails_queued": emails_queued,
        "actor_user_id": actor.user_id if actor else None,
    }


def _matching_rules(event: dict[str, Any]) -> list[dict[str, Any]]:
    docs = get_alert_rules_collection().find(
        {
            "tenant_id": event["tenant_id"],
            "condition_type": event["condition_type"],
            "active": True,
        }
    )
    return [rule for rule in docs if _rule_matches_event(rule, event)]


def _rule_matches_event(rule: dict[str, Any], event: dict[str, Any]) -> bool:
    if rule.get("condition_type") in {"consumption_threshold", "cost_threshold"}:
        value = event.get("value")
        threshold = rule.get("threshold")
        if value is None or threshold is None:
            return False
        return float(value) > float(threshold)

    event_severity = event.get("severity")
    rule_severity = rule.get("severity") or "high"
    if event_severity not in SEVERITY_RANK or rule_severity not in SEVERITY_RANK:
        return False
    return SEVERITY_RANK[str(event_severity)] >= SEVERITY_RANK[str(rule_severity)]


def _record_alert_notification(
    rule: dict[str, Any],
    event: dict[str, Any],
    recipient: str,
) -> bool:
    rule_id = rule.get("_id")
    now = _utcnow()
    doc = {
        "tenant_id": event["tenant_id"],
        "alert_rule_id": rule_id,
        "alert_rule_name": rule["name"],
        "condition_type": event["condition_type"],
        "recipient": recipient,
        "title": f"Alerta V-Kallpa: {rule['name']}",
        "body": _build_alert_body(rule, event),
        "event_key": event["event_key"],
        "event_timestamp": event.get("timestamp"),
        "event_value": event.get("value"),
        "event_severity": event.get("severity"),
        "site_id": event.get("site_id"),
        "site_label": event.get("site_label"),
        "source_id": event.get("source_id"),
        "metadata": event.get("metadata") or {},
        "visible_in_app": "in_app" in rule.get("channels", []),
        "read_at": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        get_notifications_collection().insert_one(doc)
        return True
    except DuplicateKeyError:
        return False


def _queue_alert_email(
    rule: dict[str, Any],
    event: dict[str, Any],
    recipient: str,
) -> None:
    now = _utcnow()
    result = get_email_outbox_collection().insert_one(
        {
            "recipient": recipient,
            "subject": f"Alerta V-Kallpa: {rule['name']}",
            "body": _build_alert_body(rule, event),
            "metadata": {
                "type": "alert_rule",
                "tenant_id": event["tenant_id"],
                "alert_rule_id": serialize_mongo_id(rule.get("_id")),
                "condition_type": event["condition_type"],
                "event_key": event["event_key"],
            },
            "status": EMAIL_STATUS_QUEUED,
            "attempts": 0,
            "created_at": now,
            "updated_at": now,
        }
    )
    deliver_email_if_enabled(result.inserted_id)


def _build_alert_body(rule: dict[str, Any], event: dict[str, Any]) -> str:
    condition = CONDITION_LABELS.get(str(event["condition_type"]), "Alerta")
    site = event.get("site_label") or event.get("site_id") or "Tenant"
    value = event.get("value")
    severity = event.get("severity")
    if value is not None:
        detail = f"valor detectado {float(value):.2f}"
    elif severity is not None:
        detail = f"severidad detectada {severity}"
    else:
        detail = "evento detectado"
    return f"{condition} en {site}: {detail}. Regla activa: {rule['name']}."


def _mark_rule_triggered(rule: dict[str, Any]) -> None:
    now = _utcnow()
    get_alert_rules_collection().update_one(
        {"_id": rule["_id"]},
        {
            "$set": {"last_triggered_at": now, "updated_at": now},
            "$inc": {"trigger_count": 1},
        },
    )


def _tenant_tariff_per_kwh(tenant_id: str) -> float:
    company = get_companies_collection().find_one({"tenant_id": tenant_id})
    config = dict(DEFAULT_TENANT_CONFIG["energy"])
    raw_config = (company or {}).get("config")
    if isinstance(raw_config, dict) and isinstance(raw_config.get("energy"), dict):
        config.update(raw_config["energy"])
    return float(config.get("tariff_per_kwh") or 0)


def _build_notification_query(
    actor: CurrentUserContext,
    tenant_id: str | None,
) -> dict[str, Any]:
    query: dict[str, Any] = {
        "recipient": actor.username.lower(),
        "visible_in_app": True,
    }
    if actor.role == ROLE_VKALLPA_ADMIN:
        if tenant_id:
            query["tenant_id"] = resolve_alert_tenant(actor, tenant_id)
        return query

    query["tenant_id"] = resolve_alert_tenant(actor, tenant_id)
    return query


def _empty_evaluation_result(tenant_id: str) -> dict[str, Any]:
    return {
        "status": "completed",
        "tenant_id": tenant_id,
        "event_key": None,
        "matched_rules": 0,
        "matched_rule_ids": [],
        "notifications_created": 0,
        "emails_queued": 0,
        "actor_user_id": None,
    }


def _merge_evaluation_results(
    first: dict[str, Any],
    second: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "completed",
        "tenant_id": first["tenant_id"],
        "event_key": None,
        "matched_rules": first["matched_rules"] + second["matched_rules"],
        "matched_rule_ids": [
            *first.get("matched_rule_ids", []),
            *second.get("matched_rule_ids", []),
        ],
        "notifications_created": (
            first["notifications_created"] + second["notifications_created"]
        ),
        "emails_queued": first["emails_queued"] + second["emails_queued"],
        "actor_user_id": None,
    }


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _serialize_datetime(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _serialize_alert_rule(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": serialize_mongo_id(doc.get("_id")) or "",
        "tenant_id": doc["tenant_id"],
        "name": doc["name"],
        "condition_type": doc["condition_type"],
        "threshold": _float_or_none(doc.get("threshold")),
        "severity": doc.get("severity"),
        "channels": list(doc.get("channels", [])),
        "recipients": list(doc.get("recipients", [])),
        "active": bool(doc.get("active", True)),
        "trigger_count": int(doc.get("trigger_count", 0)),
        "last_triggered_at": _serialize_datetime(doc.get("last_triggered_at")),
        "created_at": _serialize_datetime(doc.get("created_at")),
        "updated_at": _serialize_datetime(doc.get("updated_at")),
    }


def _serialize_notification(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": serialize_mongo_id(doc.get("_id")) or "",
        "tenant_id": doc["tenant_id"],
        "alert_rule_id": serialize_mongo_id(doc.get("alert_rule_id")),
        "alert_rule_name": doc.get("alert_rule_name"),
        "condition_type": doc.get("condition_type"),
        "recipient": doc.get("recipient"),
        "title": doc.get("title"),
        "body": doc.get("body"),
        "event_key": doc.get("event_key"),
        "event_timestamp": doc.get("event_timestamp"),
        "event_value": _float_or_none(doc.get("event_value")),
        "event_severity": doc.get("event_severity"),
        "site_id": doc.get("site_id"),
        "site_label": doc.get("site_label"),
        "read_at": _serialize_datetime(doc.get("read_at")),
        "created_at": _serialize_datetime(doc.get("created_at")),
    }


def _record_audit_log(
    actor: CurrentUserContext | None,
    tenant_id: str,
    action: str,
    target_id: str,
    details: dict[str, Any],
) -> None:
    get_audit_logs_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "action": action,
            "target_id": target_id,
            "actor_user_id": _parse_object_id(actor.user_id) if actor else None,
            "details": details,
            "created_at": _utcnow(),
        }
    )
