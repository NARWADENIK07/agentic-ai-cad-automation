"""Agent request service (F12): create, state, clarifications, plan, approve, reject, artifacts.

Runs the F09/F10 graph synchronously inside the call (background execution is F13). The
graph is built per call with the project's scope, so its revision store and audit sink write
to this project only. A request id works only inside the project that created it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_core.execution import ExecutionDeps
from agent_core.graph import AgentDeps, AgentResult, build_graph, read_result, resume_approval, resume_request, start_request
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.audit_sink import DbAuditSink
from backend.app.repositories.base import Scope, not_found
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import AgentRequestRepository, ConversationRepository, MessageRepository
from backend.app.services import idempotency
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from storage.revisions.paths import ensure_inside
from storage.revisions.store import sha256_of

PRIVATE_KEYS = {"path", "file", "storage_key", "directory", "working_path"}
MAX_TEXT_CHARS = 20000


def scrub(value: Any) -> Any:
    """Drop filesystem-ish keys at any depth. Responses never carry server paths."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def public_error(error: dict[str, Any] | None) -> dict[str, Any] | None:
    if not error:
        return None
    return {"code": error.get("code"), "message": error.get("message"), "retryable": bool(error.get("retryable", False))}


class AgentRequestService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    # ---- wiring --------------------------------------------------------------------
    def _graph(self, scope: Scope, adapter_id: str) -> Any:
        execution = ExecutionDeps(
            adapter=self.runtime.adapter(adapter_id),
            store=DbRevisionStore(self.runtime.session_factory, self.runtime.workspace / "store", self.actor),
            audit=DbAuditSink(self.runtime.session_factory, scope),
            artifacts_dir=self.runtime.workspace / "artifacts",
            actor=self.actor,
        )
        deps = AgentDeps(gateway=self.runtime.gateway_factory(), execution=execution)
        return build_graph(deps, self.runtime.checkpointer())

    def _row(self, scope: Scope, request_id: str) -> Any:
        parse_id(request_id, IdPrefix.REQUEST)
        with self.runtime.session_factory() as session:
            return AgentRequestRepository(session, scope).get(request_id)

    def _view(self, result: AgentResult, project_id: str) -> dict[str, Any]:
        artifacts = [
            {"id": a["artifact_id"], "kind": a["kind"], "format": a.get("format"), "sha256": a["sha256"],
             "size_bytes": a["size_bytes"], "revision_id": a.get("revision_id"),
             "download_url": f"/api/v1/projects/{project_id}/requests/{result.request_id}/artifacts/{a['artifact_id']}/download"}
            for a in result.artifacts
        ]
        data = result.model_dump(mode="json", exclude={"audit_context", "artifacts", "error", "report", "revision", "approval"})
        return {
            "id": result.request_id, "project_id": project_id, **scrub(data),
            "awaiting": ("approval" if result.approval else "clarification" if result.questions else None),
            "approval": scrub(result.approval), "report": scrub(result.report), "revision": scrub(result.revision),
            "artifacts": artifacts, "error": public_error(result.error),
        }

    # ---- use cases -----------------------------------------------------------------
    def create(self, project_id: str, text: str, adapter_id: str | None, conversation_id: str | None,
               idempotency_key: str | None) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id)
        text = text.strip()
        if not text or len(text) > MAX_TEXT_CHARS:
            raise CADError(ErrorCode.INVALID_PARAMETERS, f"The request text must be 1-{MAX_TEXT_CHARS} characters.",
                           details={"field": "text"})
        adapter_id = adapter_id or self.runtime.default_adapter
        if adapter_id not in self.runtime.adapters.discover():
            self.runtime.adapters.get(adapter_id)  # raises ADAPTER_NOT_FOUND with the list

        def create() -> tuple[str, dict[str, Any]]:
            request_id, conv = new_id(IdPrefix.REQUEST), conversation_id
            with self.runtime.session_factory.begin() as session:
                if conv is None:
                    conv = new_id(IdPrefix.CONVERSATION)
                    ConversationRepository(session, scope).create(conv, title=text[:80])
                else:
                    ConversationRepository(session, scope).get(conv)  # must be in this project
                MessageRepository(session, scope).add(conv, "user", text, {"request_id": request_id})
                AgentRequestRepository(session, scope).create(request_id, conv, adapter_id)
            result = start_request(self._graph(scope, adapter_id), user_request=text, user_id=self.actor,
                                   project_id=project_id, conversation_id=conv, request_id=request_id)
            return request_id, self._view(result, project_id)

        return idempotency.run_once(self.runtime.session_factory, project_id, "request", idempotency_key,
                                    {"text": text, "adapter_id": adapter_id, "conversation_id": conversation_id}, create)

    def list(self, project_id: str, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id)
        with self.runtime.session_factory() as session:
            rows = AgentRequestRepository(session, scope).list(limit=500)
            views = [{"id": r.id, "conversation_id": r.conversation_id, "adapter_id": r.adapter_id,
                      "created_at": r.created_at} for r in rows]
        return paginate(views, lambda v: v["id"], limit, cursor)

    def get(self, project_id: str, request_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id)
        row = self._row(scope, request_id)
        return self._view(read_result(self._graph(scope, row.adapter_id), request_id), project_id)

    def _expect(self, result: AgentResult, what: str) -> None:
        pending = result.approval is not None if what == "approval" else bool(result.questions)
        if not pending:
            raise CADError(ErrorCode.CONFLICT, f"The request is not waiting for {what}.",
                           details={"status": result.status})

    def clarify(self, project_id: str, request_id: str, answers: dict[str, str] | None) -> dict[str, Any]:
        """Answer the pending questions; ``answers=None`` cancels the request."""
        scope = self.projects.scope(project_id)
        graph = self._graph(scope, self._row(scope, request_id).adapter_id)
        self._expect(read_result(graph, request_id), "clarification")
        return self._view(resume_request(graph, request_id, answers), project_id)

    def plan(self, project_id: str, request_id: str) -> dict[str, Any]:
        view = self.get(project_id, request_id)
        plan = (view.get("approval") or {}).get("plan") or view.get("plan")
        if plan is None:
            raise CADError(ErrorCode.NOT_FOUND, "The request has no plan yet.", details={"status": view["status"]})
        return {"request_id": request_id, "status": view["status"], "plan": plan,
                "plan_hash": (view.get("approval") or {}).get("plan_hash"),
                "policy": (view.get("approval") or {}).get("policy")}

    def decide(self, project_id: str, request_id: str, decision: str, answers: dict[str, str] | None = None,
               plan_hash: str | None = None) -> dict[str, Any]:
        """``approve``, ``reject`` or ``edit``. An approval names the plan hash it saw, if given."""
        scope = self.projects.scope(project_id)
        graph = self._graph(scope, self._row(scope, request_id).adapter_id)
        current = read_result(graph, request_id)
        self._expect(current, "approval")
        shown = (current.approval or {}).get("plan_hash")
        if decision == "approve" and plan_hash is not None and plan_hash != shown:
            raise CADError(ErrorCode.APPROVAL_REQUIRED, "The plan changed since you saw it; review the current plan.",
                           details={"plan_hash": shown})
        return self._view(resume_approval(graph, request_id, decision, answers), project_id)

    def artifacts(self, project_id: str, request_id: str) -> dict[str, Any]:
        return {"items": self.get(project_id, request_id)["artifacts"], "next_cursor": None}

    def artifact_file(self, project_id: str, request_id: str, artifact_id: str) -> tuple[Path, dict[str, Any]]:
        """Verified file of an artifact of this request: inside the workspace, checksum equal."""
        scope = self.projects.scope(project_id)
        row = self._row(scope, request_id)
        result = read_result(self._graph(scope, row.adapter_id), request_id)
        for art in result.artifacts:
            if art.get("artifact_id") == artifact_id:
                path = ensure_inside(self.runtime.workspace, Path(art["path"]), "artifact")
                if not path.is_file() or sha256_of(path) != art["sha256"]:
                    raise CADError(ErrorCode.INTERNAL_ERROR, "The artifact failed its integrity check.",
                                   details={"reason": "artifact_integrity"})
                return path, {"kind": art["kind"], "format": art.get("format"), "sha256": art["sha256"]}
        raise not_found("artifact", id=artifact_id)
