"""Real FreeCAD runs of the assembly operations (F23, ADR D-034). Marked ``freecad``.

The golden scenario "two-part assembly": a grounded 20 x 20 x 10 block A and a free 10 x 10 x 10
block B, joined face to face. Positions, degrees of freedom and interference are checked against
numbers worked out by hand.
"""

import hashlib
import math
import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base.models import AdapterConfig, DocumentRef, OperationRequest
from cad_adapters.freecad import FreeCADAdapter
from common.errors import ErrorCode

pytestmark = pytest.mark.freecad


def mm(v):
    return {"value": v, "unit": "mm"}


def deg(v):
    return {"value": v, "unit": "deg"}


def face(normal, extreme):
    return {"kind": "planar_face", "normal": normal, "extreme": extreme}


TOP, BOTTOM = face("+Z", "max"), face("-Z", "min")


class Bench:
    """One connected adapter and a counter for document names."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.adapter = FreeCADAdapter()
        connected = self.adapter.connect(
            AdapterConfig(workspace_root=str(workspace), timeout_seconds=180)
        )
        assert connected.ok, connected.error
        self.n = 0

    def run(self, operation, params, source=None, target=None):
        return self.adapter.execute_operation(
            OperationRequest(
                operation=operation,
                params=params,
                target_name=target,
                source=DocumentRef(name=source) if source else None,
            )
        )

    def ok(self, operation, params, source=None, target=None):
        result = self.run(operation, params, source, target)
        assert result.ok, (operation, result.error)
        return result

    def step(self, operation, params, source):
        """Run an assembly step on ``source``; return the name of the new document."""
        self.n += 1
        name = f"asm_{self.n}"
        self.ok(operation, params, source, name)
        return name

    def box(self, name, x, y, z):
        self.ok(
            "create_box",
            {"length": mm(x), "width": mm(y), "height": mm(z)},
            target=name,
        )

    def inspect(self, doc):
        return self.ok("inspect_assembly", {}, doc).data

    def file_hash(self, name):
        return hashlib.sha256(
            (self.workspace / "documents" / f"{name}.FCStd").read_bytes()
        ).hexdigest()


@pytest.fixture
def bench():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield Bench(path)
    shutil.rmtree(path, ignore_errors=True)


def stacked(bench, joint="fixed", parts=True):
    """Grounded A at the origin, B joined top of A to bottom of B. Returns the final document name."""
    if parts:
        bench.box("pa", 20, 20, 10)
        bench.box("pb", 10, 10, 10)
    bench.ok("create_assembly", {}, target="asm_0")
    doc = "asm_0"
    doc = bench.step(
        "insert_component",
        {"component_id": "block_a", "source_document": "pa", "grounded": True},
        doc,
    )
    doc = bench.step(
        "insert_component", {"component_id": "block_b", "source_document": "pb"}, doc
    )
    doc = bench.step(
        "place_component",
        {
            "component_id": "block_a",
            "position": {"x": mm(0), "y": mm(0), "z": mm(0)},
            "rotation": {"x": deg(0), "y": deg(0), "z": deg(0)},
        },
        doc,
    )
    return bench.step(
        "add_joint",
        {
            "joint_id": "j1",
            "type": joint,
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": TOP,
            "reference_b": BOTTOM,
        },
        doc,
    )


def component(model, cid):
    return next(c for c in model["components"] if c["id"] == cid)


def face_statuses(report):
    """Status of every ``joint_faces_<id>`` check in a validation report (F32)."""
    return {
        c["id"]: c["status"]
        for c in report["checks"]
        if c["id"].startswith("joint_faces_")
    }


def test_two_part_assembly_with_a_fixed_joint(bench):
    bench.box("pa", 20, 20, 10)
    bench.box("pb", 10, 10, 10)
    before = {n: bench.file_hash(n) for n in ("pa", "pb")}
    doc = stacked(bench, parts=False)
    model = bench.inspect(doc)

    b = component(model, "block_b")
    assert [round(v, 4) for v in b["position_mm"]] == [
        5.0,
        5.0,
        10.0,
    ]  # centered on A's top face, bottom at z = 10
    assert b["bounding_box_mm"]["min"] == pytest.approx([5, 5, 10], abs=0.01)
    assert b["bounding_box_mm"]["max"] == pytest.approx([15, 15, 20], abs=0.01)
    assert component(model, "block_a")["grounded"] is True

    dof = model["degrees_of_freedom"]
    assert dof["method"] == "computed"  # never presented as a solver result
    assert dof["total"] == 0 and dof["status"] == "fully_constrained"
    assert model["solver"] == {"code": 0, "ok": True}
    assert model["validation"]["status"] == "pass"
    assert face_statuses(model["validation"]) == {"joint_faces_j1": "pass"}
    joint = model["joints"][0]
    assert joint["satisfied"] and joint["gap_mm"] == pytest.approx(0, abs=0.01)

    # the part documents were only read
    assert {n: bench.file_hash(n) for n in ("pa", "pb")} == before
    # saved and reopened by a second FreeCAD process: same poses
    again = bench.inspect(doc)
    assert component(again, "block_b")["position_mm"] == pytest.approx(
        b["position_mm"], abs=1e-6
    )


def test_revolute_joint_leaves_one_degree_of_freedom(bench):
    doc = stacked(bench, joint="revolute")
    model = bench.inspect(doc)
    assert (
        model["degrees_of_freedom"]["total"] == 1
        and model["degrees_of_freedom"]["method"] == "computed"
    )
    assert component(model, "block_b")["position_mm"] == pytest.approx(
        [5, 5, 10], abs=0.01
    )
    assert model["validation"]["status"] == "pass"
    assert face_statuses(model["validation"]) == {"joint_faces_j1": "pass"}


def test_slider_joint_leaves_one_degree_of_freedom(bench):
    doc = stacked(bench, joint="slider")
    model = bench.inspect(doc)
    assert model["degrees_of_freedom"]["total"] == 1
    assert model["joints"][0]["type"] == "slider"
    assert face_statuses(model["validation"]) == {"joint_faces_j1": "pass"}


def test_a_conflicting_second_joint_is_reported_not_hidden(bench):
    """FreeCAD's solver returns 0 for an impossible second fixed joint; the joint's gap shows it."""
    doc = stacked(bench)
    result = bench.run(
        "add_joint",
        {
            "joint_id": "j2",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": BOTTOM,
            "reference_b": face("+Z", "max"),
        },
        doc,
        "asm_conflict",
    )
    assert not result.ok and result.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    checks = {c["id"]: c for c in result.error.details["validation"]["checks"]}
    assert (
        checks["solver_ok"]["status"] == "pass"
    )  # the solver itself reported nothing wrong
    unsatisfied = [
        c
        for k, c in checks.items()
        if k.startswith("joint_satisfied_") and c["status"] == "fail"
    ]
    assert (
        len(unsatisfied) == 1
    )  # the solver kept one joint and silently dropped the other
    failed = unsatisfied[0]
    assert "not satisfied" in failed["message"] and "conflict" in failed["message"]
    assert failed["measured"] > 1.0  # the connectors stayed apart
    # measured from the faces too, not only from the stored connector frames
    assert "fail" in face_statuses(result.error.details["validation"]).values()


def test_a_redundant_second_joint_shows_as_over_constrained(bench):
    doc = stacked(bench)
    doc = bench.step(
        "add_joint",
        {
            "joint_id": "j2",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": TOP,
            "reference_b": BOTTOM,
        },
        doc,
    )
    dof = bench.inspect(doc)["degrees_of_freedom"]
    assert (
        dof["status"] == "over_constrained" and dof["raw"] == -6 and dof["total"] == 0
    )
    assert dof["method"] == "computed" and "independent" in dof["assumption"]


def test_a_selector_that_matches_nothing_is_a_clear_error(bench):
    bench.box("pa", 20, 20, 10)
    bench.ok("create_cylinder", {"radius": mm(5), "height": mm(10)}, target="pc")
    bench.ok("create_assembly", {}, target="asm_0")
    doc = bench.step(
        "insert_component",
        {"component_id": "block_a", "source_document": "pa", "grounded": True},
        "asm_0",
    )
    doc = bench.step(
        "insert_component", {"component_id": "pin", "source_document": "pc"}, doc
    )
    result = bench.run(
        "add_joint",
        {
            "joint_id": "j1",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "pin",
            "reference_a": TOP,
            "reference_b": face("+X", "max"),  # a cylinder has no planar face facing +X
        },
        doc,
        "asm_bad",
    )
    assert not result.ok and result.error.code == ErrorCode.INVALID_OPERATION
    assert (
        result.error.details["matched"] == 0
        and result.error.details["component_id"] == "pin"
    )


def test_an_empty_face_reference_is_rejected_before_freecad_starts(bench):
    doc = stacked(bench)
    result = bench.run(
        "add_joint",
        {
            "joint_id": "j9",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": {"kind": "planar_face", "normal": "+Z", "extreme": ""},
            "reference_b": BOTTOM,
        },
        doc,
        "asm_blank",
    )
    assert not result.ok and result.error.code == ErrorCode.INVALID_PARAMETERS
    missing = bench.run(
        "add_joint",
        {
            "joint_id": "j9",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_b": BOTTOM,
        },
        doc,
        "asm_blank2",
    )
    assert not missing.ok and missing.error.code == ErrorCode.MISSING_REQUIRED_PARAMETER


def test_placing_a_jointed_component_is_refused(bench):
    doc = stacked(bench)
    result = bench.run(
        "place_component",
        {
            "component_id": "block_b",
            "position": {"x": mm(1), "y": mm(1), "z": mm(1)},
            "rotation": {"x": deg(0), "y": deg(0), "z": deg(0)},
        },
        doc,
        "asm_nope",
    )
    assert not result.ok and result.error.code == ErrorCode.INVALID_OPERATION


def two_blocks(bench, b_position):
    bench.box("pa", 20, 20, 10)
    bench.box("pb", 10, 10, 10)
    bench.ok("create_assembly", {}, target="asm_0")
    doc = bench.step(
        "insert_component",
        {"component_id": "block_a", "source_document": "pa", "grounded": True},
        "asm_0",
    )
    doc = bench.step(
        "insert_component", {"component_id": "block_b", "source_document": "pb"}, doc
    )
    zero = {"x": deg(0), "y": deg(0), "z": deg(0)}
    doc = bench.step(
        "place_component",
        {
            "component_id": "block_a",
            "position": {"x": mm(0), "y": mm(0), "z": mm(0)},
            "rotation": zero,
        },
        doc,
    )
    x, y, z = b_position
    return bench.step(
        "place_component",
        {
            "component_id": "block_b",
            "position": {"x": mm(x), "y": mm(y), "z": mm(z)},
            "rotation": zero,
        },
        doc,
    )


def interference(bench, doc):
    return bench.ok("check_interference", {}, doc).data


def test_interference_found_for_overlapping_parts_with_the_analytic_volume(bench):
    report = interference(bench, two_blocks(bench, (10, 10, 5)))
    assert report["geometric_check"] is True and "Not a clearance" in report["note"]
    assert report["interference_found"] is True
    pair = report["pairs"][0]
    assert {pair["a"], pair["b"]} == {"block_a", "block_b"}
    assert pair["common_volume_mm3"] == pytest.approx(
        10 * 10 * 5, rel=1e-4
    )  # x 10..20, y 10..20, z 5..10


def test_interference_absent_for_separated_parts(bench):
    report = interference(bench, two_blocks(bench, (100, 0, 0)))
    assert report["interference_found"] is False and report["pairs"] == []
    assert report["skipped_pairs"] and report["checked_pairs"] == 0


def test_touching_faces_are_not_interference(bench):
    report = interference(
        bench, two_blocks(bench, (0, 0, 10))
    )  # B sits exactly on A's top face
    assert report["interference_found"] is False
    assert report["clear_pairs"] == 1 or report["skipped_pairs"]


def test_interference_uses_the_real_solid_not_a_prism_assumption(bench):
    """F22 caution: a rounded-corner extrusion is not a rectangular prism."""
    sketch = {
        "sketch_id": "s",
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(0), "y": mm(0)},
                "width": mm(40),
                "height": mm(40),
            }
        ],
        "constraints": [
            {"type": "fix", "a": {"geometry": 0, "part": "sw"}},
            {
                "type": "distance",
                "name": "w",
                "value": mm(40),
                "a": {"geometry": 0, "part": "bottom"},
            },
            {
                "type": "distance",
                "name": "h",
                "value": mm(40),
                "a": {"geometry": 0, "part": "left"},
            },
        ],
    }
    bench.ok("create_sketch", sketch, target="r0")
    bench.ok(
        "add_pad", {"feature_id": "pad", "sketch_id": "s", "length": mm(10)}, "r0", "r1"
    )
    bench.ok(
        "create_fillet",
        {
            "feature_id": "round",
            "selector": {"kind": "parallel_to_axis", "axis": "Z"},
            "radius": mm(5),
        },
        "r1",
        "rounded",
    )
    bench.box("pb", 10, 10, 10)
    bench.ok("create_assembly", {}, target="asm_0")
    doc = bench.step(
        "insert_component",
        {"component_id": "plate", "source_document": "rounded", "grounded": True},
        "asm_0",
    )
    doc = bench.step(
        "insert_component", {"component_id": "cube", "source_document": "pb"}, doc
    )
    zero = {"x": deg(0), "y": deg(0), "z": deg(0)}
    origin = {"x": mm(0), "y": mm(0), "z": mm(0)}
    doc = bench.step(
        "place_component",
        {"component_id": "plate", "position": origin, "rotation": zero},
        doc,
    )
    doc = bench.step(
        "place_component",
        {"component_id": "cube", "position": origin, "rotation": zero},
        doc,
    )
    pair = interference(bench, doc)["pairs"][0]
    corner_cut = (
        5**2 - math.pi * 5**2 / 4
    )  # area the fillet removes from the 10 x 10 corner square
    assert pair["common_volume_mm3"] == pytest.approx(
        (100 - corner_cut) * 10, rel=1e-3
    )  # about 946.35, not 1000


def test_a_body_part_can_be_joined_like_a_primitive(bench):
    sketch = {
        "sketch_id": "s",
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(0), "y": mm(0)},
                "width": mm(10),
                "height": mm(10),
            }
        ],
        "constraints": [
            {"type": "fix", "a": {"geometry": 0, "part": "sw"}},
            {
                "type": "distance",
                "name": "w",
                "value": mm(10),
                "a": {"geometry": 0, "part": "bottom"},
            },
            {
                "type": "distance",
                "name": "h",
                "value": mm(10),
                "a": {"geometry": 0, "part": "left"},
            },
        ],
    }
    bench.ok("create_sketch", sketch, target="b0")
    bench.ok(
        "add_pad", {"feature_id": "pad", "sketch_id": "s", "length": mm(10)}, "b0", "pb"
    )
    bench.box("pa", 20, 20, 10)
    bench.ok("create_assembly", {}, target="asm_0")
    doc = bench.step(
        "insert_component",
        {"component_id": "block_a", "source_document": "pa", "grounded": True},
        "asm_0",
    )
    doc = bench.step(
        "insert_component", {"component_id": "block_b", "source_document": "pb"}, doc
    )
    zero = {"x": deg(0), "y": deg(0), "z": deg(0)}
    doc = bench.step(
        "place_component",
        {
            "component_id": "block_a",
            "position": {"x": mm(0), "y": mm(0), "z": mm(0)},
            "rotation": zero,
        },
        doc,
    )
    doc = bench.step(
        "add_joint",
        {
            "joint_id": "j1",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": TOP,
            "reference_b": BOTTOM,
        },
        doc,
    )
    b = component(bench.inspect(doc), "block_b")
    assert b["position_mm"] == pytest.approx([5, 5, 10], abs=0.01)


def test_a_grounded_component_without_a_stated_placement_fails_inspection(bench):
    bench.box("pa", 20, 20, 10)
    bench.ok("create_assembly", {}, target="asm_0")
    doc = bench.step(
        "insert_component",
        {"component_id": "block_a", "source_document": "pa", "grounded": True},
        "asm_0",
    )
    model = bench.inspect(doc)
    checks = {c["id"]: c for c in model["validation"]["checks"]}
    assert (
        checks["grounded_placed_block_a"]["status"] == "fail"
        and model["validation"]["status"] == "fail"
    )


def test_the_changed_source_part_is_noticed(bench):
    doc = stacked(bench)
    # a new document can never replace pa (never overwritten), so edit the file the way a revision restore would
    path = bench.workspace / "documents" / "pb.FCStd"
    path.write_bytes(path.read_bytes() + b"\0")
    result = bench.run("inspect_assembly", {}, doc)
    assert result.ok and any(w.code == "SOURCE_CHANGED" for w in result.warnings)
