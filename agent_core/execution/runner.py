"""Run an approved plan on a connected adapter, step by step (F10).

Steps form a chain: step 0 writes document ``<tag>_s0``; step N reads the document
of step N-1 and writes ``<tag>_sN`` (adapters never modify a source document, so a
failed or retried step leaves every earlier document intact). ``<tag>`` comes from
the plan id, so two runs never collide. Every attempt is recorded in the result
list and in the audit trail. The runner never retries: ``recover`` decides that.
"""

from __future__ import annotations

from typing import Any

from agent_core.audit import AuditSink
from agent_core.planning.plan import ExecutionPlan, PlanStep
from cad_adapters.base import CADAdapter, DocumentRef, OperationRequest
from common.errors import ErrorCode
from common.results import ResultEnvelope


def document_tag(plan: ExecutionPlan) -> str:
    return plan.plan_id.removeprefix("plan_")[:12]


def target_name(plan: ExecutionPlan, step: int) -> str:
    return f"{document_tag(plan)}_s{step}"


def final_document(plan: ExecutionPlan) -> str:
    return target_name(plan, len(plan.steps) - 1)


def pending_step(plan: ExecutionPlan, results: list[dict[str, Any]]) -> int | None:
    """Index of the first step with no successful attempt, or ``None`` when all are done."""
    done = {r["step"] for r in results if r["ok"]}
    for step in plan.steps:
        if step.step not in done:
            return step.step
    return None


def _error(res: ResultEnvelope[Any]) -> dict[str, Any]:
    assert res.error is not None
    return res.error.model_dump(mode="json")


class PlanRunner:
    def __init__(self, adapter: CADAdapter, audit: AuditSink, actor: str) -> None:
        self.adapter = adapter
        self.audit = audit
        self.actor = actor

    def _request(self, plan: ExecutionPlan, step: PlanStep) -> OperationRequest:
        source = (
            DocumentRef(name=target_name(plan, step.step - 1))
            if step.step > 0
            else None
        )
        return OperationRequest(
            operation=step.operation,
            params=step.params,
            operation_id=step.operation_id,
            source=source,
            target_name=target_name(plan, step.step),
        )

    def run_pending(
        self,
        plan: ExecutionPlan,
        results: list[dict[str, Any]],
        attempts: dict[str, int],
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Run every step that has not succeeded yet, stopping at the first failure.

        Returns the extended result list and the error of the failed step (or ``None``).
        ``attempts`` (step -> count) is updated in place.
        """
        results = list(results)
        while (index := pending_step(plan, results)) is not None:
            step = plan.steps[index]
            attempts[str(index)] = attempts.get(str(index), 0) + 1
            res = self.adapter.execute_operation(self._request(plan, step))
            record: dict[str, Any] = {
                "step": step.step,
                "feature_id": step.feature_id,
                "operation": step.operation,
                "operation_id": step.operation_id,
                "attempt": attempts[str(index)],
                "ok": res.ok,
                "document": target_name(plan, step.step),
                "warnings": [w.model_dump(mode="json") for w in res.warnings],
                "error": None if res.ok else _error(res),
                "validation_status": ((res.data or {}).get("validation") or {}).get(
                    "status"
                ),
                "geometry": (res.data or {}).get("geometry"),
            }
            results.append(record)
            self.audit.record(
                plan.request_id,
                "operation_attempt",
                self.actor,
                {
                    k: record[k]
                    for k in (
                        "step",
                        "feature_id",
                        "operation",
                        "operation_id",
                        "attempt",
                        "ok",
                        "error",
                        "validation_status",
                    )
                },
            )
            if not res.ok:
                return results, record["error"]
            # A step that reports success but a failing own validation report is a failure.
            if record["validation_status"] not in (None, "pass", "warn"):
                record["ok"] = False
                record["error"] = {
                    "code": ErrorCode.GEOMETRY_VALIDATION_FAILED.value,
                    "message": "The operation's own validation did not pass.",
                    "retryable": False,
                    "details": {},
                }
                return results, record["error"]
        return results, None
