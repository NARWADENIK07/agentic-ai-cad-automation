"""Agent request service (F12, F13): create, state, clarifications, plan, approve, reject, artifacts.

Since F13 no call here runs the agent or CAD. A call records what the user asked for as a job
command (``JobService``) and returns at once; a worker runs the graph and writes C10 events.
Reads rebuild the graph only to read its checkpoint (no CAD adapter is connected). A request
id works only inside the project that created it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_core.graph import AgentResult, read_result
from backend.app.auth.permissions import Action, AssistantGrant
from backend.app.core.runtime import ApiRuntime
from backend.app.jobs import JobStatus
from backend.app.repositories.audit_sink import DbAuditSink
from backend.app.repositories.base import Scope, not_found
from backend.app.repositories.runs import (
    AgentRequestRepository,
    ConversationRepository,
    MessageRepository,
)
from backend.app.services import idempotency
from backend.app.services.agent_graph import (
    PRIVATE_KEYS,
    build_request_graph,
    proposed_by,
    public_error,
    scrub,
)
from backend.app.services.drawing_files import DrawingFiles, load_interpretation
from backend.app.services.jobs import JobService
from backend.app.services.knowledge import answer_view
from backend.app.services.model_access import request_model
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from storage.revisions.paths import ensure_inside
from storage.revisions.store import sha256_of

MAX_TEXT_CHARS = 20000
PREVIEW_KIND = "preview_mesh"
LIVE_ADAPTER = "freecad_live"
DECISION_ACTIONS = {
    "approve": Action.REQUEST_APPROVE,
    "reject": Action.REQUEST_REJECT,
    "edit": Action.REQUEST_EDIT,
}
__all__ = ["PRIVATE_KEYS", "AgentRequestService", "public_error", "scrub"]


class AgentRequestService:
    def __init__(
        self,
        runtime: ApiRuntime,
        actor: str,
        assistant: AssistantGrant | None = None,
    ) -> None:
        self.runtime, self.actor = runtime, actor
        self.assistant = assistant
        self.projects = ProjectService(runtime, actor, assistant)
        self.jobs = JobService(runtime, actor, assistant)

    # ---- wiring --------------------------------------------------------------------
    def _graph(self, scope: Scope, adapter_id: str) -> Any:
        """Graph for reading checkpoints only: the adapter is not connected here."""
        return build_request_graph(self.runtime, scope, adapter_id, connect=False)

    def _row(self, scope: Scope, request_id: str) -> Any:
        parse_id(request_id, IdPrefix.REQUEST)
        with self.runtime.session_factory() as session:
            return AgentRequestRepository(session, scope).get(request_id)

    def _trace(self, scope: Scope, request_id: str, kind: str, **data: Any) -> None:
        """What an assistant did, in the project's audit log (F58)."""
        assert self.assistant is not None
        DbAuditSink(self.runtime.session_factory, scope).record(
            request_id,
            kind,
            self.actor,
            {
                "assistant_id": self.assistant.token_id,
                "assistant_name": self.assistant.name,
                **data,
            },
        )

    def _job_fields(self, scope: Scope, request_id: str) -> dict[str, Any]:
        job = self.jobs.for_request(scope, request_id)
        return {
            "job_id": job.id if job else None,
            "job_status": job.status if job else None,
        }

    def _view(self, result: AgentResult, project_id: str) -> dict[str, Any]:
        base = f"/api/v1/projects/{project_id}/requests/{result.request_id}/artifacts"
        previews = {
            a["artifact_id"] for a in result.artifacts if a["kind"] == PREVIEW_KIND
        }
        previews |= {
            a.get("source_artifact_id")
            for a in result.artifacts
            if a["kind"] == PREVIEW_KIND
        }
        artifacts = [
            {
                "id": a["artifact_id"],
                "kind": a["kind"],
                "format": a.get("format"),
                "sha256": a["sha256"],
                "size_bytes": a["size_bytes"],
                "revision_id": a.get("revision_id"),
                "download_url": f"{base}/{a['artifact_id']}/download",
                "preview_url": f"{base}/{a['artifact_id']}/preview"
                if a["artifact_id"] in previews
                else None,
                "source_artifact_id": a.get("source_artifact_id"),
                "triangle_count": a.get("triangle_count"),
                "bounds_mm": a.get("bounds_mm"),
                "units": a.get("units"),
                "up_axis": a.get("up_axis"),
            }
            for a in result.artifacts
        ]
        data = result.model_dump(
            mode="json",
            exclude={
                "audit_context",
                "artifacts",
                "error",
                "report",
                "revision",
                "approval",
                "answer",
            },
        )
        return {
            "id": result.request_id,
            "project_id": project_id,
            **scrub(data),
            "awaiting": (
                "approval"
                if result.approval
                else "clarification"
                if result.questions
                else "drawing_confirmation"
                if result.drawing_confirmation
                else None
            ),
            "approval": scrub(result.approval),
            "report": scrub(result.report),
            "revision": scrub(result.revision),
            "artifacts": artifacts,
            "error": public_error(result.error),
        }

    def _check_proposal(
        self,
        adapter_id: str | None,
        conversation_id: str | None,
        drawing_id: str | None,
    ) -> None:
        """An assistant sends a text, for the default CAD system or the live view, in a conversation of its own (F58).

        The chat page decides about the last request of a conversation. In a conversation that a person is reading, an
        assistant could put another plan under the Approve button.
        """
        for field, bad in (
            ("conversation_id", conversation_id is not None),
            ("drawing_id", drawing_id is not None),
            (
                "adapter_id",
                adapter_id not in (None, self.runtime.default_adapter, LIVE_ADAPTER),
            ),
        ):
            if bad:
                raise CADError(
                    ErrorCode.PERMISSION_DENIED,
                    f"An assistant cannot choose `{field}` here.",
                    details={"reason": "assistant", "field": field},
                )

    # ---- use cases -----------------------------------------------------------------
    def create(
        self,
        project_id: str,
        text: str,
        adapter_id: str | None,
        conversation_id: str | None,
        idempotency_key: str | None,
        timeout_seconds: float | None = None,
        drawing_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Record the request and queue its job. The response says where to watch (`job_id`)."""
        scope = self.projects.scope(project_id, Action.REQUEST_CREATE)
        if self.assistant is not None:
            self._check_proposal(adapter_id, conversation_id, drawing_id)
        text = text.strip()
        if not text or len(text) > MAX_TEXT_CHARS:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"The request text must be 1-{MAX_TEXT_CHARS} characters.",
                details={"field": "text"},
            )
        if drawing_id is not None:
            load_interpretation(
                self.runtime, scope, drawing_id
            )  # NOT_FOUND unless it is a drawing of this project
        adapter_id = adapter_id or self.runtime.default_adapter
        if (
            not self.runtime.is_bridge(adapter_id)
            and adapter_id not in self.runtime.adapters.discover()
        ):
            self.runtime.adapters.get(
                adapter_id
            )  # raises ADAPTER_NOT_FOUND with the list

        def create() -> tuple[str, dict[str, Any]]:
            request_id, conv = new_id(IdPrefix.REQUEST), conversation_id
            with self.runtime.session_factory.begin() as session:
                if conv is None:
                    conv = new_id(IdPrefix.CONVERSATION)
                    ConversationRepository(session, scope).create(conv, title=text[:80])
                else:
                    ConversationRepository(session, scope).get(
                        conv
                    )  # must be in this project
                data = {"request_id": request_id}
                if drawing_id is not None:  # F34: the page shows the original again
                    data["drawing_id"] = drawing_id
                MessageRepository(session, scope).add(conv, "user", text, data)
                AgentRequestRepository(session, scope).create(
                    request_id,
                    conv,
                    adapter_id,
                    self.assistant.token_id if self.assistant else None,
                )
            if self.assistant is not None:
                self._trace(scope, request_id, "request_proposed")
            command = {
                "action": "start",
                "text": text,
                "adapter_id": adapter_id,
                "conversation_id": conv,
            }
            if drawing_id is not None:
                command["drawing_id"] = drawing_id
            job = self.jobs.enqueue(scope, request_id, command, timeout_seconds)
            return request_id, {
                **self._accepted(project_id, request_id, job.id),
                "conversation_id": conv,
            }

        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "request",
            idempotency_key,
            {
                "text": text,
                "adapter_id": adapter_id,
                "conversation_id": conversation_id,
                "timeout_seconds": timeout_seconds,
                "drawing_id": drawing_id,
            },
            create,
        )

    @staticmethod
    def _accepted(project_id: str, request_id: str, job_id: str) -> dict[str, Any]:
        return {
            "id": request_id,
            "project_id": project_id,
            "job_id": job_id,
            "job_status": "queued",
            "status": "received",
            "awaiting": None,
            "events_url": f"/api/v1/projects/{project_id}/jobs/{job_id}/events",
            "stream_url": f"/api/v1/ws/jobs/{job_id}",
        }

    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.REQUEST_READ)
        with self.runtime.session_factory() as session:
            rows = AgentRequestRepository(session, scope).list(limit=500)
            views = [
                {
                    "id": r.id,
                    "conversation_id": r.conversation_id,
                    "adapter_id": r.adapter_id,
                    "created_at": r.created_at,
                    **self._texts(session, scope, r),
                    "proposed_by": proposed_by(session, r),
                }
                for r in rows
            ]
        return paginate(views, lambda v: v["id"], limit, cursor)

    @staticmethod
    def _texts(session: Any, scope: Scope, row: Any) -> dict[str, Any]:
        """What a reloaded chat shows: the conversation title, the text the user sent and the drawing attached to it."""
        title = ConversationRepository(session, scope).get(row.conversation_id).title
        message = next(
            (
                m
                for m in MessageRepository(session, scope).for_conversation(
                    row.conversation_id
                )
                if m.role == "user" and m.data.get("request_id") == row.id
            ),
            None,
        )
        return {
            "title": title,
            "text": message.content if message else "",
            "drawing_id": message.data.get("drawing_id") if message else None,
        }

    def get(self, project_id: str, request_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.REQUEST_READ)
        row = self._row(scope, request_id)
        # Order matters: a worker writes the checkpoint first and moves the job to a paused or final status after it.
        # Reading the job first means a paused status always comes with a checkpoint at least as new; the other
        # order could show "no pending question" next to `needs_clarification`.
        job_fields = self._job_fields(scope, request_id)
        with self.runtime.session_factory() as session:
            texts = {
                "conversation_id": row.conversation_id,
                **self._texts(session, scope, row),
                "proposed_by": proposed_by(session, row),
                "model": request_model(session, scope, request_id),
            }
        drawing = texts["drawing_id"]
        texts["drawing_deleted"] = drawing is not None and not DrawingFiles(
            self.runtime, scope
        ).is_ready(drawing)
        result = read_result(self._graph(scope, row.adapter_id), request_id)
        view = self._view(result, project_id)
        # F35: an assistant has no right to read project documents, so it does not see what was answered from them.
        answer = (
            None
            if self.assistant is not None
            else answer_view(self.runtime, scope, result.answer)
        )
        return {**view, "answer": answer, **texts, **job_fields}

    def clarify(
        self, project_id: str, request_id: str, answers: dict[str, str] | None
    ) -> dict[str, Any]:
        """Answer the pending questions; ``answers=None`` cancels the request. Queues the job."""
        scope = self.projects.scope(project_id, Action.REQUEST_CLARIFY)
        row = self._row(scope, request_id)
        if (
            self.assistant is not None
            and row.assistant_token_id != self.assistant.token_id
        ):  # its answers would stand in a plan that names no assistant
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "An assistant answers only the questions of a request it proposed itself.",
                details={"reason": "assistant"},
            )
        if (
            answers is not None
            and read_result(
                self._graph(scope, row.adapter_id), request_id
            ).drawing_confirmation
            is not None
        ):
            raise CADError(
                ErrorCode.CONFLICT,
                "The request waits for drawing confirmations, not answers.",
                details={"awaiting": "drawing_confirmation"},
            )
        job = self.jobs.resume(
            scope,
            request_id,
            JobStatus.NEEDS_CLARIFICATION,
            {"action": "clarify", "answers": answers, "adapter_id": row.adapter_id},
        )
        if self.assistant is not None:
            self._trace(
                scope,
                request_id,
                "assistant_answered",
                fields=sorted(answers) if answers is not None else None,
            )
        return self._accepted(project_id, request_id, job.id)

    def confirm_drawing(
        self,
        project_id: str,
        request_id: str,
        confirmations: list[Any] | None,
        unit: str | None = None,
    ) -> dict[str, Any]:
        """Decide the pending drawing items (F25); ``None`` cancels. Queues the job. Nothing is planned until every
        critical or uncertain item is confirmed; a refused decision comes back as a `notice` on the same request."""
        scope = self.projects.scope(project_id, Action.REQUEST_CLARIFY)
        row = self._row(scope, request_id)
        if (
            read_result(
                self._graph(scope, row.adapter_id), request_id
            ).drawing_confirmation
            is None
        ):
            raise CADError(
                ErrorCode.CONFLICT,
                "The request is not waiting for drawing confirmations.",
            )
        payload = (
            None
            if confirmations is None
            else [c.model_dump(mode="json", exclude_none=True) for c in confirmations]
        )
        job = self.jobs.resume(
            scope,
            request_id,
            JobStatus.NEEDS_CLARIFICATION,
            {
                "action": "confirm_drawing",
                "confirmations": payload,
                "unit": unit,
                "adapter_id": row.adapter_id,
            },
        )
        return self._accepted(project_id, request_id, job.id)

    def plan(self, project_id: str, request_id: str) -> dict[str, Any]:
        view = self.get(project_id, request_id)
        plan = (view.get("approval") or {}).get("plan") or view.get("plan")
        if plan is None:
            raise CADError(
                ErrorCode.NOT_FOUND,
                "The request has no plan yet.",
                details={"status": view["status"]},
            )
        return {
            "request_id": request_id,
            "status": view["status"],
            "plan": plan,
            "plan_hash": (view.get("approval") or {}).get("plan_hash"),
            "policy": (view.get("approval") or {}).get("policy"),
        }

    def decide(
        self,
        project_id: str,
        request_id: str,
        decision: str,
        answers: dict[str, str] | None = None,
        plan_hash: str | None = None,
    ) -> dict[str, Any]:
        """``approve``, ``reject`` or ``edit``. An approval names the plan hash it saw, if given.
        The decision is recorded on the paused job, which goes back to the queue."""
        scope = self.projects.scope(
            project_id, DECISION_ACTIONS.get(decision, Action.REQUEST_EDIT)
        )
        row = self._row(scope, request_id)
        current = read_result(self._graph(scope, row.adapter_id), request_id)
        if current.approval is None:
            raise CADError(
                ErrorCode.CONFLICT,
                "The request is not waiting for approval.",
                details={"status": current.status},
            )
        shown = current.approval.get("plan_hash")
        if decision == "approve" and plan_hash is not None and plan_hash != shown:
            raise CADError(
                ErrorCode.APPROVAL_REQUIRED,
                "The plan changed since you saw it; review the current plan.",
                details={"plan_hash": shown},
            )
        job = self.jobs.resume(
            scope,
            request_id,
            JobStatus.APPROVAL_REQUIRED,
            {
                "action": "decide",
                "decision": decision,
                "answers": answers,
                "adapter_id": row.adapter_id,
            },
        )
        return self._accepted(project_id, request_id, job.id)

    def artifacts(self, project_id: str, request_id: str) -> dict[str, Any]:
        return {
            "items": self.get(project_id, request_id)["artifacts"],
            "next_cursor": None,
        }

    def preview_file(
        self, project_id: str, request_id: str, artifact_id: str
    ) -> tuple[Path, dict[str, Any]]:
        """Verified preview mesh of an artifact (the artifact itself, or the mesh derived from it) (F17)."""
        scope = self.projects.scope(project_id, Action.ARTIFACT_DOWNLOAD)
        row = self._row(scope, request_id)
        result = read_result(self._graph(scope, row.adapter_id), request_id)
        wanted = next(
            (a for a in result.artifacts if a.get("artifact_id") == artifact_id), None
        )
        if wanted is None:
            raise not_found("artifact", id=artifact_id)
        mesh = (
            wanted
            if wanted["kind"] == PREVIEW_KIND
            else next(
                (
                    a
                    for a in result.artifacts
                    if a["kind"] == PREVIEW_KIND
                    and a.get("source_artifact_id") == artifact_id
                ),
                None,
            )
        )
        if mesh is None:
            raise not_found("preview", id=artifact_id)
        return self.artifact_file(project_id, request_id, mesh["artifact_id"])

    def artifact_file(
        self, project_id: str, request_id: str, artifact_id: str
    ) -> tuple[Path, dict[str, Any]]:
        """Verified file of an artifact of this request: inside the workspace, checksum equal."""
        scope = self.projects.scope(project_id, Action.ARTIFACT_DOWNLOAD)
        row = self._row(scope, request_id)
        result = read_result(self._graph(scope, row.adapter_id), request_id)
        for art in result.artifacts:
            if art.get("artifact_id") == artifact_id:
                path = ensure_inside(
                    self.runtime.workspace, Path(art["path"]), "artifact"
                )
                if not path.is_file() or sha256_of(path) != art["sha256"]:
                    raise CADError(
                        ErrorCode.INTERNAL_ERROR,
                        "The artifact failed its integrity check.",
                        details={"reason": "artifact_integrity"},
                    )
                return path, {
                    "kind": art["kind"],
                    "format": art.get("format"),
                    "sha256": art["sha256"],
                }
        raise not_found("artifact", id=artifact_id)
