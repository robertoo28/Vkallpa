from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..auth.dependencies import (
    get_current_user,
    get_scoped_data_repository,
    require_module_access,
)
from ..auth.service import CurrentUserContext
from ..services.analytics import EnergyRepository
from ..services.carbone import build_carbon_summary
from ..services.data_repository import DataRepository, ScopedDataRepository
from ..services.enedis_mock import EnedisMongoRepository

router = APIRouter(
    prefix="/carbone",
    tags=["carbone"],
    dependencies=[Depends(require_module_access("carbone"))],
)


class CarbonFilters(BaseModel):
    """Filters applied to the carbon summary."""

    site_id: str | None = None
    date_from: str | None = None
    date_to: str | None = None


class CarbonPeriod(BaseModel):
    """Period covered by the carbon summary."""

    start_date: str | None = None
    end_date: str | None = None


class CarbonTotals(BaseModel):
    """Tenant carbon accounting totals."""

    energy_kwh: float
    display_energy: float
    energy_unit: str
    carbon_kg_co2e: float
    carbon_tco2e: float
    estimated_cost: float
    currency: str
    building_count: int
    site_count: int


class CarbonEmissionFactor(BaseModel):
    """Emission factor metadata used for carbon conversion."""

    kg_co2e_per_kwh: float
    unit: str
    source: str
    reference: str
    url: str


class CarbonSite(BaseModel):
    """Per-site carbon accounting row."""

    id: str
    label: str
    energy_kwh: float
    share_of_total: float
    carbon_kg_co2e: float
    carbon_tco2e: float


class CarbonSource(BaseModel):
    """Energy data source metadata used by the summary."""

    energy: str | None = None
    sites: str | None = None


class CarbonSummaryResponse(BaseModel):
    """Tenant-scoped Carbone response."""

    tenant_id: str
    filters: CarbonFilters
    period: CarbonPeriod
    totals: CarbonTotals
    emission_factor: CarbonEmissionFactor
    sites: list[CarbonSite]
    source: CarbonSource


@router.get("/summary", response_model=CarbonSummaryResponse)
def get_carbon_summary(
    tenant_id: str | None = Query(default=None, max_length=120),
    site_id: str | None = Query(default=None, min_length=1, max_length=160),
    date_from: str | None = Query(default=None, max_length=10),
    date_to: str | None = Query(default=None, max_length=10),
    current_user: CurrentUserContext = Depends(get_current_user),
    repo: EnergyRepository
    | DataRepository
    | ScopedDataRepository
    | EnedisMongoRepository = Depends(get_scoped_data_repository),
) -> CarbonSummaryResponse:
    """Return energy-derived carbon accounting for a tenant."""
    return CarbonSummaryResponse.model_validate(
        build_carbon_summary(
            current_user,
            repo,
            tenant_id,
            site_id=site_id,
            date_from=date_from,
            date_to=date_to,
        )
    )
