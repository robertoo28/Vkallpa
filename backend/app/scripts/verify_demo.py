from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DEFAULT_API_BASE = "http://127.0.0.1:8000/api/v1"
DEFAULT_COMPANY_USERNAME = "admin@andes-demo.local"
DEFAULT_COMPANY_PASSWORD = "Demo2026!"
DEFAULT_PLATFORM_USERNAME = "admin"
DEFAULT_PLATFORM_PASSWORD = "admin"


class DemoVerificationError(RuntimeError):
    """Raised when a required presentation preflight check fails."""


@dataclass(frozen=True)
class DemoCheckResult:
    """Describe one successful API preflight check."""

    name: str
    duration_ms: int
    detail: str


class JsonHttpClient:
    """Small JSON API client used by the standalone demo preflight."""

    def __init__(self, api_base: str, *, timeout_seconds: float = 30.0) -> None:
        self._api_base = api_base.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self.access_token: str | None = None

    @property
    def api_base(self) -> str:
        """Return the normalized API root used by this client."""
        return self._api_base

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        expect_json: bool = True,
    ) -> Any:
        """Send one authenticated request and return JSON or raw bytes."""
        url = f"{self._api_base}/{path.lstrip('/')}"
        headers = {"Accept": "application/json"}
        if self.access_token is not None:
            headers["Authorization"] = f"Bearer {self.access_token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        request = Request(url, data=data, headers=headers, method=method)

        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                payload = response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise DemoVerificationError(
                f"{method} {path} returned HTTP {exc.code}: {detail}"
            ) from exc
        except URLError as exc:
            raise DemoVerificationError(
                f"Cannot connect to {self._api_base}: {exc.reason}"
            ) from exc

        if not expect_json:
            return payload
        if not payload:
            return None
        try:
            return json.loads(payload)
        except json.JSONDecodeError as exc:
            raise DemoVerificationError(
                f"{method} {path} did not return valid JSON"
            ) from exc


DemoCheckEmitter = Callable[[DemoCheckResult], None]


def build_path(path: str, **params: Any) -> str:
    """Build an API path with encoded, non-null query parameters."""
    clean_params = {key: value for key, value in params.items() if value is not None}
    query = urlencode(clean_params, doseq=True)
    return f"{path}?{query}" if query else path


def run_demo_verification(
    client: JsonHttpClient,
    *,
    company_username: str = DEFAULT_COMPANY_USERNAME,
    company_password: str = DEFAULT_COMPANY_PASSWORD,
    platform_username: str = DEFAULT_PLATFORM_USERNAME,
    platform_password: str = DEFAULT_PLATFORM_PASSWORD,
    include_weather: bool = True,
    generate_report: bool = True,
    expected_tenant_id: str | None = None,
    platform_client: JsonHttpClient | None = None,
    emit: DemoCheckEmitter | None = None,
) -> dict[str, Any]:
    """Exercise the presentation-critical API flows against a running backend."""
    results: list[DemoCheckResult] = []

    def check(name: str, action: Callable[[], Any], detail: str) -> Any:
        started_at = time.perf_counter()
        try:
            payload = action()
        except Exception as exc:
            raise DemoVerificationError(f"{name}: {exc}") from exc
        result = DemoCheckResult(
            name=name,
            duration_ms=round((time.perf_counter() - started_at) * 1000),
            detail=detail,
        )
        results.append(result)
        if emit is not None:
            emit(result)
        return payload

    health = check("Backend health", lambda: client.request("GET", "health"), "ok")
    _require_value(health, "status", "ok")
    readiness = check(
        "Mongo readiness",
        lambda: client.request("GET", "readiness"),
        "database ready",
    )
    _require_value(readiness, "status", "ready")
    check(
        "OAuth configuration",
        lambda: client.request("GET", "auth/oauth/providers"),
        "provider endpoint available",
    )

    login = check(
        "Company admin login",
        lambda: client.request(
            "POST",
            "auth/login",
            body={"email": company_username, "password": company_password},
        ),
        company_username,
    )
    client.access_token = _required_string(login, "access_token")
    profile = check(
        "Company profile and permissions",
        lambda: client.request("GET", "auth/me"),
        "tenant-scoped session",
    )
    tenant_id = _required_string(_required_dict(profile, "company"), "tenant_id")
    if expected_tenant_id is not None and tenant_id != expected_tenant_id:
        raise DemoVerificationError(
            "Company profile and permissions: "
            f"credentials belong to tenant '{tenant_id}', not "
            f"'{expected_tenant_id}'"
        )

    buildings_payload = check(
        "Building catalog",
        lambda: client.request("GET", "buildings"),
        "sites available",
    )
    buildings = _required_items(buildings_payload)
    building_id = _required_string(buildings[0], "id")
    building_ids = [_required_string(item, "id") for item in buildings]
    building_range = check(
        "Building data range",
        lambda: client.request("GET", f"buildings/{building_id}/range"),
        building_id,
    )
    start_date = date.fromisoformat(_required_string(building_range, "min_date"))
    end_date = date.fromisoformat(_required_string(building_range, "max_date"))
    period = _build_periods(start_date, end_date)

    common_period = {
        "date_from": start_date.isoformat(),
        "date_to": end_date.isoformat(),
    }
    monitoring_period = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }
    requests: list[tuple[str, str, str, dict[str, Any] | None]] = [
        ("Accueil summary", "GET", "accueil/summary", None),
        (
            "Portfolio dashboard",
            "GET",
            build_path("dashboard-multi/summary", **common_period),
            None,
        ),
        (
            "Energy KPIs",
            "GET",
            build_path("analytics/kpis", **common_period),
            None,
        ),
        (
            "Energy trends",
            "GET",
            build_path("analytics/trends", **common_period),
            None,
        ),
        (
            "Energy heatmap",
            "GET",
            build_path("analytics/heatmap", **common_period),
            None,
        ),
        (
            "Monitoring graphs",
            "GET",
            build_path(
                "monitoring/graphs",
                building=building_id,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                aggregation="Jour",
            ),
            None,
        ),
        (
            "Monitoring heatmap",
            "GET",
            build_path(
                "monitoring/heatmap",
                building=building_id,
                **monitoring_period,
            ),
            None,
        ),
        (
            "Monitoring calendar",
            "GET",
            build_path(
                "monitoring/calendar",
                building=building_id,
                **monitoring_period,
            ),
            None,
        ),
        (
            "Monitoring boxplots",
            "GET",
            build_path(
                "monitoring/boxplots",
                building=building_id,
                **monitoring_period,
            ),
            None,
        ),
        (
            "Daily power comparison",
            "GET",
            build_path(
                "monitoring/comparaison-puissance",
                building=building_id,
                reference_date=period["reference_date"],
                comparison_dates=[period["comparison_date"]],
            ),
            None,
        ),
        (
            "Load profiles",
            "GET",
            build_path("profils", building=building_id, **monitoring_period),
            None,
        ),
        (
            "Maximum power",
            "GET",
            build_path("puissance", building=building_id, **monitoring_period),
            None,
        ),
        (
            "Period comparison",
            "GET",
            build_path(
                "traitement/comparaison-periode",
                building=building_id,
                start_a=period["start_a"],
                end_a=period["end_a"],
                start_b=period["start_b"],
                end_b=period["end_b"],
            ),
            None,
        ),
        (
            "Building comparison",
            "GET",
            build_path(
                "traitement/batiments",
                buildings=building_ids,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
            ),
            None,
        ),
        (
            "NILM disaggregation",
            "POST",
            "ia/nilm",
            {
                "building": building_id,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "aggregation": "Jour",
            },
        ),
        ("Anomaly panel", "GET", "anomalies", None),
        ("Alert rules", "GET", "alerts", None),
        ("In-app notifications", "GET", "notifications", None),
        ("Notification counter", "GET", "notifications/summary", None),
        (
            "Energy forecast",
            "GET",
            build_path("prediction/forecast", horizon_hours=6),
            None,
        ),
        (
            "Carbon accounting",
            "GET",
            build_path("carbone/summary", **common_period),
            None,
        ),
        ("Tenant users", "GET", "users", None),
        ("Tenant configuration", "GET", f"tenants/{tenant_id}/config", None),
        ("Data source configuration", "GET", "data-sources", None),
        ("Data source sync history", "GET", "data-sources/sync/history", None),
        ("Report history", "GET", "reports", None),
    ]
    for name, method, path, body in requests:
        check(
            name,
            lambda method=method, path=path, body=body: client.request(
                method,
                path,
                body=body,
            ),
            "endpoint responded",
        )

    if include_weather:
        check(
            "Weather forecast",
            lambda: client.request("GET", "meteo/summary"),
            "Open-Meteo responded",
        )

    if generate_report:
        report = check(
            "PDF report generation",
            lambda: client.request(
                "POST",
                "reports",
                body={
                    "report_type": "executive",
                    "format": "pdf",
                    "metrics": [
                        "consumption",
                        "cost",
                        "carbon",
                        "anomalies",
                    ],
                    "date_from": start_date.isoformat(),
                    "date_to": end_date.isoformat(),
                },
            ),
            "report stored",
        )
        download_url = _required_string(report, "download_url")
        download_path = download_url.removeprefix("/api/v1/")
        report_bytes = check(
            "PDF report download",
            lambda: client.request("GET", download_path, expect_json=False),
            "binary available",
        )
        if not isinstance(report_bytes, bytes) or not report_bytes.startswith(b"%PDF"):
            raise DemoVerificationError("PDF report download: invalid PDF payload")

    platform_client = platform_client or JsonHttpClient(client.api_base)
    platform_login = check(
        "Platform admin login",
        lambda: platform_client.request(
            "POST",
            "auth/login",
            body={"email": platform_username, "password": platform_password},
        ),
        platform_username,
    )
    platform_client.access_token = _required_string(platform_login, "access_token")
    tenants = check(
        "Platform tenant administration",
        lambda: platform_client.request("GET", "tenants"),
        "tenant list available",
    )
    tenant_items = _required_items(tenants)
    if not any(item.get("tenant_id") == tenant_id for item in tenant_items):
        raise DemoVerificationError(
            "Platform tenant administration: "
            f"tenant '{tenant_id}' is missing from the platform list"
        )

    return {
        "status": "passed",
        "tenant_id": tenant_id,
        "building_count": len(buildings),
        "checks_passed": len(results),
        "checks": [asdict(result) for result in results],
    }


def _build_periods(start_date: date, end_date: date) -> dict[str, str]:
    total_days = (end_date - start_date).days
    if total_days < 3:
        raise DemoVerificationError("The demo building needs at least four data days")
    window_days = min(30, max(1, total_days // 3))
    end_a = start_date + timedelta(days=window_days)
    start_b = end_date - timedelta(days=window_days)
    return {
        "start_a": start_date.isoformat(),
        "end_a": end_a.isoformat(),
        "start_b": start_b.isoformat(),
        "end_b": end_date.isoformat(),
        "reference_date": end_date.isoformat(),
        "comparison_date": (end_date - timedelta(days=1)).isoformat(),
    }


def _required_dict(payload: Any, key: str) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get(key), dict):
        raise DemoVerificationError(f"Response is missing object field '{key}'")
    return payload[key]


def _required_string(payload: Any, key: str) -> str:
    if not isinstance(payload, dict):
        raise DemoVerificationError("Expected a JSON object response")
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise DemoVerificationError(f"Response is missing string field '{key}'")
    return value


def _required_items(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise DemoVerificationError("Response is missing an items list")
    items = payload["items"]
    if not items or not all(isinstance(item, dict) for item in items):
        raise DemoVerificationError("Response items list is empty or invalid")
    return items


def _require_value(payload: Any, key: str, expected: Any) -> None:
    if not isinstance(payload, dict) or payload.get(key) != expected:
        raise DemoVerificationError(f"Expected response field {key}={expected!r}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify presentation-critical V-Kallpa API functionality."
    )
    parser.add_argument("--api-base", default=DEFAULT_API_BASE)
    parser.add_argument("--company-username", default=DEFAULT_COMPANY_USERNAME)
    parser.add_argument("--company-password", default=DEFAULT_COMPANY_PASSWORD)
    parser.add_argument("--platform-username", default=DEFAULT_PLATFORM_USERNAME)
    parser.add_argument("--platform-password", default=DEFAULT_PLATFORM_PASSWORD)
    parser.add_argument(
        "--expected-tenant-id",
        help="Fail when the company credentials belong to another tenant.",
    )
    parser.add_argument("--skip-weather", action="store_true")
    parser.add_argument("--skip-report-generation", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Run the demo preflight command and print its summary."""
    args = _build_parser().parse_args(argv)

    def print_check(result: DemoCheckResult) -> None:
        print(f"[OK] {result.name} ({result.duration_ms} ms) - {result.detail}")

    try:
        summary = run_demo_verification(
            JsonHttpClient(args.api_base),
            company_username=args.company_username,
            company_password=args.company_password,
            platform_username=args.platform_username,
            platform_password=args.platform_password,
            include_weather=not args.skip_weather,
            generate_report=not args.skip_report_generation,
            expected_tenant_id=args.expected_tenant_id,
            emit=None if args.json else print_check,
        )
    except DemoVerificationError as exc:
        raise SystemExit(f"[FAIL] {exc}") from exc

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return
    print("\n[PREFLIGHT COMPLETADO]")
    print(
        json.dumps(
            {
                "status": summary["status"],
                "tenant_id": summary["tenant_id"],
                "building_count": summary["building_count"],
                "checks_passed": summary["checks_passed"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
