"""Batches of workflow runs (F27, ADR D-038, CONTRACTS C21).

A batch is a parameter sweep: each item creates a new document. It is high risk, so it runs only after a confirmation
of its hash and item count by a reviewer, admin or owner. Items run one after another; one failing item does not
disturb the others.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from fastapi.concurrency import run_in_threadpool

from backend.app.api.deps import DEFAULT_PAGE, Batches, Cursor, IdempotencyKey, Limit
from backend.app.api.v1.schemas import BatchConfirm, BatchCreate

router = APIRouter(prefix="/projects/{project_id}/batches", tags=["Batches"])


@router.post("", status_code=201)
async def create_batch(
    project_id: str,
    body: BatchCreate,
    batches: Batches,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Expand the items into plans and store the batch `awaiting_confirmation`. Any invalid item refuses the whole batch
    (`details.item_index` names it) and nothing is stored. Nothing runs yet."""
    view, replayed = await run_in_threadpool(
        batches.create, project_id, body.model_dump(), idempotency_key
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.get("")
def list_batches(
    project_id: str,
    batches: Batches,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    return batches.list(project_id, limit, cursor).model_dump()


@router.get("/{batch_id}")
def get_batch(project_id: str, batch_id: str, batches: Batches) -> dict[str, Any]:
    """The batch with the status of every item (`queued running completed failed cancelled skipped`)."""
    return batches.get(project_id, batch_id)


@router.post("/{batch_id}/confirm", status_code=202)
async def confirm_batch(
    project_id: str, batch_id: str, body: BatchConfirm, batches: Batches
) -> dict[str, Any]:
    """Confirm with the `batch_hash` and the exact item count. A different hash is `APPROVAL_REQUIRED`, a different
    count `INVALID_PARAMETERS`; either way nothing runs. Engineers cannot confirm; reviewers, admins and owners can."""
    return await run_in_threadpool(
        batches.confirm, project_id, batch_id, body.batch_hash, body.confirm_item_count
    )


@router.post("/{batch_id}/cancel")
async def cancel_batch(
    project_id: str, batch_id: str, batches: Batches
) -> dict[str, Any]:
    """Stop the batch. The running item's CAD process is killed, finished items keep their revisions, the rest are `cancelled`."""
    return await run_in_threadpool(batches.cancel, project_id, batch_id)
