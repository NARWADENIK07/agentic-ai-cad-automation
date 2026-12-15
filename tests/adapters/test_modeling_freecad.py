"""Real FreeCAD runs of sketch, pad, pocket and inspection (F03). Marked ``freecad``."""

import hashlib
import math
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode
from common.ids import IdPrefix, new_id

pytestmark = pytest.mark.freecad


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


def plate_sketch(**over):
    """120 x 80 rectangle pinned at the origin and dimensioned: 0 degrees of freedom."""
    params = {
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
    params.update(over)
    return params


def build_plate(ex):
    s = ex.execute("create_sketch", plate_sketch(), document_name="s1")
    assert s.ok, s.error
    p = ex.execute(
        "add_pad",
        {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)},
        document_name="plate",
        source_document="s1",
    )
    assert p.ok, p.error
    return s, p


def test_constrained_rectangle_pad_is_120_x_80_x_10(ex):
    s, p = build_plate(ex)
    solver = s.data["sketch"]["solver"]
    assert solver["fully_constrained"] is True and solver["degrees_of_freedom"] == 0
    assert s.data["sketch"]["dimensions"] == {
        "plate_length": 120.0,
        "plate_width": 80.0,
    }
    g = p.data["geometry"]
    assert near(g["volume_mm3"], 96000, 96000 * 1e-4)
    assert (
        round(g["bounding_box_mm"]["x"], 2),
        round(g["bounding_box_mm"]["y"], 2),
    ) == (120.0, 80.0)
    assert near(g["bounding_box_mm"]["z"], 10, 0.01)
    assert g["solid_count"] == 1
    checks = {c["id"]: c for c in p.data["validation"]["checks"]}
    assert (
        checks["volume_added"]["status"] == "pass"
        and checks["solid_count"]["status"] == "pass"
    )


def test_pocket_removes_the_expected_volume(ex):
    build_plate(ex)
    cut = {
        "sketch_id": "cut_sketch",
        "plane_offset": mm(10),  # on the top face of the 10 mm plate
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(10), "y": mm(10)},
                "width": mm(20),
                "height": mm(10),
            }
        ],
        "constraints": [
            {"type": "fix", "a": ref(0, "sw")},
            {
                "type": "distance",
                "name": "cut_length",
                "value": mm(20),
                "a": ref(0, "bottom"),
            },
            {
                "type": "distance",
                "name": "cut_width",
                "value": mm(10),
                "a": ref(0, "left"),
            },
        ],
    }
    r = ex.execute("create_sketch", cut, document_name="s2", source_document="plate")
    assert r.ok, r.error
    r = ex.execute(
        "add_pocket",
        {"feature_id": "cut_pocket", "sketch_id": "cut_sketch", "length": mm(5)},
        document_name="pocketed",
        source_document="s2",
    )
    assert r.ok, r.error
    removed = next(
        c for c in r.data["validation"]["checks"] if c["id"] == "volume_removed"
    )
    assert near(removed["measured"], 20 * 10 * 5, 20 * 10 * 5 * 1e-4)
    assert near(r.data["geometry"]["volume_mm3"], 96000 - 1000, 96000 * 1e-4)


def test_through_all_pocket(ex):
    build_plate(ex)
    circle = {
        "sketch_id": "hole_sketch",
        "plane_offset": mm(10),
        "geometry": [
            {"type": "circle", "center": {"x": mm(60), "y": mm(40)}, "radius": mm(5)}
        ],
    }
    assert ex.execute(
        "create_sketch", circle, document_name="s2", source_document="plate"
    ).ok
    r = ex.execute(
        "add_pocket",
        {"feature_id": "hole_cut", "sketch_id": "hole_sketch", "through_all": True},
        document_name="holed",
        source_document="s2",
    )
    assert r.ok, r.error
    assert near(
        r.data["geometry"]["volume_mm3"], 96000 - math.pi * 25 * 10, 96000 * 1e-4
    )


def test_under_constrained_sketch_is_not_reported_as_fully_constrained(ex):
    params = plate_sketch()
    params["constraints"] = params["constraints"][:2]  # drop the width dimension
    r = ex.execute("create_sketch", params, document_name="loose")
    assert r.ok, r.error  # it solves; it is just not finished
    solver = r.data["sketch"]["solver"]
    assert solver["fully_constrained"] is False
    assert solver["degrees_of_freedom"] == 1
    assert [w.code for w in r.warnings] == ["SKETCH_UNDER_CONSTRAINED"]


def test_conflicting_constraints_fail_with_solver_detail(ex, workspace):
    params = plate_sketch()
    params["constraints"].append(
        {
            "type": "distance",
            "name": "other_length",
            "value": mm(50),
            "a": ref(0, "bottom"),
        }
    )
    r = ex.execute("create_sketch", params, document_name="bad")
    assert not r.ok
    assert r.error.code == ErrorCode.VALIDATION_FAILED
    solver = r.error.details["solver"]
    assert solver["conflicting"] or solver["redundant"]
    assert any(
        c.get("source") == "constraints[3]"
        for c in solver["conflicting"] + solver["redundant"]
    )
    assert not (workspace / "documents" / "bad.FCStd").exists()


def test_inspect_document_lists_features_in_order_with_links(ex):
    build_plate(ex)
    cut = {
        "sketch_id": "cut_sketch",
        "plane_offset": mm(10),
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(10), "y": mm(10)},
                "width": mm(20),
                "height": mm(10),
            }
        ],
    }
    assert ex.execute(
        "create_sketch", cut, document_name="s2", source_document="plate"
    ).ok
    assert ex.execute(
        "add_pocket",
        {"feature_id": "cut_pocket", "sketch_id": "cut_sketch", "length": mm(5)},
        document_name="final",
        source_document="s2",
    ).ok
    r = ex.execute("inspect_document", {}, source_document="final")
    assert r.ok, r.error
    tree = r.data["features"]
    assert [(f["id"], f["type"]) for f in tree] == [
        ("base_sketch", "sketch"),
        ("base_pad", "pad"),
        ("cut_sketch", "sketch"),
        ("cut_pocket", "pocket"),
    ]
    by_id = {f["id"]: f for f in tree}
    assert by_id["base_sketch"]["upstream"] == []
    assert by_id["base_pad"]["upstream"] == ["base_sketch"]
    assert by_id["cut_pocket"]["upstream"] == ["cut_sketch", "base_pad"]
    assert all(f["state"] == "valid" for f in tree)
    assert by_id["base_sketch"]["parameters"]["solver"]["fully_constrained"] is True
    assert by_id["base_pad"]["parameters"]["length_mm"] == pytest.approx(10.0)
    body = r.data["body"]
    assert body["solid_count"] == 1 and body["tip"] == "cut_pocket"
    assert near(body["volume_mm3"], 95000, 9.5)
    assert [round(v, 2) for v in body["bounding_box_mm"]["size"]] == [120.0, 80.0, 10.0]
    assert r.data["validation"]["status"] == "pass"


def test_source_document_is_never_modified(ex, workspace):
    build_plate(ex)
    source = workspace / "documents" / "plate.FCStd"
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    cut = {
        "sketch_id": "cut_sketch",
        "geometry": [
            {"type": "circle", "center": {"x": mm(5), "y": mm(5)}, "radius": mm(2)}
        ],
    }
    assert ex.execute(
        "create_sketch", cut, document_name="next", source_document="plate"
    ).ok
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    # An existing target is never overwritten either.
    again = ex.execute(
        "create_sketch", cut, document_name="next", source_document="plate"
    )
    assert not again.ok and again.error.code == ErrorCode.CONFLICT


def test_errors_use_contract_codes(ex):
    build_plate(ex)
    missing = ex.execute(
        "add_pad",
        {"feature_id": "p2", "sketch_id": "nope", "length": mm(5)},
        document_name="x",
        source_document="plate",
    )
    assert not missing.ok and missing.error.code == ErrorCode.NOT_FOUND
    no_source = ex.execute(
        "add_pad",
        {"feature_id": "p2", "sketch_id": "base_sketch", "length": mm(5)},
        document_name="x",
    )
    assert (
        not no_source.ok
        and no_source.error.code == ErrorCode.MISSING_REQUIRED_PARAMETER
    )
    no_doc = ex.execute("inspect_document", {}, source_document="ghost")
    assert not no_doc.ok and no_doc.error.code == ErrorCode.DOCUMENT_NOT_FOUND
    bare = ex.execute(
        "add_pad",
        {"feature_id": "p2", "sketch_id": "base_sketch", "length": 5},
        document_name="x",
        source_document="plate",
    )
    assert not bare.ok and bare.error.code == ErrorCode.MISSING_REQUIRED_PARAMETER
    cut_first = ex.execute("create_sketch", plate_sketch(), document_name="fresh")
    assert cut_first.ok
    early = ex.execute(
        "add_pocket",
        {"feature_id": "c", "sketch_id": "base_sketch", "length": mm(1)},
        document_name="y",
        source_document="fresh",
    )
    assert not early.ok and early.error.code == ErrorCode.INVALID_OPERATION


def test_pad_operation_id_replay_creates_nothing_new(ex, workspace):
    assert ex.execute("create_sketch", plate_sketch(), document_name="s1").ok
    params = {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)}
    op_id = new_id(IdPrefix.OPERATION)
    first = ex.execute(
        "add_pad", params, operation_id=op_id, document_name="p", source_document="s1"
    )
    assert first.ok, first.error
    stamp = (workspace / "documents" / "p.FCStd").stat().st_mtime_ns
    again = ex.execute(
        "add_pad", params, operation_id=op_id, document_name="p", source_document="s1"
    )
    assert again.ok and [w.code for w in again.warnings] == ["IDEMPOTENT_REPLAY"]
    assert (workspace / "documents" / "p.FCStd").stat().st_mtime_ns == stamp
    other = ex.execute(
        "add_pad",
        {**params, "length": mm(11)},
        operation_id=op_id,
        document_name="p",
        source_document="s1",
    )
    assert not other.ok and other.error.code == ErrorCode.CONFLICT


def test_plate_with_a_circle_inside_pads_to_a_plate_with_a_hole(ex):
    """rectangle + circle in one sketch; symmetric pins the circle at the rectangle centre."""
    params = plate_sketch(
        geometry=[
            {
                "type": "rectangle",
                "origin": {"x": mm(0), "y": mm(0)},
                "width": mm(120),
                "height": mm(80),
            },
            {"type": "circle", "center": {"x": mm(60), "y": mm(40)}, "radius": mm(5)},
        ]
    )
    params["constraints"] += [
        {
            "type": "symmetric",
            "a": ref(0, "sw"),
            "b": ref(0, "ne"),
            "about": ref(1, "center"),
        },
        {"type": "diameter", "name": "hole_d", "value": mm(10), "a": ref(1)},
    ]
    s = ex.execute("create_sketch", params, document_name="s1")
    assert s.ok, s.error
    assert s.data["sketch"]["solver"]["fully_constrained"] is True
    p = ex.execute(
        "add_pad",
        {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)},
        document_name="p",
        source_document="s1",
    )
    assert p.ok, p.error
    expected = (120 * 80 - math.pi * 25) * 10
    assert near(p.data["geometry"]["volume_mm3"], expected, expected * 1e-4)


def test_slot_profile_uses_lines_arcs_equal_and_coincident(ex):
    deg = lambda v: {"value": v, "unit": "deg"}  # noqa: E731
    P = lambda x, y: {"x": mm(x), "y": mm(y)}  # noqa: E731
    params = {
        "sketch_id": "slot",
        "geometry": [
            {"type": "line", "start": P(0, 0), "end": P(30, 0)},
            {"type": "line", "start": P(30, 10), "end": P(0, 10)},
            {
                "type": "arc",
                "center": P(30, 5),
                "radius": mm(5),
                "start_angle": deg(-90),
                "end_angle": deg(90),
            },
            {
                "type": "arc",
                "center": P(0, 5),
                "radius": mm(5),
                "start_angle": deg(90),
                "end_angle": deg(270),
            },
        ],
        "constraints": [
            {"type": "coincident", "a": ref(0, "end"), "b": ref(2, "start")},
            {"type": "coincident", "a": ref(2, "end"), "b": ref(1, "start")},
            {"type": "coincident", "a": ref(1, "end"), "b": ref(3, "start")},
            {"type": "coincident", "a": ref(3, "end"), "b": ref(0, "start")},
            {"type": "horizontal", "a": ref(0)},
            {"type": "horizontal", "a": ref(1)},
            {"type": "equal", "a": ref(0), "b": ref(1)},
            {"type": "radius", "name": "slot_r", "value": mm(5), "a": ref(2)},
            {"type": "fix", "a": ref(3, "center")},
            {
                "type": "distance",
                "name": "slot_pitch",
                "value": mm(30),
                "axis": "x",
                "a": ref(3, "center"),
                "b": ref(2, "center"),
            },
        ],
    }
    s = ex.execute("create_sketch", params, document_name="s1")
    assert s.ok, s.error
    assert s.data["sketch"]["solver"]["solved"] is True
    p = ex.execute(
        "add_pad",
        {"feature_id": "slot_pad", "sketch_id": "slot", "length": mm(4)},
        document_name="p",
        source_document="s1",
    )
    assert p.ok, p.error
    expected = (30 * 10 + math.pi * 25) * 4
    assert near(p.data["geometry"]["volume_mm3"], expected, expected * 1e-3)


def test_mounting_plate_base_from_a_registered_operation_list_alone(ex):
    """DoD: the plate base (no holes) comes only from (operation, params) pairs, chained by document name."""
    steps = [
        ("create_sketch", plate_sketch()),
        (
            "add_pad",
            {"feature_id": "plate_pad", "sketch_id": "base_sketch", "length": mm(10)},
        ),
    ]
    source = None
    for n, (operation, params) in enumerate(steps):
        name = f"step_{n}"
        result = ex.execute(
            operation, params, document_name=name, source_document=source
        )
        assert result.ok, (operation, result.error)
        source = name
    final = ex.execute("inspect_document", {}, source_document=source)
    assert final.ok
    body = final.data["body"]
    assert [round(v, 2) for v in body["bounding_box_mm"]["size"]] == [120.0, 80.0, 10.0]
    assert near(body["volume_mm3"], 96000, 96000 * 1e-4) and body["solid_count"] == 1
