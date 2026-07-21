from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DataSourceType = Literal["azure_blob", "enedis_mock"]
SyncFrequency = Literal["manual", "daily", "weekly", "monthly"]
SyncRunStatus = Literal["running", "completed", "failed"]
SyncRunTrigger = Literal["manual", "scheduled", "demo_seed"]
ConnectionStatus = Literal["connected", "disconnected", "error"]
AuthorizationStatus = Literal["pending", "active", "revoked", "expired"]
EnedisSegment = Literal["C1", "C2", "C3", "C4", "C5", "P1", "P2", "P3", "P4"]


class DataSourceFieldMapping(BaseModel):
    """Column mapping used to normalize energy files."""

    model_config = ConfigDict(extra="forbid")

    timestamp: str = Field(min_length=1)
    energy_kwh: str = Field(min_length=1)
    power_kw: str | None = None
    site: str | None = None
    energy_type: str | None = None
    location: str | None = None

    @field_validator(
        "timestamp",
        "energy_kwh",
        "power_kw",
        "site",
        "energy_type",
        "location",
        mode="before",
    )
    @classmethod
    def normalize_column_name(cls, value: Any) -> Any:
        """Trim string column names and collapse empty optional values."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


class EnedisUsagePointRequest(BaseModel):
    """Enedis mock usage point linked to a tenant building."""

    model_config = ConfigDict(extra="forbid")

    prm: str = Field(pattern=r"^\d{14}$")
    building_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    authorization_status: AuthorizationStatus = "active"
    meter_type: str = Field(default="Linky", min_length=1)
    segment: EnedisSegment = "C5"
    subscribed_power_kva: float = Field(default=36, ge=0)
    address: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    reference_profile: dict[str, Any] | None = None

    @field_validator("prm", "building_id", "label", "meter_type", mode="before")
    @classmethod
    def strip_required_text(cls, value: Any) -> Any:
        """Trim required Enedis text values."""
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("address", mode="before")
    @classmethod
    def strip_optional_text(cls, value: Any) -> Any:
        """Trim optional Enedis text values."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


class EnedisUsagePointItem(EnedisUsagePointRequest):
    """Stored Enedis mock usage point."""

    id: str | None = None
    tenant_id: str
    created_at: str | None = None
    updated_at: str | None = None


class DataSourceConfigRequest(BaseModel):
    """Payload used to create or update a tenant data source."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    source_type: DataSourceType = "azure_blob"
    name: str = Field(default="Azure Blob Storage", min_length=1)
    container_name: str | None = None
    blob_prefix: str | None = None
    default_sheet_name: str | None = None
    field_mapping: DataSourceFieldMapping
    sync_frequency: SyncFrequency = "daily"
    connection_status: ConnectionStatus = "connected"
    usage_points: list[EnedisUsagePointRequest] = Field(default_factory=list)

    @field_validator("name", "container_name", mode="before")
    @classmethod
    def strip_required_text(cls, value: Any) -> Any:
        """Trim required text values."""
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("tenant_id", "blob_prefix", "default_sheet_name", mode="before")
    @classmethod
    def strip_optional_text(cls, value: Any) -> Any:
        """Trim optional text values."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_source_specific_fields(self) -> "DataSourceConfigRequest":
        """Require Azure container settings only for Azure Blob sources."""
        if self.source_type == "azure_blob" and not self.container_name:
            raise ValueError("container_name is required for Azure Blob sources")
        return self


class DataSourceConfigResponse(BaseModel):
    """Stored data source configuration for one tenant."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    tenant_id: str
    source_type: DataSourceType = "azure_blob"
    name: str
    container_name: str | None = None
    blob_prefix: str | None = None
    default_sheet_name: str | None = None
    field_mapping: DataSourceFieldMapping
    sync_frequency: SyncFrequency = "daily"
    connection_status: ConnectionStatus = "connected"
    last_sync_at: str | None = None
    next_sync_at: str | None = None
    usage_points: list[EnedisUsagePointItem] = Field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None


class DataSourceFileItem(BaseModel):
    """File available in the configured Azure Blob container."""

    name: str
    format: Literal["csv", "xlsx"]


class DataSourceFilesResponse(BaseModel):
    """List of files available for a tenant data source."""

    items: list[DataSourceFileItem]


class DataSourceValidationError(BaseModel):
    """Specific validation error found while previewing a file."""

    field: str
    column: str | None = None
    message: str
    invalid_count: int | None = None


class DataSourcePreviewRequest(BaseModel):
    """Request used to preview and validate a CSV or Excel file."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    blob_name: str = Field(min_length=1)
    sheet_name: str | None = None
    field_mapping: DataSourceFieldMapping | None = None

    @field_validator("tenant_id", "blob_name", "sheet_name", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        """Trim text values."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


class DataSourcePreviewResponse(BaseModel):
    """Preview rows and validation state for an energy file."""

    blob_name: str
    format: Literal["csv", "xlsx"]
    columns: list[str]
    rows: list[dict[str, Any]]
    validation_errors: list[DataSourceValidationError]
    is_valid: bool


class EnedisSyncRequest(BaseModel):
    """Request used to run an Enedis mock ingestion manually."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str | None = None
    start_date: str | None = None
    end_date: str | None = None

    @field_validator("tenant_id", "start_date", "end_date", mode="before")
    @classmethod
    def strip_sync_text(cls, value: Any) -> Any:
        """Trim optional sync text values."""
        if value is None or not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None


class EnedisSyncResponse(BaseModel):
    """Result of an Enedis mock ingestion run."""

    ingestion_run_id: str
    tenant_id: str
    status: Literal["completed", "failed"]
    records_loaded: int
    period_start: str
    period_end: str
    next_sync_at: str | None = None
    anomaly_scoring: dict[str, Any] | None = None


class DataSourceSyncRequest(EnedisSyncRequest):
    """Request used to synchronize the active tenant data source."""


class DataSourceSyncResponse(EnedisSyncResponse):
    """Result of a tenant data source synchronization run."""


class SyncRunItem(BaseModel):
    """Stored synchronization run shown in the history table."""

    id: str
    tenant_id: str
    source_type: DataSourceType
    trigger: SyncRunTrigger = "manual"
    frequency: SyncFrequency
    period_start: str | None = None
    period_end: str | None = None
    status: SyncRunStatus
    records_loaded: int = 0
    errors: list[str] = Field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None
    completed_at: str | None = None


class SyncRunHistoryResponse(BaseModel):
    """List of synchronization runs for one tenant."""

    items: list[SyncRunItem]
