"""Edges by one face and by a loop: request, stored rule, plan text and messages (F38, D-094). No FreeCAD."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from agent_core.planning.plan import describe
from cad_engine.runtime import freecad_runtime as rt
from cad_engine.schemas.features import normalize_params
from cad_ir import parse_cad_ir
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import CADError, ErrorCode
from tests.unit.test_cad_ir_03 import feature, flange

TOP = {"normal": "+Z", "at": "max"}
NAME = "n" * 64
WAY_OUT = "Nothing was saved. Go back to the revision before the rounding, change the size there, and round again."  # fmt: skip


def mm(value):
    return {"value": value, "unit": "mm"}


def chamfer(selector):
    return {"feature_id": "c", "selector": selector, "size": mm(1)}


GOOD = [
    ({"kind": "face", "on": TOP}, "all edges of the outermost +Z face"),
    ({"kind": "face", "on": {"normal": "-X", "at": {"offset": mm(5)}}}, "all edges of the -X face at 5 mm"),
    ({"kind": "loop", "on": TOP, "loop": "outer"}, "the outline of the outermost +Z face"),
    ({"kind": "loop", "on": TOP, "loop": "inner", "diameter": mm(8)}, "the round opening of diameter 8 mm in the outermost +Z face"),
    ({"kind": "loop", "on": TOP, "loop": "inner", "diameter": mm(8), "expected_count": 4},
     "the round openings of diameter 8 mm in the outermost +Z face"),
]  # fmt: skip


@pytest.mark.parametrize("selector, words", GOOD)
def test_a_rule_is_read_said_and_stored(selector, words) -> None:
    params = normalize_params("create_chamfer", chamfer(selector))
    assert describe("create_chamfer", params) == f"Apply a chamfer to {words}."
    stored = SimpleNamespace(
        Name="c", TypeId="PartDesign::Chamfer", PropertiesList=["CADStudioRule"]
    )
    rt._store_edge_rule(stored, params["selector"], 4)
    rule = rt._rule_of(stored)
    assert rule["count"] == 4 and rule["edges"]["kind"] == selector["kind"]
    assert "expected_count" not in rule["edges"]
    assert rule["edges"].get("diameter") == (8.0 if "diameter" in selector else None)


def test_an_inner_loop_without_a_diameter_is_asked_for() -> None:
    selector = {"kind": "loop", "on": TOP, "loop": "inner"}
    with pytest.raises(ValidationError) as info:
        normalize_params("create_chamfer", chamfer(selector))
    assert [e["type"] for e in info.value.errors()] == ["missing"]


@pytest.mark.parametrize(
    "selector",
    [
        {"kind": "face"},
        {"kind": "face", "on": {"normal": "+Z"}},
        {"kind": "face", "on": TOP, "name": "Face6"},
        {"kind": "face", "on": TOP, "loop": "outer"},
        {"kind": "loop", "on": TOP},
        {"kind": "loop", "on": TOP, "loop": "both"},
        {"kind": "loop", "on": TOP, "loop": "outer", "diameter": mm(8)},
        {"kind": "loop", "on": TOP, "loop": "inner", "diameter": mm(0)},
        {"kind": "loop", "on": TOP, "loop": "inner", "diameter": 8},
    ],
)
def test_a_wrong_rule_is_refused(selector) -> None:
    with pytest.raises((ValidationError, CADError)):  # CADError: no unit
        normalize_params("create_chamfer", chamfer(selector))


@pytest.mark.parametrize(
    "edges",
    [
        {"kind": "face", "on": {"normal": "+Z", "at": "Face6"}},
        {"kind": "face", "on": TOP, "run": "x"},
        {"kind": "loop", "on": TOP, "loop": "outer", "diameter": 8},
        {"kind": "loop", "on": TOP, "loop": "inner"},
        {"kind": "loop", "on": TOP, "loop": "inner", "diameter": -8},
        {"kind": "loop", "on": TOP, "loop": "inner", "diameter": True},
        {"kind": "loop", "on": TOP, "loop": ["outer"]},
        {"kind": "loop", "on": "max", "loop": "outer"},
    ],
)
def test_a_strange_stored_rule_is_refused(edges) -> None:
    text = json.dumps({"edges": edges, "count": 4})
    stored = SimpleNamespace(Name="c", TypeId="PartDesign::Fillet", CADStudioRule=text)
    with pytest.raises(rt._Failure) as info:
        rt._rule_of(stored)
    assert info.value.details["reason"] == "rule_unreadable"


@pytest.mark.parametrize("reason", ["face_not_found", "face_not_unique"])
def test_the_message_after_a_change_is_complete_with_the_longest_name(
    monkeypatch, reason
) -> None:
    """The text about the face plus the way out, with 64 characters, a far face and many matches."""
    faces = [] if reason == "face_not_found" else [(-99999.5, None)] * 100000
    monkeypatch.setattr(rt.sys.modules[rt._one_face.__module__], "_planar_faces", lambda *_: faces)  # fmt: skip
    on = {"normal": "-Z", "at": {"offset": 99999.5}}
    rule = {"edges": {"kind": "face", "on": on}, "count": 4}
    vector = lambda *xyz: SimpleNamespace(__mul__=None, xyz=xyz)  # noqa: E731
    monkeypatch.setattr(rt.sys.modules[rt._one_face.__module__], "_axis_vector", lambda *_: 1.0)  # fmt: skip
    app = SimpleNamespace(Vector=vector)
    monkeypatch.setitem(rt.sys.modules, "FreeCAD", app)
    monkeypatch.setitem(rt.sys.modules, "Part", SimpleNamespace())
    shape = SimpleNamespace(Edges=[])
    fillet = SimpleNamespace(Name=NAME, Base=(None, ["?Edge1"]))
    with pytest.raises(rt._Failure) as info:
        rt._choose_edges_again(None, SimpleNamespace(Shape=shape), fillet, rule, 0.01)
    message = info.value.message
    assert info.value.details["reason"] == reason
    assert message.startswith(f"The face rule of '{NAME}'")
    assert message.endswith(". " + WAY_OUT) and len(message) <= 300


def test_an_unknown_diameter_in_cad_ir_blocks_and_asks() -> None:
    data = flange()
    data["features"].append({
        "id": "bevel", "type": "chamfer", "inputs": [], "depends_on": ["bolt_circle"], "coordinate_system": "cs_flange",
        "parameters": {"size": mm(1), "selector": {"kind": "loop", "on": TOP, "loop": "inner", "diameter": None}},
    })  # fmt: skip
    with pytest.raises(CADError) as info:
        translate_to_operations(parse_cad_ir(data))
    assert info.value.code is ErrorCode.CLARIFICATION_REQUIRED
    assert "bevel" in info.value.details["missing"]
    feature(data, "bevel")["parameters"]["selector"]["diameter"] = mm(8)
    last = translate_to_operations(parse_cad_ir(data)).operations[-1]
    assert last.operation == "create_chamfer"
    assert last.params["selector"]["loop"] == "inner"
