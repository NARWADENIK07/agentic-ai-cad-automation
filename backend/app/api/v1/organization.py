"""Organization and members (F18 basics)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.app.api.deps import Organization
from backend.app.api.v1.schemas import MemberAdd, MemberRole

router = APIRouter(prefix="/organization", tags=["Organization"])


@router.get("")
def get_organization(organization: Organization) -> dict[str, Any]:
    """The caller's organization with its members and the caller's role."""
    return organization.get()


@router.post("/members", status_code=201)
def add_member(body: MemberAdd, organization: Organization) -> dict[str, Any]:
    """Add an existing account by e-mail (admin and owner)."""
    return organization.add(body.email, body.role)


@router.patch("/members/{user_id}")
def set_member_role(
    user_id: str, body: MemberRole, organization: Organization
) -> dict[str, Any]:
    return organization.set_role(user_id, body.role)
