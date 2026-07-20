from __future__ import annotations

import mongomock
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from backend.app.core.mongo import reset_database_state, set_test_database
from backend.app.main import app


class FailingDatabase:
    """Database double that simulates an unavailable Mongo dependency."""

    def command(self, _: str) -> None:
        """Raise an error for every Mongo command."""
        raise RuntimeError("mongo unavailable")


def test_health_returns_liveness_payload() -> None:
    client = TestClient(app)
    try:
        response = client.get("/api/v1/health")
    finally:
        client.close()

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_checks_mongo() -> None:
    reset_database_state()
    set_test_database(mongomock.MongoClient()["vkallpa_health_test"])
    client = TestClient(app)
    try:
        response = client.get("/api/v1/readiness")

        assert response.status_code == 200
        assert response.json()["status"] == "ready"
        assert response.json()["checks"] == {"mongo": "ok"}
    finally:
        client.close()
        reset_database_state()


def test_readiness_reports_mongo_failure(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.app.routers.health.get_database",
        lambda: FailingDatabase(),
    )
    client = TestClient(app)
    try:
        response = client.get("/api/v1/readiness")
    finally:
        client.close()

    assert response.status_code == 503
    assert response.json()["detail"]["status"] == "unavailable"
    assert response.json()["detail"]["checks"] == {"mongo": "error"}
