from __future__ import annotations

import io
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, cast

import joblib
import numpy as np
import pandas as pd
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..auth.service import CurrentUserContext
from ..core.azure import AzureBlobClient
from ..core.mongo import get_audit_logs_collection, get_energy_data_collection
from ..data_sources.service import resolve_tenant_id
from .enedis_mock import LOAD_CURVE_MEASURE
from .file_storage import LocalModelStorage, get_local_storage_root

MODEL_TYPE = "isolation_forest"
MODEL_VERSION = 1
MODEL_BLOB_TEMPLATE = "models/{tenant_id}/isolation_forest.joblib"
MIN_TRAINING_RECORDS = 24
FEATURE_COLUMNS = [
    "energy_kwh",
    "power_kw",
    "hour_sin",
    "hour_cos",
    "weekday_sin",
    "weekday_cos",
    "month_sin",
    "month_cos",
    "is_weekend",
    "site_index",
]


class ModelStorage(Protocol):
    """Storage adapter used to persist serialized ML models."""

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        """Persist bytes at the requested model path."""
        ...

    def download_bytes(self, blob_name: str) -> bytes:
        """Read bytes from the requested model path."""
        ...


class AzureModelStorage:
    """Persist trained models in Azure Blob Storage."""

    def __init__(self, client: AzureBlobClient | None = None) -> None:
        self._client = client or AzureBlobClient()

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        """Upload a serialized model blob, replacing the previous model."""
        container = self._client.get_container_client()
        blob_client = container.get_blob_client(blob_name)
        blob_client.upload_blob(data, overwrite=True)

    def download_bytes(self, blob_name: str) -> bytes:
        """Download a serialized model blob."""
        container = self._client.get_container_client()
        blob_client = container.get_blob_client(blob_name)
        return blob_client.download_blob().readall()


@dataclass(frozen=True)
class TrainingDataset:
    """Feature matrix and metadata used to train a tenant model."""

    features: pd.DataFrame
    records_trained: int
    building_count: int
    site_count: int
    start_timestamp: datetime
    end_timestamp: datetime


@dataclass(frozen=True)
class FeatureDataset:
    """Feature matrix aligned with the original valid energy records."""

    features: pd.DataFrame
    records: list[dict[str, Any]]


def train_isolation_forest_model(
    actor: CurrentUserContext,
    requested_tenant_id: str,
    storage: ModelStorage,
) -> dict[str, Any]:
    """Train and persist an Isolation Forest model for one tenant."""
    tenant_id = resolve_tenant_id(actor, requested_tenant_id)
    dataset = _build_training_dataset(tenant_id)
    trained_at = datetime.now(timezone.utc)
    model = _fit_model(dataset.features)
    blob_path = MODEL_BLOB_TEMPLATE.format(tenant_id=tenant_id)
    storage.upload_bytes(
        blob_path,
        _serialize_model(tenant_id, trained_at, model, dataset),
    )

    result = {
        "tenant_id": tenant_id,
        "model_type": MODEL_TYPE,
        "model_version": MODEL_VERSION,
        "model_blob_path": blob_path,
        "records_trained": dataset.records_trained,
        "building_count": dataset.building_count,
        "site_count": dataset.site_count,
        "feature_columns": FEATURE_COLUMNS,
        "start_timestamp": dataset.start_timestamp.isoformat(),
        "end_timestamp": dataset.end_timestamp.isoformat(),
        "trained_at": trained_at.isoformat(),
    }
    _record_training_audit(actor, tenant_id, result)
    return result


def get_model_storage() -> ModelStorage:
    """Return the default storage adapter used for serialized ML models."""
    local_root = get_local_storage_root()
    if local_root is not None:
        return LocalModelStorage(local_root)
    return AzureModelStorage()


def build_training_record_query(tenant_id: str) -> dict[str, Any]:
    """Return the normalized consumption records query used by ML jobs."""
    return _training_query(tenant_id)


def build_feature_dataset(records: list[dict[str, Any]]) -> FeatureDataset:
    """Build the Isolation Forest feature matrix from energy records."""
    if not records:
        return FeatureDataset(
            features=pd.DataFrame(columns=FEATURE_COLUMNS),
            records=[],
        )

    frame = pd.DataFrame.from_records(records)
    timestamps = pd.Series(
        pd.to_datetime(frame["timestamp"], errors="coerce", utc=True)
    )
    energy_values = pd.Series(pd.to_numeric(frame["energy_kwh"], errors="coerce"))
    power_values = _power_series(frame, energy_values)
    valid_rows = timestamps.notna() & energy_values.notna()
    frame = frame.loc[valid_rows].copy()
    timestamps = timestamps.loc[valid_rows]
    energy_values = energy_values.loc[valid_rows]
    power_values = power_values.loc[valid_rows]

    if frame.empty:
        return FeatureDataset(
            features=pd.DataFrame(columns=FEATURE_COLUMNS),
            records=[],
        )

    valid_records = [records[int(index)] for index in frame.index]
    features = _build_feature_matrix(frame, timestamps, energy_values, power_values)
    return FeatureDataset(features=features, records=valid_records)


def train_initial_isolation_forest_model(
    actor: CurrentUserContext,
    tenant_id: str,
    storage: ModelStorage | None = None,
) -> dict[str, Any]:
    """Train the initial tenant model without blocking tenant creation."""
    try:
        result = train_isolation_forest_model(
            actor,
            tenant_id,
            storage or get_model_storage(),
        )
    except HTTPException as exc:
        return {"status": "skipped", "reason": str(exc.detail)}
    except Exception:
        logging.exception("Initial ML training failed for tenant %s", tenant_id)
        return {
            "status": "skipped",
            "reason": "Initial model training could not be completed",
        }

    return {"status": "trained", **result}


def _fit_model(features: pd.DataFrame) -> Pipeline:
    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "isolation_forest",
                IsolationForest(
                    contamination=cast(Any, 0.05),
                    n_estimators=100,
                    random_state=42,
                    n_jobs=1,
                ),
            ),
        ]
    )
    model.fit(features)
    return model


def _training_query(tenant_id: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "$and": [
            {
                "$or": [
                    {"measure_type": LOAD_CURVE_MEASURE},
                    {"measure_type": {"$exists": False}},
                ]
            },
            {
                "$or": [
                    {"direction": "CONS"},
                    {"direction": {"$exists": False}},
                ]
            },
        ],
    }


def _load_training_records(tenant_id: str) -> list[dict[str, Any]]:
    projection = {
        "_id": 0,
        "timestamp": 1,
        "energy_kwh": 1,
        "power_kw": 1,
        "building_id": 1,
        "site_id": 1,
    }
    return list(
        get_energy_data_collection()
        .find(_training_query(tenant_id), projection)
        .sort("timestamp", 1)
    )


def _build_training_dataset(tenant_id: str) -> TrainingDataset:
    records = _load_training_records(tenant_id)
    if not records:
        _raise_not_enough_data()

    frame = pd.DataFrame.from_records(records)
    timestamps = pd.Series(
        pd.to_datetime(frame["timestamp"], errors="coerce", utc=True)
    )
    energy_values = pd.Series(pd.to_numeric(frame["energy_kwh"], errors="coerce"))
    power_values = _power_series(frame, energy_values)
    valid_rows = timestamps.notna() & energy_values.notna()
    frame = frame.loc[valid_rows].copy()
    timestamps = timestamps.loc[valid_rows]
    energy_values = energy_values.loc[valid_rows]
    power_values = power_values.loc[valid_rows]

    if len(frame) < MIN_TRAINING_RECORDS:
        _raise_not_enough_data()

    features = _build_feature_matrix(frame, timestamps, energy_values, power_values)
    start_timestamp = _to_datetime(timestamps.min())
    end_timestamp = _to_datetime(timestamps.max())
    return TrainingDataset(
        features=features,
        records_trained=len(features),
        building_count=_unique_count(frame, "building_id"),
        site_count=_unique_count(frame, "site_id"),
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
    )


def _raise_not_enough_data() -> None:
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"At least {MIN_TRAINING_RECORDS} valid energy records are required "
            "to train the model"
        ),
    )


def _power_series(frame: pd.DataFrame, energy_values: pd.Series) -> pd.Series:
    if "power_kw" not in frame:
        return energy_values.copy()

    power_values = pd.Series(pd.to_numeric(frame["power_kw"], errors="coerce"))
    return power_values.fillna(energy_values)


def _build_feature_matrix(
    frame: pd.DataFrame,
    timestamps: pd.Series,
    energy_values: pd.Series,
    power_values: pd.Series,
) -> pd.DataFrame:
    hour = timestamps.dt.hour + timestamps.dt.minute / 60
    weekday = timestamps.dt.weekday
    month = timestamps.dt.month
    site_codes = _site_codes(frame)
    features = pd.DataFrame(
        {
            "energy_kwh": energy_values.astype(float),
            "power_kw": power_values.astype(float),
            "hour_sin": np.sin(math.tau * hour / 24),
            "hour_cos": np.cos(math.tau * hour / 24),
            "weekday_sin": np.sin(math.tau * weekday / 7),
            "weekday_cos": np.cos(math.tau * weekday / 7),
            "month_sin": np.sin(math.tau * (month - 1) / 12),
            "month_cos": np.cos(math.tau * (month - 1) / 12),
            "is_weekend": (weekday >= 5).astype(float),
            "site_index": site_codes.astype(float),
        },
        columns=FEATURE_COLUMNS,
    )
    return features.fillna(0.0).astype(float)


def _site_codes(frame: pd.DataFrame) -> pd.Series:
    if "site_id" in frame:
        raw_sites = frame["site_id"]
    elif "building_id" in frame:
        raw_sites = frame["building_id"]
    else:
        raw_sites = pd.Series(["tenant"] * len(frame), index=frame.index)
    site_labels = raw_sites.fillna("tenant").astype(str)
    codes, _ = pd.factorize(site_labels, sort=True)
    return pd.Series(codes, index=frame.index)


def _unique_count(frame: pd.DataFrame, column: str) -> int:
    if column not in frame:
        return 0
    return int(cast(Any, frame[column].dropna().astype(str).nunique()))


def _to_datetime(value: Any) -> datetime:
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    parsed = pd.Timestamp(value)
    if not isinstance(parsed, pd.Timestamp) or pd.isna(parsed):
        raise ValueError("Invalid training timestamp")
    return parsed.to_pydatetime()


def _serialize_model(
    tenant_id: str,
    trained_at: datetime,
    model: Pipeline,
    dataset: TrainingDataset,
) -> bytes:
    payload = {
        "model_type": MODEL_TYPE,
        "model_version": MODEL_VERSION,
        "tenant_id": tenant_id,
        "trained_at": trained_at.isoformat(),
        "feature_columns": FEATURE_COLUMNS,
        "records_trained": dataset.records_trained,
        "building_count": dataset.building_count,
        "site_count": dataset.site_count,
        "start_timestamp": dataset.start_timestamp.isoformat(),
        "end_timestamp": dataset.end_timestamp.isoformat(),
        "model": model,
    }
    buffer = io.BytesIO()
    joblib.dump(payload, buffer)
    return buffer.getvalue()


def _parse_object_id(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except InvalidId:
        return None


def _record_training_audit(
    actor: CurrentUserContext,
    tenant_id: str,
    result: dict[str, Any],
) -> None:
    get_audit_logs_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "action": "ml.model_trained",
            "target_id": result["model_blob_path"],
            "actor_user_id": _parse_object_id(actor.user_id),
            "details": {
                "model_type": result["model_type"],
                "records_trained": result["records_trained"],
                "building_count": result["building_count"],
                "site_count": result["site_count"],
            },
            "created_at": datetime.now(timezone.utc),
        }
    )
