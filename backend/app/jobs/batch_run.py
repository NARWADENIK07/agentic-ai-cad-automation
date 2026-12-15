"""A confirmed batch as one background job (F27, ADR D-038 D-4).

Items run one after another, each through the same code as a single workflow run (``drive_workflow``), already
approved because a person confirmed the batch hash. A failed item is recorded and the next one starts, unless the batch
says ``stop_on_first_failure``. Cancelling kills the running CAD process, keeps finished items and marks the rest
``cancelled``. Item results never carry file paths.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from agent_core.graph import AgentResult
from automation_engine.batches import counts, final_status
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.jobs.states import EventType
from backend.app.jobs.stop import Stopped
from backend.app.jobs.store import JobStore
from backend.app.jobs.workflow_run import drive_workflow
from backend.app.repositories.base import Scope
from backend.app.repositories.workflows import BatchRepository
from backend.app.services.agent_graph import public_error
from common.errors import CADError, ErrorCode, is_retryable_by_default

log = logging.getLogger("backend.jobs")
OPEN = ("queued", "running")


def _public(exc: CADError) -> dict[str, Any]:
    return {
        "code": exc.code.value,
        "message": exc.message,
        "retryable": bool(exc.retryable),
    }


def mark_items(
    runtime: ApiRuntime,
    scope: Scope,
    batch_id: str,
    from_statuses: tuple[str, ...],
    to: str,
    **fields: Any,
) -> None:
    with runtime.session_factory.begin() as session:
        for item in BatchRepository(session, scope).items(batch_id):
            if item.status in from_statuses:
                item.status = to
                for key, value in fields.items():
                    setattr(item, key, value)
                if (
                    to in ("cancelled", "skipped", "failed")
                    and item.finished_at is None
                ):
                    item.finished_at = utc_now()


def finish(
    runtime: ApiRuntime, scope: Scope, batch_id: str, *, cancelled: bool = False
) -> dict[str, Any]:
    """Settle the batch status from its items and return the summary."""
    with runtime.session_factory.begin() as session:
        repo = BatchRepository(session, scope)
        batch, items = repo.get(batch_id), repo.items(batch_id)
        batch.status = final_status([i.status for i in items], cancelled=cancelled)
        batch.finished_at = utc_now()
        return {
            "id": batch.id,
            "status": batch.status,
            "counts": counts(i.status for i in items),
            "total": len(items),
        }


def drive_batch(
    runtime: ApiRuntime,
    store: JobStore,
    job: Any,
    command: dict[str, Any],
    check: Callable[[], None],
) -> AgentResult:
    scope = Scope(job.created_by, job.project_id)
    batch_id = command["batch_id"]
    with runtime.session_factory.begin() as session:
        repo = BatchRepository(session, scope)
        batch = repo.get(batch_id)
        batch.status = "running"
        adapter_id, workflow_id, version = (
            batch.adapter_id,
            batch.workflow_id,
            batch.workflow_version,
        )
        queued = [
            (i.idx, i.plan, i.plan_hash)
            for i in repo.items(batch_id)
            if i.status == "queued"
        ]
        total = len(repo.items(batch_id))
    stop_first = bool(command.get("stop_on_first_failure"))

    def event(index: int, status: str, document: str) -> None:
        store.add_event(
            job.id,
            EventType.PROGRESS,
            {
                "phase": "batch_item",
                "index": index,
                "total": total,
                "status": status,
                "document": document,
            },
        )

    for index, plan, digest in queued:
        try:
            check()
        except Stopped as stop:
            mark_items(runtime, scope, batch_id, OPEN, "cancelled")
            finish(runtime, scope, batch_id, cancelled=stop.reason == "cancelled")
            raise
        document = plan["document_name"]
        with runtime.session_factory.begin() as session:
            for item in BatchRepository(session, scope).items(batch_id):
                if item.idx == index:
                    item.status, item.started_at = "running", utc_now()
        event(index, "running", document)
        item_command = {
            "action": "decide",
            "decision": "approve",
            "plan": plan,
            "plan_hash": digest,
            "adapter_id": adapter_id,
            "workflow_id": workflow_id,
            "workflow_version": version,
            "workflow_name": command.get("workflow_name", ""),
        }
        status, revision, validation, error = "failed", None, None, None
        try:
            result = drive_workflow(
                runtime, job, item_command, lambda node, update: check()
            )
            if result.status == "completed":
                status = "completed"
                revision = (result.revision or {}).get("revision_id")
                validation = (result.revision or {}).get("validation_status")
            else:
                error = public_error(result.error) or {
                    "code": ErrorCode.INTERNAL_ERROR.value,
                    "message": "The item did not finish.",
                    "retryable": False,
                }
        except Stopped as stop:
            mark_items(runtime, scope, batch_id, ("running", *OPEN), "cancelled")
            finish(runtime, scope, batch_id, cancelled=stop.reason == "cancelled")
            raise
        except CADError as exc:
            error = _public(exc)
        except Exception:  # noqa: BLE001 - one item must not take the batch down
            log.exception("batch %s item %s crashed", batch_id, index)
            error = {
                "code": ErrorCode.INTERNAL_ERROR.value,
                "message": "The item stopped because of an internal error.",
                "retryable": is_retryable_by_default(ErrorCode.INTERNAL_ERROR),
            }
        with runtime.session_factory.begin() as session:
            for item in BatchRepository(session, scope).items(batch_id):
                if item.idx == index:
                    item.status, item.revision_id, item.validation_status = (
                        status,
                        revision,
                        validation,
                    )
                    item.error, item.finished_at = error, utc_now()
        event(index, status, document)
        if status != "completed" and stop_first:
            mark_items(runtime, scope, batch_id, OPEN, "skipped")
            break

    summary = finish(runtime, scope, batch_id)
    ok = summary["status"] in ("completed", "completed_with_errors")
    return AgentResult(
        request_id=batch_id,
        status="completed" if ok else "failed",
        report={"batch": summary},
        error=None
        if ok
        else {
            "code": ErrorCode.EXECUTION_FAILED.value,
            "message": "No item of the batch completed.",
            "retryable": False,
            "details": {"batch_id": batch_id},
        },
    )


LOST = {
    "code": ErrorCode.INTERNAL_ERROR.value,
    "retryable": False,
    "message": "The worker stopped while this item was running. Start a new batch for the items that did not finish.",
}


def reconcile_lost(runtime: ApiRuntime, job: Any) -> None:
    """After a restart: the item that was running failed, the ones not started are skipped, finished items stay."""
    command = job.command or {}
    if not command.get("batch_id"):
        return
    scope = Scope(job.created_by, job.project_id)
    mark_items(runtime, scope, command["batch_id"], ("running",), "failed", error=LOST)
    mark_items(runtime, scope, command["batch_id"], ("queued",), "skipped")
    finish(runtime, scope, command["batch_id"])
