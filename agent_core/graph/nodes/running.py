"""execute, inspect, validate_model, recover, artifacts, report (F10)."""

from __future__ import annotations

from typing import Any

from agent_core.execution.artifacts import create_artifacts
from agent_core.execution.measure import check_expectations, measurements_from
from agent_core.execution.report import build_report
from agent_core.execution.runner import PlanRunner, final_document
from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import error_dict
from agent_core.graph.state import AgentState
from agent_core.planning import ExecutionPlan, plan_hash
from agent_core.recovery import decide_recovery
from cad_adapters.base import CapabilityReport, DocumentRef
from engineering.rule_packs import RuleContext, evaluate_packs
from common.errors import ErrorCode

_RANK = {"pass": 0, "warn": 1, "fail": 2}


def is_approved(state: AgentState) -> bool:
    """True only if the plan in the state is exactly the plan that was approved.

    The hash is recomputed from the plan here; the stored ``plan_hash`` is not trusted,
    so a plan changed after approval (or never approved) cannot run.
    """
    plan = state.get("execution_plan")
    return (
        bool(plan)
        and state.get("approval_status") in ("approved", "auto_approved")
        and state.get("approved_plan_hash") == plan_hash(plan or {})
    )


def make_execute(deps: AgentDeps):
    def execute(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        if not is_approved(state):
            return {
                "status": "failed",
                "step_error": None,
                "error": error_dict(
                    ErrorCode.APPROVAL_REQUIRED,
                    "The plan has not been approved. Nothing was executed.",
                ),
            }
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        recovery = dict(state.get("recovery") or {})
        attempts: dict[str, int] = dict(recovery.get("attempts") or {})
        runner = PlanRunner(
            deps.execution.adapter, deps.execution.audit, deps.execution.actor
        )
        results, error = runner.run_pending(
            plan, list(state.get("operation_results") or []), attempts
        )
        update: dict[str, Any] = {
            "operation_results": results,
            "recovery": {**recovery, "attempts": attempts},
            "step_error": error,
            "status": "executing",
        }
        return update

    return execute


def make_recover(deps: AgentDeps):
    def recover(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        error = state.get("step_error")
        results = state.get("operation_results") or []
        failed = next((r for r in reversed(results) if not r["ok"]), None)
        step = str(failed["step"]) if failed else "?"
        attempts = int(
            ((state.get("recovery") or {}).get("attempts") or {}).get(step, 1)
        )
        decision = decide_recovery(
            error,
            step_attempts=attempts,
            total_retries=int(state.get("retry_count") or 0),
            policy=deps.execution.recovery,
        )
        deps.execution.audit.record(
            state["request_id"],
            "recovery_decision",
            deps.execution.actor,
            {
                "step": step,
                "retry": decision.retry,
                "class": decision.failure_class,
                "reason": decision.reason,
                "error_code": (error or {}).get("code"),
                "attempts": attempts,
            },
        )
        if decision.retry:
            return {
                "retry_count": int(state.get("retry_count") or 0) + 1,
                "step_error": None,
                "status": "recovering",
            }
        failure = dict(error or {})
        failure["details"] = {
            **(failure.get("details") or {}),
            "recovery": decision.reason,
            "failed_step": step,
            "failure_class": decision.failure_class,
        }
        return {"status": "failed", "error": failure, "step_error": None}

    return recover


def make_inspect(deps: AgentDeps):
    def inspect(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        res = deps.execution.adapter.inspect_document(
            DocumentRef(name=final_document(plan))
        )
        return {"status": "validating", "inspection": res.data if res.ok else None}

    return inspect


def make_validate_model(deps: AgentDeps):
    def validate_model(state: AgentState) -> dict[str, Any]:
        """Independent validation: re-read the saved result and compare it with the plan's expectations."""
        assert deps.execution is not None
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        results: list[dict[str, Any]] = []
        adapter_res = deps.execution.adapter.validate_document(
            DocumentRef(name=final_document(plan))
        )
        last_ok = next(
            (r for r in reversed(state.get("operation_results") or []) if r["ok"]), {}
        )
        if adapter_res.ok and adapter_res.data is not None:
            results.append(
                {
                    "source": "adapter_inspection",
                    "report": adapter_res.data["validation"],
                }
            )
        else:  # e.g. a primitive-only document cannot be inspected (F07 note): use the operation's own report
            own = last_ok.get("validation_status") or "warn"
            results.append(
                {
                    "source": "operation_report",
                    "report": {
                        "status": own,
                        "checks": [
                            {
                                "id": "operation_validation",
                                "type": "state",
                                "status": own
                                if own in ("pass", "fail")
                                else "unmeasured",
                                "expected": None,
                                "measured": None,
                                "message": "Independent re-inspection is not available for this document.",
                            }
                        ],
                    },
                }
            )
        measured = measurements_from(state.get("inspection"))
        for key, value in measurements_from(
            {"geometry": last_ok.get("geometry")}
        ).items():
            measured.setdefault(key, value)
        results.append(
            {
                "source": "plan_expectations",
                "report": check_expectations(plan.expectations, measured),
            }
        )
        if deps.execution.rules:  # F26: configured checks from the project's rule packs, evaluated by code on measured numbers
            intent = (state.get("intent") or {}).get("name")
            context = RuleContext(
                intent=intent,
                outline="rectangular"
                if intent == "create_mounting_plate"
                else "unknown",
            )
            rules = evaluate_packs(
                list(deps.execution.rules),
                measured,
                context,
                deps.execution.tolerances.linear_mm,
            )
            if rules["applied_rules"]:
                results.append({"source": "rule_packs", "report": rules})
        worst = max(
            (r["report"]["status"] for r in results), key=lambda s: _RANK.get(s, 1)
        )
        deps.execution.audit.record(
            state["request_id"],
            "validation",
            deps.execution.actor,
            {
                "status": worst,
                "sources": [
                    {
                        "source": r["source"],
                        "status": r["report"]["status"],
                        **(
                            {"packs": r["report"]["packs"]}
                            if r["source"] == "rule_packs"
                            else {}
                        ),
                        "failed": [
                            c["id"]
                            for c in r["report"]["checks"]
                            if c["status"] == "fail"
                        ],
                    }
                    for r in results
                ],
            },
        )
        update: dict[str, Any] = {"validation_results": results}
        if worst == "fail":
            failed = [
                c["id"]
                for r in results
                for c in r["report"]["checks"]
                if c["status"] == "fail"
            ]
            update.update(
                status="failed",
                error=error_dict(
                    ErrorCode.VALIDATION_FAILED,
                    "The result did not match the plan. No revision was saved.",
                    failed_checks=failed,
                ),
            )
        return update

    return validate_model


def make_artifacts(deps: AgentDeps):
    def artifacts(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = ExecutionPlan.model_validate(state["execution_plan"])
        results = state.get("validation_results") or []
        worst = (
            max((r["report"]["status"] for r in results), key=lambda s: _RANK.get(s, 1))
            if results
            else "fail"
        )
        combined = {
            "status": worst,
            "checks": [c for r in results for c in r["report"]["checks"]],
        }
        op_ids = [
            r["operation_id"] for r in state.get("operation_results") or [] if r["ok"]
        ]
        made, revision, notes, error = create_artifacts(
            deps.execution,
            plan,
            state["project_id"],
            combined,
            CapabilityReport.model_validate(state["capabilities"]),
            op_ids,
        )
        audit = deps.execution.audit
        for item in made:
            audit.record(
                state["request_id"],
                "artifact",
                deps.execution.actor,
                {k: item[k] for k in ("artifact_id", "kind", "sha256")},
            )
        if revision:
            audit.record(
                state["request_id"],
                "revision_promoted",
                deps.execution.actor,
                {
                    k: revision[k]
                    for k in ("revision_id", "number", "sha256", "validation_status")
                },
            )
        if error:
            return {"status": "failed", "error": error, "artifact_notes": notes}
        return {
            "status": "completed",
            "artifacts": made,
            "revision": revision,
            "artifact_notes": notes,
        }

    return artifacts


def make_report(deps: AgentDeps):
    def report(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        built = build_report(dict(state))
        deps.execution.audit.record(
            state["request_id"],
            "run_finished",
            deps.execution.actor,
            {
                "status": state.get("status"),
                "error": (state.get("error") or {}).get("code"),
                "operations": len(state.get("operation_results") or []),
            },
        )
        return {"report": built}

    return report
