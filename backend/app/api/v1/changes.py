"""Change requests and impact reports (F21, C18)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from fastapi.concurrency import run_in_threadpool

from backend.app.api.deps import DEFAULT_PAGE, Changes, Cursor, IdempotencyKey, Limit
from backend.app.api.v1.schemas import ChangeApprove, ChangeCreate, ChangeReject

router = APIRouter(prefix="/projects/{project_id}/changes", tags=["Changes"])


@router.post("", status_code=201)
async def create_change(
    project_id: str,
    body: ChangeCreate,
    changes: Changes,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Dry-run one parameter change on a copy of the current revision and store the impact report.

    Nothing is changed in the document. A failed dry run is still a 201 with `status: failed` and the report.
    """
    view, replayed = await run_in_threadpool(
        changes.create, project_id, body.model_dump(), idempotency_key
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.get("")
def list_changes(
    project_id: str,
    changes: Changes,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    return changes.list(project_id, limit, cursor).model_dump()


@router.get("/{change_id}")
def get_change(project_id: str, change_id: str, changes: Changes) -> dict[str, Any]:
    """The request with its latest impact report (`report`, `report_hash`, `approvable`)."""
    return changes.get(project_id, change_id)


@router.post("/{change_id}/approve")
async def approve_change(
    project_id: str, change_id: str, body: ChangeApprove, changes: Changes
) -> dict[str, Any]:
    """Approve the reviewed report and apply it as a new revision linked to this request."""
    return await run_in_threadpool(
        changes.approve, project_id, change_id, body.report_hash
    )


@router.post("/{change_id}/reject")
def reject_change(
    project_id: str, change_id: str, body: ChangeReject, changes: Changes
) -> dict[str, Any]:
    return changes.reject(project_id, change_id, body.reason)
