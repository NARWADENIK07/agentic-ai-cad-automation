"""Jobs (F13): a job is one agent request running in the background.

Live events: WebSocket `/api/v1/ws/jobs/{job_id}?after=<sequence>` (see `ws.py`) or poll
`GET .../events?after=<sequence>`.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response

from backend.app.api.deps import (
    DEFAULT_PAGE,
    AgentRequests,
    Cursor,
    IdempotencyKey,
    Jobs,
    Limit,
)
from backend.app.api.v1.schemas import JobCreate

router = APIRouter(prefix="/projects/{project_id}/jobs", tags=["Jobs"])
After = Annotated[
    int,
    Query(
        ge=0, description="Only events with a higher `sequence` (the last one you saw)."
    ),
]


@router.post("", status_code=202)
def create_job(
    project_id: str,
    body: JobCreate,
    requests: AgentRequests,
    jobs: Jobs,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Create an agent request and queue its job. Same idempotency scope as `POST /requests`."""
    view, replayed = requests.create(
        project_id,
        body.text,
        body.adapter_id,
        body.conversation_id,
        idempotency_key,
        body.timeout_seconds,
        body.drawing_id,
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return jobs.get(project_id, view["job_id"])


@router.get("")
def list_jobs(
    project_id: str, jobs: Jobs, limit: Limit = DEFAULT_PAGE, cursor: Cursor = None
) -> dict[str, Any]:
    return jobs.list(project_id, limit, cursor).model_dump()


@router.get("/{job_id}")
def get_job(project_id: str, job_id: str, jobs: Jobs) -> dict[str, Any]:
    return jobs.get(project_id, job_id)


@router.get("/{job_id}/events")
def job_events(
    project_id: str, job_id: str, jobs: Jobs, after: After = 0
) -> dict[str, Any]:
    """C10 events in `sequence` order, after the given sequence number."""
    items = jobs.events(project_id, job_id, after)
    return {"items": items, "next_cursor": None}


@router.post("/{job_id}/cancel")
def cancel_job(project_id: str, job_id: str, jobs: Jobs) -> dict[str, Any]:
    """Stop the job. A running CAD process is killed; the source revision is never changed by a cancelled run.
    The job becomes `cancelled` (immediately if it was queued or paused, when the worker stops otherwise)."""
    return jobs.cancel(project_id, job_id)
