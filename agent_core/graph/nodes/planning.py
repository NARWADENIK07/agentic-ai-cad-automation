"""build_cad_ir, plan, capability_check, policy_check, approval (F10).

All deterministic. The model does not take part after requirements are verified, so
no value in the IR, the plan or the operations can come from a model.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    dump_items,
    dump_requirements,
    error_dict,
    failure_update,
    load_items,
    load_requirements,
)
from agent_core.graph.state import AgentState
from agent_core.planning import (
    EXECUTABLE_INTENTS,
    ExecutionPlan,
    build_cad_ir,
    build_plan,
    plan_hash,
)
from agent_core.policy import PolicyDecision, decide_policy
from agent_core.requirements import apply_answers
from cad_ir import parse_cad_ir
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import CADError, ErrorCode

_BASE_NAME = {
    "create_mounting_plate": "mounting_plate",
    "create_box": "box",
    "create_cylinder": "cylinder",
}


def cad_error_update(exc: CADError) -> dict[str, Any]:
    return failure_update(
        {
            "code": exc.code.value,
            "message": exc.message,
            "retryable": False,
            "details": dict(exc.details or {}),
        }
    )


def _unique_name(deps: AgentDeps, project: str, base: str) -> str:
    """``base``, or ``base_2``, ``base_3`` ... so an existing document is never touched."""
    assert deps.execution is not None
    for n in range(1, 1000):
        name = base if n == 1 else f"{base}_{n}"
        try:
            deps.execution.store.get_manifest(project, name)
        except CADError as exc:
            if exc.code is ErrorCode.DOCUMENT_NOT_FOUND:
                return name
            raise
    raise CADError(ErrorCode.CONFLICT, "Too many documents share this name.")


def make_build_cad_ir(deps: AgentDeps):
    def build_cad_ir_node(state: AgentState) -> dict[str, Any]:
        intent = state["intent"]["name"]
        if intent not in EXECUTABLE_INTENTS:
            return failure_update(
                error_dict(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    "The agent cannot execute this kind of request yet.",
                    intent=intent,
                )
            )
        try:
            name = _unique_name(deps, state["project_id"], _BASE_NAME[intent])
            ir = build_cad_ir(
                intent,
                load_requirements(state),
                document_name=name,
                tolerances=deps.execution.tolerances,
            )  # type: ignore[union-attr]
        except CADError as exc:
            return cad_error_update(exc)
        return {"cad_ir": ir.model_dump(mode="json"), "document_name": name}

    return build_cad_ir_node


def make_plan(deps: AgentDeps):
    def plan(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        try:
            ir = parse_cad_ir(state["cad_ir"])
            report = translate_to_operations(ir)
            built = build_plan(
                ir,
                report,
                request_id=state["request_id"],
                intent=state["intent"]["name"],
                document_name=state["document_name"],
                risk="low",  # a new, isolated document (C12)
            )
        except CADError as exc:
            return cad_error_update(exc)
        digest = plan_hash(built)
        deps.execution.audit.record(
            state["request_id"],
            "plan_created",
            deps.execution.actor,
            {
                "plan_id": built.plan_id,
                "plan_hash": digest,
                "plan": built.model_dump(mode="json"),
            },
        )
        return {
            "execution_plan": built.model_dump(mode="json"),
            "plan_hash": digest,
            "status": "planned",
            "approval_status": None,
            "approved_plan_hash": None,
        }

    return plan


def make_capability_check(deps: AgentDeps):
    def capability_check(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        res = deps.execution.adapter.get_capabilities()
        if not res.ok or res.data is None:
            assert res.error is not None
            return failure_update(res.error.model_dump(mode="json"))
        caps = res.data
        lacking = sorted(
            {s.operation for s in plan.steps if not caps.supports(s.operation)}
        )
        if lacking:
            reasons = {
                op: caps.reasons.get(op, "not reported as supported") for op in lacking
            }
            message = (
                "The {} adapter does not support: {}. Nothing was executed.".format(
                    caps.adapter_id,
                    "; ".join(f"{op} ({why})" for op, why in reasons.items()),
                )
            )
            return failure_update(
                error_dict(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    message,
                    adapter_id=caps.adapter_id,
                    operations=lacking,
                    reasons=reasons,
                )
            )
        limited = sorted(
            {
                s.operation
                for s in plan.steps
                if caps.operations.get(s.operation) == "limited"
            }
        )
        update: dict[str, Any] = {
            "capabilities": caps.model_dump(mode="json"),
            "adapter_id": caps.adapter_id,
        }
        if limited:
            raw = dict(state["execution_plan"])
            raw["limitations"] = [
                *raw.get("limitations", []),
                *(
                    f"{op}: limited on {caps.adapter_id}: {caps.reasons.get(op, '')}"
                    for op in limited
                ),
            ]
            update["execution_plan"] = raw
            update["plan_hash"] = plan_hash(raw)
        return update

    return capability_check


def make_policy_check(deps: AgentDeps):
    def policy_check(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        decision = decide_policy(
            plan,
            auto_run_low_risk=deps.execution.auto_run_low_risk,
            by_assistant=deps.execution.proposed_by is not None,
        )
        deps.execution.audit.record(
            state["request_id"],
            "policy_decided",
            deps.execution.actor,
            decision.model_dump(mode="json"),
        )
        update: dict[str, Any] = {"policy": decision.model_dump(mode="json")}
        if not decision.approval_required:
            digest = plan_hash(plan)
            deps.execution.audit.record(
                state["request_id"],
                "approval_decided",
                "policy",
                {
                    "decision": "auto_approved",
                    "plan_hash": digest,
                    "reason": "Low-risk auto-run is on and the plan has no assumptions.",
                },
            )
            update.update(
                approval_status="auto_approved",
                approved_plan_hash=digest,
                status="approved",
            )
        else:
            update.update(approval_status="pending", status="awaiting_approval")
        return update

    return policy_check


def make_approval(deps: AgentDeps):
    def approval(state: AgentState) -> dict[str, Any]:
        """Pause for a human. Resume with ``{"decision": "approve" | "reject"}`` or
        ``{"decision": "edit", "answers": {field: text}}``. Anything else counts as a rejection."""
        assert deps.execution is not None
        audit, actor, rid = (
            deps.execution.audit,
            deps.execution.actor,
            state["request_id"],
        )
        digest = plan_hash(state["execution_plan"] or {})
        audit.record(rid, "approval_requested", actor, {"plan_hash": digest})
        reply = interrupt(
            {
                "type": "approval",
                "request_id": rid,
                "plan": state["execution_plan"],
                "plan_hash": digest,
                "policy": state.get("policy"),
                "questions": [],
            }
        )
        decision = reply.get("decision") if isinstance(reply, dict) else None
        if decision == "approve":
            audit.record(
                rid,
                "approval_decided",
                actor,
                {"decision": "approved", "plan_hash": digest},
            )
            return {
                "approval_status": "approved",
                "approved_plan_hash": digest,
                "status": "approved",
            }
        if decision == "edit" and isinstance(reply, dict):
            rounds = int(state.get("approval_round") or 0)
            audit.record(
                rid,
                "approval_decided",
                actor,
                {"decision": "edit", "plan_hash": digest},
            )
            if rounds >= deps.max_edit_rounds:
                return failure_update(
                    error_dict(
                        ErrorCode.CLARIFICATION_REQUIRED,
                        "Too many plan edits; please start a new request.",
                        rounds=rounds,
                    )
                )
            answers = (
                reply.get("answers") if isinstance(reply.get("answers"), dict) else {}
            )
            requirements, issues = apply_answers(
                state["intent"]["name"],
                load_requirements(state),
                {str(k): v for k, v in answers.items()},
            )
            kept = {
                i.field: i
                for i in load_items(state.get("extraction_issues"))
                if i.field not in requirements
            }
            kept.update({i.field: i for i in issues})
            return {
                "requirements": dump_requirements(requirements),
                "extraction_issues": dump_items(list(kept.values())),
                "approval_status": "edited",
                "approved_plan_hash": None,
                "approval_round": rounds + 1,
                "status": "classified",
                "cad_ir": None,
                "execution_plan": None,
                "plan_hash": "",
                "capabilities": None,
                "operation_results": [],
                "step_error": None,
            }
        audit.record(
            rid,
            "approval_decided",
            actor,
            {"decision": "rejected", "plan_hash": digest},
        )
        return {
            "approval_status": "rejected",
            "approved_plan_hash": None,
            "status": "rejected",
        }

    return approval


__all__ = [
    "PolicyDecision",
    "make_approval",
    "make_build_cad_ir",
    "make_capability_check",
    "make_plan",
    "make_policy_check",
]
