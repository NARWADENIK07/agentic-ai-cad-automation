"""Audit log read (F18)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from backend.app.api.deps import DEFAULT_PAGE, Audit, Cursor, Limit

router = APIRouter(prefix="/projects/{project_id}/audit", tags=["Audit"])


@router.get("")
def list_audit(
    project_id: str,
    audit: Audit,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
    kind: Annotated[str | None, Query(max_length=48)] = None,
    actor: Annotated[str | None, Query(max_length=64)] = None,
    request_id: Annotated[str | None, Query(max_length=48)] = None,
    since: Annotated[
        str | None, Query(max_length=40, description="ISO 8601 UTC, inclusive.")
    ] = None,
    until: Annotated[
        str | None, Query(max_length=40, description="ISO 8601 UTC, inclusive.")
    ] = None,
) -> dict[str, Any]:
    """Audit events of the project, newest first. Data is redacted."""
    return audit.list(
        project_id,
        limit,
        cursor,
        kind=kind,
        actor=actor,
        request_id=request_id,
        since=since,
        until=until,
    ).model_dump()
