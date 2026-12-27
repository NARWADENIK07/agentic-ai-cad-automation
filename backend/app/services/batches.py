"""Batches of workflow runs (F27, ADR D-038 D-2 to D-4).

``create`` expands every item into its plan, refuses the whole batch if any item is invalid, and stores it
``awaiting_confirmation``. Nothing runs until a person with ``batch.confirm`` (reviewer, admin, owner; not an engineer)
sends the ``batch_hash`` and the exact item count. A batch is always high risk.
"""

from __future__ import annotations

from typing import Any

from agent_core.graph import AgentDeps
from agent_core.graph.nodes.planning import make_capability_check
from agent_core.planning.plan import plan_hash
from automation_engine.batches import batch_hash, check_item_count, document_names
from automation_engine.workflows import content_hash, instantiate
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.database.models import BatchItem, BatchRun
from backend.app.jobs import JobStore
from backend.app.jobs.batch_run import finish, mark_items
from backend.app.repositories.base import Scope
from backend.app.repositories.workflows import BatchRepository
from backend.app.services import idempotency
from backend.app.services.model_access import gateway_for
from backend.app.services.agent_graph import build_execution_deps
from backend.app.services.jobs import JobService, check_timeout
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from backend.app.services.workflow_runs import parse_run_at
from backend.app.services.workflows import WorkflowService, default_document_name
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id

POLICY = {
    "risk": "high",
    "approval_required": True,
    "explicit_confirmation": True,
    "reasons": [
        "A batch is high risk: it needs a confirmation of the batch hash and the item count by a reviewer, admin or owner."
    ],
}
TERMINAL = ("completed", "completed_with_errors", "failed", "cancelled")


def item_view(item: BatchItem) -> dict[str, Any]:
    return {
        "index": item.idx,
        "values": item.values,
        "document": item.document_name,
        "plan_hash": item.plan_hash,
        "status": item.status,
        "revision_id": item.revision_id,
        "validation_status": item.validation_status,
        "error": item.error,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
    }


def batch_view(row: BatchRun, items: list[BatchItem] | None = None) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": row.id,
        "project_id": row.project_id,
        "workflow_id": row.workflow_id,
        "workflow_version": row.workflow_version,
        "status": row.status,
        "risk": "high",
        "policy": POLICY,
        "stop_on_first_failure": row.stop_on_first_failure,
        "batch_hash": row.batch_hash,
        "adapter_id": row.adapter_id,
        "run_at": row.run_at,
        "job_id": row.job_id,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "confirmed_by": row.confirmed_by,
        "confirmed_at": row.confirmed_at,
        "finished_at": row.finished_at,
    }
    if items is not None:
        view["items"] = [item_view(i) for i in items]
        view["counts"] = {
            s: sum(1 for i in items if i.status == s)
            for s in (
                "queued",
                "running",
                "completed",
                "failed",
                "cancelled",
                "skipped",
            )
        }
        view["item_count"] = len(items)
    return view


class BatchService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)
        self.workflows = WorkflowService(runtime, actor)
        self.store = JobStore(runtime.session_factory)

    # ---- create -----------------------------------------------------------------------
    def create(
        self, project_id: str, body: dict[str, Any], idempotency_key: str | None = None
    ) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_RUN)
        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "batch",
            idempotency_key,
            body,
            lambda: self._create(scope, body),
        )

    def _create(self, scope: Scope, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        items = body.get("items") or []
        check_item_count(len(items))
        run_at = parse_run_at(body.get("run_at"))
        check_timeout(body.get("timeout_seconds"))
        row, defn = self.workflows._definition(
            scope, body["workflow_id"], body.get("version")
        )
        prefix = (
            body.get("document_prefix")
            or default_document_name(defn.name).rsplit("_", 1)[0]
        )
        names = document_names(prefix, [i.get("document_name") for i in items])
        plans = []
        for index, (item, name) in enumerate(zip(items, names, strict=True)):
            try:
                plans.append(
                    instantiate(
                        defn,
                        item.get("values") or {},
                        request_id=new_id(IdPrefix.REQUEST),
                        document_name=name,
                    )
                )
            except CADError as exc:  # say which item; the whole batch is refused and nothing is stored
                raise CADError(
                    exc.code,
                    exc.message,
                    details={**(exc.details or {}), "item_index": index},
                ) from exc
        adapter = body.get("adapter_id") or self.runtime.default_adapter
        execution = build_execution_deps(self.runtime, scope, adapter, connect=True)
        checked = make_capability_check(
            AgentDeps(gateway=gateway_for(self.runtime, scope), execution=execution)
        )(
            {"execution_plan": plans[0].model_dump(mode="json")}
        )  # every item has the same operations
        if checked.get("error"):
            error = checked["error"]
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                error.get("message", "The adapter lacks an operation."),
                details=error.get("details") or {},
            )
        hashes = [plan_hash(p) for p in plans]
        batch_id = new_id(IdPrefix.BATCH)
        digest = batch_hash(
            content_hash(defn),
            hashes,
            stop_on_first_failure=bool(body.get("stop_on_first_failure")),
            adapter_id=adapter,
        )
        with self.runtime.session_factory.begin() as session:
            repo = BatchRepository(session, scope)
            batch = repo._add(
                id=batch_id,
                workflow_id=row.id,
                workflow_version=row.version,
                status="awaiting_confirmation",
                stop_on_first_failure=bool(body.get("stop_on_first_failure")),
                batch_hash=digest,
                adapter_id=adapter,
                run_at=run_at,
                created_by=self.actor,
            )
            repo.add_items(
                batch_id,
                [
                    {
                        "idx": i,
                        "values": it.get("values") or {},
                        "plan": p.model_dump(mode="json"),
                        "plan_hash": h,
                        "document_name": p.document_name,
                        "status": "queued",
                    }
                    for i, (it, p, h) in enumerate(
                        zip(items, plans, hashes, strict=True)
                    )
                ],
            )
            view = batch_view(batch, repo.items(batch_id))
        self.workflows._audit(
            scope,
            "batch_created",
            batch_id=batch_id,
            workflow_id=row.id,
            version=row.version,
            item_count=len(plans),
            batch_hash=digest,
        )
        return batch_id, view

    # ---- read -------------------------------------------------------------------------
    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        with self.runtime.session_factory() as session:
            return paginate(
                [batch_view(b) for b in BatchRepository(session, scope).for_project()],
                lambda v: v["id"],
                limit,
                cursor,
            )

    def get(self, project_id: str, batch_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        parse_id(batch_id, IdPrefix.BATCH)
        with self.runtime.session_factory() as session:
            repo = BatchRepository(session, scope)
            return batch_view(repo.get(batch_id), repo.items(batch_id))

    # ---- confirm and cancel -------------------------------------------------------------
    def confirm(
        self, project_id: str, batch_id: str, digest: str, item_count: int
    ) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.BATCH_CONFIRM)
        parse_id(batch_id, IdPrefix.BATCH)
        with self.runtime.session_factory.begin() as session:
            repo = BatchRepository(session, scope)
            batch, total = repo.get(batch_id), len(repo.items(batch_id))
            if batch.status != "awaiting_confirmation":
                raise CADError(
                    ErrorCode.CONFLICT,
                    "The batch is not waiting for confirmation.",
                    details={"status": batch.status},
                )
            if digest != batch.batch_hash:
                raise CADError(
                    ErrorCode.APPROVAL_REQUIRED,
                    "The batch changed since you saw it; review it again.",
                    details={"batch_hash": batch.batch_hash},
                )
            if item_count != total:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "The item count is not the number of items in the batch.",
                    details={"field": "confirm_item_count", "item_count": total},
                )
            batch.status, batch.confirmed_by, batch.confirmed_at = (
                "queued",
                self.actor,
                utc_now(),
            )
            run_at, stop_first, created_by = (
                batch.run_at,
                batch.stop_on_first_failure,
                batch.created_by,
            )
            workflow_id = batch.workflow_id
        name = self.workflows.get(project_id, workflow_id)["name"]
        job = self.store.create(
            scope,
            request_id=None,
            kind="batch_run",
            not_before=run_at,
            timeout_seconds=None,
            command={
                "action": "start",
                "batch_id": batch_id,
                "stop_on_first_failure": stop_first,
                "workflow_name": name,
            },
        )
        with self.runtime.session_factory.begin() as session:
            BatchRepository(session, scope).get(batch_id).job_id = job.id
        self.workflows._audit(
            scope,
            "batch_confirmed",
            batch_id=batch_id,
            batch_hash=digest,
            item_count=total,
            job_id=job.id,
            self_confirmed=created_by == self.actor,
        )
        self.runtime.job_queue().submit(job.id)
        return self.get(project_id, batch_id)

    def cancel(self, project_id: str, batch_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.JOB_CANCEL)
        parse_id(batch_id, IdPrefix.BATCH)
        with self.runtime.session_factory() as session:
            batch = BatchRepository(session, scope).get(batch_id)
            status, job_id = batch.status, batch.job_id
        if status in TERMINAL:
            raise CADError(
                ErrorCode.CONFLICT,
                "The batch has already finished.",
                details={"status": status},
            )
        if job_id is None:  # never confirmed: nothing is running
            mark_items(self.runtime, scope, batch_id, ("queued",), "cancelled")
            finish(self.runtime, scope, batch_id, cancelled=True)
        else:
            JobService(self.runtime, self.actor).cancel(project_id, job_id)
            if (
                self.store.get(job_id).status == "cancelled"
            ):  # it had not started: the worker will never settle the batch
                mark_items(self.runtime, scope, batch_id, ("queued",), "cancelled")
                finish(self.runtime, scope, batch_id, cancelled=True)
        self.workflows._audit(scope, "batch_cancelled", batch_id=batch_id)
        return self.get(project_id, batch_id)
