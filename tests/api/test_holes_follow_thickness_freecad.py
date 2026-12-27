"""CH-8-HOLES-FIXED on real FreeCAD: through holes stay open when the thickness of a plate changes.

A plate of 120 x 80 mm with four 8 mm through holes is 10 mm thick and becomes 12 or 8 mm. Everything is measured
on a file that was opened again, not taken from the answer of the change.
"""

from __future__ import annotations

import math
import re
import shutil
import uuid
from pathlib import Path

import pytest
from api_support import Api
from changes_chat import PLATE, Chat
from test_changes_freecad import reinspect

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig, DocumentRef, ExportRequest
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.change_intelligence import ChangeSpec, run_dry_run
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad

LENGTH, WIDTH, DIAMETER, HOLES = 120.0, 80.0, 8.0, 4
CORNERS = [(10.0, 10.0), (10.0, 70.0), (110.0, 10.0), (110.0, 70.0)]
THICKNESS = pytest.mark.parametrize(
    "thickness", [12.0, 8.0], ids=["10-to-12", "10-to-8"]
)


@pytest.fixture
def folder():  # noqa: ANN201
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def problems(inspection: dict, thickness: float) -> list[str]:
    """Everything that is wrong with the plate, so that a red test shows all of it at once."""
    body, found = inspection["body"], []
    size = body["bounding_box_mm"]["size"]
    if size != pytest.approx([LENGTH, WIDTH, thickness], abs=0.01):
        found.append(f"size {size}, expected thickness {thickness}")
    holes = body["holes"]
    centers = sorted((h["center_mm"][0], h["center_mm"][1]) for h in holes)
    if len(holes) != HOLES or any(
        c != pytest.approx(want, abs=0.01)
        for c, want in zip(centers, CORNERS, strict=False)
    ):
        found.append(f"holes at {centers}")
    if any(abs(h["diameter_mm"] - DIAMETER) > 0.01 for h in holes):
        found.append(f"diameters {[h['diameter_mm'] for h in holes]}")
    # a hole that goes through is as deep as the plate is thick
    if any(abs(h["depth_mm"] - thickness) > 0.01 for h in holes):
        found.append(
            f"holes are {[h['depth_mm'] for h in holes]} mm deep in a {thickness} mm plate"
        )
    # material that covers a hole shows in the volume, whatever the hole says about itself
    area = LENGTH * WIDTH - HOLES * math.pi * (DIAMETER / 2) ** 2
    if body["volume_mm3"] != pytest.approx(area * thickness, rel=1e-4):
        extra = body["volume_mm3"] - area * thickness
        found.append(
            f"volume {body['volume_mm3']:.1f} mm3, expected {area * thickness:.1f} ({extra:+.1f})"
        )
    return found


@THICKNESS
def test_through_holes_stay_open_in_the_trial_run(folder: Path, thickness: float):
    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    run(ex, "add_hole", hole_params(), build_plate(ex), "holed")
    adapter = FreeCADAdapter(executor=ex)
    assert adapter.connect(AdapterConfig(workspace_root=folder.as_posix())).ok
    spec = ChangeSpec(
        document="plate",
        feature_id="base_pad",
        parameter="length",
        new_value_mm=thickness,
    )
    dry = run_dry_run(adapter, ex._document_path("holed"), spec, "t1")
    assert dry.report.outcome == "ok", dry.report.error
    after = adapter.inspect_document(DocumentRef(name=dry.document))
    assert problems(after.data, thickness) == []


@THICKNESS
def test_through_holes_stay_open_in_the_saved_revision(folder: Path, thickness: float):
    (folder / "api").mkdir()
    api = Api(folder / "api", adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        chat = Chat(api, api.project())
        plate = chat.make(PLATE)
        assert problems(reinspect(folder, chat.file(plate)), 10.0) == []
        done = chat.approve(
            chat.say(f"Make the plate {thickness:g} mm thick.", {"fields": []})
        )
        assert done["error"] is None, done["error"]
        assert problems(reinspect(folder, chat.file(plate)), thickness) == []
        assert problems(reinspect(folder, chat.file(plate, 0)), 10.0) == []
    finally:
        api.runtime.close()


# ------------------------------------------------ holes that do not go all the way through (D-073, option A)
NOW_THROUGH = "The holes of mount_holes did not go through the part before. After this change they do."
NOT_THROUGH = "The holes of mount_holes went through the part before. After this change they do not."


def changed_plate(folder: Path, hole: dict, thickness: float) -> tuple[dict, list]:
    """Drill ``hole`` in the 10 mm plate, change the thickness, measure the file again. Also the report's warnings."""
    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    params = hole_params(**hole)
    if "depth" in hole:
        del params["through_all"]
    run(ex, "add_hole", params, build_plate(ex), "holed")
    adapter = FreeCADAdapter(executor=ex)
    assert adapter.connect(AdapterConfig(workspace_root=folder.as_posix())).ok
    spec = ChangeSpec(
        document="plate",
        feature_id="base_pad",
        parameter="length",
        new_value_mm=thickness,
    )
    dry = run_dry_run(adapter, ex._document_path("holed"), spec, "t1")
    assert dry.report.outcome == "ok", dry.report.error
    after = adapter.inspect_document(DocumentRef(name=dry.document))
    return after.data, [(w["code"], w["message"]) for w in dry.report.warnings]


def hole_problems(inspection: dict, thickness: float, low: float, high: float):  # noqa: ANN201
    """What is wrong when all four holes should run from height ``low`` to ``high`` (mm above the bottom face)."""
    body, found = inspection["body"], []
    size = body["bounding_box_mm"]["size"]
    if size != pytest.approx([LENGTH, WIDTH, thickness], abs=0.01):
        found.append(f"size {size}, expected thickness {thickness}")
    holes = body["holes"]
    if len(holes) != HOLES:
        found.append(f"{len(holes)} holes, expected {HOLES}")
    depths = [h["depth_mm"] for h in holes]
    if any(abs(d - (high - low)) > 0.01 for d in depths):
        found.append(f"depths {depths}, expected {high - low}")
    starts = [h["center_mm"][2] for h in holes]
    if any(abs(z - low) > 0.01 for z in starts):
        found.append(f"holes start at height {starts}, expected {low}")
    want = [s for s, on in (("+z", high == thickness), ("-z", low == 0)) if on]
    seen = [h["visible_from"] for h in holes]
    if any(s != want for s in seen):
        found.append(f"open at {seen}, expected {want}")
    removed = HOLES * math.pi * (DIAMETER / 2) ** 2 * (high - low)
    volume = LENGTH * WIDTH * thickness - removed
    if body["volume_mm3"] != pytest.approx(volume, rel=1e-4):
        found.append(f"volume {body['volume_mm3']:.1f} mm3, expected {volume:.1f}")
    return found


@pytest.mark.parametrize(
    ("depth", "thickness", "low", "warnings"),
    [
        (5.0, 12.0, 7.0, []),
        (5.0, 8.0, 3.0, []),
        (5.0, 4.0, 0.0, [("HOLE_END_CHANGED", NOW_THROUGH)]),
        (10.0, 12.0, 2.0, [("HOLE_END_CHANGED", NOT_THROUGH)]),
    ],
    ids=["5-deep-at-12", "5-deep-at-8", "5-deep-at-4", "10-deep-at-12"],
)
def test_a_hole_with_a_depth_keeps_it_from_the_top_face(
    folder: Path, depth: float, thickness: float, low: float, warnings: list
):
    hole = {"depth": {"value": depth, "unit": "mm"}}
    after, said = changed_plate(folder, hole, thickness)
    wrong = hole_problems(after, thickness, low, thickness)
    if said != warnings:
        wrong.append(f"warnings {said}, expected {warnings}")
    assert wrong == []


def test_a_cut_at_another_height_does_not_move(folder: Path):
    """Holes that start 4 mm above the bottom and go down: the top face is not theirs, so the old warning stays."""
    hole = {"placement": {"plane": "XY", "plane_offset": {"value": 4, "unit": "mm"}}}
    after, said = changed_plate(folder, hole, 12.0)
    assert hole_problems(after, 12.0, 0.0, 4.0) == []
    assert [code for code, _ in said] == ["SKETCH_PLANE_NOT_FOLLOWING"]
    assert "mount_holes_sketch" in said[0][1]


def test_the_result_names_the_sketch_that_moved(folder: Path):
    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    run(ex, "add_hole", hole_params(), build_plate(ex), "holed")
    twelve = {"value": 12, "unit": "mm"}
    change = {"feature_id": "base_pad", "parameter": "length", "value": twelve}
    done = run(ex, "modify_parameter", change, "holed", "taller")
    assert done.data["moved_sketches"] == [
        {"sketch_id": "mount_holes_sketch", "from_mm": 10.0, "to_mm": 12.0}
    ]
    checks = {c["id"]: c for c in done.data["validation"]["checks"]}
    check = checks["sketch_on_face_mount_holes_sketch"]
    assert check["status"] == "pass" and check["expected"] == 12.0
    assert check["measured"] == pytest.approx(12.0, abs=0.01)


def test_a_hole_in_another_pad_of_the_same_height_stays(folder: Path):
    """A second block, 10 mm high like the plate, stands beside it with a 5 mm deep hole. Only the plate changes."""

    def mm(value: float) -> dict:
        return {"value": value, "unit": "mm"}

    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    block = {
        "sketch_id": "block_sketch",
        "plane": "XY",
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(120), "y": mm(0)},
                "width": mm(40),
                "height": mm(80),
            }
        ],
        "constraints": [],
    }
    run(ex, "create_sketch", block, build_plate(ex), "s2")
    pad = {"feature_id": "block_pad", "sketch_id": "block_sketch", "length": mm(10)}
    run(ex, "add_pad", pad, "s2", "two")
    hole = hole_params(positions=[{"x": mm(140), "y": mm(40)}], depth=mm(5))
    del hole["through_all"]
    run(ex, "add_hole", hole, "two", "drilled")
    change = {"feature_id": "base_pad", "parameter": "length", "value": mm(12)}
    done = run(ex, "modify_parameter", change, "drilled", "taller")
    assert "moved_sketches" not in done.data
    assert [w.code for w in done.warnings] == ["SKETCH_PLANE_NOT_FOLLOWING"]
    body = run(ex, "inspect_document", {}, "taller", None).data["body"]
    assert [(h["center_mm"][2], h["depth_mm"]) for h in body["holes"]] == [
        (pytest.approx(5.0, abs=0.01), pytest.approx(5.0, abs=0.01))
    ]
    volume = 120 * 80 * 12 + 40 * 80 * 10 - math.pi * 4**2 * 5
    assert body["volume_mm3"] == pytest.approx(volume, rel=1e-4)


@pytest.mark.parametrize(
    ("depth", "low", "warnings"),
    [
        (5.0, 7.0, []),
        (
            10.0,
            2.0,
            [
                (
                    "HOLE_END_CHANGED",
                    "The cut slot_cut went through the part before. After this change it does not.",
                )
            ],
        ),
    ],
    ids=["5-deep", "10-deep"],
)
def test_a_rectangular_cut_follows_from_10_to_12(
    folder: Path, depth: float, low: float, warnings: list
):
    """A 20 x 10 mm pocket in the top face. Its corners are read from the exported solid, not from the settings."""

    def mm(value: float) -> dict:
        return {"value": value, "unit": "mm"}

    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    slot = {
        "sketch_id": "slot_sketch",
        "plane_offset": mm(10),
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(50), "y": mm(30)},
                "width": mm(20),
                "height": mm(10),
            }
        ],
    }
    run(ex, "create_sketch", slot, build_plate(ex), "s2")
    cut = {"feature_id": "slot_cut", "sketch_id": "slot_sketch", "length": mm(depth)}
    run(ex, "add_pocket", cut, "s2", "slotted")
    change = {"feature_id": "base_pad", "parameter": "length", "value": mm(12)}
    done = run(ex, "modify_parameter", change, "slotted", "taller")
    body = run(ex, "inspect_document", {}, "taller", None).data["body"]
    assert body["bounding_box_mm"]["size"] == pytest.approx([120, 80, 12], abs=0.01)
    volume = 120 * 80 * 12 - 20 * 10 * depth
    assert body["volume_mm3"] == pytest.approx(volume, rel=1e-4)
    corners = sorted(z for x, y, z in step_points(ex, "taller") if (x, y) == (50, 30))
    assert corners == [low, 12.0]
    assert [(w.code, w.message) for w in done.warnings] == warnings


def step_points(ex: PrimitiveExecutor, document: str) -> set[tuple[float, ...]]:
    """The corner points (mm) of the solid of a document, read from its STEP export."""
    adapter = FreeCADAdapter(executor=ex)
    folder = ex._document_path(document).parent
    assert adapter.connect(AdapterConfig(workspace_root=folder.as_posix())).ok
    request = ExportRequest(document=DocumentRef(name=document), target_format="STEP")
    done = adapter.export_document(request)
    assert done.ok, done.error
    text = Path(done.data["file"]).read_text(encoding="utf-8").replace("\n", "")
    points = dict(
        re.findall(r"#(\d+)\s*=\s*CARTESIAN_POINT\('[^']*',\(([^)]*)\)\)", text)
    )
    used = re.findall(r"VERTEX_POINT\('[^']*',#(\d+)\)", text)
    return {tuple(round(float(v), 3) + 0.0 for v in points[n].split(",")) for n in used}
