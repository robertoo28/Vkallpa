from __future__ import annotations

import io
import logging
from datetime import datetime, timezone
from typing import Any, Literal, cast

import joblib
import pandas as pd
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_energy_data_collection,
    serialize_mongo_id,
)
from .ml_training import (
    FEATURE_COLUMNS,
    MODEL_BLOB_TEMPLATE,
    ModelStorage,
    build_feature_dataset,
    build_training_record_query,
    get_model_storage,
)

logger = logging.getLogger(__name__)

AnomalySeverity = Literal["low", "medium", "high"]
AnomalyStatus = Literal["pending", "in_review", "resolved"]

ANOMALY_STATUS_VALUES: set[str] = {"pending", "in_review", "resolved"}
ANOMALY_SEVERITY_VALUES: set[str] = {"low", "medium", "high"}
HIGH_SEVERITY_SCORE = 0.12
MEDIUM_SEVERITY_SCORE = 0.04


def list_anomalies(
    actor: CurrentUserContext,
    tenant_id: str | None,
    *,
    severity: str | None = None,
    anomaly_status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Return tenant-scoped detected anomalies with optional filters."""
    resolved_tenant_id = resolve_anomaly_tenant(actor, tenant_id)
    query = _build_anomaly_query(
        resolved_tenant_id,
        severity=severity,
        anomaly_status=anomaly_status,
        date_from=date_from,
        date_to=date_to,
    )
    docs = (
        get_anomalies_collection()
        .find(query)
        .sort("timestamp", -1)
        .limit(max(1, min(limit, 250)))
    )
    items = [_serialize_anomaly(doc) for doc in docs]
    return {
        "tenant_id": resolved_tenant_id,
        "items": items,
        "summary": _summarize_anomalies(resolved_tenant_id),
    }


def update_anomaly_status(
    actor: CurrentUserContext,
    anomaly_id: str,
    next_status: str,
    resolution_comment: str | None,
) -> dict[str, Any]:
    """Update a detected anomaly status and optional resolution comment."""
    if next_status not in ANOMALY_STATUS_VALUES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid anomaly status",
        )

    object_id = _parse_object_id(anomaly_id)
    if object_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anomaly not found",
        )

    anomalies = get_anomalies_collection()
    anomaly = anomalies.find_one({"_id": object_id})
    if anomaly is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anomaly not found",
        )

    tenant_id = resolve_anomaly_tenant(actor, anomaly.get("tenant_id"))
    if tenant_id != anomaly.get("tenant_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    now = _utcnow()
    comment = _clean_comment(resolution_comment)
    update_doc: dict[str, Any] = {
        "status": next_status,
        "updated_at": now,
    }
    if next_status == "resolved":
        update_doc["resolved_at"] = now
    else:
        update_doc["resolved_at"] = None
    if comment is not None:
        update_doc["resolution_comment"] = comment

    update: dict[str, Any] = {"$set": update_doc}
    if comment is not None:
        update["$push"] = {
            "comments": {
                "body": comment,
                "status": next_status,
                "actor_user_id": _parse_object_id(actor.user_id),
                "created_at": now,
            }
        }

    anomalies.update_one({"_id": object_id}, update)
    saved = anomalies.find_one({"_id": object_id})
    _record_audit_log(
        actor,
        tenant_id,
        "ml.anomaly_status_updated",
        anomaly_id,
        {"status": next_status, "has_comment": comment is not None},
    )
    return _serialize_anomaly(saved or anomaly)


def score_anomalies_for_sync(
    tenant_id: str,
    ingestion_run_id: str,
    storage: ModelStorage | None = None,
) -> dict[str, Any]:
    """Score normalized records from one ingestion run and persist anomalies."""
    if not ingestion_run_id:
        return {"status": "skipped", "reason": "Missing ingestion run id"}

    model_storage = storage or get_model_storage()
    model_payload = _load_model_payload(tenant_id, model_storage)
    records = _load_scoring_records(tenant_id, ingestion_run_id)
    return _score_records(
        tenant_id,
        records,
        model_payload,
        ingestion_run_id=ingestion_run_id,
        actor=None,
    )


def score_sync_anomalies_non_blocking(
    tenant_id: str,
    ingestion_run_id: str | None,
) -> dict[str, Any]:
    """Run sync-triggered scoring without failing the ingestion flow."""
    if ingestion_run_id is None:
        return {"status": "skipped", "reason": "Missing ingestion run id"}
    try:
        return score_anomalies_for_sync(tenant_id, ingestion_run_id)
    except HTTPException as exc:
        return {"status": "skipped", "reason": str(exc.detail)}
    except Exception:
        logger.exception("Anomaly scoring failed for tenant %s", tenant_id)
        return {
            "status": "skipped",
            "reason": "Anomaly scoring could not be completed",
        }


def resolve_anomaly_tenant(
    actor: CurrentUserContext,
    requested_tenant_id: str | None,
) -> str:
    """Resolve and authorize a tenant for anomaly operations."""
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = _get_company_by_identifier(requested_tenant_id)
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


def _get_company_by_identifier(identifier: str) -> dict[str, Any] | None:
    object_id = _parse_object_id(identifier)
    companies = get_companies_collection()
    if object_id is not None:
        company = companies.find_one({"_id": object_id})
        if company is not None:
            return company
    return companies.find_one({"tenant_id": identifier})


def _parse_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date filter",
        ) from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _build_anomaly_query(
    tenant_id: str,
    *,
    severity: str | None,
    anomaly_status: str | None,
    date_from: str | None,
    date_to: str | None,
) -> dict[str, Any]:
    query: dict[str, Any] = {"tenant_id": tenant_id}
    if severity:
        if severity not in ANOMALY_SEVERITY_VALUES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid anomaly severity",
            )
        query["severity"] = severity
    if anomaly_status:
        if anomaly_status not in ANOMALY_STATUS_VALUES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid anomaly status",
            )
        query["status"] = anomaly_status

    start = _parse_datetime(date_from)
    end = _parse_datetime(date_to)
    if start is not None or end is not None:
        timestamp_filter: dict[str, datetime] = {}
        if start is not None:
            timestamp_filter["$gte"] = start
        if end is not None:
            timestamp_filter["$lte"] = end
        query["timestamp"] = timestamp_filter
    return query


def _load_model_payload(
    tenant_id: str,
    storage: ModelStorage,
) -> dict[str, Any]:
    blob_path = MODEL_BLOB_TEMPLATE.format(tenant_id=tenant_id)
    try:
        raw_model = storage.download_bytes(blob_path)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant model is not available; train the model before scoring",
        ) from exc

    payload = joblib.load(io.BytesIO(raw_model))
    if not isinstance(payload, dict) or payload.get("tenant_id") != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant model payload is invalid",
        )
    if "model" not in payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant model payload is invalid",
        )
    return payload


def _load_scoring_records(
    tenant_id: str,
    ingestion_run_id: str,
) -> list[dict[str, Any]]:
    query = build_training_record_query(tenant_id)
    object_id = _parse_object_id(ingestion_run_id)
    query["ingestion_run_id"] = object_id or ingestion_run_id
    return list(get_energy_data_collection().find(query).sort("timestamp", 1))


def _score_records(
    tenant_id: str,
    records: list[dict[str, Any]],
    model_payload: dict[str, Any],
    *,
    ingestion_run_id: str,
    actor: CurrentUserContext | None,
) -> dict[str, Any]:
    dataset = build_feature_dataset(records)
    if dataset.features.empty:
        return {
            "status": "skipped",
            "reason": "No valid records to score",
            "scored_records": 0,
            "anomalies_detected": 0,
        }

    model = model_payload["model"]
    feature_columns = _model_feature_columns(model_payload)
    features = dataset.features[feature_columns]
    predictions = list(cast(Any, model.predict(features)))
    decisions = list(cast(Any, model.decision_function(features)))
    anomalies_detected = _persist_anomaly_results(
        tenant_id,
        dataset.records,
        predictions,
        decisions,
        model_payload,
        ingestion_run_id,
    )
    result = {
        "status": "completed",
        "tenant_id": tenant_id,
        "ingestion_run_id": ingestion_run_id,
        "scored_records": len(dataset.records),
        "anomalies_detected": anomalies_detected,
    }
    _record_audit_log(
        actor,
        tenant_id,
        "ml.anomalies_scored",
        ingestion_run_id,
        result,
    )
    return result


def _model_feature_columns(model_payload: dict[str, Any]) -> list[str]:
    raw_columns = model_payload.get("feature_columns") or FEATURE_COLUMNS
    columns = [str(column) for column in raw_columns]
    missing = [column for column in columns if column not in FEATURE_COLUMNS]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant model feature columns are invalid",
        )
    return columns


def _persist_anomaly_results(
    tenant_id: str,
    records: list[dict[str, Any]],
    predictions: list[Any],
    decisions: list[Any],
    model_payload: dict[str, Any],
    ingestion_run_id: str,
) -> int:
    anomalies = get_anomalies_collection()
    now = _utcnow()
    detected = 0

    for record, prediction, decision in zip(records, predictions, decisions):
        if int(prediction) != -1:
            continue
        energy_data_id = serialize_mongo_id(record.get("_id"))
        if energy_data_id is None:
            continue
        anomaly_score = max(0.0, -float(decision))
        timestamp = _record_datetime(record.get("timestamp"))
        detected += 1
        anomalies.update_one(
            {"tenant_id": tenant_id, "energy_data_id": energy_data_id},
            {
                "$set": {
                    "tenant_id": tenant_id,
                    "energy_data_id": energy_data_id,
                    "ingestion_run_id": ingestion_run_id,
                    "timestamp": timestamp,
                    "detected_at": now,
                    "severity": _severity_for_score(anomaly_score),
                    "score": anomaly_score,
                    "model_type": str(model_payload.get("model_type", "")),
                    "model_version": int(model_payload.get("model_version", 1)),
                    "site_id": record.get("site_id") or record.get("building_id"),
                    "site_label": record.get("site_label")
                    or record.get("building_label")
                    or record.get("site_id")
                    or record.get("building_id"),
                    "building_id": record.get("building_id"),
                    "building_label": record.get("building_label"),
                    "energy_kwh": _float_or_none(record.get("energy_kwh")),
                    "power_kw": _float_or_none(record.get("power_kw")),
                    "updated_at": now,
                },
                "$setOnInsert": {
                    "status": "pending",
                    "comments": [],
                    "resolution_comment": None,
                    "resolved_at": None,
                    "created_at": now,
                },
            },
            upsert=True,
        )
        saved = anomalies.find_one(
            {"tenant_id": tenant_id, "energy_data_id": energy_data_id}
        )
        if saved is not None:
            from .alerts import evaluate_anomaly_alerts_non_blocking

            evaluate_anomaly_alerts_non_blocking(tenant_id, saved)

    return detected


def _severity_for_score(score: float) -> AnomalySeverity:
    if score >= HIGH_SEVERITY_SCORE:
        return "high"
    if score >= MEDIUM_SEVERITY_SCORE:
        return "medium"
    return "low"


def _record_datetime(value: Any) -> datetime:
    if isinstance(value, pd.Timestamp):
        return _ensure_utc_datetime(value.to_pydatetime())
    if isinstance(value, datetime):
        return _ensure_utc_datetime(value)
    parsed = pd.Timestamp(value)
    return _ensure_utc_datetime(parsed.to_pydatetime())


def _ensure_utc_datetime(value: Any) -> datetime:
    if not isinstance(value, datetime):
        return _utcnow()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean_comment(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _serialize_datetime(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _serialize_comment(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "body": str(doc.get("body", "")),
        "status": str(doc.get("status", "")),
        "actor_user_id": serialize_mongo_id(doc.get("actor_user_id")),
        "created_at": _serialize_datetime(doc.get("created_at")),
    }


def _serialize_anomaly(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": serialize_mongo_id(doc.get("_id")),
        "tenant_id": doc["tenant_id"],
        "energy_data_id": doc.get("energy_data_id"),
        "ingestion_run_id": doc.get("ingestion_run_id"),
        "timestamp": _serialize_datetime(doc.get("timestamp")),
        "detected_at": _serialize_datetime(doc.get("detected_at")),
        "site_id": doc.get("site_id"),
        "site_label": doc.get("site_label"),
        "building_id": doc.get("building_id"),
        "building_label": doc.get("building_label"),
        "severity": doc.get("severity", "low"),
        "status": doc.get("status", "pending"),
        "score": float(doc.get("score", 0.0)),
        "energy_kwh": _float_or_none(doc.get("energy_kwh")),
        "power_kw": _float_or_none(doc.get("power_kw")),
        "model_type": doc.get("model_type"),
        "model_version": doc.get("model_version"),
        "resolution_comment": doc.get("resolution_comment"),
        "resolved_at": _serialize_datetime(doc.get("resolved_at")),
        "comments": [
            _serialize_comment(comment)
            for comment in list(doc.get("comments", []))
            if isinstance(comment, dict)
        ],
    }


def _summarize_anomalies(tenant_id: str) -> dict[str, Any]:
    docs = list(get_anomalies_collection().find({"tenant_id": tenant_id}))
    by_status = {value: 0 for value in sorted(ANOMALY_STATUS_VALUES)}
    by_severity = {value: 0 for value in sorted(ANOMALY_SEVERITY_VALUES)}
    for doc in docs:
        doc_status = str(doc.get("status", "pending"))
        doc_severity = str(doc.get("severity", "low"))
        if doc_status in by_status:
            by_status[doc_status] += 1
        if doc_severity in by_severity:
            by_severity[doc_severity] += 1
    return {
        "total": len(docs),
        "by_status": by_status,
        "by_severity": by_severity,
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
