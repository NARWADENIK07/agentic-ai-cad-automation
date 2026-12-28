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
from cad_adapters.base import (
    BatchExecutor,
    CADAdapter,
    DocumentRef,
    OperationRequest,
    batch_executor,
)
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


class _StepRefused(Exception):
    """A step said it succeeded, but its own report did not pass: stop the batch."""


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
        ``attempts`` (step -> count) is updated in place. An adapter that can batch gets the steps
        together (F37); records, audit rows and errors are the same as step by step.
        """
        results = list(results)
        batch = batch_executor(self.adapter)
        while (index := pending_step(plan, results)) is not None:
            if batch is not None:
                before = len(results)
                error = self._run_batch(batch, plan, index, results, attempts)
                if (
                    len(results) == before
                ):  # no answer at all: do not ask that way again
                    batch = None
            else:
                step = plan.steps[index]
                res = self.adapter.execute_operation(self._request(plan, step))
                error = self._record(plan, step, res, results, attempts)
            if error is not None:
                return results, error
        return results, None

    def _run_batch(
        self,
        batch: BatchExecutor,
        plan: ExecutionPlan,
        first: int,
        results: list[dict[str, Any]],
        attempts: dict[str, int],
    ) -> dict[str, Any] | None:
        """Run the unfinished steps from ``first`` on together. Returns the error of the failed step."""
        done = {r["step"] for r in results if r["ok"]}
        steps: list[PlanStep] = []
        for step in plan.steps[first:]:
            if step.step in done:
                break
            steps.append(step)
        error: dict[str, Any] | None = None

        def on_result(index: int, res: ResultEnvelope[Any]) -> None:
            nonlocal error
            crash = res.error is not None and res.error.code == ErrorCode.CAD_PROCESS_FAILED  # fmt: skip
            if crash and "step" in res.error.details:
                res.error.details["step"] = steps[index].step  # of the plan
            error = self._record(plan, steps[index], res, results, attempts)
            if error is not None and res.ok:
                raise _StepRefused  # the adapter would go on

        try:
            batch.execute_batch([self._request(plan, s) for s in steps], on_result)
        except _StepRefused:
            pass
        return error

    def _record(
        self,
        plan: ExecutionPlan,
        step: PlanStep,
        res: ResultEnvelope[Any],
        results: list[dict[str, Any]],
        attempts: dict[str, int],
    ) -> dict[str, Any] | None:
        """Add one attempt to the results and to the audit trail. Returns the error when the step has failed."""
        key = str(step.step)
        attempts[key] = attempts.get(key, 0) + 1
        record: dict[str, Any] = {
            "step": step.step,
            "feature_id": step.feature_id,
            "operation": step.operation,
            "operation_id": step.operation_id,
            "attempt": attempts[key],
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
        # A step that reports success but a failing own validation report is a failure.
        if res.ok and record["validation_status"] not in (None, "pass", "warn"):
            record["ok"] = False
            record["error"] = {
                "code": ErrorCode.GEOMETRY_VALIDATION_FAILED.value,
                "message": "The operation's own validation did not pass.",
                "retryable": False,
                "details": {},
            }
        return record["error"]
