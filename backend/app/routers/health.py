from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, status

from ..core.mongo import get_database

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    """Return a lightweight liveness response for load balancers."""
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@router.get("/readiness")
def readiness() -> dict[str, Any]:
    """Report whether required runtime dependencies are available."""
    timestamp = datetime.now(timezone.utc).isoformat()

    try:
        get_database().command("ping")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "unavailable",
                "timestamp": timestamp,
                "checks": {"mongo": "error"},
            },
        ) from exc

    return {
        "status": "ready",
        "timestamp": timestamp,
        "checks": {"mongo": "ok"},
    }
