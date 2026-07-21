from __future__ import annotations

import io
import re
from datetime import date, datetime, time, timezone
from html import escape
from typing import Any, Literal, Protocol, cast
from uuid import uuid4

from azure.storage.blob import ContentSettings
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..auth.service import CurrentUserContext
from ..core.azure import AzureBlobClient
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import (
    get_anomalies_collection,
    get_audit_logs_collection,
    get_companies_collection,
    get_reports_collection,
    serialize_mongo_id,
)
from .analytics import (
    EnergyRepository,
    build_energy_heatmap,
    build_energy_kpis,
    build_energy_trends,
)
from .dashboard_filters import DashboardFilters, build_dashboard_filters
from .file_storage import LocalFileStorage, get_local_storage_root

ReportType = Literal["executive", "detailed", "compliance"]
ReportFormat = Literal["pdf", "excel"]
ReportMetric = Literal["consumption", "cost", "carbon", "anomalies"]
ReportFile = tuple[bytes, str, str]

REPORT_TYPE_LABELS: dict[str, str] = {
    "executive": "Ejecutivo",
    "detailed": "Detallado",
    "compliance": "Cumplimiento Normativo",
}
REPORT_FORMAT_EXTENSIONS = {"pdf": "pdf", "excel": "xlsx"}
REPORT_FORMAT_MIME_TYPES = {
    "pdf": "application/pdf",
    "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
REPORT_METRIC_LABELS: dict[str, str] = {
    "consumption": "Consumo",
    "cost": "Costo",
    "carbon": "Carbono",
    "anomalies": "Anomalias",
}
DEFAULT_REPORT_METRICS: list[ReportMetric] = [
    "consumption",
    "cost",
    "carbon",
    "anomalies",
]
MAX_HISTORY_LIMIT = 100


class ReportStorage(Protocol):
    """Storage contract for generated report binary files."""

    def upload_bytes(
        self,
        blob_name: str,
        data: bytes,
        content_type: str,
    ) -> str:
        """Persist a report file and return its storage URL."""
        ...

    def download_bytes(self, blob_name: str) -> bytes:
        """Read a previously persisted report file."""
        ...


class AzureReportStorage:
    """Store report files in the configured Azure Blob Storage container."""

    def __init__(self) -> None:
        self._client = AzureBlobClient()

    def upload_bytes(
        self,
        blob_name: str,
        data: bytes,
        content_type: str,
    ) -> str:
        """Upload a report file to Azure Blob Storage."""
        container = self._client.get_container_client()
        blob_client = container.get_blob_client(blob_name)
        blob_client.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        return str(blob_client.url)

    def download_bytes(self, blob_name: str) -> bytes:
        """Download a report file from Azure Blob Storage."""
        container = self._client.get_container_client()
        blob_client = container.get_blob_client(blob_name)
        return bytes(blob_client.download_blob().readall())


_DEFAULT_REPORT_STORAGE: ReportStorage | None = None


def get_report_storage() -> ReportStorage:
    """Return the process-wide report storage implementation."""
    global _DEFAULT_REPORT_STORAGE
    if _DEFAULT_REPORT_STORAGE is None:
        local_root = get_local_storage_root()
        if local_root is not None:
            _DEFAULT_REPORT_STORAGE = LocalFileStorage(
                local_root,
                url_prefix="local://artifacts",
            )
        else:
            _DEFAULT_REPORT_STORAGE = AzureReportStorage()
    return _DEFAULT_REPORT_STORAGE


def generate_report(
    actor: CurrentUserContext,
    repo: EnergyRepository,
    storage: ReportStorage,
    *,
    tenant_id: str | None,
    report_type: ReportType,
    report_format: ReportFormat,
    metrics: list[ReportMetric],
    date_from: str | None,
    date_to: str | None,
) -> dict[str, Any]:
    """Generate, store, and register a tenant report."""
    tenant = _resolve_report_tenant(actor, tenant_id)
    filters = build_dashboard_filters(date_from=date_from, date_to=date_to)
    selected_metrics = metrics or DEFAULT_REPORT_METRICS
    dataset = _build_report_dataset(
        actor,
        repo,
        tenant,
        filters,
        selected_metrics,
    )
    data, filename, content_type = _render_report_file(
        dataset,
        report_type,
        report_format,
    )
    blob_name = _build_blob_name(dataset["tenant_id"], report_format)
    storage_url = _upload_report(storage, blob_name, data, content_type)

    now = _utcnow()
    reports = get_reports_collection()
    doc = {
        "tenant_id": dataset["tenant_id"],
        "tenant_name": dataset["tenant_name"],
        "report_type": report_type,
        "format": report_format,
        "metrics": selected_metrics,
        "period": dataset["period"],
        "filename": filename,
        "content_type": content_type,
        "file_size": len(data),
        "blob_name": blob_name,
        "storage_url": storage_url,
        "status": "generated",
        "generated_by_user_id": _parse_object_id(actor.user_id),
        "created_at": now,
        "updated_at": now,
    }
    result = reports.insert_one(doc)
    report_id = serialize_mongo_id(result.inserted_id) or ""
    download_url = _build_download_url(report_id)
    reports.update_one(
        {"_id": result.inserted_id},
        {"$set": {"download_url": download_url}},
    )
    doc.update({"_id": result.inserted_id, "download_url": download_url})
    _record_audit_log(
        actor,
        dataset["tenant_id"],
        "reports.generated",
        report_id,
        {
            "report_type": report_type,
            "format": report_format,
            "metrics": selected_metrics,
        },
    )
    return _serialize_report(doc)


def list_reports(
    actor: CurrentUserContext,
    tenant_id: str | None,
    *,
    limit: int = 50,
) -> dict[str, Any]:
    """Return generated report history for the authorized tenant."""
    tenant = _resolve_report_tenant(actor, tenant_id)
    bounded_limit = max(1, min(limit, MAX_HISTORY_LIMIT))
    docs = (
        get_reports_collection()
        .find({"tenant_id": tenant["tenant_id"]})
        .sort("created_at", -1)
        .limit(bounded_limit)
    )
    return {
        "tenant_id": tenant["tenant_id"],
        "items": [_serialize_report(doc) for doc in docs],
    }


def get_report_download(
    actor: CurrentUserContext,
    report_id: str,
    storage: ReportStorage,
) -> tuple[dict[str, Any], bytes]:
    """Return report metadata and binary content for an authorized download."""
    object_id = _parse_object_id(report_id)
    if object_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found",
        )

    report = get_reports_collection().find_one({"_id": object_id})
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found",
        )
    _resolve_report_tenant(actor, str(report.get("tenant_id")))
    try:
        data = storage.download_bytes(str(report["blob_name"]))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Report storage unavailable",
        ) from exc
    return report, data


def _build_report_dataset(
    actor: CurrentUserContext,
    repo: EnergyRepository,
    tenant: dict[str, str],
    filters: DashboardFilters,
    metrics: list[ReportMetric],
) -> dict[str, Any]:
    kpis = build_energy_kpis(
        actor,
        repo,
        tenant_id=tenant["tenant_id"],
        filters=filters,
    )
    heatmap = build_energy_heatmap(
        actor,
        repo,
        tenant_id=tenant["tenant_id"],
        filters=filters,
    )
    trends = build_energy_trends(
        actor,
        repo,
        tenant_id=tenant["tenant_id"],
        filters=filters,
    )
    anomalies = _build_anomaly_section(tenant["tenant_id"], filters)
    return {
        "tenant_id": tenant["tenant_id"],
        "tenant_name": tenant["tenant_name"],
        "generated_at": _utcnow(),
        "metrics": metrics,
        "period": _build_period(kpis, filters),
        "kpis": kpis,
        "heatmap": heatmap,
        "trends": trends,
        "anomalies": anomalies,
    }


def _render_report_file(
    dataset: dict[str, Any],
    report_type: ReportType,
    report_format: ReportFormat,
) -> ReportFile:
    if report_format == "pdf":
        return _render_pdf_report(dataset, report_type)
    return _render_excel_report(dataset, report_type)


def _render_pdf_report(dataset: dict[str, Any], report_type: ReportType) -> ReportFile:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=0.45 * inch,
        leftMargin=0.45 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
    )
    styles = _build_pdf_styles()
    story: list[Any] = [
        Paragraph("V-Kallpa Energy Analytics", styles["eyebrow"]),
        Paragraph(
            f"Reporte {REPORT_TYPE_LABELS[report_type]}",
            styles["title"],
        ),
        Paragraph(
            _pdf_text(
                f"{dataset['tenant_name']} - "
                f"{_period_label(dataset['period'])} - "
                f"Generado {_format_datetime(dataset['generated_at'])}"
            ),
            styles["subtitle"],
        ),
        Spacer(1, 12),
    ]
    story.extend(_build_pdf_summary_section(dataset, report_type, styles))

    if report_type in {"detailed", "executive"}:
        story.extend(_build_pdf_site_section(dataset, styles))

    if report_type == "detailed":
        story.extend(_build_pdf_trend_section(dataset, styles))

    if "anomalies" in dataset["metrics"]:
        story.extend(_build_pdf_anomaly_section(dataset, styles))

    if report_type == "compliance":
        story.extend(_build_pdf_compliance_section(dataset, styles))

    doc.build(story)
    data = buffer.getvalue()
    return (
        data,
        _build_filename(dataset["tenant_id"], report_type, "pdf"),
        REPORT_FORMAT_MIME_TYPES["pdf"],
    )


def _render_excel_report(
    dataset: dict[str, Any],
    report_type: ReportType,
) -> ReportFile:
    workbook = Workbook()
    summary = cast(Worksheet, workbook.active)
    summary.title = "Resumen"
    _write_excel_summary(summary, dataset, report_type)
    _write_excel_sites(workbook.create_sheet("Sitios"), dataset)
    if report_type == "detailed":
        _write_excel_trends(workbook.create_sheet("Tendencias"), dataset)
    _write_excel_anomalies(workbook.create_sheet("Anomalias"), dataset)
    if report_type == "compliance":
        _write_excel_compliance(workbook.create_sheet("Cumplimiento"), dataset)

    buffer = io.BytesIO()
    workbook.save(buffer)
    data = buffer.getvalue()
    return (
        data,
        _build_filename(dataset["tenant_id"], report_type, "excel"),
        REPORT_FORMAT_MIME_TYPES["excel"],
    )


def _build_pdf_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "VkallpaTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=26,
            textColor=colors.HexColor("#0c323c"),
            spaceAfter=8,
        ),
        "eyebrow": ParagraphStyle(
            "VkallpaEyebrow",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#6b7c81"),
            uppercase=True,
            spaceAfter=4,
        ),
        "subtitle": ParagraphStyle(
            "VkallpaSubtitle",
            parent=base["Normal"],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#43555a"),
        ),
        "section": ParagraphStyle(
            "VkallpaSection",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=colors.HexColor("#0c323c"),
            spaceBefore=12,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "VkallpaBody",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#10242a"),
        ),
    }


def _build_pdf_summary_section(
    dataset: dict[str, Any],
    report_type: ReportType,
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    kpis = dataset["kpis"]
    rows = [["Indicador", "Valor"]]
    if "consumption" in dataset["metrics"]:
        rows.append(
            [
                "Consumo total",
                _format_energy(kpis.get("display_consumption"), kpis),
            ]
        )
        rows.append(["Sitios incluidos", str(kpis.get("building_count", 0))])
    if "cost" in dataset["metrics"]:
        rows.append(["Costo estimado", _format_money(kpis.get("estimated_cost"), kpis)])
    if "carbon" in dataset["metrics"]:
        rows.append(["Carbono", _format_carbon(kpis.get("carbon_tco2e"))])

    section = [
        Paragraph(f"Resumen {REPORT_TYPE_LABELS[report_type]}", styles["section"]),
        _build_pdf_table(rows, [2.2 * inch, 3.8 * inch]),
    ]
    return section


def _build_pdf_site_section(
    dataset: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    sites = dataset["heatmap"].get("sites", [])[:8]
    rows = [["Sitio", "Consumo", "Participacion", "Nivel"]]
    for site in sites:
        rows.append(
            [
                str(site.get("label") or site.get("id") or "Sitio"),
                _format_number(site.get("display_consumption")),
                _format_percent(site.get("share_of_total")),
                str(site.get("level") or "-"),
            ]
        )
    if len(rows) == 1:
        rows.append(["Sin datos", "-", "-", "-"])
    return [
        Paragraph("Consumo por sitio", styles["section"]),
        _build_pdf_table(rows, [2.2 * inch, 1.25 * inch, 1.25 * inch, 1.0 * inch]),
    ]


def _build_pdf_trend_section(
    dataset: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    weekly = dataset["trends"].get("weekly", {})
    rows = [["Dia", "Semana actual", "Semana previa"]]
    for point in weekly.get("points", [])[:7]:
        rows.append(
            [
                str(point.get("label") or "-"),
                _format_number(point.get("current_display_consumption")),
                _format_number(point.get("previous_display_consumption")),
            ]
        )
    if len(rows) == 1:
        rows.append(["Sin datos", "-", "-"])
    return [
        Paragraph("Tendencia semanal", styles["section"]),
        _build_pdf_table(rows, [1.4 * inch, 2.1 * inch, 2.1 * inch]),
    ]


def _build_pdf_anomaly_section(
    dataset: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    anomaly_summary = dataset["anomalies"]["summary"]
    rows = [
        ["Indicador", "Valor"],
        ["Total", str(anomaly_summary["total"])],
        ["Alta severidad", str(anomaly_summary["by_severity"].get("high", 0))],
        ["Pendientes", str(anomaly_summary["by_status"].get("pending", 0))],
        ["Resueltas", str(anomaly_summary["by_status"].get("resolved", 0))],
    ]
    section: list[Any] = [
        Paragraph("Anomalias detectadas", styles["section"]),
        _build_pdf_table(rows, [2.2 * inch, 3.8 * inch]),
    ]
    if dataset["anomalies"]["items"]:
        detail_rows = [["Fecha", "Sitio", "Severidad", "Energia"]]
        for item in dataset["anomalies"]["items"][:6]:
            detail_rows.append(
                [
                    str(item.get("timestamp") or "-")[:16],
                    str(item.get("site_label") or item.get("site_id") or "Sitio"),
                    str(item.get("severity") or "-"),
                    _format_number(item.get("energy_kwh")),
                ]
            )
        section.extend(
            [
                Spacer(1, 8),
                _build_pdf_table(
                    detail_rows,
                    [1.4 * inch, 2.0 * inch, 1.2 * inch, 1.2 * inch],
                ),
            ]
        )
    return section


def _build_pdf_compliance_section(
    dataset: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    kpis = dataset["kpis"]
    anomalies = dataset["anomalies"]["summary"]
    rows = [
        ["Control", "Resultado"],
        ["Periodo documentado", _period_label(dataset["period"])],
        ["Factor carbono aplicado", str(kpis.get("carbon_factor_kg_per_kwh") or 0)],
        ["Tarifa aplicada", str(kpis.get("tariff_per_kwh") or 0)],
        ["Anomalias abiertas", str(anomalies["by_status"].get("pending", 0))],
    ]
    return [
        PageBreak(),
        Paragraph("Cumplimiento normativo", styles["section"]),
        Paragraph(
            "Este reporte consolida evidencias de consumo, costo, carbono y "
            "anomalias para revision interna.",
            styles["body"],
        ),
        Spacer(1, 8),
        _build_pdf_table(rows, [2.6 * inch, 3.5 * inch]),
    ]


def _build_pdf_table(rows: list[list[str]], widths: list[float]) -> Table:
    header_style = ParagraphStyle(
        "VkallpaTableHeader",
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
    )
    cell_style = ParagraphStyle(
        "VkallpaTableCell",
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#10242a"),
    )
    table_rows = [
        [
            Paragraph(_pdf_text(value), header_style if row_index == 0 else cell_style)
            for value in row
        ]
        for row_index, row in enumerate(rows)
    ]
    table = Table(table_rows, colWidths=widths)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0c323c")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d8e1e3")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f7fafb")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _write_excel_summary(
    sheet: Worksheet,
    dataset: dict[str, Any],
    report_type: ReportType,
) -> None:
    kpis = dataset["kpis"]
    rows = [
        ("Reporte", REPORT_TYPE_LABELS[report_type]),
        ("Tenant", dataset["tenant_name"]),
        ("Periodo", _period_label(dataset["period"])),
        ("Generado", _format_datetime(dataset["generated_at"])),
        ("Consumo total", _format_energy(kpis.get("display_consumption"), kpis)),
        ("Costo estimado", _format_money(kpis.get("estimated_cost"), kpis)),
        ("Carbono", _format_carbon(kpis.get("carbon_tco2e"))),
        ("Sitios incluidos", kpis.get("building_count", 0)),
    ]
    _write_key_value_sheet(sheet, "Resumen del reporte", rows)


def _write_excel_sites(sheet: Worksheet, dataset: dict[str, Any]) -> None:
    rows: list[list[Any]] = [["Sitio", "Consumo", "Participacion", "Nivel"]]
    for site in dataset["heatmap"].get("sites", []):
        rows.append(
            [
                site.get("label") or site.get("id") or "Sitio",
                site.get("display_consumption") or 0,
                site.get("share_of_total") or 0,
                site.get("level") or "-",
            ]
        )
    _write_table_sheet(sheet, "Consumo por sitio", rows)


def _write_excel_trends(sheet: Worksheet, dataset: dict[str, Any]) -> None:
    rows: list[list[Any]] = [["Dia", "Fecha actual", "Semana actual", "Semana previa"]]
    for point in dataset["trends"].get("weekly", {}).get("points", []):
        rows.append(
            [
                point.get("label") or "-",
                point.get("current_date") or "-",
                point.get("current_display_consumption") or 0,
                point.get("previous_display_consumption") or 0,
            ]
        )
    _write_table_sheet(sheet, "Tendencia semanal", rows)


def _write_excel_anomalies(sheet: Worksheet, dataset: dict[str, Any]) -> None:
    rows: list[list[Any]] = [
        ["Fecha", "Sitio", "Severidad", "Estado", "Energia", "Score"]
    ]
    for item in dataset["anomalies"]["items"]:
        rows.append(
            [
                item.get("timestamp") or "-",
                item.get("site_label") or item.get("site_id") or "Sitio",
                item.get("severity") or "-",
                item.get("status") or "-",
                item.get("energy_kwh") or 0,
                item.get("score") or 0,
            ]
        )
    _write_table_sheet(sheet, "Anomalias", rows)


def _write_excel_compliance(sheet: Worksheet, dataset: dict[str, Any]) -> None:
    kpis = dataset["kpis"]
    anomalies = dataset["anomalies"]["summary"]
    rows = [
        ("Periodo documentado", _period_label(dataset["period"])),
        ("Factor carbono aplicado", kpis.get("carbon_factor_kg_per_kwh") or 0),
        ("Tarifa aplicada", kpis.get("tariff_per_kwh") or 0),
        ("Anomalias abiertas", anomalies["by_status"].get("pending", 0)),
    ]
    _write_key_value_sheet(sheet, "Cumplimiento", rows)


def _write_key_value_sheet(
    sheet: Worksheet,
    title: str,
    rows: list[tuple[str, Any]],
) -> None:
    sheet.append([title])
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2)
    _style_title_row(sheet)
    for label, value in rows:
        sheet.append([label, value])
    _autosize_columns(sheet)


def _write_table_sheet(sheet: Worksheet, title: str, rows: list[list[Any]]) -> None:
    sheet.append([title])
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(rows[0]))
    _style_title_row(sheet)
    for row in rows:
        sheet.append(row)
    _style_header_row(sheet, 2)
    _autosize_columns(sheet)


def _style_title_row(sheet: Worksheet) -> None:
    cell = sheet.cell(row=1, column=1)
    cell.font = Font(bold=True, size=14, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="0C323C")
    cell.alignment = Alignment(horizontal="center")


def _style_header_row(sheet: Worksheet, row_number: int) -> None:
    for cell in sheet[row_number]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0C323C")


def _autosize_columns(sheet: Worksheet) -> None:
    for index, column_cells in enumerate(sheet.columns, start=1):
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        column_letter = get_column_letter(index)
        sheet.column_dimensions[column_letter].width = min(max_length + 2, 42)


def _resolve_report_tenant(
    actor: CurrentUserContext,
    requested_tenant_id: str | None,
) -> dict[str, str]:
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = _find_company_by_identifier(requested_tenant_id)
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        return _tenant_payload(company)

    actor_tenant_id = actor.company_tenant_id
    if actor_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id not in {None, actor_tenant_id, actor.company_id}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    company = _find_company_by_identifier(actor_tenant_id)
    if company is None:
        return {
            "tenant_id": actor_tenant_id,
            "tenant_name": actor.company_name or actor_tenant_id,
        }
    return _tenant_payload(company)


def _find_company_by_identifier(identifier: str) -> dict[str, Any] | None:
    object_id = _parse_object_id(identifier)
    companies = get_companies_collection()
    if object_id is not None:
        company = companies.find_one({"_id": object_id})
        if company is not None:
            return company
    return companies.find_one({"tenant_id": identifier})


def _tenant_payload(company: dict[str, Any]) -> dict[str, str]:
    tenant_id = str(company.get("tenant_id") or company["slug"])
    tenant_name = str(company.get("name") or tenant_id)
    return {"tenant_id": tenant_id, "tenant_name": tenant_name}


def _build_anomaly_section(
    tenant_id: str,
    filters: DashboardFilters,
) -> dict[str, Any]:
    query: dict[str, Any] = {"tenant_id": tenant_id}
    timestamp_filter = _build_anomaly_timestamp_filter(filters)
    if timestamp_filter:
        query["timestamp"] = timestamp_filter

    collection = get_anomalies_collection()
    docs = list(collection.find(query).sort("timestamp", -1).limit(100))
    by_status = {"pending": 0, "in_review": 0, "resolved": 0}
    by_severity = {"high": 0, "medium": 0, "low": 0}
    for doc in docs:
        doc_status = str(doc.get("status") or "pending")
        doc_severity = str(doc.get("severity") or "low")
        if doc_status in by_status:
            by_status[doc_status] += 1
        if doc_severity in by_severity:
            by_severity[doc_severity] += 1
    return {
        "summary": {
            "total": len(docs),
            "by_status": by_status,
            "by_severity": by_severity,
        },
        "items": [_serialize_anomaly_item(doc) for doc in docs],
    }


def _build_anomaly_timestamp_filter(filters: DashboardFilters) -> dict[str, datetime]:
    timestamp_filter: dict[str, datetime] = {}
    if filters.date_from is not None:
        timestamp_filter["$gte"] = datetime.combine(
            filters.date_from,
            time.min,
            tzinfo=timezone.utc,
        )
    if filters.date_to is not None:
        timestamp_filter["$lte"] = datetime.combine(
            filters.date_to,
            time.max,
            tzinfo=timezone.utc,
        )
    return timestamp_filter


def _serialize_anomaly_item(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": serialize_mongo_id(doc.get("_id")),
        "timestamp": _serialize_datetime(doc.get("timestamp")),
        "site_id": doc.get("site_id"),
        "site_label": doc.get("site_label") or doc.get("building_label"),
        "severity": doc.get("severity", "low"),
        "status": doc.get("status", "pending"),
        "energy_kwh": _float_or_none(doc.get("energy_kwh")),
        "score": _float_or_none(doc.get("score")) or 0.0,
    }


def _build_period(
    kpis: dict[str, Any],
    filters: DashboardFilters,
) -> dict[str, str | None]:
    kpi_period = kpis.get("period") or {}
    return {
        "start_date": _date_to_string(filters.date_from)
        or kpi_period.get("start_date"),
        "end_date": _date_to_string(filters.date_to) or kpi_period.get("end_date"),
    }


def _upload_report(
    storage: ReportStorage,
    blob_name: str,
    data: bytes,
    content_type: str,
) -> str:
    try:
        return storage.upload_bytes(blob_name, data, content_type)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Report storage unavailable",
        ) from exc


def _build_blob_name(tenant_id: str, report_format: ReportFormat) -> str:
    now = _utcnow()
    extension = REPORT_FORMAT_EXTENSIONS[report_format]
    return (
        f"reports/{_safe_slug(tenant_id)}/{now:%Y/%m}/"
        f"{now:%Y%m%d%H%M%S}-{uuid4().hex}.{extension}"
    )


def _build_filename(
    tenant_id: str,
    report_type: ReportType,
    report_format: ReportFormat,
) -> str:
    now = _utcnow()
    extension = REPORT_FORMAT_EXTENSIONS[report_format]
    return (
        f"vkallpa-{_safe_slug(tenant_id)}-{report_type}-{now:%Y%m%d%H%M%S}.{extension}"
    )


def _safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "tenant"


def _build_download_url(report_id: str) -> str:
    return f"/api/v1/reports/{report_id}/download"


def _serialize_report(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": serialize_mongo_id(doc.get("_id")),
        "tenant_id": doc.get("tenant_id"),
        "tenant_name": doc.get("tenant_name"),
        "report_type": doc.get("report_type"),
        "format": doc.get("format"),
        "metrics": list(doc.get("metrics") or []),
        "period": doc.get("period") or {},
        "filename": doc.get("filename"),
        "content_type": doc.get("content_type"),
        "file_size": int(doc.get("file_size") or 0),
        "download_url": doc.get("download_url"),
        "storage_url": doc.get("storage_url"),
        "status": doc.get("status", "generated"),
        "created_at": _serialize_datetime(doc.get("created_at")),
    }


def _record_audit_log(
    actor: CurrentUserContext,
    tenant_id: str,
    action: str,
    target_id: str,
    details: dict[str, Any],
) -> None:
    get_audit_logs_collection().insert_one(
        {
            "tenant_id": tenant_id,
            "action": action,
            "target_id": target_id,
            "actor_user_id": _parse_object_id(actor.user_id),
            "details": details,
            "created_at": _utcnow(),
        }
    )


def _parse_object_id(value: Any) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except (InvalidId, TypeError):
        return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_datetime(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _date_to_string(value: date | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _period_label(period: dict[str, Any]) -> str:
    start = period.get("start_date") or "sin inicio"
    end = period.get("end_date") or "sin fin"
    return f"{start} a {end}"


def _format_energy(value: Any, kpis: dict[str, Any]) -> str:
    unit = str(kpis.get("energy_unit") or "kWh")
    return f"{_format_number(value)} {unit}"


def _format_money(value: Any, kpis: dict[str, Any]) -> str:
    currency = str(kpis.get("currency") or "USD")
    return f"{_format_number(value)} {currency}"


def _format_carbon(value: Any) -> str:
    return f"{_format_number(value)} tCO2e"


def _format_number(value: Any) -> str:
    number = _float_or_none(value)
    if number is None:
        return "-"
    return f"{number:,.2f}"


def _format_percent(value: Any) -> str:
    number = _float_or_none(value)
    if number is None:
        return "-"
    return f"{number * 100:.1f}%"


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pdf_text(value: Any) -> str:
    return escape(str(value))
