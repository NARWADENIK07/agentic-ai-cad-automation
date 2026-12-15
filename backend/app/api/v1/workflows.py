"""Saved workflows (F27, ADR D-038, CONTRACTS C21).

A workflow is validated data: ordered registered operations with named parameters. Nothing here runs code; a run
becomes an ordinary plan that needs approval like any other. An imported file is untrusted data.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend.app.api.deps import (
    DEFAULT_PAGE,
    Cursor,
    IdempotencyKey,
    Limit,
    WorkflowRuns,
    Workflows,
)
from backend.app.api.v1.schemas import (
    WorkflowCreate,
    WorkflowDecision,
    WorkflowRunBody,
    WorkflowUpdate,
    WorkflowValues,
)
from backend.app.services.drawings import read_body
from automation_engine.workflows.models import MAX_BYTES

router = APIRouter(prefix="/projects/{project_id}/workflows", tags=["Workflows"])
Version = Annotated[
    int | None, Query(ge=1, description="A specific version; the newest when omitted.")
]


@router.post("", status_code=201)
async def create_workflow(
    project_id: str,
    body: WorkflowCreate,
    workflows: Workflows,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Save a workflow from a definition, or from a finished request (`from_request_id` with the parameters and
    replacements you choose). It is saved only if it validates and, when made from a request, reproduces that run."""
    view, replayed = await run_in_threadpool(
        workflows.create, project_id, body.model_dump(), idempotency_key
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.post("/import", status_code=201)
async def import_workflow(
    project_id: str, request: Request, workflows: Workflows
) -> dict[str, Any]:
    """Import an exported workflow file (raw JSON body, up to 256 KiB). The file is checked as untrusted data: schema,
    registered operations, references, bounds and its content hash. Nothing is stored when any check fails."""
    length = request.headers.get("content-length")
    data = await read_body(
        request.stream(),
        int(length) if length and length.isdigit() else None,
        MAX_BYTES,
        "workflow file",
    )
    return await run_in_threadpool(workflows.import_file, project_id, data)


@router.get("")
def list_workflows(
    project_id: str,
    workflows: Workflows,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    return workflows.list(project_id, limit, cursor).model_dump()


@router.get("/{workflow_id}")
def get_workflow(
    project_id: str, workflow_id: str, workflows: Workflows, version: Version = None
) -> dict[str, Any]:
    return workflows.get(project_id, workflow_id, version)


@router.put("/{workflow_id}")
def update_workflow(
    project_id: str,
    workflow_id: str,
    body: WorkflowUpdate,
    workflows: Workflows,
    if_match: Annotated[
        str | None, Header(alias="If-Match", description="`content_hash` you read.")
    ] = None,
) -> dict[str, Any]:
    """Save a new version. `If-Match` must be the `content_hash` of the version you edited, else `CONFLICT`."""
    return workflows.update(project_id, workflow_id, body.definition, if_match)


@router.delete("/{workflow_id}", status_code=204)
def delete_workflow(
    project_id: str, workflow_id: str, workflows: Workflows
) -> Response:
    workflows.delete(project_id, workflow_id)
    return Response(status_code=204)


@router.post("/{workflow_id}/export")
def export_workflow(
    project_id: str, workflow_id: str, workflows: Workflows, version: Version = None
) -> Response:
    """The workflow as a JSON file with its content hash. It carries no project, user or request ids."""
    text, digest = workflows.export_file(project_id, workflow_id, version)
    return Response(
        text,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{workflow_id}.workflow.json"',
            "X-Content-Sha256": digest,
        },
    )


@router.post("/{workflow_id}/dry-run")
async def dry_run(
    project_id: str, workflow_id: str, body: WorkflowValues, workflows: Workflows
) -> dict[str, Any]:
    """Build the plan for these values, check what the adapter supports and say whether approval is needed. Writes nothing."""
    return await run_in_threadpool(
        workflows.dry_run,
        project_id,
        workflow_id,
        body.values,
        body.adapter_id,
        body.document_name,
        body.version,
    )


@router.post("/{workflow_id}/macro")
def macro(
    project_id: str, workflow_id: str, body: WorkflowValues, workflows: Workflows
) -> Response:
    """A standalone FreeCAD macro for these values, as a download. The app never runs it and keeps no copy to run."""
    text, name = workflows.macro(
        project_id, workflow_id, body.values, body.document_name, body.version
    )
    return Response(
        text,
        media_type="text/x-python",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.FCMacro"',
            "X-Content-Sha256": hashlib.sha256(text.encode()).hexdigest(),
        },
    )


@router.post("/{workflow_id}/runs", status_code=202)
async def start_run(
    project_id: str,
    workflow_id: str,
    body: WorkflowRunBody,
    runs: WorkflowRuns,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Queue a run (HTTP 202). The plan is built from the stored workflow and these values; the job pauses with
    `approval_required` unless the policy allows it to go on, and nothing is executed before the plan is approved.
    `run_at` defers the start. Follow it with `GET /workflow-runs/{job_id}` or the job events."""
    view, replayed = await run_in_threadpool(
        runs.start, project_id, workflow_id, body.model_dump(), idempotency_key
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


runs_router = APIRouter(
    prefix="/projects/{project_id}/workflow-runs", tags=["Workflows"]
)


@runs_router.get("/{job_id}")
def get_run(project_id: str, job_id: str, runs: WorkflowRuns) -> dict[str, Any]:
    """The job of one run, with the plan to approve (`approval`) while it waits."""
    return runs.get(project_id, job_id)


@runs_router.post("/{job_id}/approve", status_code=202)
async def approve_run(
    project_id: str, job_id: str, body: WorkflowDecision, runs: WorkflowRuns
) -> dict[str, Any]:
    """Approve the plan with the hash you saw. A different hash is `APPROVAL_REQUIRED` and nothing runs."""
    return await run_in_threadpool(
        runs.decide, project_id, job_id, "approve", body.plan_hash
    )


@runs_router.post("/{job_id}/reject", status_code=202)
async def reject_run(
    project_id: str, job_id: str, body: WorkflowDecision, runs: WorkflowRuns
) -> dict[str, Any]:
    return await run_in_threadpool(
        runs.decide, project_id, job_id, "reject", body.plan_hash
    )
