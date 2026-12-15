"""prepare_change, change_approval, apply_change (F21): the ``modify_parameter`` intent.

Flow: resolve the parameter name in the head revision (several or no match -> ask the user, never
guess) -> dry run -> impact report in the plan -> pause for approval (always) -> apply as a new revision.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from agent_core.changes import ChangeGateway, build_change_plan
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
from agent_core.planning.plan import plan_hash
from agent_core.requirements import MissingItem, apply_answers
from common.errors import CADError, ErrorCode
from engineering.conversion import HISTORY_FREE_LIMITATION

POLICY = {
    "risk": "modify",
    "approval_required": True,
    "explicit_confirmation": False,
    "reasons": ["The plan edits an existing document; approval is always required."],
}


def _gateway(deps: AgentDeps) -> ChangeGateway:
    assert deps.changes is not None
    return deps.changes


def _error_update(exc: CADError) -> dict[str, Any]:
    return failure_update(
        {
            "code": exc.code.value,
            "message": exc.message,
            "retryable": False,
            "details": dict(exc.details or {}),
        }
    )


def _summary(view: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "id",
        "status",
        "document",
        "report_hash",
        "base_revision_id",
        "result_revision",
        "error",
    )
    out = {k: view.get(k) for k in keys}
    out["report"] = view.get("report")
    return out


def make_prepare_change(deps: AgentDeps):
    def prepare_change(state: AgentState) -> dict[str, Any]:
        reqs = load_requirements(state)
        document, name = (
            str(reqs["document_name"].value),
            str(reqs["parameter_name"].value),
        )
        value_mm = float(reqs["new_value"].value)
        gateway = _gateway(deps)
        try:
            found = gateway.resolve(document, name)
        except CADError as exc:
            return _error_update(exc)
        if (
            found.get("feature_history") == "none"
        ):  # F22: say what the document is instead of asking "which parameter?"
            return failure_update(
                error_dict(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    f"'{document}' was imported as geometry only, so it has no parameters to change. "
                    + HISTORY_FREE_LIMITATION,
                    reason="history_free",
                )
            )
        matches = found.get("matches") or []
        if len(matches) != 1:
            labels = [m["label"] for m in matches] or list(found.get("available") or [])
            question = (
                f"'{name}' matches several parameters in '{document}'. Which one do you mean?"
                if matches
                else f"'{name}' is not a parameter of '{document}'. Which one do you mean?"
            )
            item = MissingItem(
                field="parameter_name",
                reason="invalid_answer",
                question=question,
                choices=labels[:20],
            )
            return {
                "missing_information": dump_items([item]),
                "status": "needs_clarification",
                "change": None,
            }
        match = matches[0]
        try:
            view = gateway.analyze(
                document, match["feature_id"], match["parameter"], value_mm
            )
        except CADError as exc:
            return _error_update(exc)
        update: dict[str, Any] = {"change": _summary(view), "missing_information": []}
        if view["status"] != "analyzed":
            update.update(
                failure_update(
                    view.get("error")
                    or error_dict(
                        ErrorCode.GEOMETRY_VALIDATION_FAILED,
                        "The change cannot be applied.",
                    )
                )
            )
            return update
        plan = build_change_plan(state["request_id"], view)
        digest = plan_hash(plan)
        if deps.execution is not None:
            deps.execution.audit.record(
                state["request_id"],
                "plan_created",
                deps.execution.actor,
                {
                    "plan_id": plan["plan_id"],
                    "plan_hash": digest,
                    "change_id": view["id"],
                },
            )
            deps.execution.audit.record(
                state["request_id"],
                "policy_decided",
                deps.execution.actor,
                dict(POLICY),
            )
        update.update(
            execution_plan=plan,
            plan_hash=digest,
            document_name=document,
            policy=dict(POLICY),
            status="awaiting_approval",
            approval_status="pending",
            approved_plan_hash=None,
        )
        return update

    return prepare_change


def make_change_approval(deps: AgentDeps):
    def change_approval(state: AgentState) -> dict[str, Any]:
        """Pause for a human: ``approve``, ``reject`` or ``edit`` (answers, e.g. ``new_value``). Else rejection."""
        assert deps.execution is not None
        audit, actor, rid = (
            deps.execution.audit,
            deps.execution.actor,
            state["request_id"],
        )
        digest = plan_hash(state["execution_plan"] or {})
        change_id = (state.get("change") or {}).get("id", "")
        audit.record(
            rid,
            "approval_requested",
            actor,
            {"plan_hash": digest, "change_id": change_id},
        )
        reply = interrupt(
            {
                "type": "approval",
                "kind": "change",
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
                {"decision": "approved", "plan_hash": digest, "change_id": change_id},
            )
            return {
                "approval_status": "approved",
                "approved_plan_hash": digest,
                "status": "approved",
            }
        try:  # edit and reject both retire this change request
            _gateway(deps).decide(
                change_id,
                "reject",
                reason="edited" if decision == "edit" else "rejected by the user",
            )
        except CADError:
            pass  # already decided or gone; the new request or the report still tells the truth
        if decision == "edit" and isinstance(reply, dict):
            rounds = int(state.get("approval_round") or 0)
            audit.record(
                rid,
                "approval_decided",
                actor,
                {"decision": "edit", "plan_hash": digest, "change_id": change_id},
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
                "execution_plan": None,
                "plan_hash": "",
                "change": None,
            }
        audit.record(
            rid,
            "approval_decided",
            actor,
            {"decision": "rejected", "plan_hash": digest, "change_id": change_id},
        )
        return {
            "approval_status": "rejected",
            "approved_plan_hash": None,
            "status": "rejected",
        }

    return change_approval


def make_apply_change(deps: AgentDeps):
    def apply_change(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = state.get("execution_plan") or {}
        approved = state.get("approval_status") in (
            "approved",
            "auto_approved",
        ) and state.get("approved_plan_hash") == plan_hash(plan)
        if (
            not approved
        ):  # same rule as `execute`: only the plan that was approved can run
            return failure_update(
                error_dict(
                    ErrorCode.APPROVAL_REQUIRED,
                    "The plan has not been approved. Nothing was changed.",
                )
            )
        change = state.get("change") or {}
        try:
            view = _gateway(deps).decide(
                change["id"],
                "approve",
                report_hash=(plan.get("change") or {}).get("report_hash"),
            )
        except CADError as exc:
            return {**_error_update(exc), "change": {**change, "status": "failed"}}
        revision = view.get("result_revision")
        merged = _summary(view)
        merged["report"] = merged["report"] or change.get(
            "report"
        )  # keep the reviewed report if the view carries none
        report = merged["report"] or {}
        update: dict[str, Any] = {
            "change": merged,
            "status": "completed",
            "revision": revision,
            "validation_results": [
                {
                    "source": "impact_report",
                    "report": report.get("validation")
                    or {"status": "pass", "checks": []},
                }
            ],
        }
        deps.execution.audit.record(
            state["request_id"],
            "change_applied",
            deps.execution.actor,
            {
                "change_id": change["id"],
                "revision_id": (revision or {}).get("revision_id"),
            },
        )
        return update

    return apply_change
