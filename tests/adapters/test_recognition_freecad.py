"""Feature recognition v0 on imported solids (F22): it must be unsure rather than wrong. Marked ``freecad``.

The solids are built by a test-owned FreeCAD script, written to STEP, imported as history-free
documents and inspected through the executor, so recognition runs on what a user would import.
"""

import shutil
import subprocess
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor

pytestmark = pytest.mark.freecad

SCRIPT = """
import math, sys
import FreeCAD as App, Part
V = App.Vector
out = OUT
def box(): return Part.makeBox(120, 80, 10)
def cyl(r, h, x, y, z=0, d=V(0, 0, 1)): return Part.makeCylinder(r, h, V(x, y, z), d)
def plate():
    s = box()
    for x, y in [(10, 10), (110, 10), (10, 70), (110, 70)]:
        s = s.cut(cyl(4, 10, x, y))
    return s
def rect_wire(w, h, z):
    return Part.makePolygon([V(0, 0, z), V(w, 0, z), V(w, h, z), V(0, h, z), V(0, 0, z)])
shapes = {}
shapes["plate"] = plate()
shapes["box"] = box()
a = math.radians(3)
shapes["tilted"] = box().cut(cyl(3, 30, 60, 40, -5, V(math.sin(a), 0, math.cos(a))))
shapes["countersink"] = box().cut(cyl(3, 10, 60, 40)).cut(Part.makeCone(3, 6, 3, V(60, 40, 7), V(0, 0, 1)))
slot = Part.makeBox(30, 6, 10, V(45, 37, 0)).fuse(cyl(3, 10, 45, 40)).fuse(cyl(3, 10, 75, 40))
shapes["slot"] = box().cut(slot)
shapes["tapered"] = Part.makeSolid(Part.makeLoft([rect_wire(100, 60, 0), Part.makePolygon([V(5, 5, 10), V(95, 5, 10), V(95, 55, 10), V(5, 55, 10), V(5, 5, 10)])], True, True))
shapes["stepped"] = box().fuse(Part.makeBox(60, 40, 5, V(30, 20, 10)))
b1 = box()
shapes["top_fillet"] = b1.makeFillet(2, [e for e in b1.Edges if abs(e.BoundBox.ZMin - 10) < 1e-6 and abs(e.BoundBox.ZMax - 10) < 1e-6])
circle = Part.Wire(Part.makeCircle(30, V(60, 40, 0)))
shapes["loft"] = Part.makeSolid(Part.makeLoft([circle, rect_wire(40, 40, 30)], True, False))
shapes["perturbed"] = box().cut(cyl(3.0, 5, 60, 40)).cut(cyl(3.05, 5, 60, 40, 5))
shapes["counterbore"] = box().cut(cyl(3, 10, 60, 40)).cut(cyl(6, 4, 60, 40, 6))
b2 = box()
shapes["rounded"] = b2.makeFillet(5, [e for e in b2.Edges if abs(e.BoundBox.ZLength - 10) < 1e-6])
shapes["blind"] = box().cut(cyl(4, 6, 60, 40, 4))
doc = App.newDocument("S")
for name, shape in shapes.items():
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = shape
    Part.export([obj], out + name + ".step")
"""


@pytest.fixture(scope="module")
def lab():
    root = OUTPUT_DIR / "test_workspaces" / f"recog_{uuid.uuid4().hex}"
    (root / "files").mkdir(parents=True)
    ex = PrimitiveExecutor(root / "ws", timeout_seconds=120)
    script = root / "make_shapes.py"
    source = SCRIPT.replace("OUT", repr((root / "files").as_posix() + "/"))
    # FreeCAD swallows exceptions of a script it runs; keep the traceback so a failure is visible
    wrapped = "import traceback\ntry:\n" + "\n".join(
        "    " + line for line in source.splitlines()
    )
    wrapped += (
        "\nexcept BaseException:\n    open(%r, 'w').write(traceback.format_exc())\n"
        % (root / "error.txt").as_posix()
    )
    script.write_text(wrapped, encoding="utf-8")
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        check=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=180,
    )
    assert not (root / "error.txt").exists(), (root / "error.txt").read_text()
    yield ex, root / "files"
    shutil.rmtree(root, ignore_errors=True)


def recognized(lab, name):
    ex, files = lab
    imported = ex.import_geometry(files / f"{name}.step", name, "STEP")
    assert imported.ok, imported.error
    inspected = ex.execute("inspect_document", {}, source_document=name)
    assert inspected.ok, inspected.error
    assert inspected.data["provenance"]["feature_history"] == "none"
    assert inspected.data["features"] == []
    return inspected.data["recognized"]


def of(rec, kind):
    return [f for f in rec["features"] if f["type"] == kind]


def assert_invariants(rec):
    for f in rec["features"]:
        assert f["origin"] == "recognized_not_original"
        assert isinstance(f["fit_residual_mm"], float)
        if f["confidence"] == "high":
            assert f["fit_residual_mm"] <= 0.01
    assert "not the original design" in rec["note"]


def test_flagship_plate_keeps_high_confidence(lab):
    rec = recognized(lab, "plate")
    assert_invariants(rec)
    holes = of(rec, "hole")
    assert len(holes) == 4 and all(
        h["confidence"] == "high" and h["diameter_mm"] == pytest.approx(8, abs=0.01)
        for h in holes
    )
    (ext,) = of(rec, "extrusion")
    assert (
        ext["confidence"] == "high"
        and ext["axis"] == [0.0, 0.0, 1.0]
        and ext["length_mm"] == pytest.approx(10, abs=0.01)
    )
    assert not ext["axis_ambiguous"] and rec["unrecognized"]["face_count"] == 0


def test_plain_block_is_an_ambiguous_extrusion_so_low(lab):
    rec = recognized(lab, "box")
    (ext,) = of(rec, "extrusion")
    assert (
        ext["confidence"] == "low"
        and ext["axis_ambiguous"]
        and len(ext["alternative_axes"]) == 2
    )


def test_tilted_hole_reports_its_real_axis_and_no_extrusion(lab):
    rec = recognized(lab, "tilted")
    assert_invariants(rec)
    (hole,) = of(rec, "hole")
    # an exact fit stays confident: only a real uncertainty (see the perturbed and countersink cases) lowers it
    assert hole["confidence"] == "high" and hole["fit_residual_mm"] == 0.0
    assert hole["axis_aligned"] is False and abs(hole["axis"][0]) == pytest.approx(
        0.0523, abs=0.002
    )
    assert of(rec, "extrusion") == []


def test_countersink_caps_confidence_and_leaves_the_cone_unrecognized(lab):
    rec = recognized(lab, "countersink")
    (hole,) = of(rec, "hole")
    assert hole["confidence"] == "low" and any("cone" in n for n in hole["notes"])
    assert (
        rec["unrecognized"]["by_surface"].get("Cone", 0) >= 1
        and of(rec, "extrusion") == []
    )


def test_slot_is_not_a_hole(lab):
    rec = recognized(lab, "slot")
    assert of(rec, "hole") == []
    assert any(
        "partial cylinder" in r["reason"] for r in rec["unrecognized"]["reasons"]
    )
    # the slot is part of the profile, so the extrusion explains its faces; it is still never a hole
    assert len(of(rec, "extrusion")) == 1


def test_stepped_and_counterbored_bores_are_not_holes(lab):
    rec = recognized(lab, "counterbore")
    assert of(rec, "hole") == []
    assert any("stepped" in r["reason"] for r in rec["unrecognized"]["reasons"])


@pytest.mark.parametrize("name", ["tapered", "stepped", "top_fillet"])
def test_not_an_extrusion_means_no_extrusion(lab, name):
    rec = recognized(lab, name)
    assert_invariants(rec)
    assert of(rec, "extrusion") == []
    assert all(
        f["confidence"] != "high" for f in rec["features"] if f["type"] == "extrusion"
    )
    assert rec["unrecognized"]["face_count"] > 0


def test_free_form_solid_recognizes_nothing(lab):
    rec = recognized(lab, "loft")
    assert (
        rec["features"] == []
        and rec["unrecognized"]["face_count"] == rec["faces_total"]
    )


def test_perturbed_radius_is_downgraded_to_low(lab):
    rec = recognized(lab, "perturbed")
    (hole,) = of(rec, "hole")
    assert hole["confidence"] == "low" and hole["fit_residual_mm"] == pytest.approx(
        0.05, abs=0.005
    )
    assert_invariants(rec)


def test_blind_hole_bottom_is_explained(lab):
    rec = recognized(lab, "blind")
    (hole,) = of(rec, "hole")
    assert hole["depth_mm"] == pytest.approx(6, abs=0.01) and any(
        "blind" in n for n in hole["notes"]
    )
    assert (
        of(rec, "extrusion") == []
    )  # the bottom is a second flat face parallel to the ends


def test_rounded_vertical_corners_are_still_an_extrusion(lab):
    rec = recognized(lab, "rounded")
    (ext,) = of(rec, "extrusion")
    assert ext["axis"] == [0.0, 0.0, 1.0] and ext["confidence"] == "high"
