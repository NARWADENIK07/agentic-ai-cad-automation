"""Real FreeCAD runs of holes, fillets, chamfers and parameter changes (F04). Marked ``freecad``."""

import math
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode

pytestmark = pytest.mark.freecad

PLATE_VOLUME = 120 * 80 * 10
CORNERS = [(10, 10), (110, 10), (10, 70), (110, 70)]


def mm(v):
    return {"value": v, "unit": "mm"}


def ref(g, part="edge"):
    return {"geometry": g, "part": part}


def near(a, b, tol):
    return abs(a - b) <= tol


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def ex(workspace):
    return PrimitiveExecutor(workspace, timeout_seconds=120)


def run(ex, operation, params, source, target):
    result = ex.execute(operation, params, document_name=target, source_document=source)
    assert result.ok, result.error
    return result


def build_plate(ex):
    """120 x 80 x 10 plate, lower-left corner at the origin. Returns the document name."""
    sketch = {
        "sketch_id": "base_sketch",
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(0), "y": mm(0)},
                "width": mm(120),
                "height": mm(80),
            }
        ],
        "constraints": [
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
        ],
    }
    assert ex.execute("create_sketch", sketch, document_name="p1").ok
    run(
        ex,
        "add_pad",
        {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)},
        "p1",
        "plate",
    )
    return "plate"


def hole_params(**over):
    params = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": mm(8),
        "positions": [{"x": mm(x), "y": mm(y)} for x, y in CORNERS],
        "through_all": True,
    }
    params.update(over)
    return params


def inspect(ex, doc):
    return run(ex, "inspect_document", {}, doc, None).data


def test_plate_with_four_holes_is_measured_from_geometry(ex):
    plate = build_plate(ex)
    result = run(ex, "add_hole", hole_params(), plate, "holed")
    expected_volume = PLATE_VOLUME - 4 * math.pi * 4**2 * 10
    assert near(
        result.data["geometry"]["volume_mm3"], expected_volume, expected_volume * 1e-4
    )

    # independent measurement: reopen the saved document and inspect it
    holes = inspect(ex, "holed")["body"]["holes"]
    assert len(holes) == 4
    measured = sorted(
        (round(h["center_mm"][0], 3), round(h["center_mm"][1], 3)) for h in holes
    )
    assert measured == sorted((float(x), float(y)) for x, y in CORNERS)
    for h in holes:
        assert near(h["diameter_mm"], 8.0, 0.01)
        assert near(h["depth_mm"], 10.0, 0.01)
        assert h["axis"] == [0.0, 0.0, 1.0]
    checks = {c["id"]: c["status"] for c in result.data["validation"]["checks"]}
    assert checks["hole_count"] == "pass" and checks["hole_position_3"] == "pass"
    assert all(s == "pass" for s in checks.values())


def test_pattern_helper_builds_the_same_plate(ex):
    plate = build_plate(ex)
    params = hole_params()
    del params["positions"]
    params["pattern"] = {
        "origin": {"x": mm(10), "y": mm(10)}, "count_x": 2, "count_y": 2,
        "spacing_x": mm(100), "spacing_y": mm(60),
    }  # fmt: skip
    result = run(ex, "add_hole", params, plate, "holed")
    assert len(inspect(ex, "holed")["body"]["holes"]) == 4
    expected = PLATE_VOLUME - 4 * math.pi * 4**2 * 10
    assert near(result.data["geometry"]["volume_mm3"], expected, expected * 1e-4)


def test_blind_hole_from_the_bottom_face(ex):
    plate = build_plate(ex)
    params = hole_params(
        placement={"face": "bottom"},
        positions=[{"x": mm(60), "y": mm(40)}],
        through_all=False,
        depth=mm(4),
    )
    result = run(ex, "add_hole", params, plate, "blind")
    expected = PLATE_VOLUME - math.pi * 4**2 * 4
    assert near(result.data["geometry"]["volume_mm3"], expected, expected * 1e-4)
    (hole,) = inspect(ex, "blind")["body"]["holes"]
    assert near(hole["depth_mm"], 4.0, 0.01) and near(hole["center_mm"][2], 0.0, 0.01)


def test_hole_without_coordinates_never_reaches_freecad(ex):
    plate = build_plate(ex)
    params = hole_params()
    del params["positions"]
    result = ex.execute("add_hole", params, document_name="x", source_document=plate)
    assert not result.ok and result.error.code == ErrorCode.MISSING_REQUIRED_PARAMETER


def test_hole_outside_the_part_fails_validation(ex):
    plate = build_plate(ex)
    params = hole_params(positions=[{"x": mm(300), "y": mm(40)}])
    result = ex.execute("add_hole", params, document_name="bad", source_document=plate)
    assert not result.ok
    assert result.error.code in (
        ErrorCode.GEOMETRY_VALIDATION_FAILED,
        ErrorCode.EXECUTION_FAILED,
    )
    assert not (ex.workspace_root / "documents" / "bad.FCStd").exists()


def test_fillet_on_the_four_vertical_edges(ex):
    plate = build_plate(ex)
    selector = {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4}
    result = run(ex, "create_fillet", {"feature_id": "corner_fillet", "selector": selector, "radius": mm(5)},
                 plate, "filleted")  # fmt: skip
    assert result.data["matched_edge_count"] == 4
    removed = 4 * (1 - math.pi / 4) * 5**2 * 10
    expected = PLATE_VOLUME - removed
    assert near(result.data["geometry"]["volume_mm3"], expected, expected * 1e-4)
    feature = {f["id"]: f for f in inspect(ex, "filleted")["features"]}["corner_fillet"]
    assert feature["type"] == "fillet" and feature["parameters"]["radius_mm"] == 5.0
    assert feature["upstream"] == ["base_pad"]


def test_chamfer_on_the_top_face_edges(ex):
    plate = build_plate(ex)
    selector = {"kind": "face_normal", "normal": "+Z", "expected_count": 4}
    result = run(ex, "create_chamfer", {"feature_id": "top_chamfer", "selector": selector, "size": mm(1)},
                 plate, "chamfered")  # fmt: skip
    # each chamfered edge removes 0.5 * 1 * 1 * edge length (corner overlaps are tiny: checked by tolerance)
    removed = 0.5 * (2 * 120 + 2 * 80)
    assert near(PLATE_VOLUME - result.data["geometry"]["volume_mm3"], removed, 2.0)


def test_bbox_corner_selector_matches_the_three_edges_at_a_corner(ex):
    plate = build_plate(ex)
    selector = {
        "kind": "bbox_corner",
        "x": "max",
        "y": "max",
        "z": "max",
        "expected_count": 3,
    }
    result = run(ex, "create_fillet", {"feature_id": "corner_round", "selector": selector, "radius": mm(2)},
                 plate, "rounded")  # fmt: skip
    assert result.data["matched_edge_count"] == 3


def test_selector_matching_nothing_is_an_error(ex):
    plate = build_plate(ex)
    rounded = run(
        ex, "create_fillet",
        {"feature_id": "round_all", "selector": {"kind": "parallel_to_axis", "axis": "Z"}, "radius": mm(5)},
        plate, "all_round",
    )  # fmt: skip
    assert rounded.data["matched_edge_count"] == 4
    # the corner of the bounding box is no longer a vertex once the vertical edges are rounded
    selector = {"kind": "bbox_corner", "x": "min", "y": "min", "z": "min"}
    result = ex.execute("create_chamfer", {"feature_id": "none", "selector": selector, "size": mm(1)},
                        document_name="none_doc", source_document="all_round")  # fmt: skip
    assert not result.ok
    assert result.error.code == ErrorCode.INVALID_OPERATION
    assert result.error.details["matched"] == 0
    assert not (ex.workspace_root / "documents" / "none_doc.FCStd").exists()


def test_selector_with_unexpected_count_is_an_error(ex):
    plate = build_plate(ex)
    selector = {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 3}
    result = ex.execute("create_fillet", {"feature_id": "f", "selector": selector, "radius": mm(2)},
                        document_name="wrong", source_document=plate)  # fmt: skip
    assert not result.ok and result.error.code == ErrorCode.INVALID_OPERATION
    assert result.error.details == {"matched": 4, "expected": 3}


def test_fillet_radius_too_large_fails_validation(ex):
    plate = build_plate(ex)
    selector = {"kind": "parallel_to_axis", "axis": "Z"}
    result = ex.execute("create_fillet", {"feature_id": "f", "selector": selector, "radius": mm(50)},
                        document_name="huge", source_document=plate)  # fmt: skip
    assert not result.ok


def test_modify_hole_diameter_from_8_to_10(ex):
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    before = inspect(ex, "holed")["body"]["volume_mm3"]
    result = run(ex, "modify_parameter",
                 {"feature_id": "mount_holes", "parameter": "diameter", "value": mm(10)}, "holed", "wider")  # fmt: skip
    assert result.data["old_value_mm"] == 8.0 and result.data["new_value_mm"] == 10.0
    assert result.data["edited_feature"] == "mount_holes_sketch"
    assert result.data["affected_features"] == ["mount_holes_sketch", "mount_holes"]
    assert "mount_holes" in result.data["changed_features"]
    assert "base_pad" not in result.data["changed_features"]
    expected = PLATE_VOLUME - 4 * math.pi * 5**2 * 10
    assert near(result.data["geometry"]["volume_mm3"], expected, expected * 1e-4)
    assert result.data["geometry"]["volume_before_mm3"] == pytest.approx(before)
    holes = inspect(ex, "wider")["body"]["holes"]
    assert len(holes) == 4 and all(near(h["diameter_mm"], 10.0, 0.01) for h in holes)
    # the source document is never modified
    assert all(
        near(h["diameter_mm"], 8.0, 0.01) for h in inspect(ex, "holed")["body"]["holes"]
    )


def test_modify_pad_length_and_sketch_dimension_propagate(ex):
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    taller = run(ex, "modify_parameter", {"feature_id": "base_pad", "parameter": "length", "value": mm(12)},
                 "holed", "taller")  # fmt: skip
    assert near(taller.data["geometry"]["bounding_box_mm"]["z"], 12.0, 0.01)
    assert taller.data["affected_features"] == ["base_pad", "mount_holes"]
    assert (
        "base_pad" in taller.data["changed_features"]
        and "mount_holes" in taller.data["changed_features"]
    )
    # the hole sketch sits on a fixed plane (z = 10); the tool says so instead of hiding it
    codes = [(w.code, w.message) for w in taller.warnings]
    assert any(
        c == "SKETCH_PLANE_NOT_FOLLOWING" and "mount_holes_sketch" in m
        for c, m in codes
    )
    longer = run(ex, "modify_parameter", {"feature_id": "base_sketch", "parameter": "plate_length", "value": mm(150)},
                 "holed", "longer")  # fmt: skip
    assert near(longer.data["geometry"]["bounding_box_mm"]["x"], 150.0, 0.01)
    assert len(inspect(ex, "longer")["body"]["holes"]) == 4


def test_modify_unknown_parameter_and_bad_value(ex):
    plate = build_plate(ex)
    missing = ex.execute("modify_parameter", {"feature_id": "base_sketch", "parameter": "nope", "value": mm(5)},
                         document_name="m1", source_document=plate)  # fmt: skip
    assert not missing.ok and missing.error.code == ErrorCode.NOT_FOUND
    negative = ex.execute("modify_parameter", {"feature_id": "base_pad", "parameter": "length", "value": mm(-5)},
                          document_name="m2", source_document=plate)  # fmt: skip
    assert not negative.ok and negative.error.code == ErrorCode.INVALID_PARAMETERS


def test_flagship_plate_is_reproducible_from_registered_operations(ex):
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    final = run(
        ex, "create_fillet",
        {"feature_id": "corner_fillet", "selector": {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4},
         "radius": mm(5)},
        "holed", "flagship",
    )  # fmt: skip
    expected = (
        PLATE_VOLUME - 4 * math.pi * 4**2 * 10 - 4 * (1 - math.pi / 4) * 5**2 * 10
    )
    assert near(final.data["geometry"]["volume_mm3"], expected, expected * 1e-4)
    data = inspect(ex, "flagship")
    assert [f["id"] for f in data["features"]] == [
        "base_sketch", "base_pad", "mount_holes_sketch", "mount_holes", "corner_fillet",
    ]  # fmt: skip
    assert data["validation"]["status"] == "pass" and len(data["body"]["holes"]) == 4
