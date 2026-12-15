"""Unit tests for the F03 sketch, pad and pocket parameter schemas (no FreeCAD)."""

import pytest
from pydantic import ValidationError

from cad_engine.schemas.sketch import (
    AddPadParams,
    AddPocketParams,
    CreateSketchParams,
    normalize_modeling_params,
)
from common.errors import CADError, ErrorCode


def mm(v):
    return {"value": v, "unit": "mm"}


def rect(w=120, h=80):
    return {
        "type": "rectangle",
        "origin": {"x": mm(0), "y": mm(0)},
        "width": mm(w),
        "height": mm(h),
    }


def sketch(**over):
    base = {"sketch_id": "base_sketch", "geometry": [rect()]}
    base.update(over)
    return base


def test_rectangle_sketch_normalizes_to_mm():
    out = normalize_modeling_params(
        "create_sketch",
        sketch(
            geometry=[{**rect(), "width": {"value": 12, "unit": "cm"}}],
            plane_offset={"value": 1, "unit": "in"},
        ),
    )
    assert out["geometry"][0]["width"] == pytest.approx(120.0)
    assert out["plane_offset"] == pytest.approx(25.4)
    assert out["plane"] == "XY"


def test_bare_number_is_a_missing_unit():
    with pytest.raises(CADError) as err:
        CreateSketchParams.model_validate(sketch(geometry=[{**rect(), "width": 120}]))
    assert err.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER


def test_angle_unit_converts_and_wrong_kind_is_rejected():
    arc = {
        "type": "arc",
        "center": {"x": mm(0), "y": mm(0)},
        "radius": mm(5),
        "start_angle": {"value": 0, "unit": "deg"},
        "end_angle": {"value": 3.141592653589793, "unit": "rad"},
    }
    out = normalize_modeling_params("create_sketch", sketch(geometry=[arc]))
    assert out["geometry"][0]["end_angle"] == pytest.approx(180.0)
    with pytest.raises(CADError):
        CreateSketchParams.model_validate(
            sketch(geometry=[{**arc, "start_angle": mm(0)}])
        )


@pytest.mark.parametrize(
    "bad",
    [
        {
            "type": "line",
            "start": {"x": mm(1), "y": mm(1)},
            "end": {"x": mm(1), "y": mm(1)},
        },
        {"type": "circle", "center": {"x": mm(0), "y": mm(0)}, "radius": mm(0)},
        {
            "type": "arc",
            "center": {"x": mm(0), "y": mm(0)},
            "radius": mm(2),
            "start_angle": {"value": 0, "unit": "deg"},
            "end_angle": {"value": 360, "unit": "deg"},
        },
        {**rect(), "width": mm(-1)},
    ],
)
def test_degenerate_geometry_is_rejected(bad):
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(geometry=[bad]))


def test_unknown_geometry_and_extra_fields_are_rejected():
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(geometry=[{"type": "spline"}]))
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(surprise=1))


@pytest.mark.parametrize("bad_id", ["Base", "1sketch", "a b", "x" * 65, "", "a;b"])
def test_ids_must_be_snake_case(bad_id):
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(sketch_id=bad_id))


def test_plane_may_be_standard_or_a_named_datum_only():
    assert CreateSketchParams.model_validate(sketch(plane="XZ")).plane == "XZ"
    assert (
        CreateSketchParams.model_validate(sketch(plane="mid_datum")).plane
        == "mid_datum"
    )
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(plane="../etc"))


def ref(g, part="edge"):
    return {"geometry": g, "part": part}


def test_full_constraint_vocabulary_validates():
    constraints = [
        {"type": "fix", "a": ref(0, "sw")},
        {
            "type": "distance",
            "name": "plate_length",
            "value": mm(120),
            "a": ref(0, "bottom"),
        },
        {
            "type": "distance",
            "name": "plate_width",
            "value": mm(80),
            "a": ref(0, "left"),
        },
        {
            "type": "distance",
            "name": "hole_x",
            "value": mm(10),
            "axis": "x",
            "a": ref(0, "sw"),
            "b": ref(1, "center"),
        },
        {"type": "radius", "name": "hole_r", "value": mm(4), "a": ref(1)},
        {"type": "diameter", "name": "boss_d", "value": mm(6), "a": ref(2)},
        {"type": "coincident", "a": ref(3, "end"), "b": ref(4, "start")},
        {"type": "horizontal", "a": ref(3)},
        {"type": "vertical", "a": ref(4, "start"), "b": ref(4, "end")},
        {"type": "equal", "a": ref(1), "b": ref(2)},
        {
            "type": "symmetric",
            "a": ref(3, "start"),
            "b": ref(3, "end"),
            "about": ref(4),
        },
    ]
    geometry = [
        rect(),
        {"type": "circle", "center": {"x": mm(30), "y": mm(40)}, "radius": mm(4)},
        {"type": "circle", "center": {"x": mm(60), "y": mm(40)}, "radius": mm(3)},
        {
            "type": "line",
            "start": {"x": mm(0), "y": mm(0)},
            "end": {"x": mm(5), "y": mm(0)},
        },
        {
            "type": "line",
            "start": {"x": mm(5), "y": mm(0)},
            "end": {"x": mm(5), "y": mm(5)},
        },
    ]
    parsed = CreateSketchParams.model_validate(
        sketch(geometry=geometry, constraints=constraints)
    )
    assert len(parsed.constraints) == 11


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "fix", "a": ref(5)},  # no such geometry
        {"type": "fix", "a": ref(0, "start")},  # a rectangle has no 'start'
        {"type": "horizontal", "a": ref(0, "sw")},  # a point, not an edge
        {
            "type": "radius",
            "name": "r",
            "value": mm(1),
            "a": ref(0, "bottom"),
        },  # not a curve
        {
            "type": "distance",
            "name": "d",
            "value": mm(1),
            "a": ref(0, "sw"),
        },  # a point has no length
        {"type": "distance", "name": "d", "value": mm(0), "a": ref(0, "bottom")},
        {
            "type": "distance",
            "a": ref(0, "bottom"),
            "value": mm(1),
        },  # dimension needs a parameter id
        {"type": "equal", "a": ref(0, "bottom"), "b": ref(1)},  # line vs curve
        {"type": "coincident", "a": ref(0, "bottom"), "b": ref(0, "sw")},
        {"type": "no_such_constraint", "a": ref(0)},
    ],
)
def test_bad_constraints_are_rejected(bad):
    geometry = [
        rect(),
        {"type": "circle", "center": {"x": mm(1), "y": mm(1)}, "radius": mm(1)},
    ]
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(sketch(geometry=geometry, constraints=[bad]))


def test_dimension_names_must_be_unique():
    c = {"type": "distance", "name": "w", "value": mm(1), "a": ref(0, "bottom")}
    with pytest.raises(ValidationError):
        CreateSketchParams.model_validate(
            sketch(constraints=[c, {**c, "a": ref(0, "left")}])
        )


def test_pad_schema():
    pad = AddPadParams.model_validate(
        {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)}
    )
    assert pad.length == 10 and not pad.reversed and not pad.midplane
    for bad in (
        {"feature_id": "p", "sketch_id": "s"},  # neither length nor through_all
        {
            "feature_id": "p",
            "sketch_id": "s",
            "length": mm(1),
            "through_all": True,
        },  # both
        {
            "feature_id": "p",
            "sketch_id": "s",
            "through_all": True,
        },  # a pad cannot be through-all
        {"feature_id": "p", "sketch_id": "s", "length": mm(0)},
        {"feature_id": "p", "sketch_id": "s", "length": mm(-3)},
    ):
        with pytest.raises(ValidationError):
            AddPadParams.model_validate(bad)


def test_pocket_schema():
    assert AddPocketParams.model_validate(
        {"feature_id": "c", "sketch_id": "s", "through_all": True}
    ).through_all
    cut = AddPocketParams.model_validate(
        {
            "feature_id": "c",
            "sketch_id": "s",
            "length": {"value": 0.5, "unit": "cm"},
            "midplane": True,
        }
    )
    assert cut.length == pytest.approx(5.0) and cut.midplane
    with pytest.raises(ValidationError):
        AddPocketParams.model_validate(
            {"feature_id": "c", "sketch_id": "s", "length": mm(1), "through_all": True}
        )
