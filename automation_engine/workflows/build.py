"""Turn a workflow plus parameter values into an ordinary ``ExecutionPlan`` (F27)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_core.planning.plan import (
    ExecutionPlan,
    PlanExpectation,
    PlanParameter,
    PlanStep,
    describe,
)
from automation_engine.workflows.models import WorkflowDefinition
from automation_engine.workflows.refs import resolve
from cad_engine.executor.primitives import validate_params
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id


def resolve_values(
    defn: WorkflowDefinition, supplied: Mapping[str, Any]
) -> tuple[dict[str, float], dict[str, str]]:
    """Check ``supplied`` against the declared parameters.

    Returns the numbers to use and, per parameter, its source: ``user`` (supplied) or ``default``.
    A parameter with neither a value nor a default is ``MISSING_REQUIRED_PARAMETER``; nothing is invented.
    """
    known = {p.id: p for p in defn.parameters}
    unknown = sorted(set(supplied) - set(known))
    if unknown:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "A value names a parameter the workflow does not have.",
            details={"parameters": [u[:40] for u in unknown]},
        )
    values: dict[str, float] = {}
    sources: dict[str, str] = {}
    missing: list[str] = []
    for p in defn.parameters:
        if p.id in supplied:
            raw = supplied[p.id]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw != raw:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "A parameter value must be a number.",
                    details={"parameter": p.id},
                )
            value, source = float(raw), "user"
        elif p.default is not None:
            value, source = float(p.default), "default"
        else:
            missing.append(p.id)
            continue
        if not (p.min <= value <= p.max) or (p.kind == "count" and value != int(value)):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A parameter value is outside its allowed range.",
                details={"parameter": p.id, "min": p.min, "max": p.max},
            )
        values[p.id], sources[p.id] = value, source
    if missing:
        raise CADError(
            ErrorCode.MISSING_REQUIRED_PARAMETER,
            "The workflow needs values for some parameters.",
            details={"parameters": missing},
        )
    return values, sources


def instantiate(
    defn: WorkflowDefinition,
    supplied: Mapping[str, Any],
    *,
    request_id: str,
    document_name: str,
) -> ExecutionPlan:
    """Resolve parameters and build the plan a person approves. Fresh operation ids; risk is ``low`` (new document)."""
    values, sources = resolve_values(defn, supplied)
    steps: list[PlanStep] = []
    for i, step in enumerate(defn.steps):
        params = resolve(step.params, values, f"/steps/{i}/params")
        validate_params(
            step.operation, params
        )  # raises CADError; the executor runs the same check
        steps.append(
            PlanStep(
                step=i,
                feature_id=step.id,
                operation=step.operation,
                operation_id=new_id(IdPrefix.OPERATION),
                description=describe(step.operation, params),
                translation="native",
                params=params,
            )
        )
    expectations = [
        PlanExpectation(
            id=e.id,
            type=e.type,
            expected=resolve(e.expected, values, f"/expectations/{i}/expected"),
            unit=e.unit,
            tolerance=e.tolerance,
            feature_id=e.feature_id,
            index=e.index,
        )
        for i, e in enumerate(defn.expectations)
    ]
    parameters = [
        PlanParameter(
            id=p.id,
            name=p.label,
            value=values[p.id],
            unit=p.unit or "",
            source=sources[p.id],
            confirmed=sources[p.id] == "user",
        )
        for p in defn.parameters
    ]
    assumptions = [
        f"{p.name} ({p.id}) is an assumed default."
        for p in parameters
        if p.source == "default"
    ]
    return ExecutionPlan(
        plan_id=new_id(IdPrefix.PLAN),
        request_id=request_id,
        intent="workflow",
        document_name=document_name,
        risk="low",
        summary=f"Run workflow '{defn.name}' to create new part '{document_name}' in {len(steps)} steps.",
        parameters=parameters,
        steps=steps,
        expectations=expectations,
        expected_outputs=[
            f"A native CAD document with {len(steps)} modeling steps, saved as a new revision after validation.",
            "A single valid solid, measured by an independent inspection of the saved document.",
        ],
        assumptions=assumptions,
        limitations=list(defn.limitations),
    )
