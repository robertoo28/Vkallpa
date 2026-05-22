from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from ..core.mongo import get_data_sources_collection
from ..services.enedis_mock import ENEDIS_SOURCE_TYPE, sync_enedis_mock_for_tenant

SYNC_JOB_ID = "data_sources_due_syncs"
SCHEDULER_INTERVAL_MINUTES = 1

logger = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _due_source_query(now: datetime) -> dict[str, Any]:
    return {
        "source_type": ENEDIS_SOURCE_TYPE,
        "connection_status": "connected",
        "sync_frequency": {"$ne": "manual"},
        "$or": [
            {"next_sync_at": {"$lte": now}},
            {"next_sync_at": None},
        ],
    }


def run_due_scheduled_syncs(now: datetime | None = None) -> int:
    """Synchronize every due scheduled data source and return run count."""
    effective_now = now or _utcnow()
    configs = list(get_data_sources_collection().find(_due_source_query(effective_now)))
    run_count = 0

    for config in configs:
        tenant_id = config.get("tenant_id")
        if not tenant_id:
            continue
        try:
            sync_enedis_mock_for_tenant(
                str(tenant_id),
                start_date=None,
                end_date=None,
                trigger="scheduled",
            )
            run_count += 1
        except Exception:
            logger.exception("Scheduled data sync failed for tenant %s", tenant_id)

    return run_count


def start_sync_scheduler() -> None:
    """Start the background scheduler that runs due data source syncs."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return

    _scheduler = BackgroundScheduler(timezone=timezone.utc)
    _scheduler.add_job(
        run_due_scheduled_syncs,
        "interval",
        id=SYNC_JOB_ID,
        minutes=SCHEDULER_INTERVAL_MINUTES,
        max_instances=1,
        coalesce=True,
        replace_existing=True,
        next_run_time=_utcnow(),
    )
    _scheduler.start()


def stop_sync_scheduler() -> None:
    """Stop the background scheduler if it is running."""
    global _scheduler
    if _scheduler is None:
        return
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
