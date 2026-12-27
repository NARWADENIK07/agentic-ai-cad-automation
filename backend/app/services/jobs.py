"""Job service (F13): read jobs and events, cancel, and the one place that enqueues work.

Jobs are created and resumed on behalf of agent requests (``AgentRequestService``); the HTTP
handlers only record a command and hand the job id to the queue, they never run the agent or
CAD. Reads go through the scoped repositories; ``authorize`` is for the WebSocket, which has
only a job id.
"""

from __future__ import annotations

from typing import Any

from backend.app.auth.permissions import Action, AssistantGrant
from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import ExecutionJob
from backend.app.jobs import EventType, JobStatus, JobStore
from backend.app.jobs.states import TERMINAL, WAITING
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import JobRepository
from backend.app.services.agent_graph import public_error
from backend.app.services.drawing_files import JOB_KIND as DRAWING_INTAKE
from backend.app.services.drawing_files import DrawingFiles
from backend.app.services.knowledge import JOB_KIND as KNOWLEDGE_INGEST
from backend.app.services.knowledge import staged_upload
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, parse_id

MIN_TIMEOUT_SECONDS = 1.0
MAX_TIMEOUT_SECONDS = 24 * 3600.0


def job_view(row: ExecutionJob) -> dict[str, Any]:
    return {
        "id": row.id,
        "request_id": row.request_id,
        "kind": row.kind,
        "status": row.status,
        "cancel_requested": bool(row.cancel_requested),
        "timeout_seconds": row.timeout_seconds,
        "result": row.result,
        "error": public_error(row.error),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
    }


def check_timeout(value: float | None) -> float | None:
    if value is not None and not MIN_TIMEOUT_SECONDS <= value <= MAX_TIMEOUT_SECONDS:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"timeout_seconds must be between {MIN_TIMEOUT_SECONDS:g} and {MAX_TIMEOUT_SECONDS:g}.",
            details={"field": "timeout_seconds"},
        )
    return value


class JobService:
    def __init__(
        self,
        runtime: ApiRuntime,
        actor: str,
        assistant: AssistantGrant | None = None,
    ) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor, assistant)
        self.store = JobStore(runtime.session_factory)

    # ---- enqueue (used by AgentRequestService) ---------------------------------------
    def enqueue(
        self,
        scope: Scope,
        request_id: str,
        command: dict[str, Any],
        timeout_seconds: float | None,
    ) -> ExecutionJob:
        job = self.store.create(
            scope,
            request_id=request_id,
            command=command,
            timeout_seconds=check_timeout(timeout_seconds),
        )
        self.runtime.job_queue().submit(job.id)
        return job

    def resume(
        self, scope: Scope, request_id: str, expect: JobStatus, command: dict[str, Any]
    ) -> ExecutionJob:
        """Give the paused job of this request its next command and queue it again."""
        job = self.for_request(scope, request_id)
        if job is None or job.status != expect.value:
            raise CADError(
                ErrorCode.CONFLICT,
                f"The request is not waiting for {expect.value.replace('_', ' ')}.",
                details={"status": job.status if job else None},
            )
        if not self.store.resume(job.id, command):
            raise CADError(
                ErrorCode.CONFLICT,
                "The job changed state; read it again.",
                details={"job_id": job.id},
            )
        self.runtime.job_queue().submit(job.id)
        return self.store.get(job.id)

    def for_request(self, scope: Scope, request_id: str) -> ExecutionJob | None:
        with self.runtime.session_factory() as session:
            rows = [
                r
                for r in JobRepository(session, scope).list(limit=500)
                if r.request_id == request_id
            ]
            return max(rows, key=lambda r: (r.created_at, r.id)) if rows else None

    # ---- reads ------------------------------------------------------------------------
    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.JOB_READ)
        with self.runtime.session_factory() as session:
            return paginate(
                [job_view(r) for r in JobRepository(session, scope).list(limit=500)],
                lambda v: v["id"],
                limit,
                cursor,
            )

    def get(self, project_id: str, job_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.JOB_READ)
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            return job_view(JobRepository(session, scope).get(job_id))

    def events(
        self, project_id: str, job_id: str, after: int = 0, limit: int = 500
    ) -> list[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.JOB_READ)
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            JobRepository(session, scope).get(job_id)
        return self.store.events_after(job_id, after, limit)

    def authorize(self, job_id: str) -> str:
        """Project id of the job if the actor is a member of that project. Anything else looks
        like a job that does not exist."""
        parse_id(job_id, IdPrefix.JOB)
        row = self.store.get(job_id)
        self.projects.scope(row.project_id, Action.JOB_READ)
        return row.project_id

    def stream_state(
        self, job_id: str, after: int, limit: int = 500
    ) -> tuple[list[dict[str, Any]], bool]:
        """New events after ``after`` and whether the job was finished *before* they were read
        (so a finished job's events are complete)."""
        finished = self.store.get(job_id).status in {s.value for s in TERMINAL}
        return self.store.events_after(job_id, after, limit), finished

    # ---- cancel -----------------------------------------------------------------------
    def cancel(self, project_id: str, job_id: str) -> dict[str, Any]:
        """Ask a job to stop. Queued: cancelled at once. Running: the flag is set and the CAD
        process is killed; the job turns ``cancelled`` when the worker stops. Paused: the pending
        question is answered with a rejection/cancel and the job ends ``cancelled``."""
        scope = self.projects.scope(project_id, Action.JOB_CANCEL)
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            row = JobRepository(session, scope).get(job_id)
            status, kind, command = JobStatus(row.status), row.kind, row.command or {}
        if status in TERMINAL:
            raise CADError(
                ErrorCode.CONFLICT,
                "The job has already finished.",
                details={"status": status.value},
            )
        self.store.flag_cancel(job_id)
        if status is JobStatus.QUEUED:
            stopped = self.store.transition(
                job_id,
                JobStatus.CANCELLED,
                EventType.CANCELLED,
                {"reason": "cancelled_by_user"},
            )
            if stopped and kind == DRAWING_INTAKE:  # no worker will clean up (F34)
                DrawingFiles(self.runtime, scope).remove(command["drawing_id"])
            if stopped and kind == KNOWLEDGE_INGEST:  # the same for F35
                staged_upload(self.runtime, scope, command["document_id"]).unlink(
                    missing_ok=True
                )
        elif status in WAITING:
            if self.store.resume(
                job_id, {**(self.store.get(job_id).command or {}), "action": "cancel"}
            ):
                self.runtime.job_queue().submit(job_id)
        else:
            self.runtime.job_queue().cancel(job_id)
        return self.get(project_id, job_id)
