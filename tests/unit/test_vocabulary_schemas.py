"""F38 schemas (D-091): strict, no invented value, faces only by rule. No FreeCAD."""

from __future__ import annotations

import json
import math

import pytest
from pydantic import ValidationError

from agent_core.planning.plan import describe
from cad_engine.executor.primitives import validate_params
from cad_engine.schemas.features import normalize_params
from cad_engine.runtime import freecad_runtime as rt
from common.errors import CADError, ErrorCode

TOP = {"normal": "+Z", "at": "max"}


def mm(v):
    return {"value": v, "unit": "mm"}


def deg(v):
    return {"value": v, "unit": "deg"}


def pt(x, y):
    return {"x": mm(x), "y": mm(y)}


def line(x, y):
    return {"type": "line", "end": pt(x, y)}


SLOT = {"type": "slot", "start": pt(0, 0), "end": pt(20, 0), "width": mm(8)}
ROUND = {"type": "rounded_rectangle", "origin": pt(0, 0), "width": mm(40), "height": mm(30), "corner_radius": mm(5)}  # fmt: skip
TRIANGLE = {"type": "polyline", "start": pt(0, 0), "segments": [line(10, 0), line(0, 8), line(0, 0)]}  # fmt: skip


def sketch(*geometry, **over):
    return {"sketch_id": "s", "geometry": list(geometry or [SLOT]), **over}


def refused(operation, params):
    with pytest.raises((ValidationError, CADError)) as info:
        normalize_params(operation, params)
    return info.value


def test_a_plain_call_sends_what_it_sent_before() -> None:
    circle = {"type": "circle", "center": pt(0, 0), "radius": mm(5)}
    assert normalize_params("create_sketch", sketch(circle)) == {
        "sketch_id": "s",
        "plane": "XY",
        "plane_offset": 0.0,
        "geometry": [{"type": "circle", "center": {"x": 0.0, "y": 0.0}, "radius": 5.0}],
        "constraints": [],
    }
    assert normalize_params(
        "add_pad", {"feature_id": "p", "sketch_id": "s", "length": mm(3)}
    ) == {
        "feature_id": "p",
        "sketch_id": "s",
        "length": 3.0,
        "through_all": False,
        "reversed": False,
        "midplane": False,
    }


@pytest.mark.parametrize(
    "geometry",
    [
        {**TRIANGLE, "segments": [line(10, 0), line(0, 8)]},  # open
        {**TRIANGLE, "segments": [line(10, 0), line(0, 0)]},  # no area
        {**TRIANGLE, "segments": [line(10, 0), line(10, 0), line(0, 0)]},
        {**TRIANGLE, "segments": [{"type": "arc", "via": pt(5, 0), "end": pt(10, 0)}, line(0, 8), line(0, 0)]},
        {**SLOT, "end": pt(0, 0)},
        {**ROUND, "corner_radius": mm(15)},
        {**SLOT, "width": 8},
        {k: v for k, v in SLOT.items() if k != "width"},
        {**SLOT, "depth": mm(1)},
    ],
)  # fmt: skip
def test_bad_outlines_are_refused(geometry) -> None:
    refused("create_sketch", sketch(geometry))


def ref(part, geometry=0, **over):
    return {"geometry": geometry, "part": part, **over}


@pytest.mark.parametrize(
    "constraint",
    [
        {"type": "tangent", "a": ref("edge", segment=0), "b": ref("edge", segment=1)},
        {"type": "tangent", "a": ref("start", segment=0), "b": ref("edge", segment=1)},
        {"type": "parallel", "a": ref("start", segment=0), "b": ref("edge", segment=1)},
        {"type": "horizontal", "a": ref("edge")},  # which segment?
        {"type": "horizontal", "a": ref("edge", segment=3)},
        {"type": "vertical", "a": ref("side", 1, segment=0)},
        {"type": "vertical", "a": ref("corner", 1)},
        {"type": "angle", "value": deg(30), "a": ref("edge", segment=0)},
        {"type": "angle", "name": "q", "value": 30, "a": ref("edge", segment=0)},
        {"type": "angle", "name": "q", "value": deg(0), "a": ref("edge", segment=0)},
        {"type": "angle", "name": "q", "value": mm(3), "a": ref("edge", segment=0)},
        {
            "type": "point_on_object",
            "a": ref("edge", segment=0),
            "b": ref("edge", segment=1),
        },
    ],
)
def test_constraints_that_make_no_sense_are_refused(constraint) -> None:
    refused("create_sketch", sketch(TRIANGLE, SLOT, constraints=[constraint]))


def test_the_new_constraints_are_accepted() -> None:
    e = [ref("edge", segment=i) for i in range(3)]
    done = normalize_params(
        "create_sketch",
        sketch(
            TRIANGLE,
            SLOT,
            constraints=[
                {"type": "perpendicular", "a": e[0], "b": e[2]},
                {"type": "parallel", "a": e[0], "b": ref("side", 1)},
                {
                    "type": "angle",
                    "name": "q",
                    "value": {"value": math.pi / 6, "unit": "rad"},
                    "a": e[1],
                },
                {"type": "tangent", "a": e[1], "b": ref("arc", 1)},
                {"type": "point_on_object", "a": ref("start", 1), "b": e[2]},
            ],
        ),
    )
    assert done["constraints"][2]["value"] == pytest.approx(30)


@pytest.mark.parametrize(
    "rule",
    [
        {"normal": "+Z"},
        {"at": "max"},
        {"normal": "Z", "at": "max"},
        {"normal": "+Z", "at": "Face6"},
        {"normal": "+Z", "at": {"offset": 3}},
        {"normal": "+Z", "at": "max", "face": "Face6"},
        "Face6",
    ],
)
def test_a_face_is_chosen_by_a_rule_only(rule) -> None:
    refused("create_sketch", sketch(on=rule))
    refused("create_datum_plane", {"feature_id": "p", "on": rule, "offset": mm(1)})
    refused("add_pocket", {"feature_id": "p", "sketch_id": "s", "up_to": rule})


def test_one_place_and_one_length() -> None:
    refused("create_sketch", sketch(on=TOP, plane="XZ"))
    refused("create_sketch", sketch(on=TOP, plane_offset=mm(2)))
    pad = {"feature_id": "p", "sketch_id": "s"}
    for extra in (
        {"up_to": TOP, "length": mm(3)},
        {"up_to": TOP, "through_all": True},
        {"up_to": TOP, "reversed": True},
        {"up_to": TOP, "midplane": True},
        {},
    ):
        refused("add_pocket", {**pad, **extra})
    assert normalize_params("add_pad", {**pad, "up_to": TOP})["up_to"] == TOP
    hole = {"feature_id": "h", "diameter": mm(4), "positions": [pt(0, 0)], "through_all": True}  # fmt: skip
    assert normalize_params("add_hole", {**hole, "placement": {"on": TOP}})
    for placement in (
        {},
        {"on": TOP, "face": "top"},
        {"on": TOP, "plane": "XY"},
        {"on": TOP, "plane_offset": mm(1)},
    ):
        refused("add_hole", {**hole, "placement": placement})


TURN = {"feature_id": "r", "sketch_id": "s", "axis": "sketch_y", "angle": deg(360)}


@pytest.mark.parametrize("operation", ["add_revolve", "add_groove"])
def test_a_turn_needs_its_axis_and_angle(operation) -> None:
    assert normalize_params(operation, TURN)["angle"] == 360
    for key in TURN:
        with pytest.raises(CADError) as info:
            validate_params(operation, {k: v for k, v in TURN.items() if k != key})
        assert info.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER
    for bad in (deg(0), deg(-90), deg(361), mm(90), 90):
        refused(operation, {**TURN, "angle": bad})
    refused(operation, {**TURN, "axis": "Edge1"})


def test_a_datum_plane_needs_its_base_and_offset() -> None:
    plane = {"feature_id": "d", "plane": "XZ", "offset": mm(-5)}
    assert normalize_params("create_datum_plane", plane)["offset"] == -5
    refused("create_datum_plane", {"feature_id": "d", "plane": "XZ"})
    refused("create_datum_plane", {"feature_id": "d", "offset": mm(1)})
    refused("create_datum_plane", {**plane, "on": TOP})
    refused("create_datum_plane", {**plane, "tilt": {"axis": "z", "angle": deg(3)}})
    refused("create_datum_plane", {**plane, "tilt": {"axis": "x"}})


def test_the_plan_says_what_is_built() -> None:
    def said(operation, params):
        return describe(operation, params)

    assert said("create_sketch", sketch(ROUND, on=TOP)) == (
        "Sketch on the outermost +Z face: rounded rectangle, with 0 constraints."
    )
    assert (
        said("add_revolve", TURN)
        == "Revolve sketch 's' by 360° about the sketch's y axis."
    )
    assert "Cut a groove from sketch 's'" in said("add_groove", TURN)
    up = {"feature_id": "p", "sketch_id": "s", "up_to": {"normal": "-Z", "at": {"offset": mm(4)}}}  # fmt: skip
    assert (
        said("add_pocket", up)
        == "Cut a pocket from sketch 's' up to the -Z face at 4 mm."
    )
    tilt = {"axis": "x", "angle": deg(30)}
    assert said(
        "create_datum_plane",
        {"feature_id": "d", "plane": "XZ", "offset": mm(5), "tilt": tilt},
    ) == ("Place a datum plane 5 mm from the XZ plane, turned by 30° about its x axis.")


class Stored:
    """Stands in for a FreeCAD object that carries a stored rule."""

    Name = "b"

    def __init__(self, text) -> None:
        self.CADStudioRule = text


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        "null",
        '{"on": {"normal": "+Z", "at": "Face6"}}',
        '{"on": {"normal": "+Z", "at": {"offset": true}}}',
        '{"on": {"normal": "+Z", "at": {"offset": 1e99}}}',
        '{"on": {"normal": ["+Z"], "at": "max"}}',
        '{"on": {"normal": "+Z", "at": ["max"]}}',
        '{"on": {"normal": "+Z", "at": "max"}, "run": "x"}',
        '{"up_to": {"normal": "+Z", "at": "max"}, "side": 2}',
        '{"up_to": {"normal": "+Z", "at": "max"}, "side": [1]}',
        '{"on": {"normal": "+Z", "at": "max"}, "x": "' + "y" * 600 + '"}',
    ],
)
def test_a_stored_rule_from_a_strange_document_is_refused(text) -> None:
    with pytest.raises(rt._Failure) as info:
        rt._rule_of(Stored(text))
    assert info.value.details == {"reason": "rule_unreadable", "feature_id": "b"}


UPRIGHT_RULE = {"edges": {"kind": "parallel_to_axis", "axis": "Z"}, "count": 4}


@pytest.mark.parametrize(
    "type_id, rule",
    [
        ("PartDesign::Fillet", {"edges": {"kind": "parallel_to_axis", "axis": "Z"}}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "count": 0}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "count": True}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "run": "x"}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "edges": ["Edge1"]}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "edges": {"kind": "parallel_to_axis", "axis": "Q"}}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "edges": {"kind": ["face_normal"], "normal": "+Z"}}),
        ("PartDesign::Fillet", {**UPRIGHT_RULE, "edges": {"kind": "bbox_corner", "x": "min", "y": "min"}}),
        ("PartDesign::Fillet", {"on": {"normal": "+Z", "at": "max"}}),
        ("PartDesign::Pad", UPRIGHT_RULE),
    ],
)  # fmt: skip
def test_a_strange_edge_rule_is_refused(type_id, rule) -> None:
    stored = Stored(json.dumps(rule))
    stored.TypeId = type_id
    with pytest.raises(rt._Failure) as info:
        rt._rule_of(stored)
    assert info.value.details == {"reason": "rule_unreadable", "feature_id": "b"}


@pytest.mark.parametrize("type_id", ["PartDesign::Fillet", "PartDesign::Chamfer"])
@pytest.mark.parametrize(
    "edges",
    [
        {"kind": "parallel_to_axis", "axis": "Z"},
        {"kind": "face_normal", "normal": "-X"},
        {"kind": "bbox_corner", "x": "min", "y": "max", "z": "min"},
    ],
)
def test_an_edge_rule_is_read(type_id, edges) -> None:
    stored = Stored(json.dumps({"edges": edges, "count": 3}))
    stored.TypeId = type_id
    assert rt._rule_of(stored) == {"edges": edges, "count": 3}


def test_a_stored_rule_is_read_and_none_is_none() -> None:
    assert rt._rule_of(Stored("")) is None
    assert rt._rule_of(Stored('{"on": {"at": "max", "normal": "+Z"}}')) == {"on": TOP}
