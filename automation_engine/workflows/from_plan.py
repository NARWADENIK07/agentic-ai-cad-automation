"""Create a workflow from an approved plan (F27).

The person decides which numbers become parameters and where they go: nothing is guessed. A number that equals
another plan number (a 10 mm thickness and a 10 mm edge offset) is ambiguous, so the caller names each place.
The result is accepted only if instantiating it with the original values gives back the plan's steps exactly.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from agent_core.planning.plan import ExecutionPlan
from automation_engine.workflows.check import check_definition
from automation_engine.workflows.models import (
    WorkflowDefinition,
    WorkflowExpectation,
    WorkflowParameter,
    WorkflowStep,
)
from automation_engine.workflows.refs import is_ref, resolve, terms_of
from common.errors import CADError, ErrorCode


class Replacement(BaseModel):
    """Put ``ref`` where the plan has a literal number. ``pointer`` is ``/steps/<i>/params/...`` or ``/expectations/<i>/expected``."""

    model_config = ConfigDict(extra="forbid")

    pointer: str
    ref: dict[str, Any]


def _document(plan: ExecutionPlan) -> dict[str, Any]:
    # A JSON round trip, not deepcopy: the plan may share one dict between two places, and a replacement must hit one place.
    return json.loads(
        json.dumps(
            {
                "steps": [{"params": s.params} for s in plan.steps],
                "expectations": [{"expected": e.expected} for e in plan.expectations],
            }
        )
    )


def candidate_locations(plan: ExecutionPlan) -> list[dict[str, Any]]:
    """Every numeric place a parameter could go (for a screen that lets a person pick): pointer, value, step."""
    out: list[dict[str, Any]] = []

    def walk(value: Any, pointer: str, step: str) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            out.append({"pointer": pointer, "value": value, "where": step})
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, f"{pointer}/{k}", step)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{pointer}/{i}", step)

    for i, s in enumerate(plan.steps):
        walk(s.params, f"/steps/{i}/params", f"{s.step}: {s.operation}")
    for i, e in enumerate(plan.expectations):
        walk(e.expected, f"/expectations/{i}/expected", f"expectation {e.id}")
    return out


def _set(doc: dict[str, Any], pointer: str, ref: dict[str, Any]) -> None:
    parts = pointer.lstrip("/").split("/")
    node: Any = doc
    try:
        for part in parts[:-1]:
            node = node[int(part)] if isinstance(node, list) else node[part]
        last = parts[-1]
        key: Any = int(last) if isinstance(node, list) else last
        old = node[key]
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "A replacement points at nothing.",
            details={"pointer": pointer[:120]},
        ) from exc
    if isinstance(old, bool) or not isinstance(old, (int, float)):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "A replacement must point at a number.",
            details={"pointer": pointer[:120]},
        )
    node[key] = ref


def workflow_from_plan(
    plan: ExecutionPlan,
    *,
    name: str,
    description: str,
    parameters: list[WorkflowParameter],
    replacements: list[Replacement],
    original_values: dict[str, float],
) -> WorkflowDefinition:
    """Build a workflow from ``plan``; raise ``PLAN_INVALID`` if it would not reproduce the plan."""
    doc = _document(plan)
    seen: set[str] = set()
    for r in replacements:
        if r.pointer in seen:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A place is replaced twice.",
                details={"pointer": r.pointer[:120]},
            )
        seen.add(r.pointer)
        if not is_ref(r.ref):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A replacement needs a reference.",
                details={"pointer": r.pointer[:120]},
            )
        terms_of(r.ref, r.pointer)
        _set(doc, r.pointer, r.ref)
    defn = WorkflowDefinition(
        name=name,
        description=description,
        parameters=parameters,
        steps=[
            WorkflowStep(
                id=s.feature_id, operation=s.operation, params=doc["steps"][i]["params"]
            )
            for i, s in enumerate(plan.steps)
        ],
        expectations=[
            WorkflowExpectation(
                id=e.id,
                type=e.type,
                expected=doc["expectations"][i]["expected"],
                unit=e.unit,
                tolerance=e.tolerance,
                feature_id=e.feature_id,
                index=e.index,
            )
            for i, e in enumerate(plan.expectations)
        ],
        limitations=[
            *plan.limitations,
            "Values that were not turned into parameters keep the numbers of the original run.",
        ],
    )
    defn.source.request_id = plan.request_id
    check_definition(defn)
    try:
        names = {p.id for p in parameters}
        values = {k: float(v) for k, v in original_values.items() if k in names}
        for i, step in enumerate(defn.steps):
            if (
                resolve(step.params, values, f"/steps/{i}/params")
                != plan.steps[i].params
            ):
                raise ValueError(f"step {i}")
        for i, exp in enumerate(defn.expectations):
            if resolve(exp.expected, values) != plan.expectations[i].expected:
                raise ValueError(f"expectation {i}")
    except (KeyError, ValueError) as exc:
        raise CADError(
            ErrorCode.PLAN_INVALID,
            "The workflow would not reproduce the original plan, so it was not saved.",
            details={"mismatch": str(exc)[:80]},
        ) from exc
    return defn
