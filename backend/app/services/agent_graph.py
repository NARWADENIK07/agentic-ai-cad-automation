"""Shared helpers for building the agent graph for one project (F12, moved here in F13)
and for turning its results into public values. The graph is built per use with the
project's scope, so its revision store and audit sink write to this project only.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from agent_core.execution import ExecutionDeps
from agent_core.graph import AgentDeps, build_graph
from cad_adapters.base import AdapterConfig
from common.errors import CADError, ErrorCode
from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import AssistantToken
from backend.app.repositories.audit_sink import DbAuditSink
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import AgentRequestRepository
from backend.app.services.change_gateway import ServiceChangeGateway
from backend.app.services.knowledge import load_active_packs
from backend.app.services.knowledge_source import ServiceKnowledgeSource
from backend.app.services.model_access import gateway_for, whole_parts_released

PRIVATE_KEYS = {"path", "file", "storage_key", "directory", "working_path"}
# The only reasons that leave the server in the error of a failed request (C11, D-082). Fixed words, never user text.
PUBLIC_REASONS = frozenset(
    {
        (ErrorCode.CAPABILITY_UNSUPPORTED.value, "unsupported_shape"),
        (ErrorCode.CAPABILITY_UNSUPPORTED.value, "no_shape_named"),
    }
)


def scrub(value: Any) -> Any:
    """Drop filesystem-ish keys at any depth. Responses never carry server paths."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def public_error(error: dict[str, Any] | None) -> dict[str, Any] | None:
    """What a client sees of an error: code, message, retryable and, when it is listed, the reason (D-082).

    ``error`` comes from the agent (the reason is in ``details``) or is a stored public error (``reason``).
    """
    if not error:
        return None
    public = {
        "code": error.get("code"),
        "message": error.get("message"),
        "retryable": bool(error.get("retryable", False)),
    }
    reason = error.get("reason") or (error.get("details") or {}).get("reason")
    if isinstance(reason, str) and (public["code"], reason) in PUBLIC_REASONS:
        public["reason"] = reason
    return public


def proposed_by(session: Any, row: Any) -> dict[str, Any] | None:
    """The assistant that proposed a request (F58); ``None`` when a person made it."""
    if row.assistant_token_id is None:
        return None
    token = session.get(AssistantToken, row.assistant_token_id)
    return {
        "kind": "assistant",
        "id": row.assistant_token_id,
        "name": token.name if token else "unknown",
    }


def build_execution_deps(
    runtime: ApiRuntime, scope: Scope, adapter_id: str, *, connect: bool
) -> ExecutionDeps:
    """Execution dependencies for one project and adapter. ``connect=False`` creates the adapter but never connects it."""
    if runtime.is_bridge(
        adapter_id
    ):  # F19: the user's own computer; resolved per user, never cached or shared
        adapter = runtime.bridge_adapter(scope.actor, scope.project_id, adapter_id)
        if connect:
            opened = adapter.connect(
                AdapterConfig(workspace_root="", timeout_seconds=120)
            )
            if not opened.ok and opened.error is not None:
                raise CADError(
                    opened.error.code,
                    opened.error.message,
                    retryable=opened.error.retryable,
                    details=opened.error.details,
                )
    else:
        adapter = (
            runtime.adapter(adapter_id) if connect else runtime.adapters.get(adapter_id)
        )
    return ExecutionDeps(
        adapter=adapter,
        store=DbRevisionStore(
            runtime.session_factory, runtime.workspace / "store", scope.actor
        ),
        audit=DbAuditSink(runtime.session_factory, scope),
        artifacts_dir=runtime.workspace / "artifacts",
        actor=scope.actor,
        # F26: only a run that can execute loads the packs. A pack that fails its integrity check fails the job loudly.
        rules=tuple(load_active_packs(runtime, scope)) if connect else (),
    )


def build_request_graph(
    runtime: ApiRuntime,
    scope: Scope,
    adapter_id: str,
    *,
    connect: bool,
    request_id: str | None = None,
) -> Any:
    """The compiled graph. ``connect=False`` is for reading checkpoints only: the adapter is
    created but never connected, so no CAD process is started (workers pass ``connect=True``).
    ``request_id`` is written beside the model calls of the run (F36), and tells who proposed the request (F58)."""
    execution = build_execution_deps(runtime, scope, adapter_id, connect=connect)
    if request_id is not None:
        with runtime.session_factory() as session:
            assistant = proposed_by(
                session, AgentRequestRepository(session, scope).get(request_id)
            )
        if assistant is not None:  # F58: such a plan always waits for a person
            execution = replace(execution, proposed_by=assistant["name"])
    deps = AgentDeps(
        gateway=gateway_for(runtime, scope, request_id=request_id)
        if connect
        else runtime.gateway_factory(),
        execution=execution,
        changes=ServiceChangeGateway(
            runtime, scope.actor, scope.project_id, execution.adapter
        ),
        knowledge=ServiceKnowledgeSource(runtime, scope.actor, scope.project_id),
        whole_parts=connect and whole_parts_released(runtime, scope),
    )
    return build_graph(deps, runtime.checkpointer())
