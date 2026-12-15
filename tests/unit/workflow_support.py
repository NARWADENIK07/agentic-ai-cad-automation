"""Shared builders for workflow tests (F27): the flagship plate plan and a workflow made from it."""

from __future__ import annotations

import json
from pathlib import Path

from agent_core.planning.plan import ExecutionPlan, PlanExpectation, build_plan
from automation_engine.workflows import (
    Replacement,
    WorkflowDefinition,
    WorkflowParameter,
    workflow_from_plan,
)
from cad_ir import parse_cad_ir
from cad_ir.translators.to_operations import translate_to_operations

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir" / "mounting_plate.json"
)
ORIGINAL = {
    "plate_length": 120.0,
    "plate_width": 80.0,
    "plate_thickness": 10.0,
    "hole_diameter": 8.0,
    "edge_offset": 10.0,
}


def plate_plan() -> ExecutionPlan:
    ir = parse_cad_ir(json.loads(FIXTURE.read_text()))
    plan = build_plan(
        ir,
        translate_to_operations(ir),
        request_id="req_" + "a" * 32,
        intent="create_mounting_plate",
        document_name="plate",
    )
    exp = [
        PlanExpectation(
            id="size_x", type="bbox_x", expected=120.0, unit="mm", tolerance=0.01
        ),
        PlanExpectation(
            id="size_y", type="bbox_y", expected=80.0, unit="mm", tolerance=0.01
        ),
        PlanExpectation(
            id="size_z", type="bbox_z", expected=10.0, unit="mm", tolerance=0.01
        ),
        PlanExpectation(
            id="holes", type="hole_count", expected=4, unit=None, tolerance=0
        ),
    ]
    return plan.model_copy(update={"expectations": exp})


def length(
    pid: str, label: str, lo: float, hi: float, default: float | None = None
) -> WorkflowParameter:
    return WorkflowParameter(
        id=pid, label=label, kind="length", unit="mm", default=default, min=lo, max=hi
    )


def P(name: str, scale: float = 1.0) -> dict:  # noqa: N802 - short builder
    return {"param": name, "scale": scale} if scale != 1.0 else {"param": name}


def minus(a: str, b: str) -> dict:
    return {"terms": [{"param": a}, {"param": b, "scale": -1}]}


def plate_parameters(default: bool = False) -> list[WorkflowParameter]:
    d = ORIGINAL if default else {}
    return [
        length("plate_length", "Plate length", 20, 1000, d.get("plate_length")),
        length("plate_width", "Plate width", 20, 1000, d.get("plate_width")),
        length("plate_thickness", "Plate thickness", 1, 100, d.get("plate_thickness")),
        length("hole_diameter", "Hole diameter", 1, 50, d.get("hole_diameter")),
        length("edge_offset", "Hole edge offset", 2, 100, d.get("edge_offset")),
    ]


def plate_replacements() -> list[Replacement]:
    R = Replacement  # noqa: N806
    hp = "/steps/2/params/positions"
    out = [
        R(pointer="/steps/0/params/geometry/0/width/value", ref=P("plate_length")),
        R(pointer="/steps/0/params/geometry/0/height/value", ref=P("plate_width")),
        R(pointer="/steps/0/params/constraints/1/value/value", ref=P("plate_length")),
        R(pointer="/steps/0/params/constraints/2/value/value", ref=P("plate_width")),
        R(pointer="/steps/1/params/length/value", ref=P("plate_thickness")),
        R(pointer="/steps/2/params/diameter/value", ref=P("hole_diameter")),
        R(pointer=f"{hp}/0/x/value", ref=P("edge_offset")),
        R(pointer=f"{hp}/0/y/value", ref=P("edge_offset")),
        R(pointer=f"{hp}/1/x/value", ref=minus("plate_length", "edge_offset")),
        R(pointer=f"{hp}/1/y/value", ref=P("edge_offset")),
        R(pointer=f"{hp}/2/x/value", ref=P("edge_offset")),
        R(pointer=f"{hp}/2/y/value", ref=minus("plate_width", "edge_offset")),
        R(pointer=f"{hp}/3/x/value", ref=minus("plate_length", "edge_offset")),
        R(pointer=f"{hp}/3/y/value", ref=minus("plate_width", "edge_offset")),
        R(pointer="/expectations/0/expected", ref=P("plate_length")),
        R(pointer="/expectations/1/expected", ref=P("plate_width")),
        R(pointer="/expectations/2/expected", ref=P("plate_thickness")),
    ]
    return out


def plate_workflow(default: bool = False) -> WorkflowDefinition:
    return workflow_from_plan(
        plate_plan(),
        name="Mounting plate",
        description="Rectangular plate, four corner holes.",
        parameters=plate_parameters(default),
        replacements=plate_replacements(),
        original_values=ORIGINAL,
    )
