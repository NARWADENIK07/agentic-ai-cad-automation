"""The three reference parts of F38 as workflows (D-096): which numbers become parameters, and where each one goes.

Every place is named here; nothing is guessed. Lengths in mm. Values that are no parameter keep the number of the fixture.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

from agent_core.planning.plan import ExecutionPlan, PlanExpectation, build_plan
from automation_engine.workflows import (
    Replacement,
    WorkflowDefinition,
    WorkflowParameter,
    workflow_from_plan,
)
from cad_ir import loads
from cad_ir.translators.to_operations import translate_to_operations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"


class Reference(NamedTuple):
    fixture: str
    original: dict[str, float]
    places: dict[str, dict[str, Any]]
    size: tuple[float, float, float]  # outer size at the original values


def p(name: str, scale: float = 1.0) -> dict[str, Any]:
    return {"param": name, "scale": scale}


def total(*names: str, offset: float = 0.0) -> dict[str, Any]:
    return {"terms": [p(n) for n in names], "offset": offset}


def step(index: int, place: str) -> str:
    return f"/steps/{index}/params/{place}/value"


def size(axis: int) -> str:
    return f"/expectations/{axis}/expected"


SKETCH = "geometry/0/"
FLANGE = Reference(
    "flange.json",
    {"thickness": 16, "hub_diameter": 50, "hub_height": 20, "bore": 30, "bolts": 6},
    {
        step(1, "length"): p("thickness"),
        step(2, "diameter"): p("hub_diameter"),
        step(2, "height"): p("hub_height"),
        step(3, "diameter"): p("bore"),
        "/steps/5/params/count": p("bolts"),
        size(2): total("thickness", "hub_height"),
    },
    (120, 120, 36),
)
SHAFT = Reference(
    "shaft_with_keyway.json",
    {
        "small_radius": 10,
        "small_length": 30,
        "large_radius": 15,
        "large_length": 40,
        "key_start": 40,
        "key_depth": 4,
    },
    {
        step(0, SKETCH + "segments/0/end/x"): p("small_radius"),
        step(0, SKETCH + "segments/1/end/x"): p("small_radius"),
        step(0, SKETCH + "segments/1/end/y"): p("small_length"),
        step(0, SKETCH + "segments/2/end/x"): p("large_radius"),
        step(0, SKETCH + "segments/2/end/y"): p("small_length"),
        step(0, SKETCH + "segments/3/end/x"): p("large_radius"),
        step(0, SKETCH + "segments/3/end/y"): total("small_length", "large_length"),
        step(0, SKETCH + "segments/4/end/y"): total("small_length", "large_length"),
        step(0, "constraints/7/value"): p("small_radius"),
        step(0, "constraints/8/value"): p("small_length"),
        step(0, "constraints/9/value"): p("large_length"),
        step(0, "constraints/10/value"): p("large_radius"),
        step(2, "offset"): p("large_radius"),
        step(3, SKETCH + "start/y"): p("key_start"),
        step(3, SKETCH + "end/y"): total("key_start", offset=20),
        step(3, "constraints/2/value"): p("key_start"),
        step(4, "length"): p("key_depth"),
        size(0): p("large_radius", 2),
        size(1): p("large_radius", 2),
        size(2): total("small_length", "large_length"),
    },
    (30, 30, 70),
)
ENCLOSURE = Reference(
    "enclosure.json",
    {
        "length": 100,
        "width": 70,
        "height": 40,
        "corner_radius": 6,
        "wall": 2.5,
        "boss_height": 25,
    },
    {
        step(0, SKETCH + "width"): p("length"),
        step(0, SKETCH + "height"): p("width"),
        step(0, "constraints/1/value"): p("length"),
        step(0, "constraints/2/value"): p("width"),
        step(1, "length"): p("height"),
        step(2, "radius"): p("corner_radius"),
        step(3, "thickness"): p("wall"),
        step(5, "height"): p("boss_height"),
        # the bosses and their holes stay 12 mm from the sides
        **{
            step(i, f"positions/{k}/x"): total("length", offset=-12)
            for i in (5, 6)
            for k in (1, 3)
        },
        **{
            step(i, f"positions/{k}/y"): total("width", offset=-12)
            for i in (5, 6)
            for k in (2, 3)
        },
        size(0): p("length"),
        size(1): p("width"),
        size(2): p("height"),
    },
    (100, 70, 40),
)
PARTS = {"flange": FLANGE, "shaft": SHAFT, "enclosure": ENCLOSURE}


def reference_plan(ref: Reference) -> ExecutionPlan:
    ir = loads((FIXTURES / ref.fixture).read_text(encoding="utf-8"))
    plan = build_plan(
        ir,
        translate_to_operations(ir),
        request_id="req_" + "a" * 32,
        intent="workflow",
        document_name="reference",
    )
    outer = [
        PlanExpectation(id=f"size_{a}", type=f"bbox_{a}", expected=v, unit="mm", tolerance=0.01)
        for a, v in zip("xyz", ref.size, strict=True)
    ]  # fmt: skip
    rest = [e for e in plan.expectations if not e.type.startswith("bbox_")]
    return plan.model_copy(update={"expectations": outer + rest})


def reference_workflow(name: str) -> WorkflowDefinition:
    ref = PARTS[name]
    parameters = [
        WorkflowParameter(id=k, label=k, kind="count", min=1, max=60)
        if k == "bolts"
        else WorkflowParameter(
            id=k, label=k, kind="length", unit="mm", min=0.1, max=1000
        )  # fmt: skip
        for k in ref.original
    ]
    return workflow_from_plan(
        reference_plan(ref),
        name=name,
        description="Dimensions chosen for the test, not a standard part.",
        parameters=parameters,
        replacements=[Replacement(pointer=k, ref=v) for k, v in ref.places.items()],
        original_values=ref.original,
    )
