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

from cad_engine.schemas.threads import COARSE_THREADS, DRILL_NOTE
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
    # F39: what was said in words ("in the center"). Left out when empty, so the hash of an older plan stays the same.
    text: str | None = Field(default=None, exclude_if=lambda v: v is None)


class PlanHole(BaseModel):
    """One hole as an inspection reports it (F39): the point of its axis at the lower end, and its depth. mm."""

    model_config = ConfigDict(extra="forbid")

    at: tuple[float, float, float]
    depth: float


class PlanExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    expected: float | None
    unit: str | None
    tolerance: float | None
    feature_id: str | None = None
    index: int | None = None
    # F39, type ``hole_group``: the holes of one diameter along one axis. Left out when empty, as ``PlanParameter.text``.
    axis: Literal["X", "Y", "Z"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    holes: list[PlanHole] = Field(default_factory=list, exclude_if=lambda v: not v)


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
    # F39: shown without a tick (D-103). Left out when empty, for the same reason as ``PlanParameter.text``.
    conventions: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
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


_AXIS_WORDS = {
    "sketch_x": "the sketch's x axis",
    "sketch_y": "the sketch's y axis",
    "construction_line": "its construction line",
}


def _face(rule: dict[str, Any]) -> str:
    at = rule["at"]
    if at == "max":
        return f"the outermost {rule['normal']} face"
    if at == "min":
        return f"the innermost {rule['normal']} face"
    return f"the {rule['normal']} face at {_q(at['offset'])} mm"


def _edges(selector: dict[str, Any]) -> str:
    if selector.get("kind") == "face":
        return f"all edges of {_face(selector['on'])}"
    if selector.get("kind") == "loop":
        if selector["loop"] == "outer":
            return f"the outline of {_face(selector['on'])}"
        many = "s" if (selector.get("expected_count") or 1) > 1 else ""
        return f"the round opening{many} of diameter {_q(selector['diameter'])} mm in {_face(selector['on'])}"
    return "the selected edges"


def _where(params: dict[str, Any]) -> str:
    if params.get("on"):
        return _face(params["on"])
    offset = params.get("plane_offset")
    shift = f" shifted by {_q(offset)} mm" if offset and float(_q(offset)) else ""
    return f"the {params.get('plane', 'XY')} plane{shift}"


def _points(params: dict[str, Any]) -> str:
    return ", ".join(f"({_q(p['x'])}, {_q(p['y'])})" for p in params["positions"])


def _describe_repeat(operation: str, params: dict[str, Any]) -> str:
    names = ", ".join(f"'{n}'" for n in params["features"])
    if operation == "add_mirror":
        return f"Mirror {names} at the {params['plane']} plane."
    if operation == "add_linear_pattern":
        ways = " and ".join(
            f"{_n(d['count'])} times along {'-' if d.get('reversed') else ''}{d['axis']}, {_q(d['spacing'])} mm apart"
            for d in params["directions"]
        )
        return f"Repeat {names} {ways} (the counts include the original)."
    about = (
        f"the {params['axis']} axis"
        if params.get("axis")
        else f"the axis of '{params['axis_of']}'"
    )
    back = ", in the reverse direction" if params.get("reversed") else ""
    return (
        f"Repeat {names} {_n(params['count'])} times over {_q(params['angle'])}° about {about}{back} "
        "(the count includes the original)."
    )


def _describe_shaped_hole(params: dict[str, Any]) -> str:
    n, thread = len(params["positions"]), params.get("thread")
    through = params.get("through_all")
    deep = "through all" if through else f"{_q(params['depth'])} mm deep"
    many = "s" if n > 1 else ""
    if thread:
        size = thread["size"]
        text = f"Drill {n} tapping-drill hole{many} for {size}, bore {_n(COARSE_THREADS[size][1])} mm, {deep}"
        if thread.get("depth"):
            text += f", thread {_q(thread['depth'])} mm deep"
    else:
        text = f"Drill {n} hole{many} of diameter {_q(params['diameter'])} mm, {deep}"
    if params.get("counterbore"):
        c = params["counterbore"]
        text += f", with a counterbore of diameter {_q(c['diameter'])} mm, {_q(c['depth'])} mm deep"
    if params.get("countersink"):
        c = params["countersink"]
        text += f", with a countersink of diameter {_q(c['diameter'])} mm and {_q(c['angle'])}°"
    note = f" The thread is a note, not modeled. {DRILL_NOTE}" if thread else ""
    return f"{text}, at {_points(params)} mm.{note}"


def describe(operation: str, params: dict[str, Any]) -> str:
    """One human-readable sentence for a planned operation. Never invents numbers."""
    if operation == "create_box":
        return f"Create a box {_q(params['length'])} × {_q(params['width'])} × {_q(params['height'])} mm."
    if operation == "create_cylinder":
        return f"Create a cylinder of diameter {_n(2 * float(params['radius']['value']))} mm and height {_q(params['height'])} mm."
    if operation == "create_sketch":
        geometry = params["geometry"][0]
        if (
            params.get("on")
            or len(params["geometry"]) > 1
            or geometry["type"] not in ("rectangle", "circle")
        ):
            shapes = ", ".join(
                ("construction " if g.get("construction") else "")
                + g["type"].replace("_", " ")
                for g in params["geometry"][:8]
            )
            more = len(params["geometry"]) - 8
            return (
                f"Sketch on {_where(params)}: {shapes}{f' and {more} more' if more > 0 else ''}, "
                f"with {len(params.get('constraints', []))} constraints."
            )
        if geometry["type"] == "rectangle":
            return (
                f"Sketch a {_q(geometry['width'])} × {_q(geometry['height'])} mm rectangle on the {params.get('plane', 'XY')} plane, "
                f"lower-left corner at ({_q(geometry['origin']['x'])}, {_q(geometry['origin']['y'])}) mm, fixed and fully dimensioned."
            )
        return f"Sketch a circle of radius {_q(geometry['radius'])} mm."
    if operation == "create_datum_plane":
        base = (
            _face(params["on"]) if params.get("on") else f"the {params['plane']} plane"
        )
        tilt = params.get("tilt")
        turn = (
            f", turned by {_q(tilt['angle'])}° about its {tilt['axis']} axis"
            if tilt
            else ""
        )
        return f"Place a datum plane {_q(params['offset'])} mm from {base}{turn}."
    if operation in ("add_revolve", "add_groove"):
        verb = "Revolve" if operation == "add_revolve" else "Cut a groove from"
        back = ", in the reverse direction" if params.get("reversed") else ""
        return f"{verb} sketch '{params['sketch_id']}' by {_q(params['angle'])}° about {_AXIS_WORDS[params['axis']]}{back}."
    if operation in ("add_pad", "add_pocket") and params.get("up_to"):
        verb = "Pad" if operation == "add_pad" else "Cut a pocket from"
        return f"{verb} sketch '{params['sketch_id']}' up to {_face(params['up_to'])}."
    if operation == "add_pad":
        return f"Pad sketch '{params['sketch_id']}' by {_q(params['length'])} mm."
    if operation == "add_pocket":
        return f"Cut a pocket from sketch '{params['sketch_id']}'."
    if operation in ("add_linear_pattern", "add_polar_pattern", "add_mirror"):
        return _describe_repeat(operation, params)
    if operation == "add_shell":
        wall = _q(params["thickness"])
        effect = (
            "inward, so the outer size stays"
            if params["direction"] == "inward"
            else f"outward, so the part grows by {wall} mm on every closed side"
        )
        faces = " and ".join(_face(rule) for rule in params["open_faces"])
        return f"Hollow the part out to a wall of {wall} mm, open at {faces}; the wall goes {effect}."
    if operation == "add_boss":
        n = len(params["positions"])
        return (
            f"Add {n} round boss{'es' if n > 1 else ''} of diameter {_q(params['diameter'])} mm and height "
            f"{_q(params['height'])} mm on {_face(params['on'])}, at {_points(params)} mm."
        )
    if operation == "add_hole" and any(
        params.get(k) for k in ("counterbore", "countersink", "thread")
    ):
        return _describe_shaped_hole(params)
    if operation == "add_hole":
        pts = ", ".join(f"({_q(p['x'])}, {_q(p['y'])})" for p in params["positions"])
        depth = (
            "through all"
            if params.get("through_all")
            else f"{_q(params['depth'])} mm deep"
        )
        return f"Drill {len(params['positions'])} holes of diameter {_q(params['diameter'])} mm, {depth}, at {pts} mm from the plate's lower-left corner."
    if operation in ("create_fillet", "create_chamfer"):
        return f"Apply a {operation.removeprefix('create_')} to {_edges(params.get('selector') or {})}."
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
