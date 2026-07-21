from __future__ import annotations

import io
import math
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, cast

import joblib
from bson import ObjectId
from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN, USER_STATUS_ACTIVE
from ..core.mongo import (
    get_alert_rules_collection,
    get_anomalies_collection,
    get_companies_collection,
    get_email_outbox_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
    get_notifications_collection,
    get_users_collection,
    serialize_mongo_id,
)
from .anomalies import score_anomalies_for_sync
from .enedis_mock import LOAD_CURVE_MEASURE
from .ml_training import (
    FEATURE_COLUMNS,
    MODEL_BLOB_TEMPLATE,
    ModelStorage,
    build_feature_dataset,
    train_isolation_forest_model,
)
from .prediction import build_energy_forecast

DemoEventEmitter = Callable[[str, dict[str, Any]], None]

BASELINE_DAYS = 14
BASELINE_INTERVAL_MINUTES = 30
BASELINE_RECORD_COUNT = BASELINE_DAYS * 24 * 2
DEMO_RULE_NAME = "Demo - anomalía detectada"
DEMO_SOURCE_TYPE = "enedis_mock"
DEMO_TRIGGER = "manual"


def run_live_model_demo(
    tenant_id: str,
    storage: ModelStorage,
    *,
    recipient: str | None = None,
    horizon_hours: int = 24,
    spike_multiplier: float = 100.0,
    emit: DemoEventEmitter | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run a visible ETL, anomaly, alert, and forecasting demo for a tenant."""
    company = _get_company(tenant_id)
    resolved_tenant_id = str(company.get("tenant_id") or company["slug"])
    actor = _build_demo_actor()
    demo_recipient = _resolve_recipient(company, recipient)
    site = _resolve_site(company, resolved_tenant_id)
    started_at = _ensure_utc(now or datetime.now(timezone.utc))

    _emit(
        emit,
        "tenant_resolved",
        {
            "tenant_id": resolved_tenant_id,
            "company": company.get("name"),
            "site_id": site["site_id"],
            "recipient": demo_recipient,
        },
    )

    baseline = _ensure_training_baseline(
        resolved_tenant_id,
        site,
        started_at,
        emit,
    )
    training = train_isolation_forest_model(
        actor,
        resolved_tenant_id,
        storage,
    )
    _emit(
        emit,
        "anomaly_model_trained",
        {
            "model_type": training["model_type"],
            "records_trained": training["records_trained"],
            "feature_columns": training["feature_columns"],
        },
    )

    rule = _ensure_demo_alert_rule(resolved_tenant_id, demo_recipient, started_at)
    _emit(
        emit,
        "alert_rule_ready",
        {
            "rule_id": serialize_mongo_id(rule.get("_id")),
            "severity_threshold": rule["severity"],
            "channels": rule["channels"],
        },
    )

    run_id = _start_ingestion_run(resolved_tenant_id, started_at)
    raw_record = _extract_raw_record(
        resolved_tenant_id,
        site,
        spike_multiplier,
        started_at,
        storage,
    )
    _emit(emit, "etl_extract", raw_record)

    normalized = _transform_record(raw_record, run_id, started_at)
    _emit(
        emit,
        "etl_transform",
        {
            "timestamp": normalized["timestamp"].isoformat(),
            "energy_kwh": normalized["energy_kwh"],
            "power_kw": normalized["power_kw"],
            "measure_type": normalized["measure_type"],
            "direction": normalized["direction"],
        },
    )
    energy_id = _load_normalized_record(normalized)
    _complete_ingestion_run(run_id, started_at)
    _emit(
        emit,
        "etl_load",
        {
            "energy_data_id": energy_id,
            "ingestion_run_id": serialize_mongo_id(run_id),
            "collection": "energy_data",
        },
    )

    scoring = score_anomalies_for_sync(
        resolved_tenant_id,
        serialize_mongo_id(run_id) or "",
        storage,
    )
    anomaly = get_anomalies_collection().find_one(
        {"tenant_id": resolved_tenant_id, "energy_data_id": energy_id}
    )
    if anomaly is None:
        raise RuntimeError(
            "The synthetic spike was not classified as an anomaly; "
            "increase --spike-multiplier or review the tenant history"
        )
    _emit(
        emit,
        "anomaly_scored",
        {
            **scoring,
            "anomaly_id": serialize_mongo_id(anomaly.get("_id")),
            "severity": anomaly["severity"],
            "score": anomaly["score"],
        },
    )

    notifications = list(
        get_notifications_collection()
        .find(
            {
                "tenant_id": resolved_tenant_id,
                "recipient": demo_recipient,
                "source_id": serialize_mongo_id(anomaly.get("_id")),
            }
        )
        .sort("created_at", -1)
    )
    emails = list(
        get_email_outbox_collection()
        .find(
            {
                "recipient": demo_recipient,
                "metadata.tenant_id": resolved_tenant_id,
                "metadata.event_key": f"anomaly:{resolved_tenant_id}:{energy_id}",
            }
        )
        .sort("created_at", -1)
    )
    email_statuses = [str(email.get("status") or "unknown") for email in emails]
    _emit(
        emit,
        "notification_delivered",
        {
            "in_app_notifications": len(notifications),
            "emails_queued": len(emails),
            "emails_sent": email_statuses.count("sent"),
            "email_statuses": email_statuses,
            "recipient": demo_recipient,
        },
    )

    forecast = build_energy_forecast(
        actor,
        resolved_tenant_id,
        building_id=None,
        site_id=None,
        horizon_hours=horizon_hours,
    )
    _emit(
        emit,
        "forecast_generated",
        {
            "model_type": forecast["model_metadata"]["model_type"],
            "training_points": forecast["model_metadata"]["training_points"],
            "metrics": forecast["metrics"],
            "first_prediction": forecast["forecast"][0],
        },
    )

    return {
        "tenant_id": resolved_tenant_id,
        "ingestion_run_id": serialize_mongo_id(run_id),
        "baseline": baseline,
        "training": training,
        "anomaly": {
            "id": serialize_mongo_id(anomaly.get("_id")),
            "severity": anomaly["severity"],
            "score": anomaly["score"],
            "energy_kwh": anomaly["energy_kwh"],
        },
        "delivery": {
            "recipient": demo_recipient,
            "in_app_notifications": len(notifications),
            "emails_queued": len(emails),
            "emails_sent": email_statuses.count("sent"),
            "email_statuses": email_statuses,
        },
        "forecast": {
            "horizon_hours": horizon_hours,
            "metrics": forecast["metrics"],
            "model_metadata": forecast["model_metadata"],
            "points": forecast["forecast"],
        },
    }


def _emit(
    emitter: DemoEventEmitter | None,
    stage: str,
    details: dict[str, Any],
) -> None:
    if emitter is not None:
        emitter(stage, details)


def _get_company(tenant_id: str) -> dict[str, Any]:
    companies = get_companies_collection()
    company = companies.find_one({"tenant_id": tenant_id})
    if company is None and ObjectId.is_valid(tenant_id):
        company = companies.find_one({"_id": ObjectId(tenant_id)})
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant not found: {tenant_id}",
        )
    return company


def _build_demo_actor() -> CurrentUserContext:
    return CurrentUserContext(
        user_id="000000000000000000000000",
        username="live-demo@vkallpa.local",
        full_name="V-Kallpa Live Demo",
        role=ROLE_VKALLPA_ADMIN,
        status=USER_STATUS_ACTIVE,
        company_id=None,
        company_tenant_id=None,
        company_name=None,
        company_slug=None,
        company_status=None,
        company_config=None,
        module_permissions=[],
        effective_building_ids=None,
        company_allowed_building_ids=[],
        user_allowed_building_ids=[],
        created_by_user_id=None,
    )


def _resolve_recipient(company: dict[str, Any], recipient: str | None) -> str:
    if recipient:
        return recipient.strip().lower()
    user = get_users_collection().find_one(
        {
            "company_id": company["_id"],
            "status": USER_STATUS_ACTIVE,
            "deleted_at": None,
        },
        sort=[("role", 1), ("created_at", 1)],
    )
    if user is None:
        raise RuntimeError(
            "The tenant has no active recipient; provide --recipient EMAIL"
        )
    return str(user["username"]).strip().lower()


def _resolve_site(
    company: dict[str, Any],
    tenant_id: str,
) -> dict[str, str]:
    point = get_enedis_usage_points_collection().find_one(
        {"tenant_id": tenant_id, "authorization_status": "active"}
    )
    if point is not None:
        site_id = str(point["building_id"])
        return {
            "site_id": site_id,
            "site_label": str(point.get("label") or site_id),
            "prm": str(point["prm"]),
        }
    building_ids = list(company.get("allowed_building_ids") or [])
    site_id = str(building_ids[0]) if building_ids else "demo-site"
    return {
        "site_id": site_id,
        "site_label": site_id.replace("-", " ").title(),
        "prm": f"DEMO-{tenant_id}-{site_id}",
    }


def _ensure_training_baseline(
    tenant_id: str,
    site: dict[str, str],
    now: datetime,
    emit: DemoEventEmitter | None,
) -> dict[str, Any]:
    energy = get_energy_data_collection()
    existing_count = energy.count_documents(
        {
            "tenant_id": tenant_id,
            "measure_type": LOAD_CURVE_MEASURE,
            "direction": "CONS",
        }
    )
    if existing_count >= BASELINE_RECORD_COUNT:
        result = {"created": False, "records": existing_count}
        _emit(emit, "baseline_reused", result)
        return result

    run_id = _start_ingestion_run(tenant_id, now, demo_kind="baseline")
    latest = energy.find_one(
        {"tenant_id": tenant_id},
        sort=[("timestamp", -1)],
    )
    if latest:
        start = _ensure_utc(latest["timestamp"]) + timedelta(
            minutes=BASELINE_INTERVAL_MINUTES
        )
    else:
        start = now - timedelta(
            minutes=BASELINE_INTERVAL_MINUTES * BASELINE_RECORD_COUNT
        )
    documents: list[dict[str, Any]] = []
    for index in range(BASELINE_RECORD_COUNT):
        timestamp = start + timedelta(minutes=BASELINE_INTERVAL_MINUTES * index)
        hour = timestamp.hour + timestamp.minute / 60
        daily_wave = 7.0 + 3.0 * math.sin((hour - 7.0) / 24.0 * math.tau)
        weekly_factor = 0.82 if timestamp.weekday() >= 5 else 1.0
        power_kw = max(1.0, daily_wave * weekly_factor)
        documents.append(
            {
                "tenant_id": tenant_id,
                "building_id": site["site_id"],
                "site_id": site["site_id"],
                "building_label": site["site_label"],
                "site_label": site["site_label"],
                "prm": site["prm"],
                "source": "live_demo",
                "ingestion_run_id": run_id,
                "timestamp": timestamp,
                "energy_kwh": round(power_kw / 2, 3),
                "power_kw": round(power_kw, 3),
                "measure_type": LOAD_CURVE_MEASURE,
                "direction": "CONS",
                "interval_minutes": BASELINE_INTERVAL_MINUTES,
                "created_at": now,
                "updated_at": now,
            }
        )
    energy.insert_many(documents)
    _complete_ingestion_run(run_id, now, records_loaded=len(documents))
    result = {
        "created": True,
        "records": len(documents),
        "ingestion_run_id": serialize_mongo_id(run_id),
    }
    _emit(emit, "baseline_created", result)
    return result


def _ensure_demo_alert_rule(
    tenant_id: str,
    recipient: str,
    now: datetime,
) -> dict[str, Any]:
    rules = get_alert_rules_collection()
    rule = rules.find_one(
        {
            "tenant_id": tenant_id,
            "name": DEMO_RULE_NAME,
            "recipients": recipient,
        }
    )
    values = {
        "condition_type": "anomaly_severity",
        "threshold": None,
        "severity": "low",
        "channels": ["in_app", "email"],
        "recipients": [recipient],
        "active": True,
        "updated_at": now,
    }
    if rule is not None:
        rules.update_one({"_id": rule["_id"]}, {"$set": values})
        return rules.find_one({"_id": rule["_id"]}) or {**rule, **values}
    result = rules.insert_one(
        {
            "tenant_id": tenant_id,
            "name": DEMO_RULE_NAME,
            **values,
            "created_by_user_id": None,
            "created_at": now,
            "last_triggered_at": None,
            "trigger_count": 0,
        }
    )
    return rules.find_one({"_id": result.inserted_id}) or {}


def _start_ingestion_run(
    tenant_id: str,
    now: datetime,
    *,
    demo_kind: str = "anomaly",
) -> ObjectId:
    result = get_ingestion_runs_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "source_type": DEMO_SOURCE_TYPE,
            "trigger": DEMO_TRIGGER,
            "frequency": "manual",
            "status": "running",
            "records_loaded": 0,
            "errors": [],
            "metadata": {"demo_kind": demo_kind},
            "created_at": now,
            "updated_at": now,
        }
    )
    return result.inserted_id


def _complete_ingestion_run(
    run_id: ObjectId,
    now: datetime,
    *,
    records_loaded: int = 1,
) -> None:
    get_ingestion_runs_collection().update_one(
        {"_id": run_id},
        {
            "$set": {
                "status": "completed",
                "records_loaded": records_loaded,
                "updated_at": now,
                "completed_at": now,
            }
        },
    )


def _extract_raw_record(
    tenant_id: str,
    site: dict[str, str],
    spike_multiplier: float,
    now: datetime,
    storage: ModelStorage,
) -> dict[str, Any]:
    latest = get_energy_data_collection().find_one(
        {"tenant_id": tenant_id, "measure_type": LOAD_CURVE_MEASURE},
        sort=[("timestamp", -1)],
    )
    if latest is None:
        raise RuntimeError("Training baseline was not created")
    first_timestamp = _ensure_utc(latest["timestamp"]) + timedelta(
        minutes=BASELINE_INTERVAL_MINUTES
    )
    peak = get_energy_data_collection().find_one(
        {"tenant_id": tenant_id, "measure_type": LOAD_CURVE_MEASURE},
        sort=[("energy_kwh", -1)],
    )
    peak_energy = float((peak or {}).get("energy_kwh") or 1.0)
    model_payload = _load_demo_model_payload(tenant_id, storage)
    for offset in range(48):
        timestamp = first_timestamp + timedelta(
            minutes=BASELINE_INTERVAL_MINUTES * offset
        )
        candidate = {
            "tenant_id": tenant_id,
            "meter": site["prm"],
            "site": site["site_id"],
            "site_label": site["site_label"],
            "observed_at": timestamp.isoformat(),
            "value_wh": round(peak_energy * spike_multiplier * 1000, 3),
            "interval_minutes": BASELINE_INTERVAL_MINUTES,
            "received_at": now.isoformat(),
        }
        if _model_flags_candidate(candidate, model_payload):
            return candidate
    raise RuntimeError(
        "The model did not classify any candidate spike as anomalous; "
        "review the tenant history"
    )


def _load_demo_model_payload(
    tenant_id: str,
    storage: ModelStorage,
) -> dict[str, Any]:
    blob_name = MODEL_BLOB_TEMPLATE.format(tenant_id=tenant_id)
    payload = joblib.load(io.BytesIO(storage.download_bytes(blob_name)))
    if not isinstance(payload, dict):
        raise RuntimeError("The tenant model payload is invalid")
    return payload


def _model_flags_candidate(
    raw_record: dict[str, Any],
    payload: dict[str, Any],
) -> bool:
    normalized = _transform_record(raw_record, ObjectId(), datetime.now(timezone.utc))
    dataset = build_feature_dataset([normalized])
    columns = [str(item) for item in payload.get("feature_columns", FEATURE_COLUMNS)]
    prediction = cast(Any, payload["model"]).predict(dataset.features[columns])
    return int(prediction[0]) == -1


def _transform_record(
    raw_record: dict[str, Any],
    run_id: ObjectId,
    now: datetime,
) -> dict[str, Any]:
    energy_kwh = float(raw_record["value_wh"]) / 1000
    interval_hours = float(raw_record["interval_minutes"]) / 60
    return {
        "tenant_id": raw_record["tenant_id"],
        "building_id": raw_record["site"],
        "site_id": raw_record["site"],
        "building_label": raw_record["site_label"],
        "site_label": raw_record["site_label"],
        "prm": raw_record["meter"],
        "source": "live_demo",
        "ingestion_run_id": run_id,
        "timestamp": datetime.fromisoformat(raw_record["observed_at"]),
        "energy_kwh": energy_kwh,
        "power_kw": energy_kwh / interval_hours,
        "measure_type": LOAD_CURVE_MEASURE,
        "direction": "CONS",
        "interval_minutes": int(raw_record["interval_minutes"]),
        "raw_payload": raw_record,
        "created_at": now,
        "updated_at": now,
    }


def _load_normalized_record(record: dict[str, Any]) -> str:
    result = get_energy_data_collection().insert_one(record)
    return serialize_mongo_id(result.inserted_id) or ""


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
