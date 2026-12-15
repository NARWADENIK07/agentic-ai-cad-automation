"""Agent requests: create, state, clarifications, plan, approve, reject, artifacts (F12)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse

from backend.app.api.deps import (
    DEFAULT_PAGE,
    AgentRequests,
    Cursor,
    IdempotencyKey,
    Limit,
)
from backend.app.api.v1.schemas import (
    ApprovalBody,
    ClarificationAnswers,
    DrawingConfirmations,
    EditBody,
    RejectBody,
    RequestCreate,
)

router = APIRouter(prefix="/projects/{project_id}/requests", tags=["Agent requests"])


@router.post("", status_code=202)
def create_request(
    project_id: str,
    body: RequestCreate,
    requests: AgentRequests,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Submit a request. It is queued as a job (`job_id`) and runs in the background; follow it with
    `GET /jobs/{job_id}/events` or the WebSocket `/ws/jobs/{job_id}`, read the outcome with `GET /requests/{id}`.
    With `Idempotency-Key`, a repeat returns the first response (status 200, header `Idempotent-Replay: true`)."""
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
    return view


@router.get("")
def list_requests(
    project_id: str,
    requests: AgentRequests,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    return requests.list(project_id, limit, cursor).model_dump()


@router.get("/{request_id}")
def get_request(
    project_id: str, request_id: str, requests: AgentRequests
) -> dict[str, Any]:
    """State of a request: status, requirements, pending questions or approval, report."""
    return requests.get(project_id, request_id)


@router.post("/{request_id}/clarifications", status_code=202)
def answer_clarifications(
    project_id: str,
    request_id: str,
    body: ClarificationAnswers,
    requests: AgentRequests,
) -> dict[str, Any]:
    """Answer the pending questions (keys = question `field`). `answers: null` cancels the request."""
    return requests.clarify(project_id, request_id, body.answers)


@router.post("/{request_id}/drawing-confirmations", status_code=202)
def confirm_drawing(
    project_id: str,
    request_id: str,
    body: DrawingConfirmations,
    requests: AgentRequests,
) -> dict[str, Any]:
    """Decide the pending drawing items (`awaiting: "drawing_confirmation"`). Every critical or uncertain value must be
    confirmed before the request goes on; a decision that cannot hold is refused with a `notice` on `drawing_confirmation`.
    `confirmations: null` cancels the request."""
    return requests.confirm_drawing(
        project_id, request_id, body.confirmations, body.unit
    )


@router.get("/{request_id}/plan")
def get_plan(
    project_id: str, request_id: str, requests: AgentRequests
) -> dict[str, Any]:
    """The plan, its hash and the policy decision. Approve against this hash."""
    return requests.plan(project_id, request_id)


@router.post("/{request_id}/approve", status_code=202)
def approve(
    project_id: str,
    request_id: str,
    requests: AgentRequests,
    body: ApprovalBody | None = None,
) -> dict[str, Any]:
    """Approve the pending plan; the job is queued and runs it. Nothing executes before this call."""
    return requests.decide(
        project_id, request_id, "approve", plan_hash=body.plan_hash if body else None
    )


@router.post("/{request_id}/reject", status_code=202)
def reject(
    project_id: str,
    request_id: str,
    requests: AgentRequests,
    body: RejectBody | None = None,
) -> dict[str, Any]:
    return requests.decide(project_id, request_id, "reject")


@router.post("/{request_id}/edit", status_code=202)
def edit(
    project_id: str, request_id: str, body: EditBody, requests: AgentRequests
) -> dict[str, Any]:
    """Change values; the agent re-checks them and builds a new plan for approval."""
    return requests.decide(project_id, request_id, "edit", answers=body.answers)


@router.get("/{request_id}/artifacts")
def list_artifacts(
    project_id: str, request_id: str, requests: AgentRequests
) -> dict[str, Any]:
    return requests.artifacts(project_id, request_id)


@router.get("/{request_id}/artifacts/{artifact_id}/preview")
def preview_artifact(
    project_id: str, request_id: str, artifact_id: str, requests: AgentRequests
) -> FileResponse:
    """The preview mesh (GLB, mm, Z up) of an artifact. A display copy; the native file stays the source of truth."""
    path, info = requests.preview_file(project_id, request_id, artifact_id)
    return FileResponse(
        path,
        media_type="model/gltf-binary",
        headers={
            "X-Preview-Sha256": info["sha256"],
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get("/{request_id}/artifacts/{artifact_id}/download")
def download_artifact(
    project_id: str, request_id: str, artifact_id: str, requests: AgentRequests
) -> FileResponse:
    """Authorized download: the request must belong to the project; the file is checked inside the workspace and by checksum."""
    path, info = requests.artifact_file(project_id, request_id, artifact_id)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=f"{artifact_id}.{(info['format'] or 'bin').lower()}",
    )
