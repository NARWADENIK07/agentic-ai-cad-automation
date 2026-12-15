"""Jobs (F12). Stubbed state until F13: a job is recorded as `queued` and nothing runs it yet."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from backend.app.api.deps import DEFAULT_PAGE, Cursor, IdempotencyKey, Jobs, Limit
from backend.app.api.v1.schemas import JobCreate

router = APIRouter(prefix="/projects/{project_id}/jobs", tags=["Jobs"])


@router.post("", status_code=201)
def create_job(project_id: str, body: JobCreate, jobs: Jobs, response: Response, idempotency_key: IdempotencyKey = None) -> dict[str, Any]:
    """Record a job (status `queued`). F13 will execute it."""
    view, replayed = jobs.create(project_id, body.request_id, idempotency_key)
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.get("")
def list_jobs(project_id: str, jobs: Jobs, limit: Limit = DEFAULT_PAGE, cursor: Cursor = None) -> dict[str, Any]:
    return jobs.list(project_id, limit, cursor).model_dump()


@router.get("/{job_id}")
def get_job(project_id: str, job_id: str, jobs: Jobs) -> dict[str, Any]:
    return jobs.get(project_id, job_id)


@router.get("/{job_id}/events")
def job_events(project_id: str, job_id: str, jobs: Jobs) -> dict[str, Any]:
    """C10 events in `sequence` order."""
    return {"items": jobs.events(project_id, job_id), "next_cursor": None}
