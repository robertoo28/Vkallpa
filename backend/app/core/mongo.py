from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from .constants import (
    ROLE_VKALLPA_ADMIN,
    USER_STATUS_ACTIVE,
    VKALLPA_ADMIN_MODULE_KEYS,
)
from .security import ensure_password_hash
from .settings import settings

_client: MongoClient | None = None
_database: Database | None = None
_initialized = False


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_database() -> Database:
    global _client, _database
    if _database is None:
        _client = MongoClient(settings.mongo_uri)
        _database = _client[settings.mongo_db_name]
    return _database


def get_users_collection() -> Collection:
    return get_database()["users"]


def get_companies_collection() -> Collection:
    return get_database()["companies"]


def get_audit_logs_collection() -> Collection:
    return get_database()["audit_logs"]


def get_email_outbox_collection() -> Collection:
    return get_database()["email_outbox"]


def get_password_reset_tokens_collection() -> Collection:
    return get_database()["password_reset_tokens"]


def get_oauth_states_collection() -> Collection:
    """Return one-use OAuth state records for authorization-code login."""
    return get_database()["oauth_states"]


def get_data_sources_collection() -> Collection:
    """Return the tenant data source configuration collection."""
    return get_database()["data_sources"]


def get_enedis_authorizations_collection() -> Collection:
    """Return the Enedis mock authorization collection."""
    return get_database()["enedis_authorizations"]


def get_enedis_usage_points_collection() -> Collection:
    """Return the Enedis mock usage point collection."""
    return get_database()["enedis_usage_points"]


def get_energy_data_collection() -> Collection:
    """Return the normalized energy data collection."""
    return get_database()["energy_data"]


def get_ingestion_runs_collection() -> Collection:
    """Return the ingestion run tracking collection."""
    return get_database()["ingestion_runs"]


def get_anomalies_collection() -> Collection:
    """Return the detected anomalies collection."""
    return get_database()["anomalies"]


def get_alert_rules_collection() -> Collection:
    """Return the tenant alert rule collection."""
    return get_database()["alert_rules"]


def get_notifications_collection() -> Collection:
    """Return the in-app notifications collection."""
    return get_database()["notifications"]


def get_reports_collection() -> Collection:
    """Return the generated reports collection."""
    return get_database()["reports"]


def initialize_database() -> None:
    global _initialized
    if _initialized:
        return

    db = get_database()
    users = db["users"]
    companies = db["companies"]
    audit_logs = db["audit_logs"]
    email_outbox = db["email_outbox"]
    password_reset_tokens = db["password_reset_tokens"]
    oauth_states = db["oauth_states"]
    data_sources = db["data_sources"]
    enedis_authorizations = db["enedis_authorizations"]
    enedis_usage_points = db["enedis_usage_points"]
    energy_data = db["energy_data"]
    ingestion_runs = db["ingestion_runs"]
    anomalies = db["anomalies"]
    alert_rules = db["alert_rules"]
    notifications = db["notifications"]
    reports = db["reports"]

    users.create_index(
        [("username", ASCENDING)],
        unique=True,
        name="users_username_unique",
    )
    users.create_index([("company_id", ASCENDING)], name="users_company_id_idx")
    companies.create_index(
        [("slug", ASCENDING)],
        unique=True,
        name="companies_slug_unique",
    )
    companies.create_index(
        [("tenant_id", ASCENDING)],
        unique=True,
        sparse=True,
        name="companies_tenant_id_unique",
    )
    audit_logs.create_index([("tenant_id", ASCENDING)], name="audit_logs_tenant_id_idx")
    audit_logs.create_index(
        [("actor_user_id", ASCENDING)],
        name="audit_logs_actor_user_id_idx",
    )
    audit_logs.create_index(
        [("created_at", ASCENDING)],
        name="audit_logs_created_at_idx",
    )
    email_outbox.create_index(
        [("recipient", ASCENDING)],
        name="email_outbox_recipient_idx",
    )
    email_outbox.create_index(
        [("created_at", ASCENDING)],
        name="email_outbox_created_at_idx",
    )
    password_reset_tokens.create_index(
        [("token_hash", ASCENDING)],
        unique=True,
        name="password_reset_token_hash_unique",
    )
    password_reset_tokens.create_index(
        [("user_id", ASCENDING)],
        name="password_reset_user_id_idx",
    )
    password_reset_tokens.create_index(
        [("expires_at", ASCENDING)],
        name="password_reset_expires_at_idx",
    )
    oauth_states.create_index(
        [("state_hash", ASCENDING)],
        unique=True,
        name="oauth_states_state_hash_unique",
    )
    oauth_states.create_index(
        [("expires_at", ASCENDING)],
        name="oauth_states_expires_at_idx",
    )
    oauth_states.create_index(
        [("provider", ASCENDING), ("used_at", ASCENDING)],
        name="oauth_states_provider_used_idx",
    )
    data_sources.create_index(
        [("tenant_id", ASCENDING)],
        unique=True,
        name="data_sources_tenant_id_unique",
    )
    enedis_authorizations.create_index(
        [("tenant_id", ASCENDING), ("prm", ASCENDING)],
        unique=True,
        name="enedis_authorizations_tenant_prm_unique",
    )
    enedis_usage_points.create_index(
        [("tenant_id", ASCENDING), ("prm", ASCENDING)],
        unique=True,
        name="enedis_usage_points_tenant_prm_unique",
    )
    enedis_usage_points.create_index(
        [("tenant_id", ASCENDING), ("building_id", ASCENDING)],
        name="enedis_usage_points_tenant_building_idx",
    )
    energy_data.create_index(
        [
            ("tenant_id", ASCENDING),
            ("prm", ASCENDING),
            ("timestamp", ASCENDING),
            ("measure_type", ASCENDING),
        ],
        unique=True,
        name="energy_data_tenant_prm_timestamp_measure_unique",
    )
    energy_data.create_index(
        [
            ("tenant_id", ASCENDING),
            ("building_id", ASCENDING),
            ("timestamp", ASCENDING),
        ],
        name="energy_data_tenant_building_timestamp_idx",
    )
    energy_data.create_index(
        [
            ("tenant_id", ASCENDING),
            ("site_id", ASCENDING),
            ("timestamp", ASCENDING),
        ],
        name="energy_data_tenant_site_timestamp_idx",
    )
    ingestion_runs.create_index(
        [("tenant_id", ASCENDING), ("created_at", ASCENDING)],
        name="ingestion_runs_tenant_created_at_idx",
    )
    anomalies.create_index(
        [("tenant_id", ASCENDING), ("energy_data_id", ASCENDING)],
        unique=True,
        name="anomalies_tenant_energy_data_unique",
    )
    anomalies.create_index(
        [
            ("tenant_id", ASCENDING),
            ("status", ASCENDING),
            ("severity", ASCENDING),
            ("timestamp", ASCENDING),
        ],
        name="anomalies_tenant_status_severity_timestamp_idx",
    )
    alert_rules.create_index(
        [
            ("tenant_id", ASCENDING),
            ("condition_type", ASCENDING),
            ("active", ASCENDING),
        ],
        name="alert_rules_tenant_condition_active_idx",
    )
    alert_rules.create_index(
        [("tenant_id", ASCENDING), ("created_at", ASCENDING)],
        name="alert_rules_tenant_created_at_idx",
    )
    notifications.create_index(
        [("tenant_id", ASCENDING), ("recipient", ASCENDING), ("read_at", ASCENDING)],
        name="notifications_tenant_recipient_read_idx",
    )
    notifications.create_index(
        [("recipient", ASCENDING), ("created_at", ASCENDING)],
        name="notifications_recipient_created_at_idx",
    )
    notifications.create_index(
        [
            ("tenant_id", ASCENDING),
            ("alert_rule_id", ASCENDING),
            ("recipient", ASCENDING),
            ("event_key", ASCENDING),
        ],
        unique=True,
        name="notifications_alert_event_recipient_unique",
    )
    reports.create_index(
        [("tenant_id", ASCENDING), ("created_at", ASCENDING)],
        name="reports_tenant_created_at_idx",
    )
    reports.create_index(
        [("tenant_id", ASCENDING), ("report_type", ASCENDING), ("format", ASCENDING)],
        name="reports_tenant_type_format_idx",
    )

    if users.count_documents({"deleted_at": None}) == 0:
        sync_bootstrap_admin()

    _initialized = True


def sync_bootstrap_admin() -> None:
    """Upsert the configured bootstrap administrator and current password hash."""
    now = _utcnow()
    get_users_collection().update_one(
        {"username": settings.bootstrap_admin_username},
        {
            "$set": {
                "full_name": "Bootstrap Admin",
                "password_hash": ensure_password_hash(
                    settings.bootstrap_admin_password_hash
                ),
                "role": ROLE_VKALLPA_ADMIN,
                "status": USER_STATUS_ACTIVE,
                "company_id": None,
                "module_permissions": VKALLPA_ADMIN_MODULE_KEYS,
                "allowed_building_ids": [],
                "updated_at": now,
                "deleted_at": None,
            },
            "$setOnInsert": {
                "created_by_user_id": None,
                "created_at": now,
            },
        },
        upsert=True,
    )


def close_database() -> None:
    global _client, _database, _initialized
    if _client is not None:
        _client.close()
    _client = None
    _database = None
    _initialized = False


def set_test_database(database: Database) -> None:
    global _client, _database, _initialized
    _client = None
    _database = database
    _initialized = False


def reset_database_state() -> None:
    close_database()


def serialize_mongo_id(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)
