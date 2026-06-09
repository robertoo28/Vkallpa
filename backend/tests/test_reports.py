from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

import mongomock
import pandas as pd
from bson import ObjectId
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from backend.app.auth.dependencies import get_data_repository
from backend.app.auth.service import hash_password
from backend.app.core.constants import (
    COMPANY_STATUS_ACTIVE,
    ROLE_COMPANY_USER,
    USER_STATUS_ACTIVE,
)
from backend.app.core.mongo import (
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_reports_collection,
    get_users_collection,
    reset_database_state,
    set_test_database,
)
from backend.app.core.settings import settings
from backend.app.main import app
from backend.app.services.reports import get_report_storage


class FakeEnergyRepo:
    """Small energy repository double for report generation tests."""

    def __init__(self) -> None:
        timestamps = pd.date_range("2024-01-01", periods=48, freq="h")
        self._df = pd.DataFrame(
            {
                "Date": timestamps,
                "Energie_periode_kWh": [10.0 + (index % 6) for index in range(48)],
                "Puissance_moyenne_kW": [5.0 + (index % 4) for index in range(48)],
                "Batiment": ["Campus A"] * 48,
                "latitude": [43.599] * 48,
                "longitude": [1.441] * 48,
            }
        )

    def list_blobs(self) -> list[str]:
        return ["building-a.xlsx"]

    def load_excel(self, blob_name: str, sheet_name: str) -> pd.DataFrame:
        if blob_name != "building-a.xlsx" or sheet_name != "Donnees_Detaillees":
            raise RuntimeError("Missing fixture")
        return self._df.copy()


class FakeReportStorage:
    """In-memory report storage double used to avoid Azure during tests."""

    def __init__(self) -> None:
        self.uploads: dict[str, bytes] = {}
        self.content_types: dict[str, str] = {}

    def upload_bytes(
        self,
        blob_name: str,
        data: bytes,
        content_type: str,
    ) -> str:
        self.uploads[blob_name] = data
        self.content_types[blob_name] = content_type
        return f"https://storage.test/{blob_name}"

    def download_bytes(self, blob_name: str) -> bytes:
        return self.uploads[blob_name]


def auth_headers(token: str) -> dict[str, str]:
    """Return bearer authorization headers for API tests."""
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient, username: str, password: str) -> dict[str, Any]:
    """Login and return the auth payload."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def insert_company(tenant_id: str) -> ObjectId:
    """Insert a tenant company with access to the fake building."""
    now = datetime.now(timezone.utc)
    result = get_companies_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "name": "Acme Energy",
            "slug": tenant_id,
            "status": COMPANY_STATUS_ACTIVE,
            "allowed_building_ids": ["building-a.xlsx"],
            "user_quota": 25,
            "config": {
                "energy": {
                    "tariff_per_kwh": 0.2,
                    "carbon_factor_kg_per_kwh": 0.35,
                    "energy_unit": "kWh",
                },
                "general": {"currency": "USD"},
            },
            "created_at": now,
            "updated_at": now,
        }
    )
    return result.inserted_id


def insert_company_user(company_id: ObjectId, username: str) -> None:
    """Insert a reports-enabled company user."""
    now = datetime.now(timezone.utc)
    get_users_collection().insert_one(
        {
            "username": username,
            "full_name": "Report User",
            "password_hash": hash_password("secret1"),
            "role": ROLE_COMPANY_USER,
            "status": USER_STATUS_ACTIVE,
            "company_id": company_id,
            "module_permissions": ["reports"],
            "allowed_building_ids": ["building-a.xlsx"],
            "created_by_user_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    )


def insert_report_anomalies(tenant_id: str) -> None:
    """Insert anomaly rows included in generated reports."""
    now = datetime.now(timezone.utc)
    get_anomalies_collection().insert_many(
        [
            {
                "tenant_id": tenant_id,
                "timestamp": datetime(2024, 1, 1, 12, tzinfo=timezone.utc),
                "site_id": "building-a.xlsx",
                "site_label": "Campus A",
                "severity": "high",
                "status": "pending",
                "energy_kwh": 142.0,
                "score": 0.16,
                "created_at": now,
                "updated_at": now,
            },
            {
                "tenant_id": tenant_id,
                "timestamp": datetime(2024, 1, 2, 12, tzinfo=timezone.utc),
                "site_id": "building-a.xlsx",
                "site_label": "Campus A",
                "severity": "medium",
                "status": "resolved",
                "energy_kwh": 116.0,
                "score": 0.08,
                "created_at": now,
                "updated_at": now,
            },
        ]
    )


def setup_client() -> tuple[TestClient, FakeReportStorage]:
    """Create an isolated API client with fake data and storage."""
    database = mongomock.MongoClient()["vkallpa_reports_test"]
    settings.bootstrap_admin_username = "admin"
    settings.bootstrap_admin_password_hash = "plain:admin"
    settings.jwt_secret = "test-secret"
    reset_database_state()
    set_test_database(database)

    storage = FakeReportStorage()
    app.dependency_overrides[get_data_repository] = lambda: FakeEnergyRepo()
    app.dependency_overrides[get_report_storage] = lambda: storage
    return TestClient(app), storage


def teardown_client(client: TestClient) -> None:
    """Reset FastAPI overrides and Mongo state after a report test."""
    client.close()
    app.dependency_overrides.clear()
    reset_database_state()


def test_generate_pdf_report_persists_history_and_downloads_file() -> None:
    client, storage = setup_client()
    try:
        company_id = insert_company("acme-energy")
        insert_company_user(company_id, "reports-user@example.com")
        insert_report_anomalies("acme-energy")
        session = login(client, "reports-user@example.com", "secret1")

        response = client.post(
            "/api/v1/reports",
            headers=auth_headers(session["access_token"]),
            json={
                "report_type": "executive",
                "format": "pdf",
                "metrics": ["consumption", "cost", "carbon", "anomalies"],
                "date_from": "2024-01-01",
                "date_to": "2024-01-02",
            },
        )

        assert response.status_code == 201, response.text
        payload = response.json()
        assert payload["tenant_id"] == "acme-energy"
        assert payload["format"] == "pdf"
        assert payload["download_url"].startswith("/api/v1/reports/")
        assert payload["file_size"] > 1000
        assert len(storage.uploads) == 1
        assert (
            get_reports_collection().count_documents({"tenant_id": "acme-energy"}) == 1
        )
        assert get_audit_logs_collection().find_one(
            {"tenant_id": "acme-energy", "action": "reports.generated"}
        )

        history = client.get(
            "/api/v1/reports",
            headers=auth_headers(session["access_token"]),
        )
        assert history.status_code == 200, history.text
        assert history.json()["items"][0]["id"] == payload["id"]

        download = client.get(
            payload["download_url"],
            headers=auth_headers(session["access_token"]),
        )
        assert download.status_code == 200, download.text
        assert download.headers["content-type"].startswith("application/pdf")
        pdf = PdfReader(io.BytesIO(download.content))
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        assert "Reporte Ejecutivo" in text
        assert "Acme Energy" in text
        assert "Anomalias detectadas" in text
    finally:
        teardown_client(client)


def test_generate_excel_report_contains_requested_sections() -> None:
    client, _ = setup_client()
    try:
        company_id = insert_company("acme-energy")
        insert_company_user(company_id, "reports-user@example.com")
        insert_report_anomalies("acme-energy")
        session = login(client, "reports-user@example.com", "secret1")

        response = client.post(
            "/api/v1/reports",
            headers=auth_headers(session["access_token"]),
            json={
                "report_type": "detailed",
                "format": "excel",
                "date_from": "2024-01-01",
                "date_to": "2024-01-02",
            },
        )
        assert response.status_code == 201, response.text
        payload = response.json()

        download = client.get(
            payload["download_url"],
            headers=auth_headers(session["access_token"]),
        )
        assert download.status_code == 200, download.text
        workbook = load_workbook(io.BytesIO(download.content))
        assert {"Resumen", "Sitios", "Tendencias", "Anomalias"} <= set(
            workbook.sheetnames
        )
        assert workbook["Resumen"]["A1"].value == "Resumen del reporte"
        assert workbook["Sitios"]["A2"].value == "Sitio"
        assert workbook["Anomalias"]["A2"].value == "Fecha"
    finally:
        teardown_client(client)


def test_company_user_cannot_generate_report_for_another_tenant() -> None:
    client, _ = setup_client()
    try:
        company_id = insert_company("acme-energy")
        insert_company("other-energy")
        insert_company_user(company_id, "reports-user@example.com")
        session = login(client, "reports-user@example.com", "secret1")

        response = client.post(
            "/api/v1/reports",
            headers=auth_headers(session["access_token"]),
            json={
                "tenant_id": "other-energy",
                "report_type": "executive",
                "format": "pdf",
            },
        )

        assert response.status_code == 403
    finally:
        teardown_client(client)
