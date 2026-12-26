"""The execution plan: what will run, in plain words, with its numbers (F10).

A plan is built from a validated CAD-IR and its translation. It carries the
pre-assigned ``operation_id`` of every step (so a repeated run is idempotent), the
parameters with their sources, assumptions, expected outputs and limitations. Its
SHA-256 (``plan_hash``) is what a human approves; the executor refuses any plan
whose hash differs from the approved one. Lengths are mm.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from cad_ir import CADIR
from cad_ir.translators.to_operations import TranslationReport
from common.ids import IdPrefix, new_id

Risk = Literal["read", "low", "modify", "high"]


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int
    feature_id: str
    operation: str
    operation_id: str
    description: str
    translation: str  # native | translated | limited
    params: dict[str, Any]


class PlanParameter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    value: float | None
    unit: str
    source: str  # user | extracted | derived | default
    confirmed: bool


class PlanExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    expected: float | None
    unit: str | None
    tolerance: float | None
    feature_id: str | None = None
    index: int | None = None


class ExecutionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    request_id: str
    intent: str
    document_name: str
    risk: Risk
    summary: str
    parameters: list[PlanParameter]
    steps: list[PlanStep]
    expectations: list[PlanExpectation]
    expected_outputs: list[str]
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


def plan_hash(plan: ExecutionPlan | dict[str, Any]) -> str:
    """SHA-256 over the canonical JSON of the plan."""
    data = plan.model_dump(mode="json") if isinstance(plan, ExecutionPlan) else plan
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _n(value: Any) -> str:
    return f"{float(value):g}"


def _q(q: Any) -> str:
    return _n(q["value"]) if isinstance(q, dict) else _n(q)


def describe(operation: str, params: dict[str, Any]) -> str:
    """One human-readable sentence for a planned operation. Never invents numbers."""
    if operation == "create_box":
        return f"Create a box {_q(params['length'])} × {_q(params['width'])} × {_q(params['height'])} mm."
    if operation == "create_cylinder":
        return f"Create a cylinder of diameter {_n(2 * float(params['radius']['value']))} mm and height {_q(params['height'])} mm."
    if operation == "create_sketch":
        geometry = params["geometry"][0]
        if geometry["type"] == "rectangle":
            return (
                f"Sketch a {_q(geometry['width'])} × {_q(geometry['height'])} mm rectangle on the {params.get('plane', 'XY')} plane, "
                f"lower-left corner at ({_q(geometry['origin']['x'])}, {_q(geometry['origin']['y'])}) mm, fixed and fully dimensioned."
            )
        return f"Sketch a circle of radius {_q(geometry['radius'])} mm."
    if operation == "add_pad":
        return f"Pad sketch '{params['sketch_id']}' by {_q(params['length'])} mm."
    if operation == "add_pocket":
        return f"Cut a pocket from sketch '{params['sketch_id']}'."
    if operation == "add_hole":
        pts = ", ".join(f"({_q(p['x'])}, {_q(p['y'])})" for p in params["positions"])
        depth = (
            "through all"
            if params.get("through_all")
            else f"{_q(params['depth'])} mm deep"
        )
        return f"Drill {len(params['positions'])} holes of diameter {_q(params['diameter'])} mm, {depth}, at {pts} mm from the plate's lower-left corner."
    if operation in ("create_fillet", "create_chamfer"):
        return f"Apply a {operation.removeprefix('create_')} to the selected edges."
    return f"Run {operation}."


def _expected_outputs(ir: CADIR, step_count: int) -> list[str]:
    outputs = [
        f"A native CAD document with {step_count} modeling steps, saved as a new revision after validation."
    ]
    sizes = {
        e.type: e.expected
        for e in ir.validation_expectations
        if e.type.startswith("bbox_")
    }
    if len(sizes) == 3:
        outputs.append(
            f"Bounding box {_n(sizes['bbox_x'])} × {_n(sizes['bbox_y'])} × {_n(sizes['bbox_z'])} mm."
        )
    counts = {e.type: e.expected for e in ir.validation_expectations}
    if "hole_count" in counts:
        outputs.append(
            f"{int(counts['hole_count'])} holes of diameter {_n(counts['hole_diameter'])} mm at the listed centers."
        )
    outputs.append(
        "A single valid solid, measured by an independent inspection of the saved document."
    )
    return outputs


def build_plan(
    ir: CADIR,
    report: TranslationReport,
    *,
    request_id: str,
    intent: str,
    document_name: str,
    risk: Risk = "low",
    notes: Sequence[str] = (),
) -> ExecutionPlan:
    """Plan from a translated IR. Raises nothing; ``report`` must come from ``translate_to_operations``.

    ``notes`` are lines for ``limitations`` that the IR does not know, such as a name that was not used (D-081).
    """
    steps = [
        PlanStep(
            step=op.step,
            feature_id=op.feature_id,
            operation=op.operation,
            operation_id=new_id(IdPrefix.OPERATION),
            description=describe(op.operation, op.params),
            translation=next(
                (f.status for f in report.features if f.feature_id == op.feature_id),
                "translated",
            ),
            params=op.params,
        )
        for op in report.operations
    ]
    parameters = [
        PlanParameter(
            id=p.id,
            name=p.name,
            value=p.value,
            unit=p.unit,
            source=p.source,
            confirmed=p.confirmed,
        )
        for p in ir.parameters
    ]
    assumptions = [
        f"{p.name} ({p.id}) is {'an assumed default' if p.source == 'default' else 'not confirmed'}."
        for p in ir.parameters
        if p.source == "default" or not p.confirmed
    ]
    limitations = [*notes] + [
        f"{f.feature_id}: {note}" for f in report.features for note in f.notes
    ]
    derived = [p.name for p in ir.parameters if p.source == "derived"]
    if derived:
        limitations.append(
            "Derived by arithmetic from your values: " + ", ".join(derived) + "."
        )
    return ExecutionPlan(
        plan_id=new_id(IdPrefix.PLAN),
        request_id=request_id,
        intent=intent,
        document_name=document_name,
        risk=risk,
        summary=f"Create new part '{document_name}' in {len(steps)} steps.",
        parameters=parameters,
        steps=steps,
        expectations=[
            PlanExpectation(
                id=e.id,
                type=e.type,
                expected=e.expected,
                unit=e.unit,
                tolerance=e.tolerance,
                feature_id=e.feature_id,
                index=getattr(e, "x_index", None),
            )
            for e in ir.validation_expectations
        ],
        expected_outputs=_expected_outputs(ir, len(steps)),
        assumptions=assumptions,
        limitations=limitations,
    )
