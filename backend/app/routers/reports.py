from __future__ import annotations

import io
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..auth.dependencies import (
    get_current_user,
    get_scoped_data_repository,
    require_module_access,
)
from ..auth.service import CurrentUserContext
from ..services.analytics import EnergyRepository
from ..services.reports import (
    DEFAULT_REPORT_METRICS,
    ReportFormat,
    ReportMetric,
    ReportStorage,
    ReportType,
    generate_report,
    get_report_download,
    get_report_storage,
    list_reports,
)

router = APIRouter(
    prefix="/reports",
    tags=["reports"],
    dependencies=[Depends(require_module_access("reports"))],
)


class ReportPeriod(BaseModel):
    """Period covered by a generated report."""

    start_date: str | None = None
    end_date: str | None = None


class ReportItem(BaseModel):
    """Generated report metadata returned to the frontend."""

    id: str
    tenant_id: str
    tenant_name: str
    report_type: ReportType
    format: ReportFormat
    metrics: list[ReportMetric]
    period: ReportPeriod
    filename: str
    content_type: str
    file_size: int
    download_url: str
    storage_url: str
    status: Literal["generated"]
    created_at: str | None = None


class ReportListResponse(BaseModel):
    """Generated report history for a tenant."""

    tenant_id: str
    items: list[ReportItem]


class GenerateReportRequest(BaseModel):
    """Payload used to generate a report export."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    report_type: ReportType = "executive"
    format: ReportFormat = "pdf"
    metrics: list[ReportMetric] = Field(default_factory=lambda: DEFAULT_REPORT_METRICS)
    date_from: str | None = None
    date_to: str | None = None

    @field_validator("metrics")
    @classmethod
    def normalize_metrics(cls, value: list[ReportMetric]) -> list[ReportMetric]:
        """Deduplicate selected metrics while preserving order."""
        if not value:
            return DEFAULT_REPORT_METRICS
        result: list[ReportMetric] = []
        for metric in value:
            if metric not in result:
                result.append(metric)
        return result


@router.post("", response_model=ReportItem, status_code=status.HTTP_201_CREATED)
def post_report(
    payload: GenerateReportRequest,
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository = Depends(get_scoped_data_repository),
    storage: ReportStorage = Depends(get_report_storage),
) -> ReportItem:
    """Generate a tenant report and store it for later download."""
    return ReportItem.model_validate(
        generate_report(
            current_user,
            repo,
            storage,
            tenant_id=payload.tenant_id,
            report_type=payload.report_type,
            report_format=payload.format,
            metrics=payload.metrics,
            date_from=payload.date_from,
            date_to=payload.date_to,
        )
    )


@router.get("", response_model=ReportListResponse)
def get_reports(
    tenant_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: CurrentUserContext = Depends(get_current_user),
) -> ReportListResponse:
    """Return generated report history for the selected tenant."""
    return ReportListResponse.model_validate(
        list_reports(current_user, tenant_id, limit=limit)
    )


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    current_user: CurrentUserContext = Depends(get_current_user),
    storage: ReportStorage = Depends(get_report_storage),
) -> StreamingResponse:
    """Download a stored report file without regenerating it."""
    report, data = get_report_download(current_user, report_id, storage)
    filename = str(report.get("filename") or "vkallpa-report")
    return StreamingResponse(
        io.BytesIO(data),
        media_type=str(report.get("content_type") or "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
