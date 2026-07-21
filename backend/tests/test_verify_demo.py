from __future__ import annotations

from typing import Any

import pytest

from backend.app.scripts.verify_demo import (
    DemoVerificationError,
    JsonHttpClient,
    build_path,
    run_demo_verification,
)


class FakeDemoClient(JsonHttpClient):
    """Return deterministic responses for the demo preflight regression test."""

    def __init__(self, *, platform: bool = False) -> None:
        super().__init__("http://demo.test/api/v1")
        self.platform = platform
        self.requested_paths: list[str] = []

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        expect_json: bool = True,
    ) -> Any:
        """Return the response required by each preflight stage."""
        del body
        self.requested_paths.append(f"{method} {path}")
        if path == "health":
            return {"status": "ok"}
        if path == "readiness":
            return {"status": "ready"}
        if path == "auth/login":
            return {"access_token": "demo-token"}
        if path == "auth/me":
            return {"company": {"tenant_id": "demo-andes-campus"}}
        if path == "buildings":
            return {"items": [{"id": "building-a", "label": "Building A"}]}
        if path == "buildings/building-a/range":
            return {"min_date": "2024-01-01", "max_date": "2024-06-30"}
        if method == "POST" and path == "reports":
            return {"download_url": "/api/v1/reports/report-a/download"}
        if path == "reports/report-a/download" and not expect_json:
            return b"%PDF-1.7 demo"
        if self.platform and path == "tenants":
            return {
                "items": [
                    {
                        "id": "tenant-a",
                        "tenant_id": "demo-andes-campus",
                    }
                ]
            }
        return {}


def test_build_path_encodes_repeated_query_parameters() -> None:
    """Preflight query paths preserve repeated list arguments."""
    path = build_path(
        "traitement/batiments",
        buildings=["building a", "building-b"],
        date_from=None,
    )

    assert path == ("traitement/batiments?buildings=building+a&buildings=building-b")


def test_demo_verification_covers_business_and_platform_flows() -> None:
    """The preflight exercises API modules and validates a generated PDF."""
    company_client = FakeDemoClient()
    platform_client = FakeDemoClient(platform=True)

    result = run_demo_verification(
        company_client,
        include_weather=False,
        expected_tenant_id="demo-andes-campus",
        platform_client=platform_client,
    )

    assert result["status"] == "passed"
    assert result["tenant_id"] == "demo-andes-campus"
    assert result["checks_passed"] >= 30
    assert "POST ia/nilm" in company_client.requested_paths
    assert "POST reports" in company_client.requested_paths
    assert "GET tenants" in platform_client.requested_paths


def test_demo_verification_rejects_credentials_for_another_tenant() -> None:
    """A custom-tenant rehearsal must not silently verify another tenant."""
    with pytest.raises(DemoVerificationError, match="credentials belong to tenant"):
        run_demo_verification(
            FakeDemoClient(),
            include_weather=False,
            generate_report=False,
            expected_tenant_id="presentation-tenant",
            platform_client=FakeDemoClient(platform=True),
        )
