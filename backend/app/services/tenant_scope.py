from __future__ import annotations

from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import HTTPException, status

from ..auth.service import CurrentUserContext
from ..core.constants import ROLE_VKALLPA_ADMIN
from ..core.mongo import get_companies_collection


def resolve_tenant_id(
    actor: CurrentUserContext,
    requested_tenant_id: str | None,
) -> str:
    """Resolve and authorize a tenant identifier for tenant-scoped modules."""
    if actor.role == ROLE_VKALLPA_ADMIN:
        if not requested_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required",
            )
        company = get_company_by_identifier(requested_tenant_id)
        if company is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )
        return str(company.get("tenant_id") or company["slug"])

    actor_tenant_id = actor.company_tenant_id
    if actor_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current user is not associated with a tenant",
        )
    if requested_tenant_id in {
        None,
        actor_tenant_id,
        actor.company_id,
        actor.company_slug,
    }:
        return actor_tenant_id
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")


def get_company_by_identifier(identifier: str) -> dict[str, Any] | None:
    """Return a company document by ObjectId, tenant_id, or slug."""
    companies = get_companies_collection()
    object_id = _parse_object_id(identifier)
    if object_id is not None:
        company = companies.find_one({"_id": object_id})
        if company is not None:
            return company
    company = companies.find_one({"tenant_id": identifier})
    if company is not None:
        return company
    return companies.find_one({"slug": identifier})


def _parse_object_id(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except InvalidId:
        return None
