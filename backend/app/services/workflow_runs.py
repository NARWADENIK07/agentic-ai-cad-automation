"""Running a saved workflow as a background job (F27, ADR D-038).

``start`` builds the plan from the stored definition and the given values and queues a ``workflow_run`` job; it never
runs CAD itself. The plan then follows the same approval policy as an agent plan: the job pauses with
``approval_required`` and runs only when someone approves the exact plan hash. Cancel, events and the job list use the
ordinary job routes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from agent_core.planning.plan import plan_hash
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import ExecutionJob
from backend.app.jobs import JobStatus, JobStore
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import JobRepository
from backend.app.services import idempotency
from backend.app.services.jobs import check_timeout, job_view
from backend.app.services.projects import ProjectService
from backend.app.services.workflows import WorkflowService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, parse_id

MAX_DEFER = timedelta(days=30)


def parse_run_at(value: str | None) -> str | None:
    """A UTC instant at most 30 days ahead, normalised to ISO-8601; ``None`` means start now."""
    if value is None:
        return None
    try:
        when = datetime.fromisoformat(value)
    except ValueError as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "run_at must be an ISO-8601 time.",
            details={"field": "run_at"},
        ) from exc
    if when.tzinfo is None:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "run_at needs a time zone (use UTC).",
            details={"field": "run_at"},
        )
    when = when.astimezone(UTC)
    if when > datetime.now(UTC) + MAX_DEFER:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "run_at is more than 30 days ahead.",
            details={"field": "run_at"},
        )
    return when.isoformat()


def run_view(row: ExecutionJob) -> dict[str, Any]:
    view = job_view(row)
    command = row.command or {}
    view.update(
        workflow_id=command.get("workflow_id"),
        workflow_version=command.get("workflow_version"),
        document=(command.get("plan") or {}).get("document_name"),
        not_before=row.not_before,
    )
    view["approval"] = (
        (row.result or {}).get("approval")
        if row.status == JobStatus.APPROVAL_REQUIRED.value
        else None
    )
    return view


class WorkflowRunService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)
        self.workflows = WorkflowService(runtime, actor)
        self.store = JobStore(runtime.session_factory)

    def start(
        self,
        project_id: str,
        workflow_id: str,
        body: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_RUN)

        def create() -> tuple[str, dict[str, Any]]:
            timeout, not_before = (
                check_timeout(body.get("timeout_seconds")),
                parse_run_at(body.get("run_at")),
            )
            row, defn, plan = self.workflows.plan_for(
                scope,
                workflow_id,
                body.get("values") or {},
                body.get("document_name"),
                body.get("version"),
            )
            adapter = body.get("adapter_id") or self.runtime.default_adapter
            command = {
                "action": "start",
                "workflow_id": row.id,
                "workflow_version": row.version,
                "workflow_name": defn.name,
                "adapter_id": adapter,
                "plan": plan.model_dump(mode="json"),
                "plan_hash": plan_hash(plan),
            }
            job = self.store.create(
                scope,
                request_id=None,
                command=command,
                timeout_seconds=timeout,
                kind="workflow_run",
                not_before=not_before,
            )
            self.workflows._audit(
                scope,
                "workflow_run",
                workflow_id=row.id,
                version=row.version,
                job_id=job.id,
                document=plan.document_name,
                plan_hash=command["plan_hash"],
            )
            self.runtime.job_queue().submit(job.id)
            return job.id, {
                "job_id": job.id,
                "workflow_id": row.id,
                "workflow_version": row.version,
                "document": plan.document_name,
                "plan_hash": command["plan_hash"],
                "not_before": not_before,
            }

        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "workflow_run",
            idempotency_key,
            body,
            create,
        )

    def _job(self, scope: Scope, job_id: str) -> ExecutionJob:
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            row = JobRepository(session, scope).get(job_id)
            if row.kind != "workflow_run":
                raise CADError(
                    ErrorCode.NOT_FOUND,
                    "The workflow run does not exist in this project.",
                    details={"id": job_id},
                )
            session.expunge(row)
            return row

    def get(self, project_id: str, job_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.JOB_READ)
        return run_view(self._job(scope, job_id))

    def decide(
        self, project_id: str, job_id: str, decision: str, plan_hash_seen: str | None
    ) -> dict[str, Any]:
        scope = self.projects.scope(
            project_id,
            Action.REQUEST_APPROVE if decision == "approve" else Action.REQUEST_REJECT,
        )
        row = self._job(scope, job_id)
        if row.status != JobStatus.APPROVAL_REQUIRED.value:
            raise CADError(
                ErrorCode.CONFLICT,
                "The run is not waiting for approval.",
                details={"status": row.status},
            )
        shown = ((row.result or {}).get("approval") or {}).get("plan_hash")
        if decision == "approve" and plan_hash_seen != shown:
            raise CADError(
                ErrorCode.APPROVAL_REQUIRED,
                "The plan changed since you saw it; review the current plan.",
                details={"plan_hash": shown},
            )
        command = {
            **row.command,
            "action": "decide",
            "decision": decision,
            "plan_hash": shown,
        }
        if not self.store.resume(job_id, command):
            raise CADError(
                ErrorCode.CONFLICT,
                "The job changed state; read it again.",
                details={"job_id": job_id},
            )
        self.workflows._audit(
            scope, f"workflow_run_{decision}", job_id=job_id, plan_hash=shown
        )
        self.runtime.job_queue().submit(job_id)
        return run_view(self._job(scope, job_id))
