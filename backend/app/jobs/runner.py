"""Runs one job segment in a worker thread (F13, ADR D-024).

A job is one agent request. Each segment is one command: ``start``, ``clarify``, ``confirm_drawing`` (F25), ``decide`` or
``cancel``. The runner streams the graph node by node: every node becomes a ``progress`` event,
and between nodes it checks the cancel token (cancel flag or deadline). A CAD process that is
running when the token trips is killed by the process launcher (``common.cancellation``).
Whatever happens, the job leaves ``started``: it pauses, completes, fails or is cancelled.
"""

from __future__ import annotations

import logging
from typing import Any

from agent_core.graph import (
    AgentResult,
    read_result,
    resume_approval,
    resume_request,
    start_request,
)
from backend.app.core.runtime import ApiRuntime
from backend.app.jobs.batch_run import drive_batch
from backend.app.jobs.drawing_build import drive_drawing
from backend.app.jobs.drawing_intake import drive_intake
from backend.app.jobs.knowledge_ingest import drive_ingest
from backend.app.jobs.states import EventType, JobStatus
from backend.app.jobs.stop import Stopped as _Stopped
from backend.app.jobs.workflow_run import drive_workflow
from backend.app.jobs.store import JobStore
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import MessageRepository
from backend.app.services.agent_graph import build_request_graph, public_error, scrub
from backend.app.services.drawing_files import load_interpretation
from common.cancellation import (
    PROCESS_LEFT_AFTER_CANCEL,
    PROCESS_LEFT_AFTER_TIMEOUT,
    CancelToken,
    StopReason,
    use_token,
)
from common.errors import CADError, ErrorCode, is_retryable_by_default

log = logging.getLogger("backend.jobs")
# Jobs without an agent and without a pause: they run once and return their result.
SIMPLE_JOBS = {
    "drawing_build": drive_drawing,  # F33
    "drawing_intake": drive_intake,  # F34
    "knowledge_ingest": drive_ingest,  # F35
}


def _error(code: ErrorCode, message: str, **details: Any) -> dict[str, Any]:
    return {
        "code": code.value,
        "message": message,
        "retryable": is_retryable_by_default(code),
        "details": details,
    }


def _left(token: CancelToken) -> dict[str, Any]:
    """D-088, 9a: for the payload of the last event, when a CAD process was stopped but is still alive."""
    if token.process_left is None:
        return {}
    return {"process_left": True, "process_id": token.process_left}


class JobRunner:
    def __init__(self, runtime: ApiRuntime, store: JobStore, worker_id: str) -> None:
        self.runtime, self.store, self.worker_id = runtime, store, worker_id

    def run(self, job_id: str, token: CancelToken) -> None:
        job = self.store.claim(job_id, self.worker_id)
        if job is None:  # cancelled while queued, or taken by another worker
            return
        command = dict(job.command or {})
        if job.cancel_requested and command.get("action") != "cancel":
            token.cancel()
        try:
            with use_token(token):
                if job.kind in SIMPLE_JOBS:
                    self._simple(job, command, token)
                    return
                result = self._drive(job, command, token)
        except _Stopped as stop:
            self._stopped(job_id, stop.reason, job.timeout_seconds, token)
            return
        except CADError as exc:
            self._fail(
                job_id, _error(exc.code, exc.message, **(exc.details or {})), token
            )
            return
        except Exception as exc:  # noqa: BLE001 - a worker must never leave the job in `started`
            log.exception("job %s crashed", job_id)
            self._fail(
                job_id,
                _error(
                    ErrorCode.INTERNAL_ERROR,
                    "The job stopped because of an internal error.",
                    reason="worker_exception",
                    exception=type(exc).__name__,
                ),
            )
            return
        if getattr(result, "answer", None) is not None:
            self._store_answer(job, result)
        self._settle(job_id, command, result, token)

    def _simple(self, job: Any, command: dict[str, Any], token: CancelToken) -> None:
        def progress(payload: dict[str, Any]) -> None:
            self.store.add_event(job.id, EventType.PROGRESS, payload)

        summary = SIMPLE_JOBS[job.kind](
            self.runtime, job, command, self._guard(job.id, token), progress
        )
        self.store.transition(
            job.id,
            JobStatus.COMPLETED,
            EventType.COMPLETED,
            summary,
            result=summary,
        )

    # ---- the graph ------------------------------------------------------------------
    def _drive(
        self, job: Any, command: dict[str, Any], token: CancelToken
    ) -> AgentResult:
        if (
            job.kind == "batch_run"
        ):  # F27: items run one after another; per-item results are stored on the batch
            return drive_batch(
                self.runtime, self.store, job, command, self._guard(job.id, token)
            )
        if (
            job.kind == "workflow_run"
        ):  # F27: same stages as an agent run, driven from a stored plan
            return drive_workflow(
                self.runtime, job, command, self._observer(job.id, token)
            )
        scope = Scope(job.created_by, job.project_id)
        action = command.get("action")
        adapter_id = command.get("adapter_id") or self.runtime.default_adapter
        rid = job.request_id
        if (
            action == "cancel"
        ):  # answer the pending question so the checkpoint ends cleanly; no CAD
            graph = build_request_graph(self.runtime, scope, adapter_id, connect=False)
            current = read_result(graph, rid)
            if current.approval is not None:
                return resume_approval(graph, rid, "reject")
            if current.questions or current.drawing_confirmation is not None:
                return resume_request(graph, rid, None)
            return current
        graph = build_request_graph(
            self.runtime, scope, adapter_id, connect=True, request_id=rid
        )
        observer = self._observer(job.id, token)
        if action == "start":
            drawing = (
                load_interpretation(self.runtime, scope, command["drawing_id"])
                if command.get("drawing_id")
                else None
            )
            return start_request(
                graph,
                user_request=command["text"],
                user_id=job.created_by,
                project_id=job.project_id,
                conversation_id=command["conversation_id"],
                request_id=rid,
                observer=observer,
                drawing=drawing,
            )
        if action == "confirm_drawing":
            return resume_request(
                graph,
                rid,
                None,
                observer,
                confirmations=command.get("confirmations"),
                drawing_unit=command.get("unit"),
            )
        if action == "clarify":
            return resume_request(graph, rid, command.get("answers"), observer)
        if action == "decide":
            return resume_approval(
                graph, rid, command["decision"], command.get("answers"), observer
            )
        raise CADError(
            ErrorCode.INTERNAL_ERROR,
            "The job has no valid command.",
            details={"reason": "bad_command"},
        )

    def _guard(self, job_id: str, token: CancelToken):  # noqa: ANN202
        """Raise ``Stopped`` when the job was cancelled or timed out; add no event (a batch writes its own)."""

        def check() -> None:
            reason = token.stop_reason()
            if reason is None and self.store.get(job_id).cancel_requested:
                token.cancel()
                reason = "cancelled"
            if reason is not None:
                raise _Stopped(reason)

        return check

    def _observer(self, job_id: str, token: CancelToken):  # noqa: ANN202
        def observe(node: str, update: dict[str, Any]) -> None:
            reason = token.stop_reason()
            if reason is None and self.store.get(job_id).cancel_requested:
                token.cancel()
                reason = "cancelled"
            if reason is not None:
                raise _Stopped(reason)
            self.store.add_event(
                job_id,
                EventType.PROGRESS,
                {"node": node, "status": update.get("status")},
            )
            if node == "execute" and not update.get("step_error"):
                self.store.add_event(job_id, EventType.VALIDATION_STARTED, {})

        return observe

    def _store_answer(self, job: Any, result: AgentResult) -> None:
        """F35: the answer as a message of the conversation. References only, never passage text."""
        answer = result.answer or {}
        scope = Scope(job.created_by, job.project_id)
        with self.runtime.session_factory.begin() as session:
            MessageRepository(session, scope).add_answer(
                job.request_id,
                "\n".join(s["text"] for s in answer["sentences"]),
                answer,
            )

    # ---- outcomes -------------------------------------------------------------------
    def _settle(
        self,
        job_id: str,
        command: dict[str, Any],
        result: AgentResult,
        token: CancelToken,
    ) -> None:
        store = self.store
        if command.get("action") == "cancel":
            store.transition(
                job_id,
                JobStatus.CANCELLED,
                EventType.CANCELLED,
                {"reason": "cancelled_by_user"},
                result={"request_status": result.status},
            )
        elif result.approval is not None:
            # A workflow job has no checkpoint to read the plan from, so the approval payload is kept on the job (F27).
            extra = (
                {"result": {"approval": scrub(result.approval)}}
                if command.get("plan") is not None
                else {}
            )
            store.transition(
                job_id,
                JobStatus.APPROVAL_REQUIRED,
                EventType.APPROVAL_REQUIRED,
                {"plan_hash": result.approval.get("plan_hash")},
                **extra,
            )
        elif result.questions:
            store.transition(
                job_id,
                JobStatus.NEEDS_CLARIFICATION,
                EventType.PROGRESS,
                {
                    "phase": "clarification_required",
                    "fields": [q.get("field") for q in result.questions],
                },
            )
        elif result.drawing_confirmation is not None:
            pending = [
                p["item_id"] for p in result.drawing_confirmation.get("pending", [])
            ]
            store.transition(
                job_id,
                JobStatus.NEEDS_CLARIFICATION,
                EventType.PROGRESS,
                {"phase": "drawing_confirmation_required", "items": pending},
            )
        elif result.status == "completed" and command.get(
            "batch_id"
        ):  # F27: the batch itself holds the per-item results
            batch = (result.report or {}).get("batch", {})
            store.transition(
                job_id,
                JobStatus.COMPLETED,
                EventType.COMPLETED,
                {
                    "request_status": "completed",
                    "batch_id": batch.get("id"),
                    "batch_status": batch.get("status"),
                },
                result={
                    "request_status": "completed",
                    "batch_id": batch.get("id"),
                    "batch_status": batch.get("status"),
                    "counts": batch.get("counts"),
                    "total": batch.get("total"),
                },
            )
        elif result.status == "completed":
            validation = (result.revision or {}).get("validation_status")
            summary = {
                "request_status": "completed",
                "validation_status": validation,
                "revision_id": (result.revision or {}).get("revision_id"),
                "artifact_count": len(result.artifacts),
            }
            full = (
                {
                    **summary,
                    "document": (result.plan or {}).get("document_name"),
                    "report": result.report,
                    "revision": result.revision,
                    "artifacts": result.artifacts,
                }
                if command.get("plan") is not None
                else summary
            )  # F27: a workflow job has no checkpoint to read these from
            store.transition(
                job_id,
                JobStatus.COMPLETED,
                EventType.COMPLETED,
                scrub(summary),
                result=scrub(full),
            )
        elif result.status in ("rejected",):
            store.transition(
                job_id,
                JobStatus.COMPLETED,
                EventType.COMPLETED,
                {"outcome": "rejected"},
                result={"request_status": "rejected"},
            )
        elif result.status == "cancelled":
            store.transition(
                job_id,
                JobStatus.CANCELLED,
                EventType.CANCELLED,
                {"reason": "cancelled_by_user"},
                result={"request_status": "cancelled"},
            )
        else:
            error = public_error(result.error) or _error(
                ErrorCode.INTERNAL_ERROR,
                "The request did not finish.",
                reason="unexpected_status",
                status=result.status,
            )
            self._fail(job_id, error, token, result={"request_status": result.status})

    def _stopped(
        self,
        job_id: str,
        reason: StopReason,
        timeout: float | None,
        token: CancelToken,
    ) -> None:
        left = _left(token)
        if reason == "cancelled":
            said = {"message": PROCESS_LEFT_AFTER_CANCEL} if left else {}
            self.store.transition(
                job_id,
                JobStatus.CANCELLED,
                EventType.CANCELLED,
                {"reason": "cancelled_by_user", **said, **left},
            )
        else:
            self._fail(
                job_id,
                _error(
                    ErrorCode.EXECUTION_TIMEOUT,
                    PROCESS_LEFT_AFTER_TIMEOUT
                    if left
                    else "The job exceeded its time limit and was stopped.",
                    timeout_seconds=timeout,
                ),
                token,
            )

    def _fail(
        self,
        job_id: str,
        error: dict[str, Any],
        token: CancelToken | None = None,
        **fields: Any,
    ) -> None:
        self.store.transition(
            job_id,
            JobStatus.FAILED,
            EventType.FAILED,
            {"error": error, **(_left(token) if token else {})},
            error=error,
            **fields,
        )
