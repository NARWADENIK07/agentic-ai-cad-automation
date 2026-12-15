"""Schemas of add_hole, create_fillet, create_chamfer, modify_parameter (F04). No FreeCAD."""

import pytest
from pydantic import ValidationError

from cad_engine.executor.primitives import MODELING_OPERATIONS, PrimitiveExecutor
from cad_engine.schemas.features import normalize_params
from common.errors import CADError, ErrorCode


def mm(v):
    return {"value": v, "unit": "mm"}


def pt(x, y):
    return {"x": mm(x), "y": mm(y)}


def hole(**over):
    params = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": mm(8),
        "positions": [pt(10, 10), pt(110, 10)],
        "through_all": True,
    }
    params.update(over)
    return params


def test_operations_are_registered_with_the_executor():
    for name in ("add_hole", "create_fillet", "create_chamfer", "modify_parameter"):
        assert name in MODELING_OPERATIONS


def test_hole_normalizes_to_mm_floats():
    out = normalize_params("add_hole", hole(diameter={"value": 1, "unit": "cm"}))
    assert out["diameter"] == 10.0
    assert out["positions"][1] == {"x": 110.0, "y": 10.0}
    assert out["placement"] == {"face": "top", "plane_offset": 0.0}


def test_hole_without_positions_is_rejected_as_missing_parameter():
    params = hole()
    del params["positions"]
    with pytest.raises(ValidationError) as exc:
        normalize_params("add_hole", params)
    assert any(
        e["type"] == "missing" and e["loc"] == ("positions",)
        for e in exc.value.errors()
    )


def test_executor_reports_missing_coordinates_with_the_contract_code(tmp_path):
    params = hole()
    del params["positions"]
    ex = PrimitiveExecutor(tmp_path, freecad_cmd=tmp_path / "none")
    result = ex.execute("add_hole", params, document_name="out", source_document="src")
    assert not result.ok
    assert result.error.code == ErrorCode.MISSING_REQUIRED_PARAMETER
    assert result.error.details["problems"][0]["parameter"] == "positions"


def test_hole_with_empty_positions_is_rejected():
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(positions=[]))


def test_hole_coordinates_need_units():
    with pytest.raises(CADError) as exc:
        normalize_params("add_hole", hole(positions=[{"x": 10, "y": mm(10)}]))
    assert exc.value.code == ErrorCode.MISSING_REQUIRED_PARAMETER


def test_hole_needs_exactly_one_of_depth_or_through_all():
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(through_all=False))
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(depth=mm(5)))
    assert (
        normalize_params("add_hole", hole(through_all=False, depth=mm(5)))["depth"]
        == 5.0
    )


def test_hole_placement_needs_exactly_one_target():
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(placement={}))
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(placement={"face": "top", "plane": "XY"}))
    with pytest.raises(ValidationError):
        normalize_params(
            "add_hole", hole(placement={"face": "top", "plane_offset": mm(3)})
        )
    out = normalize_params(
        "add_hole", hole(placement={"plane": "XZ", "plane_offset": mm(3)})
    )
    assert out["placement"] == {"plane": "XZ", "plane_offset": 3.0}


def test_overlapping_holes_are_rejected():
    with pytest.raises(ValidationError, match="overlap"):
        normalize_params("add_hole", hole(positions=[pt(10, 10), pt(15, 10)]))


def test_hole_rejects_non_positive_diameter_and_extra_fields():
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(diameter=mm(0)))
    with pytest.raises(ValidationError):
        normalize_params("add_hole", hole(face_name="Face3"))


def test_pattern_expands_to_explicit_positions():
    params = hole(through_all=True)
    del params["positions"]
    params["pattern"] = {
        "origin": pt(10, 10),
        "count_x": 2,
        "count_y": 2,
        "spacing_x": mm(100),
        "spacing_y": mm(60),
    }
    out = normalize_params("add_hole", params)
    assert "pattern" not in out
    assert out["positions"] == [
        {"x": 10.0, "y": 10.0},
        {"x": 110.0, "y": 10.0},
        {"x": 10.0, "y": 70.0},
        {"x": 110.0, "y": 70.0},
    ]


def test_pattern_and_positions_together_are_rejected():
    params = hole()
    params["pattern"] = {"origin": pt(0, 0), "count_x": 1}
    with pytest.raises(ValidationError):
        normalize_params("add_hole", params)


def test_pattern_needs_spacing_when_repeating():
    params = hole()
    del params["positions"]
    params["pattern"] = {"origin": pt(0, 0), "count_x": 3}
    with pytest.raises(ValidationError, match="spacing_x"):
        normalize_params("add_hole", params)


@pytest.mark.parametrize(
    "selector",
    [
        {"kind": "parallel_to_axis", "axis": "Z"},
        {"kind": "face_normal", "normal": "+Z", "expected_count": 4},
        {"kind": "bbox_corner", "x": "min", "y": "max", "z": "max"},
    ],
)
def test_fillet_and_chamfer_accept_geometric_selectors(selector):
    fillet = normalize_params(
        "create_fillet", {"feature_id": "f1", "selector": selector, "radius": mm(3)}
    )
    chamfer = normalize_params(
        "create_chamfer", {"feature_id": "c1", "selector": selector, "size": mm(1)}
    )
    assert fillet["radius"] == 3.0 and fillet["selector"]["kind"] == selector["kind"]
    assert chamfer["size"] == 1.0


@pytest.mark.parametrize(
    "selector",
    [
        {"kind": "name", "name": "Edge7"},
        {"kind": "parallel_to_axis", "axis": "W"},
        {"kind": "parallel_to_axis", "axis": "Z", "name": "Edge7"},
        {"kind": "face_normal", "normal": "Z"},
        {"kind": "bbox_corner", "x": "min", "y": "max"},
        {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 0},
    ],
)
def test_selectors_reject_names_and_malformed_input(selector):
    with pytest.raises(ValidationError):
        normalize_params(
            "create_fillet", {"feature_id": "f1", "selector": selector, "radius": mm(3)}
        )


def test_fillet_radius_must_be_positive_with_a_unit():
    sel = {"kind": "parallel_to_axis", "axis": "Z"}
    with pytest.raises(ValidationError):
        normalize_params(
            "create_fillet", {"feature_id": "f1", "selector": sel, "radius": mm(0)}
        )
    with pytest.raises(CADError):
        normalize_params(
            "create_fillet", {"feature_id": "f1", "selector": sel, "radius": 3}
        )


def test_modify_parameter_schema():
    out = normalize_params(
        "modify_parameter",
        {"feature_id": "mount_holes_sketch", "parameter": "diameter", "value": mm(10)},
    )
    assert out == {
        "feature_id": "mount_holes_sketch",
        "parameter": "diameter",
        "value": 10.0,
    }
    with pytest.raises(ValidationError):
        normalize_params(
            "modify_parameter",
            {"feature_id": "x", "parameter": "Edge7!", "value": mm(1)},
        )
    with pytest.raises(CADError):
        normalize_params(
            "modify_parameter", {"feature_id": "x", "parameter": "length", "value": 5}
        )


def test_no_public_schema_exposes_cad_internal_names():
    from cad_engine.schemas import features

    for model in features.FEATURE_PARAMS.values():
        text = str(model.model_json_schema()).lower()
        assert "edge7" not in text and "face3" not in text
        assert "'edges'" not in text and "'faces'" not in text
