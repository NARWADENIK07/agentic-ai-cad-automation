"""One workflow run as a job segment (F27, ADR D-038).

A run is not a new executor. The plan comes from ``automation_engine.workflows.instantiate`` and the stages after
approval are the agent graph's own node functions (``make_execute``, ``make_inspect``, ``make_validate_model``,
``make_artifacts``, ``make_report``), called in the graph's order with a minimal state, so a workflow run cannot
drift from an agent run. No automatic retry: a failed step is a failed run.

Segments: ``start`` (check the adapter, decide policy, pause for approval or go on), ``decide`` (approve or reject),
``cancel``. The paused job keeps its plan in ``command["plan"]`` and the approval payload in ``result``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_core.graph import AgentDeps, AgentResult
from agent_core.graph.nodes._util import error_dict
from agent_core.graph.nodes.planning import make_capability_check
from agent_core.graph.nodes.running import (
    make_artifacts,
    make_execute,
    make_inspect,
    make_report,
    make_validate_model,
)
from agent_core.planning.plan import ExecutionPlan, plan_hash
from agent_core.policy import decide_policy
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope
from backend.app.services.model_access import gateway_for
from backend.app.services.agent_graph import build_execution_deps
from common.errors import ErrorCode

Observer = Callable[[str, dict[str, Any]], None]
STAGES = (
    ("execute", make_execute),
    ("inspect", make_inspect),
    ("validate_model", make_validate_model),
    ("artifacts", make_artifacts),
    ("report", make_report),
)


def _result(state: dict[str, Any], **fields: Any) -> AgentResult:
    return AgentResult(
        request_id=state["request_id"],
        status=state.get("status", "failed"),
        plan=state.get("execution_plan"),
        report=state.get("report"),
        artifacts=state.get("artifacts") or [],
        revision=state.get("revision"),
        error=state.get("error"),
        **fields,
    )


def drive_workflow(
    runtime: ApiRuntime, job: Any, command: dict[str, Any], observer: Observer
) -> AgentResult:
    scope = Scope(job.created_by, job.project_id)
    plan = ExecutionPlan.model_validate(command["plan"])
    stored_hash = plan_hash(
        plan
    )  # what a person confirmed for a batch item, before the capability check adds notes
    action, adapter_id = (
        command.get("action"),
        command.get("adapter_id") or runtime.default_adapter,
    )
    state: dict[str, Any] = {
        "request_id": plan.request_id,
        "user_id": job.created_by,
        "project_id": job.project_id,
        "user_request": f"Run workflow '{command.get('workflow_name', '')}' as document '{plan.document_name}'.",
        "status": "planned",
        "execution_plan": plan.model_dump(mode="json"),
        "plan_hash": plan_hash(plan),
        "intent": {"name": "workflow"},
        "adapter_id": adapter_id,
    }
    if action == "cancel":
        state["status"] = "cancelled"
        return _result(state)
    execution = build_execution_deps(runtime, scope, adapter_id, connect=True)
    deps = AgentDeps(gateway=gateway_for(runtime, scope), execution=execution)
    audit, actor = execution.audit, execution.actor
    if action == "decide" and command.get("decision") == "reject":
        audit.record(
            plan.request_id,
            "approval_decided",
            actor,
            {"decision": "rejected", "plan_hash": plan_hash(plan)},
        )
        state["status"] = "rejected"
        return _result(state)

    if action == "start":
        audit.record(
            plan.request_id,
            "plan_created",
            actor,
            {
                "plan_id": plan.plan_id,
                "plan_hash": plan_hash(plan),
                "plan": plan.model_dump(mode="json"),
                "workflow_id": command.get("workflow_id"),
                "workflow_version": command.get("workflow_version"),
            },
        )
    checked = make_capability_check(deps)(
        state
    )  # may add "limited" notes, so the hash is taken after it
    observer("capability_check", checked)
    state.update(checked)
    if state.get("error"):
        state["status"] = "failed"
        return _result(state)
    plan = ExecutionPlan.model_validate(state["execution_plan"])
    shown = plan_hash(plan)
    state["plan_hash"] = shown
    decision = decide_policy(plan, auto_run_low_risk=execution.auto_run_low_risk)

    if action == "start":
        audit.record(
            plan.request_id, "policy_decided", actor, decision.model_dump(mode="json")
        )
        if decision.approval_required:
            state["status"] = "awaiting_approval"
            return _result(
                state,
                approval={
                    "type": "approval",
                    "plan": state["execution_plan"],
                    "plan_hash": shown,
                    "policy": decision.model_dump(mode="json"),
                },
            )
        audit.record(
            plan.request_id,
            "approval_decided",
            "policy",
            {"decision": "auto_approved", "plan_hash": shown},
        )
        state.update(approval_status="auto_approved", approved_plan_hash=shown)
    else:  # decide / approve: the approver saw exactly this hash, or nothing runs
        if command.get("plan_hash") not in (
            shown,
            stored_hash,
        ):  # the steps are identical; only advisory notes can differ
            state.update(
                status="failed",
                error=error_dict(
                    ErrorCode.APPROVAL_REQUIRED,
                    "The plan changed after it was shown; nothing was executed.",
                    plan_hash=shown,
                ),
            )
            return _result(state)
        audit.record(
            plan.request_id,
            "approval_decided",
            actor,
            {"decision": "approved", "plan_hash": shown},
        )
        state.update(approval_status="approved", approved_plan_hash=shown)

    for name, factory in STAGES:
        if name == "artifacts" and state.get("status") == "failed":
            continue
        update = factory(deps)(state)
        state.update(update)
        observer(name, update)
        if name == "execute" and state.get("step_error"):
            state.update(status="failed", error=state["step_error"])
            update = make_report(deps)(state)
            state.update(update)
            observer("report", update)
            break
    return _result(state)
