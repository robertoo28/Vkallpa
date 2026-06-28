import io
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any

import mongomock
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from jose import jwt

from backend.app.auth.dependencies import get_data_repository
from backend.app.core.mongo import (
    get_audit_logs_collection,
    get_data_sources_collection,
    get_email_outbox_collection,
    get_enedis_usage_points_collection,
    get_energy_data_collection,
    get_ingestion_runs_collection,
    get_oauth_states_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.data_sources.scheduler import run_due_scheduled_syncs
from backend.app.main import app
from backend.app.services import enedis_mock, enedis_onboarding


class FakeRepo:
    def __init__(self) -> None:
        self._buildings = ["alpha.xlsx", "beta.xlsx", "gamma.xlsx"]
        self._blobs = [*self._buildings, "meter-data.csv", "notes.txt"]
        self._df = pd.DataFrame(
            {
                "Date": pd.date_range("2024-01-01", periods=48, freq="h"),
                "Energie_periode_kWh": [1.0] * 48,
                "Puissance_moyenne_kW": [2.0] * 48,
                "Batiment": ["alpha"] * 48,
            }
        )

    def list_blobs(self) -> list[str]:
        return self._blobs

    def download_blob_bytes(self, blob_name: str) -> bytes:
        if blob_name == "meter-data.csv":
            return self._df.to_csv(index=False).encode("utf-8")
        if blob_name in self._buildings:
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                self._df.to_excel(
                    writer,
                    index=False,
                    sheet_name="Donnees_Detaillees",
                )
            return buffer.getvalue()
        raise RuntimeError("Missing blob")

    def get_date_range(self, blob_name: str) -> tuple[str, str]:
        if blob_name not in self._buildings:
            raise RuntimeError("Missing blob")
        return ("2024-01-01", "2024-01-02")

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        if blob_name not in self._buildings:
            raise RuntimeError("Missing blob")
        return self._df.copy()


class EmptyReferencePopulation:
    """Population stub for tests that do not exercise Excel sampling."""

    def sample_usage_point_profile(
        self,
        tenant_id: str,
        company_name: str,
        index: int,
    ) -> None:
        return None


class FakeModelStorage:
    def __init__(self) -> None:
        self.uploads: dict[str, bytes] = {}

    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        self.uploads[blob_name] = data

    def download_bytes(self, blob_name: str) -> bytes:
        return self.uploads[blob_name]


class FailingModelStorage:
    def upload_bytes(self, blob_name: str, data: bytes) -> None:
        raise RuntimeError("Model storage unavailable")

    def download_bytes(self, blob_name: str) -> bytes:
        raise RuntimeError("Model storage unavailable")


@pytest.fixture
def client():
    database = mongomock.MongoClient()["vkallpa_test"]
    old_username = settings.bootstrap_admin_username
    old_password_hash = settings.bootstrap_admin_password_hash
    old_jwt_secret = settings.jwt_secret

    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"

    reset_database_state()
    set_test_database(database)
    app.dependency_overrides[get_data_repository] = lambda: FakeRepo()

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    reset_database_state()
    settings.bootstrap_admin_username = old_username
    settings.bootstrap_admin_password_hash = old_password_hash
    settings.jwt_secret = old_jwt_secret


def login(client: TestClient, username: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def configure_google_oauth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "oauth_google_client_id", "google-client")
    monkeypatch.setattr(settings, "oauth_google_client_secret", "google-secret")
    monkeypatch.setattr(settings, "oauth_google_authorize_url", "https://idp/auth")
    monkeypatch.setattr(settings, "oauth_google_token_url", "https://idp/token")
    monkeypatch.setattr(settings, "oauth_google_userinfo_url", "https://idp/userinfo")
    monkeypatch.setattr(settings, "oauth_google_scopes", "openid email profile")


def build_test_token(
    user_id: str,
    tenant_id: str | None,
    role: str,
    expires_delta: timedelta,
    token_type: str = "access",
) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": user_id,
            "user_id": user_id,
            "tenant_id": tenant_id,
            "role": role,
            "type": token_type,
            "iat": int(now.timestamp()),
            "exp": now + expires_delta,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def test_bootstrap_admin_can_login_and_fetch_profile(client: TestClient):
    login_payload = login(client, "admin", "admin")
    assert login_payload["user"]["role"] == "vkallpa_admin"
    assert "admin-companies" in login_payload["user"]["module_permissions"]
    assert login_payload["refresh_token"]

    me_response = client.get(
        "/api/v1/auth/me",
        headers=auth_headers(login_payload["access_token"]),
    )
    assert me_response.status_code == 200
    assert me_response.json()["username"] == "admin"


def test_login_accepts_email_and_returns_jwt_claims(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "jwt-power",
            "name": "JWT Power",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "jwt-admin@example.com",
            "admin_full_name": "JWT Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "jwt-admin@example.com", "password": "secret1"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    claims = jwt.decode(
        payload["access_token"],
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
    )
    assert claims["type"] == "access"
    assert claims["user_id"] == payload["user"]["id"]
    assert claims["tenant_id"] == "jwt-power"
    assert claims["role"] == "company_admin"
    assert payload["refresh_token"]
    assert payload["refresh_expires_in"] > payload["expires_in"]

    refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": payload["refresh_token"]},
    )
    assert refresh.status_code == 200, refresh.text
    assert refresh.json()["user"]["username"] == "jwt-admin@example.com"


def test_oauth_provider_list_returns_configured_providers(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_google_oauth(monkeypatch)

    response = client.get("/api/v1/auth/oauth/providers")

    assert response.status_code == 200, response.text
    assert response.json()["items"] == [{"id": "google", "label": "Google"}]


def test_oauth_start_stores_state_and_authorization_url(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_google_oauth(monkeypatch)
    redirect_uri = "http://127.0.0.1:5173/login/oauth/callback/google"

    response = client.post(
        "/api/v1/auth/oauth/google/start",
        json={"redirect_uri": redirect_uri},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["provider"] == "google"
    assert payload["state"]
    assert "https://idp/auth?" in payload["authorization_url"]
    assert "client_id=google-client" in payload["authorization_url"]

    state_doc = get_oauth_states_collection().find_one({"provider": "google"})
    assert state_doc is not None
    assert state_doc["redirect_uri"] == redirect_uri
    assert state_doc["used_at"] is None


def test_oauth_start_rejects_untrusted_redirect_uri(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_google_oauth(monkeypatch)

    response = client.post(
        "/api/v1/auth/oauth/google/start",
        json={"redirect_uri": "https://evil.test/login/oauth/callback/google"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid OAuth redirect URI"


def test_oauth_callback_returns_internal_session_for_registered_email(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_google_oauth(monkeypatch)
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])
    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "oauth-power",
            "name": "OAuth Power",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "oauth-admin@example.com",
            "admin_full_name": "OAuth Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    redirect_uri = "http://127.0.0.1:5173/login/oauth/callback/google"
    start = client.post(
        "/api/v1/auth/oauth/google/start",
        json={"redirect_uri": redirect_uri},
    )
    assert start.status_code == 200, start.text
    state = start.json()["state"]
    token_requests: list[dict[str, str]] = []

    def fake_post_form_json(url: str, data: dict[str, str]) -> dict[str, str]:
        token_requests.append({"url": url, **data})
        return {"access_token": "provider-access-token"}

    def fake_get_json(url: str, access_token: str) -> dict[str, object]:
        assert url == "https://idp/userinfo"
        assert access_token == "provider-access-token"
        return {"email": "oauth-admin@example.com", "email_verified": True}

    monkeypatch.setattr("backend.app.auth.oauth._post_form_json", fake_post_form_json)
    monkeypatch.setattr("backend.app.auth.oauth._get_json", fake_get_json)

    response = client.post(
        "/api/v1/auth/oauth/google/callback",
        json={"code": "oauth-code", "state": state},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["user"]["username"] == "oauth-admin@example.com"
    assert payload["user"]["company"]["tenant_id"] == "oauth-power"
    assert payload["refresh_token"]
    assert token_requests[0]["redirect_uri"] == redirect_uri

    state_doc = get_oauth_states_collection().find_one({"provider": "google"})
    assert state_doc is not None
    assert state_doc["used_at"] is not None

    audit_log = get_audit_logs_collection().find_one(
        {"tenant_id": "oauth-power", "action": "auth.oauth_login"}
    )
    assert audit_log is not None
    assert audit_log["details"]["provider"] == "google"


def test_oauth_callback_rejects_unregistered_email(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_google_oauth(monkeypatch)
    start = client.post(
        "/api/v1/auth/oauth/google/start",
        json={
            "redirect_uri": "http://127.0.0.1:5173/login/oauth/callback/google",
        },
    )
    assert start.status_code == 200, start.text

    monkeypatch.setattr(
        "backend.app.auth.oauth._post_form_json",
        lambda _url, _data: {"access_token": "provider-access-token"},
    )
    monkeypatch.setattr(
        "backend.app.auth.oauth._get_json",
        lambda _url, _token: {"email": "missing@example.com"},
    )

    response = client.post(
        "/api/v1/auth/oauth/google/callback",
        json={"code": "oauth-code", "state": start.json()["state"]},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "OAuth user is not registered"


def test_login_rejects_incorrect_credentials(client: TestClient):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_expired_token_is_rejected(client: TestClient):
    admin = login(client, "admin", "admin")
    expired_token = build_test_token(
        user_id=admin["user"]["id"],
        tenant_id=None,
        role="vkallpa_admin",
        expires_delta=timedelta(minutes=-1),
    )

    response = client.get(
        "/api/v1/auth/me",
        headers=auth_headers(expired_token),
    )

    assert response.status_code == 401


def test_token_with_incorrect_tenant_is_rejected(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "tenant-token",
            "name": "Tenant Token",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "tenant-token-admin",
            "admin_full_name": "Tenant Token Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    tenant_admin = login(client, "tenant-token-admin", "secret1")
    wrong_tenant_token = build_test_token(
        user_id=tenant_admin["user"]["id"],
        tenant_id="other-tenant",
        role="company_admin",
        expires_delta=timedelta(minutes=5),
    )

    response = client.get(
        "/api/v1/auth/me",
        headers=auth_headers(wrong_tenant_token),
    )

    assert response.status_code == 401


def test_create_tenant_generates_initial_admin_and_audit_log(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    response = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "green-power",
            "name": "Green Power",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "green-admin",
            "admin_full_name": "Green Admin",
            "admin_password": "secret1",
        },
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["tenant_id"] == "green-power"
    assert payload["initial_admin"]["username"] == "green-admin"
    assert payload["user_count"] == 1

    tenant_admin = login(client, "green-admin", "secret1")
    assert tenant_admin["user"]["role"] == "company_admin"
    assert tenant_admin["user"]["company"]["id"] == payload["id"]

    audit_actions = {
        item["action"]
        for item in get_audit_logs_collection().find({"tenant_id": "green-power"})
    }
    assert {"tenant.created", "tenant.admin_created"} <= audit_actions


def test_create_tenant_rejects_duplicate_tenant_id(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    first = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "duplicate-tenant",
            "name": "Duplicate Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "duplicate-admin",
            "admin_full_name": "Duplicate Admin",
            "admin_password": "secret1",
        },
    )
    assert first.status_code == 201, first.text

    second = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "duplicate-tenant",
            "name": "Duplicate Tenant 2",
            "allowed_building_ids": ["beta.xlsx"],
            "admin_username": "duplicate-admin-2",
            "admin_full_name": "Duplicate Admin 2",
            "admin_password": "secret2",
        },
    )
    assert second.status_code == 409
    assert second.json()["detail"] == "Tenant ID already exists"


def test_update_tenant_records_audit_log(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    created = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "audit-power",
            "name": "Audit Power",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "audit-admin",
            "admin_full_name": "Audit Admin",
            "admin_password": "secret1",
        },
    )
    assert created.status_code == 201, created.text

    updated = client.put(
        "/api/v1/tenants/audit-power",
        headers=admin_headers,
        json={
            "tenant_id": "audit-power",
            "name": "Audit Power Updated",
            "status": "inactive",
            "allowed_building_ids": ["beta.xlsx"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Audit Power Updated"
    assert updated.json()["status"] == "inactive"

    audit_log = get_audit_logs_collection().find_one(
        {"tenant_id": "audit-power", "action": "tenant.updated"}
    )
    assert audit_log is not None
    assert audit_log["details"]["changes"]["status"]["new"] == "inactive"


def test_update_tenant_config_validates_categories_and_records_audit_log(
    client: TestClient,
):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    created = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "config-power",
            "name": "Config Power",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "config-admin",
            "admin_full_name": "Config Admin",
            "admin_password": "secret1",
        },
    )
    assert created.status_code == 201, created.text

    updated = client.patch(
        "/api/v1/tenants/config-power/config",
        headers=admin_headers,
        json={
            "general": {"timezone": "America/Lima", "language": "es"},
            "energy": {"tariff_per_kwh": 0.18},
            "reports": {"default_period": "weekly"},
        },
    )
    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["general"]["timezone"] == "America/Lima"
    assert payload["energy"]["tariff_per_kwh"] == 0.18
    assert payload["reports"]["default_period"] == "weekly"

    audit_log = get_audit_logs_collection().find_one(
        {"tenant_id": "config-power", "action": "tenant.config_updated"}
    )
    assert audit_log is not None
    assert audit_log["details"]["changes"]["energy"]["tariff_per_kwh"] == {
        "old": 0.12,
        "new": 0.18,
    }

    invalid_category = client.patch(
        "/api/v1/tenants/config-power/config",
        headers=admin_headers,
        json={"billing": {"enabled": True}},
    )
    assert invalid_category.status_code == 422

    invalid_value = client.patch(
        "/api/v1/tenants/config-power/config",
        headers=admin_headers,
        json={"energy": {"tariff_per_kwh": -1}},
    )
    assert invalid_value.status_code == 422


def test_company_admin_updates_only_own_tenant_config(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    own_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "own-tenant",
            "name": "Own Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "own-admin",
            "admin_full_name": "Own Admin",
            "admin_password": "secret1",
        },
    )
    assert own_tenant.status_code == 201, own_tenant.text

    other_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "other-tenant",
            "name": "Other Tenant",
            "allowed_building_ids": ["beta.xlsx"],
            "admin_username": "other-admin",
            "admin_full_name": "Other Admin",
            "admin_password": "secret2",
        },
    )
    assert other_tenant.status_code == 201, other_tenant.text

    company_admin = login(client, "own-admin", "secret1")
    company_admin_headers = auth_headers(company_admin["access_token"])

    own_update = client.patch(
        "/api/v1/tenants/own-tenant/config",
        headers=company_admin_headers,
        json={"alerts": {"enabled": False}},
    )
    assert own_update.status_code == 200, own_update.text
    assert own_update.json()["alerts"]["enabled"] is False

    forbidden = client.patch(
        "/api/v1/tenants/other-tenant/config",
        headers=company_admin_headers,
        json={"alerts": {"enabled": False}},
    )
    assert forbidden.status_code == 403


def build_data_source_payload(
    tenant_id: str | None,
    container_name: str = "energy-data",
) -> dict:
    return {
        "tenant_id": tenant_id,
        "source_type": "azure_blob",
        "name": "Azure Blob Storage",
        "container_name": container_name,
        "blob_prefix": "",
        "default_sheet_name": "Donnees_Detaillees",
        "field_mapping": {
            "timestamp": "Date",
            "energy_kwh": "Energie_periode_kWh",
            "power_kw": "Puissance_moyenne_kW",
            "site": "Batiment",
        },
    }


def build_enedis_source_payload(
    tenant_id: str | None,
    prm: str = "12345678901234",
    building_id: str = "enedis-campus-a",
    status: str = "active",
) -> dict:
    return {
        "tenant_id": tenant_id,
        "source_type": "enedis_mock",
        "name": "Enedis",
        "container_name": None,
        "blob_prefix": None,
        "default_sheet_name": None,
        "sync_frequency": "daily",
        "connection_status": "connected",
        "field_mapping": {
            "timestamp": "Date",
            "energy_kwh": "Energie_periode_kWh",
            "power_kw": "Puissance_moyenne_kW",
            "site": "Batiment",
        },
        "usage_points": [
            {
                "prm": prm,
                "building_id": building_id,
                "label": "Campus Enedis A",
                "authorization_status": status,
                "meter_type": "Linky",
                "segment": "C5",
                "subscribed_power_kva": 36,
                "address": "1 Rue Enedis",
            }
        ],
    }


def test_data_source_config_is_associated_with_tenant(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "source-tenant",
            "name": "Source Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "source-admin@example.com",
            "admin_full_name": "Source Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    response = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_data_source_payload("source-tenant"),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tenant_id"] == "source-tenant"
    assert payload["container_name"] == "energy-data"
    assert payload["field_mapping"]["timestamp"] == "Date"

    fetched = client.get(
        "/api/v1/data-sources?tenant_id=source-tenant",
        headers=admin_headers,
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == payload["id"]


def test_company_admin_manages_only_own_data_source(client: TestClient) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    own_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "own-source",
            "name": "Own Source",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "own-source-admin@example.com",
            "admin_full_name": "Own Source Admin",
            "admin_password": "secret1",
        },
    )
    assert own_tenant.status_code == 201, own_tenant.text

    other_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "other-source",
            "name": "Other Source",
            "allowed_building_ids": ["beta.xlsx"],
            "admin_username": "other-source-admin@example.com",
            "admin_full_name": "Other Source Admin",
            "admin_password": "secret2",
        },
    )
    assert other_tenant.status_code == 201, other_tenant.text

    company_admin = login(client, "own-source-admin@example.com", "secret1")
    company_admin_headers = auth_headers(company_admin["access_token"])

    own_update = client.put(
        "/api/v1/data-sources",
        headers=company_admin_headers,
        json=build_data_source_payload("own-source"),
    )
    assert own_update.status_code == 200, own_update.text
    assert own_update.json()["tenant_id"] == "own-source"

    forbidden = client.get(
        "/api/v1/data-sources?tenant_id=other-source",
        headers=company_admin_headers,
    )
    assert forbidden.status_code == 403


def test_data_source_files_and_preview_validation(client: TestClient) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "preview-source",
            "name": "Preview Source",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "preview-source-admin@example.com",
            "admin_full_name": "Preview Source Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_data_source_payload("preview-source"),
    )
    assert saved.status_code == 200, saved.text

    files = client.get(
        "/api/v1/data-sources/files?tenant_id=preview-source",
        headers=admin_headers,
    )
    assert files.status_code == 200, files.text
    assert {item["name"] for item in files.json()["items"]} == {
        "alpha.xlsx",
        "beta.xlsx",
        "gamma.xlsx",
        "meter-data.csv",
    }

    valid_preview = client.post(
        "/api/v1/data-sources/preview",
        headers=admin_headers,
        json={
            "tenant_id": "preview-source",
            "blob_name": "meter-data.csv",
        },
    )
    assert valid_preview.status_code == 200, valid_preview.text
    assert valid_preview.json()["is_valid"] is True
    assert valid_preview.json()["rows"][0]["Batiment"] == "alpha"

    invalid_preview = client.post(
        "/api/v1/data-sources/preview",
        headers=admin_headers,
        json={
            "tenant_id": "preview-source",
            "blob_name": "meter-data.csv",
            "field_mapping": {
                "timestamp": "Date",
                "energy_kwh": "Missing energy",
            },
        },
    )
    assert invalid_preview.status_code == 200, invalid_preview.text
    assert invalid_preview.json()["is_valid"] is False
    assert invalid_preview.json()["validation_errors"] == [
        {
            "field": "energy_kwh",
            "column": "Missing energy",
            "message": "Mapped column was not found in the file",
            "invalid_count": None,
        }
    ]


def test_enedis_source_syncs_mock_data_to_mongo(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scoring_calls: list[tuple[str, str]] = []

    def fake_score_completed_sync(tenant_id: str, run_id: Any) -> dict[str, Any]:
        scoring_calls.append((tenant_id, str(run_id)))
        return {
            "status": "completed",
            "tenant_id": tenant_id,
            "ingestion_run_id": str(run_id),
            "scored_records": 48,
            "anomalies_detected": 1,
        }

    monkeypatch.setattr(enedis_mock, "_score_completed_sync", fake_score_completed_sync)

    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-tenant",
            "name": "Enedis Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "enedis-admin@example.com",
            "admin_full_name": "Enedis Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload("enedis-tenant"),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["source_type"] == "enedis_mock"
    assert saved.json()["usage_points"][0]["prm"] == "12345678901234"

    sync = client.post(
        "/api/v1/data-sources/sync",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-tenant",
            "start_date": "2024-01-01",
            "end_date": "2024-01-01",
        },
    )
    assert sync.status_code == 200, sync.text
    sync_payload = sync.json()
    assert sync_payload["records_loaded"] > 0
    assert scoring_calls[0][0] == "enedis-tenant"
    assert sync_payload["anomaly_scoring"] == {
        "status": "completed",
        "tenant_id": "enedis-tenant",
        "ingestion_run_id": scoring_calls[0][1],
        "scored_records": 48,
        "anomalies_detected": 1,
    }

    energy_count = get_energy_data_collection().count_documents(
        {"tenant_id": "enedis-tenant", "building_id": "enedis-campus-a"}
    )
    assert energy_count == sync_payload["records_loaded"]
    energy_doc = get_energy_data_collection().find_one(
        {"tenant_id": "enedis-tenant", "building_id": "enedis-campus-a"}
    )
    assert energy_doc is not None
    assert energy_doc["site_id"] == "enedis-campus-a"

    history = client.get(
        "/api/v1/data-sources/sync/history?tenant_id=enedis-tenant",
        headers=admin_headers,
    )
    assert history.status_code == 200, history.text
    history_item = history.json()["items"][0]
    assert history_item["status"] == "completed"
    assert history_item["trigger"] == "manual"
    assert history_item["records_loaded"] == sync_payload["records_loaded"]

    second_sync = client.post(
        "/api/v1/data-sources/sync",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-tenant",
            "start_date": "2024-01-01",
            "end_date": "2024-01-01",
        },
    )
    assert second_sync.status_code == 200, second_sync.text
    assert second_sync.json()["records_loaded"] == 0
    assert (
        get_energy_data_collection().count_documents(
            {"tenant_id": "enedis-tenant", "building_id": "enedis-campus-a"}
        )
        == energy_count
    )

    company_admin = login(client, "enedis-admin@example.com", "secret1")
    company_admin_headers = auth_headers(company_admin["access_token"])

    admin_buildings = client.get(
        "/api/v1/buildings?tenant_id=enedis-tenant",
        headers=admin_headers,
    )
    assert admin_buildings.status_code == 200, admin_buildings.text
    assert admin_buildings.json()["items"] == [
        {"id": "enedis-campus-a", "label": "Campus Enedis A"}
    ]

    buildings = client.get("/api/v1/buildings", headers=company_admin_headers)
    assert buildings.status_code == 200, buildings.text
    assert buildings.json()["items"] == [
        {"id": "enedis-campus-a", "label": "Campus Enedis A"}
    ]

    date_range = client.get(
        "/api/v1/buildings/enedis-campus-a/range",
        headers=company_admin_headers,
    )
    assert date_range.status_code == 200, date_range.text
    assert date_range.json() == {"min_date": "2024-01-01", "max_date": "2024-01-01"}

    accueil = client.get("/api/v1/accueil/summary", headers=company_admin_headers)
    assert accueil.status_code == 200, accueil.text
    accueil_payload = accueil.json()
    assert accueil_payload["total_annual_kwh"] > 0
    assert accueil_payload["table"][0] == {
        "building": "Campus Enedis A",
        "consumption_kwh": pytest.approx(accueil_payload["total_annual_kwh"]),
        "level": 0,
        "type": "parent",
    }
    assert len(accueil_payload["table"]) == 6
    assert {item["type"] for item in accueil_payload["table"][1:]} == {"child"}
    assert any(
        item["building"] == "Campus Enedis A - Compteur CVC"
        for item in accueil_payload["table"]
    )

    parc = client.get("/api/v1/dashboard-multi/summary", headers=company_admin_headers)
    assert parc.status_code == 200, parc.text
    parc_payload = parc.json()
    assert parc_payload["kpis"]["total_kwh"] > 0
    assert parc_payload["charts"]["consumption_by_building"] == [
        {
            "batiment": "Campus Enedis A",
            "kwh": pytest.approx(parc_payload["kpis"]["total_kwh"]),
        }
    ]
    assert parc_payload["charts"]["usage_distribution"] == [
        {
            "usage": "Consommation generale",
            "kwh": pytest.approx(parc_payload["kpis"]["total_kwh"]),
        }
    ]
    assert parc_payload["charts"]["fluid_distribution"] == [
        {
            "fluide": "Electricite",
            "kwh": pytest.approx(parc_payload["kpis"]["total_kwh"]),
        }
    ]

    filtered_parc = client.get(
        (
            "/api/v1/dashboard-multi/summary?"
            "site_id=enedis-campus-a&energy_type=electricity&"
            "date_from=2024-01-01&date_to=2024-01-01"
        ),
        headers=company_admin_headers,
    )
    assert filtered_parc.status_code == 200, filtered_parc.text
    assert filtered_parc.json()["kpis"]["total_kwh"] == pytest.approx(
        parc_payload["kpis"]["total_kwh"]
    )

    gas_parc = client.get(
        "/api/v1/dashboard-multi/summary?energy_type=gas",
        headers=company_admin_headers,
    )
    assert gas_parc.status_code == 200, gas_parc.text
    assert gas_parc.json()["table"] == []


def test_tenant_creation_seeds_varied_enedis_mock_consumption(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    fake_model_storage = FakeModelStorage()
    monkeypatch.setattr(
        enedis_onboarding,
        "load_reference_population",
        lambda: EmptyReferencePopulation(),
    )
    monkeypatch.setattr(
        "backend.app.services.ml_training.get_model_storage",
        lambda: fake_model_storage,
    )

    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    first_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "seeded-enedis-one",
            "name": "Seeded Enedis One",
            "admin_username": "seeded-one-admin@example.com",
            "admin_full_name": "Seeded One Admin",
            "admin_password": "secret1",
            "enedis_mock": {
                "enabled": True,
                "building_count": 2,
                "initial_sync_days": 1,
                "sync_frequency": "daily",
            },
        },
    )
    assert first_tenant.status_code == 201, first_tenant.text

    second_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "seeded-enedis-two",
            "name": "Seeded Enedis Two",
            "admin_username": "seeded-two-admin@example.com",
            "admin_full_name": "Seeded Two Admin",
            "admin_password": "secret1",
            "enedis_mock": {
                "enabled": True,
                "building_count": 2,
                "initial_sync_days": 1,
                "sync_frequency": "daily",
            },
        },
    )
    assert second_tenant.status_code == 201, second_tenant.text

    first_payload = first_tenant.json()
    assert first_payload["ml_training"]["status"] == "trained"
    assert first_payload["ml_training"]["model_blob_path"] == (
        "models/seeded-enedis-one/isolation_forest.joblib"
    )
    assert first_payload["ml_training"]["records_trained"] == 96
    assert (
        "models/seeded-enedis-one/isolation_forest.joblib" in fake_model_storage.uploads
    )
    first_buildings = first_payload["allowed_building_ids"]
    assert len(first_buildings) == 2
    assert all(
        building.startswith("seeded-enedis-one-") for building in first_buildings
    )

    source = get_data_sources_collection().find_one({"tenant_id": "seeded-enedis-one"})
    assert source is not None
    assert source["source_type"] == "enedis_mock"
    assert source["name"] == "Enedis"

    first_points = list(
        get_enedis_usage_points_collection()
        .find({"tenant_id": "seeded-enedis-one"})
        .sort("building_id", 1)
    )
    second_points = list(
        get_enedis_usage_points_collection()
        .find({"tenant_id": "seeded-enedis-two"})
        .sort("building_id", 1)
    )
    assert len(first_points) == 2
    assert len(second_points) == 2
    assert {point["prm"] for point in first_points} != {
        point["prm"] for point in second_points
    }
    assert {point["label"] for point in first_points} != {
        point["label"] for point in second_points
    }

    run = get_ingestion_runs_collection().find_one(
        {"tenant_id": "seeded-enedis-one"},
        sort=[("created_at", -1)],
    )
    assert run is not None
    assert run["status"] == "completed"
    expected_records = sum(
        340 if point.get("reference_profile") else 290 for point in first_points
    )
    assert run["records_loaded"] == expected_records
    assert (
        get_energy_data_collection().count_documents({"tenant_id": "seeded-enedis-one"})
        == expected_records
    )
    ml_audit_log = get_audit_logs_collection().find_one(
        {"tenant_id": "seeded-enedis-one", "action": "ml.model_trained"}
    )
    assert ml_audit_log is not None
    assert ml_audit_log["details"]["records_trained"] == 96

    company_admin = login(client, "seeded-one-admin@example.com", "secret1")
    company_headers = auth_headers(company_admin["access_token"])
    buildings = client.get("/api/v1/buildings", headers=company_headers)
    assert buildings.status_code == 200, buildings.text
    assert {item["id"] for item in buildings.json()["items"]} == set(first_buildings)

    expected_date = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    date_range = client.get(
        f"/api/v1/buildings/{first_buildings[0]}/range",
        headers=company_headers,
    )
    assert date_range.status_code == 200, date_range.text
    assert date_range.json() == {"min_date": expected_date, "max_date": expected_date}


def test_tenant_creation_does_not_fail_when_initial_ml_training_fails(
    client: TestClient,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        enedis_onboarding,
        "load_reference_population",
        lambda: EmptyReferencePopulation(),
    )
    monkeypatch.setattr(
        "backend.app.services.ml_training.get_model_storage",
        lambda: FailingModelStorage(),
    )

    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    response = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "ml-storage-fallback",
            "name": "ML Storage Fallback",
            "admin_username": "ml-storage-admin@example.com",
            "admin_full_name": "ML Storage Admin",
            "admin_password": "secret1",
            "enedis_mock": {
                "enabled": True,
                "building_count": 1,
                "initial_sync_days": 1,
                "sync_frequency": "daily",
            },
        },
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["tenant_id"] == "ml-storage-fallback"
    assert payload["ml_training"] == {
        "status": "skipped",
        "reason": "Initial model training could not be completed",
        "model_type": None,
        "model_version": None,
        "model_blob_path": None,
        "records_trained": None,
        "trained_at": None,
    }
    assert (
        get_energy_data_collection().count_documents(
            {"tenant_id": "ml-storage-fallback"}
        )
        > 0
    )
    assert (
        get_audit_logs_collection().count_documents(
            {"tenant_id": "ml-storage-fallback", "action": "ml.model_trained"}
        )
        == 0
    )


def test_analytics_kpis_use_tenant_config_and_period(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "kpi-tenant",
            "name": "KPI Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "kpi-admin@example.com",
            "admin_full_name": "KPI Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    config = client.patch(
        "/api/v1/tenants/kpi-tenant/config",
        headers=admin_headers,
        json={
            "energy": {
                "tariff_per_kwh": 0.2,
                "carbon_factor_kg_per_kwh": 0.5,
                "energy_unit": "MWh",
            }
        },
    )
    assert config.status_code == 200, config.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload(
            "kpi-tenant",
            building_id="kpi-building",
        ),
    )
    assert saved.status_code == 200, saved.text

    sync = client.post(
        "/api/v1/data-sources/sync",
        headers=admin_headers,
        json={
            "tenant_id": "kpi-tenant",
            "start_date": "2024-01-01",
            "end_date": "2024-01-02",
        },
    )
    assert sync.status_code == 200, sync.text

    company_admin = login(client, "kpi-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/kpis?start_date=2024-01-01&end_date=2024-01-01",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    expected_total = sum(
        float(doc["energy_kwh"])
        for doc in get_energy_data_collection().find(
            {
                "tenant_id": "kpi-tenant",
                "building_id": "kpi-building",
                "measure_type": "daily_consumption",
            }
        )
        if doc["timestamp"].date().isoformat() == "2024-01-01"
    )
    assert payload["source"] == "enedis_mock"
    assert payload["period"] == {
        "start_date": "2024-01-01",
        "end_date": "2024-01-01",
    }
    assert payload["energy_unit"] == "MWh"
    assert payload["building_count"] == 1
    assert payload["total_consumption_kwh"] == pytest.approx(expected_total)
    assert payload["display_consumption"] == pytest.approx(expected_total / 1000)
    assert payload["estimated_cost"] == pytest.approx(expected_total * 0.2)
    assert payload["carbon_tco2e"] == pytest.approx(expected_total * 0.5 / 1000)

    two_day_response = client.get(
        "/api/v1/analytics/kpis?start_date=2024-01-01&end_date=2024-01-02",
        headers=auth_headers(company_admin["access_token"]),
    )
    assert two_day_response.status_code == 200, two_day_response.text
    assert (
        two_day_response.json()["total_consumption_kwh"]
        > payload["total_consumption_kwh"]
    )

    filtered_response = client.get(
        (
            "/api/v1/analytics/kpis?"
            "site_id=kpi-building&energy_type=electricity&"
            "date_from=2024-01-01&date_to=2024-01-01"
        ),
        headers=auth_headers(company_admin["access_token"]),
    )
    assert filtered_response.status_code == 200, filtered_response.text
    assert filtered_response.json()["total_consumption_kwh"] == pytest.approx(
        expected_total
    )

    gas_response = client.get(
        "/api/v1/analytics/kpis?energy_type=gas",
        headers=auth_headers(company_admin["access_token"]),
    )
    assert gas_response.status_code == 200, gas_response.text
    assert gas_response.json()["total_consumption_kwh"] == 0.0

    invalid_response = client.get(
        "/api/v1/analytics/kpis?energy_type=water",
        headers=auth_headers(company_admin["access_token"]),
    )
    assert invalid_response.status_code == 400


def test_analytics_kpis_rejects_cross_tenant_access(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    own_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "own-kpi",
            "name": "Own KPI",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "own-kpi-admin@example.com",
            "admin_full_name": "Own KPI Admin",
            "admin_password": "secret1",
        },
    )
    assert own_tenant.status_code == 201, own_tenant.text

    other_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "other-kpi",
            "name": "Other KPI",
            "allowed_building_ids": ["beta.xlsx"],
            "admin_username": "other-kpi-admin@example.com",
            "admin_full_name": "Other KPI Admin",
            "admin_password": "secret1",
        },
    )
    assert other_tenant.status_code == 201, other_tenant.text

    company_admin = login(client, "own-kpi-admin@example.com", "secret1")
    forbidden = client.get(
        "/api/v1/analytics/kpis?tenant_id=other-kpi",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert forbidden.status_code == 403


def test_analytics_kpis_falls_back_to_repository_data(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "repo-kpi",
            "name": "Repository KPI",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "repo-kpi-admin@example.com",
            "admin_full_name": "Repository KPI Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    company_admin = login(client, "repo-kpi-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/kpis?start_date=2024-01-01&end_date=2024-01-01",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["source"] == "repository"
    assert payload["total_consumption_kwh"] == pytest.approx(24.0)
    assert payload["estimated_cost"] == pytest.approx(2.88)
    assert payload["carbon_tco2e"] == pytest.approx(0.006)


def test_analytics_heatmap_builds_repository_sites(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "repo-heatmap",
            "name": "Repository Heatmap",
            "allowed_building_ids": ["alpha.xlsx", "beta.xlsx"],
            "admin_username": "repo-heatmap-admin@example.com",
            "admin_full_name": "Repository Heatmap Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    company_admin = login(client, "repo-heatmap-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/heatmap?start_date=2024-01-01&end_date=2024-01-01",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["source"] == "repository"
    assert payload["period"] == {
        "start_date": "2024-01-01",
        "end_date": "2024-01-01",
    }
    assert payload["site_count"] == 2
    assert payload["total_consumption_kwh"] == pytest.approx(48.0)
    assert [site["label"] for site in payload["sites"]] == ["alpha", "beta"]
    assert all(site["location_source"] == "estimated" for site in payload["sites"])
    assert all(site["level"] == "red" for site in payload["sites"])


def test_analytics_heatmap_uses_enedis_coordinates_and_levels(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-heatmap",
            "name": "Enedis Heatmap",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "enedis-heatmap-admin@example.com",
            "admin_full_name": "Enedis Heatmap Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    payload = build_enedis_source_payload("enedis-heatmap")
    payload["usage_points"] = [
        {
            "prm": "12345678901234",
            "building_id": "low-campus",
            "label": "Low Campus",
            "authorization_status": "active",
            "meter_type": "Linky",
            "segment": "C5",
            "subscribed_power_kva": 12,
            "address": "1 Rue Basse",
            "latitude": 43.601,
            "longitude": 1.441,
        },
        {
            "prm": "12345678901235",
            "building_id": "high-campus",
            "label": "High Campus",
            "authorization_status": "active",
            "meter_type": "Linky",
            "segment": "C5",
            "subscribed_power_kva": 120,
            "address": "2 Rue Haute",
            "latitude": 43.61,
            "longitude": 1.452,
        },
    ]
    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=payload,
    )
    assert saved.status_code == 200, saved.text

    sync = client.post(
        "/api/v1/data-sources/sync",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-heatmap",
            "start_date": "2024-01-01",
            "end_date": "2024-01-01",
        },
    )
    assert sync.status_code == 200, sync.text

    company_admin = login(client, "enedis-heatmap-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/heatmap?start_date=2024-01-01&end_date=2024-01-01",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    result = response.json()
    sites = result["sites"]
    assert result["source"] == "enedis_mock"
    assert result["site_count"] == 2
    assert sites[0]["id"] == "high-campus"
    assert sites[0]["label"] == "High Campus"
    assert sites[0]["level"] == "red"
    assert sites[0]["location_source"] == "configured"
    assert sites[0]["latitude"] == pytest.approx(43.61)
    assert sites[0]["longitude"] == pytest.approx(1.452)
    assert sites[1]["id"] == "low-campus"
    assert sites[1]["level"] == "green"
    assert sites[1]["total_consumption_kwh"] < sites[0]["total_consumption_kwh"]


def test_analytics_heatmap_requires_tenant_id_for_vkallpa_admin(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    response = client.get(
        "/api/v1/analytics/heatmap",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "tenant_id is required"


def test_analytics_trends_builds_repository_24h_and_weekly_series(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "repo-trends",
            "name": "Repository Trends",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "repo-trends-admin@example.com",
            "admin_full_name": "Repository Trends Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    company_admin = login(client, "repo-trends-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/trends",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    hourly_points = payload["last_24h"]["points"]
    weekly_points = payload["weekly"]["points"]
    assert payload["source"] == "repository"
    assert payload["reference_timestamp"] == "2024-01-02T23:00:00+00:00"
    assert payload["last_24h"]["start_timestamp"] == "2024-01-02T00:00:00+00:00"
    assert len(hourly_points) == 24
    assert all(
        point["consumption_kwh"] == pytest.approx(1.0) for point in hourly_points
    )
    assert payload["weekly"]["current_week_start"] == "2024-01-01"
    assert weekly_points[0]["current_consumption_kwh"] == pytest.approx(24.0)
    assert weekly_points[1]["current_consumption_kwh"] == pytest.approx(24.0)
    assert weekly_points[2]["current_consumption_kwh"] is None
    assert weekly_points[0]["previous_consumption_kwh"] is None


def test_analytics_trends_uses_enedis_load_curve_for_week_comparison(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-trends",
            "name": "Enedis Trends",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "enedis-trends-admin@example.com",
            "admin_full_name": "Enedis Trends Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload(
            "enedis-trends",
            building_id="enedis-trends-building",
        ),
    )
    assert saved.status_code == 200, saved.text

    sync = client.post(
        "/api/v1/data-sources/sync",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-trends",
            "start_date": "2024-01-01",
            "end_date": "2024-01-08",
        },
    )
    assert sync.status_code == 200, sync.text

    company_admin = login(client, "enedis-trends-admin@example.com", "secret1")
    response = client.get(
        "/api/v1/analytics/trends",
        headers=auth_headers(company_admin["access_token"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    hourly_points = payload["last_24h"]["points"]
    first_weekday = payload["weekly"]["points"][0]
    assert payload["source"] == "enedis_mock"
    assert payload["weekly"]["current_week_start"] == "2024-01-08"
    assert payload["weekly"]["previous_week_start"] == "2024-01-01"
    assert len(hourly_points) == 24
    assert all(point["consumption_kwh"] > 0 for point in hourly_points)
    assert first_weekday["current_consumption_kwh"] > 0
    assert first_weekday["previous_consumption_kwh"] > 0

    filtered = client.get(
        (
            "/api/v1/analytics/trends?"
            "site_id=enedis-trends-building&energy_type=electricity&"
            "date_from=2024-01-08&date_to=2024-01-08"
        ),
        headers=auth_headers(company_admin["access_token"]),
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["reference_timestamp"].startswith("2024-01-08")

    gas = client.get(
        "/api/v1/analytics/trends?energy_type=gas",
        headers=auth_headers(company_admin["access_token"]),
    )
    assert gas.status_code == 200, gas.text
    assert gas.json()["reference_timestamp"] is None
    assert gas.json()["last_24h"]["points"] == []


def test_analytics_trends_requires_tenant_id_for_vkallpa_admin(
    client: TestClient,
) -> None:
    admin = login(client, "admin", "admin")
    response = client.get(
        "/api/v1/analytics/trends",
        headers=auth_headers(admin["access_token"]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "tenant_id is required"


def test_enedis_sync_requires_active_authorization(client: TestClient) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "pending-enedis",
            "name": "Pending Enedis",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "pending-enedis-admin@example.com",
            "admin_full_name": "Pending Enedis Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload("pending-enedis", status="pending"),
    )
    assert saved.status_code == 200, saved.text

    sync = client.post(
        "/api/v1/data-sources/enedis/sync",
        headers=admin_headers,
        json={"tenant_id": "pending-enedis"},
    )
    assert sync.status_code == 400
    assert (
        sync.json()["detail"] == "At least one active Enedis authorization is required"
    )

    history = client.get(
        "/api/v1/data-sources/sync/history?tenant_id=pending-enedis",
        headers=admin_headers,
    )
    assert history.status_code == 200, history.text
    item = history.json()["items"][0]
    assert item["status"] == "failed"
    assert item["records_loaded"] == 0
    assert item["errors"] == ["At least one active Enedis authorization is required"]


def test_scheduler_runs_due_enedis_syncs(client: TestClient) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "scheduled-enedis",
            "name": "Scheduled Enedis",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "scheduled-enedis-admin@example.com",
            "admin_full_name": "Scheduled Enedis Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    saved = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload("scheduled-enedis"),
    )
    assert saved.status_code == 200, saved.text

    due_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    get_data_sources_collection().update_one(
        {"tenant_id": "scheduled-enedis"},
        {"$set": {"next_sync_at": due_at}},
    )

    assert run_due_scheduled_syncs() == 1

    run = get_ingestion_runs_collection().find_one(
        {"tenant_id": "scheduled-enedis"},
        sort=[("created_at", -1)],
    )
    assert run is not None
    assert run["status"] == "completed"
    assert run["trigger"] == "scheduled"
    assert run["records_loaded"] > 0

    source = get_data_sources_collection().find_one({"tenant_id": "scheduled-enedis"})
    assert source is not None
    next_sync_at = source["next_sync_at"]
    if next_sync_at.tzinfo is None:
        next_sync_at = next_sync_at.replace(tzinfo=timezone.utc)
    assert next_sync_at > due_at


def test_enedis_buildings_are_tenant_scoped(client: TestClient) -> None:
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    first_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-one",
            "name": "Enedis One",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "enedis-one-admin@example.com",
            "admin_full_name": "Enedis One Admin",
            "admin_password": "secret1",
        },
    )
    assert first_tenant.status_code == 201, first_tenant.text

    second_tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "enedis-two",
            "name": "Enedis Two",
            "allowed_building_ids": ["beta.xlsx"],
            "admin_username": "enedis-two-admin@example.com",
            "admin_full_name": "Enedis Two Admin",
            "admin_password": "secret1",
        },
    )
    assert second_tenant.status_code == 201, second_tenant.text

    first_source = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload(
            "enedis-one",
            prm="12345678901234",
            building_id="enedis-one-building",
        ),
    )
    assert first_source.status_code == 200, first_source.text

    second_source = client.put(
        "/api/v1/data-sources",
        headers=admin_headers,
        json=build_enedis_source_payload(
            "enedis-two",
            prm="12345678901235",
            building_id="enedis-two-building",
        ),
    )
    assert second_source.status_code == 200, second_source.text

    first_admin = login(client, "enedis-one-admin@example.com", "secret1")
    first_headers = auth_headers(first_admin["access_token"])

    buildings = client.get("/api/v1/buildings", headers=first_headers)
    assert buildings.status_code == 200, buildings.text
    assert [item["id"] for item in buildings.json()["items"]] == ["enedis-one-building"]


def test_vkallpa_admin_and_company_admin_manage_users_by_scope(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    company = client.post(
        "/api/v1/admin/companies",
        headers=admin_headers,
        json={
            "name": "Acme",
            "allowed_building_ids": ["alpha.xlsx", "beta.xlsx"],
        },
    )
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]

    second_company = client.post(
        "/api/v1/admin/companies",
        headers=admin_headers,
        json={
            "name": "Other",
            "allowed_building_ids": ["gamma.xlsx"],
        },
    )
    assert second_company.status_code == 201, second_company.text

    company_admin = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": "acme-admin",
            "full_name": "Acme Admin",
            "password": "secret1",
            "role": "company_admin",
            "company_id": company_id,
        },
    )
    assert company_admin.status_code == 201, company_admin.text

    admin_login = login(client, "acme-admin", "secret1")
    company_admin_headers = auth_headers(admin_login["access_token"])

    user_response = client.post(
        "/api/v1/admin/users",
        headers=company_admin_headers,
        json={
            "username": "acme-user",
            "full_name": "Acme User",
            "password": "secret2",
            "role": "company_user",
            "module_permissions": ["monitoring"],
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    assert user_response.status_code == 201, user_response.text
    assert user_response.json()["company"]["id"] == company_id

    forbidden = client.post(
        "/api/v1/admin/users",
        headers=company_admin_headers,
        json={
            "username": "forbidden",
            "full_name": "Forbidden User",
            "password": "secret3",
            "role": "company_user",
            "company_id": second_company.json()["id"],
            "module_permissions": ["monitoring"],
            "allowed_building_ids": ["gamma.xlsx"],
        },
    )
    assert forbidden.status_code == 403


def test_create_user_respects_quota_and_queues_invitation(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    company = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "quota-tenant",
            "name": "Quota Tenant",
            "user_quota": 2,
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "quota-admin@example.com",
            "admin_full_name": "Quota Admin",
            "admin_password": "secret1",
        },
    )
    assert company.status_code == 201, company.text

    company_admin = login(client, "quota-admin@example.com", "secret1")
    company_admin_headers = auth_headers(company_admin["access_token"])

    user_response = client.post(
        "/api/v1/users",
        headers=company_admin_headers,
        json={
            "username": "quota-user@example.com",
            "full_name": "Quota User",
            "role": "company_user",
            "module_permissions": ["accueil"],
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    assert user_response.status_code == 201, user_response.text
    payload = user_response.json()
    assert payload["invitation_sent"] is True
    assert payload["temporary_password"]

    invitation = get_email_outbox_collection().find_one(
        {
            "recipient": "quota-user@example.com",
            "metadata.type": "user_invitation",
        }
    )
    assert invitation is not None
    assert invitation["metadata"]["temporary_password"] == payload["temporary_password"]

    over_quota = client.post(
        "/api/v1/users",
        headers=company_admin_headers,
        json={
            "username": "quota-user-2@example.com",
            "full_name": "Quota User 2",
            "role": "company_user",
            "module_permissions": ["accueil"],
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    assert over_quota.status_code == 409
    assert over_quota.json()["detail"] == "User quota exceeded"


def test_company_user_is_limited_to_allowed_buildings(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    company = client.post(
        "/api/v1/admin/companies",
        headers=admin_headers,
        json={
            "name": "Scoped Co",
            "allowed_building_ids": ["alpha.xlsx", "beta.xlsx"],
        },
    )
    company_id = company.json()["id"]

    user = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": "viewer",
            "full_name": "Viewer",
            "password": "secret4",
            "role": "company_user",
            "company_id": company_id,
            "module_permissions": ["monitoring"],
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    assert user.status_code == 201, user.text

    viewer_login = login(client, "viewer", "secret4")
    viewer_headers = auth_headers(viewer_login["access_token"])

    buildings = client.get("/api/v1/buildings", headers=viewer_headers)
    assert buildings.status_code == 200
    assert [item["id"] for item in buildings.json()["items"]] == ["alpha.xlsx"]

    allowed = client.get(
        "/api/v1/monitoring/graphs?building=alpha.xlsx",
        headers=viewer_headers,
    )
    assert allowed.status_code == 200

    forbidden = client.get(
        "/api/v1/monitoring/graphs?building=beta.xlsx",
        headers=viewer_headers,
    )
    assert forbidden.status_code == 403


def test_deleted_user_token_becomes_invalid(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    company = client.post(
        "/api/v1/admin/companies",
        headers=admin_headers,
        json={
            "name": "Delete Co",
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    company_id = company.json()["id"]

    user = client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": "to-delete",
            "full_name": "To Delete",
            "password": "secret5",
            "role": "company_user",
            "company_id": company_id,
            "module_permissions": ["accueil"],
            "allowed_building_ids": ["alpha.xlsx"],
        },
    )
    user_id = user.json()["id"]

    user_login = login(client, "to-delete", "secret5")
    user_headers = auth_headers(user_login["access_token"])

    delete_response = client.delete(
        f"/api/v1/users/{user_id}",
        headers=admin_headers,
    )
    assert delete_response.status_code == 204

    users = client.get("/api/v1/users", headers=admin_headers)
    assert users.status_code == 200
    inactive_user = next(
        item for item in users.json()["items"] if item["id"] == user_id
    )
    assert inactive_user["status"] == "inactive"

    me_response = client.get("/api/v1/auth/me", headers=user_headers)
    assert me_response.status_code == 401


def test_password_reset_flow_uses_one_time_token(client: TestClient):
    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])

    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "reset-tenant",
            "name": "Reset Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "reset-admin@example.com",
            "admin_full_name": "Reset Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    request = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "reset-admin@example.com"},
    )
    assert request.status_code == 200, request.text

    reset_email = get_email_outbox_collection().find_one(
        {
            "recipient": "reset-admin@example.com",
            "metadata.type": "password_reset",
        }
    )
    assert reset_email is not None
    reset_token = reset_email["metadata"]["token"]

    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "password": "new-secret"},
    )
    assert confirm.status_code == 200, confirm.text

    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "reset-admin@example.com", "password": "secret1"},
    )
    assert old_login.status_code == 401

    new_login = login(client, "reset-admin@example.com", "new-secret")
    assert new_login["user"]["username"] == "reset-admin@example.com"

    reused = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "password": "another-secret"},
    )
    assert reused.status_code == 400


def test_password_reset_sends_email_when_smtp_enabled(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            assert host == "mailpit"
            assert port == 1025
            assert timeout == 10.0

        def __enter__(self) -> "FakeSmtp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    monkeypatch.setattr(settings, "smtp_enabled", True)
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "smtp_port", 1025)
    monkeypatch.setattr(settings, "smtp_from_email", "no-reply@vkallpa.local")
    monkeypatch.setattr(
        "backend.app.services.email_delivery.smtplib.SMTP",
        FakeSmtp,
    )

    admin = login(client, "admin", "admin")
    admin_headers = auth_headers(admin["access_token"])
    tenant = client.post(
        "/api/v1/tenants",
        headers=admin_headers,
        json={
            "tenant_id": "smtp-reset-tenant",
            "name": "SMTP Reset Tenant",
            "allowed_building_ids": ["alpha.xlsx"],
            "admin_username": "smtp-reset-admin@example.com",
            "admin_full_name": "SMTP Reset Admin",
            "admin_password": "secret1",
        },
    )
    assert tenant.status_code == 201, tenant.text

    request = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "smtp-reset-admin@example.com"},
    )
    assert request.status_code == 200, request.text

    assert len(sent_messages) == 1
    sent_message = sent_messages[0]
    assert sent_message["From"] == "no-reply@vkallpa.local"
    assert sent_message["To"] == "smtp-reset-admin@example.com"
    assert sent_message["Subject"] == "Recuperacion de contrasena V-Kallpa"
    assert "/login?reset_token=" in sent_message.get_content()

    reset_email = get_email_outbox_collection().find_one(
        {
            "recipient": "smtp-reset-admin@example.com",
            "metadata.type": "password_reset",
        }
    )
    assert reset_email is not None
    assert reset_email["status"] == "sent"
    assert reset_email["attempts"] == 1
    assert reset_email["sent_at"] is not None
