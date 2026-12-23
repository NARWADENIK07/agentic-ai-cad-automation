"""F33 stage (d), real FreeCAD: center marks, notes, title block, view names and the left view.

Every export opens the saved .FCStd in a new process; positions are measured in the saved SVG by the test.
"""

from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET

import pytest

from common.errors import ErrorCode
from engineering.drawing_engine import plan_dimensions, read_dxf, read_pdf
from engineering.drawing_engine.pdf import pdf_text
from tests.adapters.test_drawing_detail_freecad import _export, _polylines
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run
from tests.adapters.test_hole_position_freecad import _solid
from tests.unit.test_drawing_annotations import FIELDS

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10 at the origin, center (60, 40), with a boss at the upper right.
#   through hole diameter 8 at (30, 20); blind hole diameter 6, 5 deep from the top, at (90, 30);
#   counterbore 12 / 6 at (60, 60), which the recognizer does not report;
#   side hole diameter 5 along X, 10 deep from the left face (x = 0), at y = 60, z = 5.
PART = (
    "box(120, 80, 10).fuse(box(20, 20, 30, V(100, 60, 0))).removeSplitter()"
    ".cut(cyl(4, 10, V(30, 20, 0))).cut(cyl(3, 5, V(90, 30, 5)))"
    ".cut(cyl(3, 10, V(60, 60, 0))).cut(cyl(6, 4, V(60, 60, 6)))"
    ".cut(cyl(2.5, 10, V(0, 60, 5), V(1, 0, 0)))"
)
MARKS = {"kind": "center_marks", "view_id": "top"}
NOTE = {"kind": "note", "text": "Break sharp edges 0.5 mm, Ø as drawn"}


def _view(view_id, direction, x, y):
    at = {"x": mm(x), "y": mm(y)}
    return {
        "view_id": view_id,
        "direction": direction,
        "show_hidden": False,
        "position": at,
    }


@pytest.fixture
def base(ex):  # noqa: F811
    """1:1 sheet, top view centered at (210, 180), with every planned dimension."""
    _solid(ex, "block", PART)
    sheet = {
        "sheet": "A3",
        "standard": "ISO",
        "projection": "third_angle",
        "scale": 1.0,
    }
    run(ex, "create_drawing", {"source_document": "block", **sheet}, None, "b0")
    run(ex, "add_view", _view("top", "top", 210, 180), "b0", "b1")
    shape = ex.execute("inspect_shape", {}, source_document="block").data
    doc = "b1"
    for i, d in enumerate(plan_dimensions(shape, ["top"]).dimensions):
        p = {"dimension_id": d.id, "view_id": "top", "kind": d.kind}
        p |= {"axis": d.axis} if d.axis else {}
        p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
        run(ex, "add_dimension", p, doc, f"dim{i}")
        doc = f"dim{i}"
    return doc


def _checks(out):
    report = out.data if out.ok else out.error.details
    return {c["id"]: c for c in report["validation"]["checks"]}


def _marks(path):
    """Center of every mark in sheet mm (Y up), read from the file."""
    ids = {
        g.get("id")
        for g in ET.parse(path).getroot().iter("{http://www.w3.org/2000/svg}g")
        if (g.get("id") or "").startswith("centermark_top-")
    }
    out = []
    for group in ids:
        centers = {
            (
                round((p[0][0] + p[1][0]) / 2, 3),
                round(297 - (p[0][1] + p[1][1]) / 2, 3),
            )
            for p in _polylines(path, group)
        }
        assert len(centers) == 1
        out.append(centers.pop())
    return sorted(out)


def test_center_marks_sit_on_the_holes_and_the_counterbore_is_listed(ex, base) -> None:  # noqa: F811
    done = run(ex, "add_annotation", MARKS, base, "c")
    assert len(done.data["annotation"]["holes"]) == 2
    out = _export(ex, "c", "marks")
    assert out.ok, out.error
    check = _checks(out)["view_top_center_marks"]
    assert check["status"] == "pass" and check["expected"] == {"marks": 2}
    # By hand: (210 + 30 - 60, 180 + 20 - 40) and (210 + 90 - 60, 180 + 30 - 40).
    path = ex.workspace_root / "exports" / "marks.svg"
    marks = _marks(path)
    assert len(marks) == 2
    for mark, by_hand in zip(marks, [(180.0, 160.0), (240.0, 170.0)], strict=True):
        assert mark == pytest.approx(by_hand, abs=1e-3)
    # The counterbore: both of its diameters are listed, and neither has a mark.
    holes = ex.execute("inspect_shape", {}, source_document="block").data["body"][
        "holes"
    ]
    counterbore = {
        f"top_hole_{k}_center_mark"
        for k, h in enumerate(holes)
        if h["center_mm"][:2] == pytest.approx([60, 60], abs=1e-6)
    }
    assert len(counterbore) == 2
    skipped = {s["id"]: s["reason"] for s in out.data["report"]["skipped"]}
    assert {k for k in skipped if "center_mark" in k} == counterbore
    assert all("does not confirm" in skipped[k] for k in counterbore)

    assert _export(ex, "c", "marks", "PDF").ok
    dxf = _export(ex, "c", "marks", "DXF")
    assert dxf.ok, dxf.error
    assert "DXF_OMITS_CENTER_MARKS" in [w.code for w in dxf.warnings]
    assert len(dxf.data["report"]["dxf_omitted_center_marks"]) == 2


def test_a_mark_the_runtime_places_wrongly_fails(ex, base, monkeypatch) -> None:  # noqa: F811
    """The runtime places a mark 0.1 mm off; the recognizer's centers catch it."""
    run(ex, "add_annotation", MARKS, base, "c")
    real = ex._run

    def moved(*args, **kwargs):
        out = real(*args, **kwargs)
        for v in (out.data or {}).get("drawing", {}).get("views", []):
            for mark in v.get("center_marks", [])[:1]:
                mark["center"] = [mark["center"][0] + 0.1, mark["center"][1]]
        return out

    monkeypatch.setattr(ex, "_run", moved)
    out = _export(ex, "c", "moved")
    assert not out.ok and out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    check = _checks(out)["view_top_center_marks"]
    assert check["status"] == "fail" and check["measured"]["misplaced"] == 1
    assert not (ex.workspace_root / "exports" / "moved.svg").exists()


def test_notes_and_title_block_are_in_every_saved_format(ex, base) -> None:  # noqa: F811
    run(ex, "add_annotation", NOTE, base, "n")
    run(ex, "set_title_block", {"fields": FIELDS}, "n", "t")
    text = f"1. {NOTE['text']}"
    svg = _export(ex, "t", "full")
    assert svg.ok, svg.error
    assert svg.data["report"]["titleblock_unfilled"] == ["approved_by"]
    checks = _checks(svg)
    assert checks["titleblock_fields"]["status"] == "pass"
    exports = ex.workspace_root / "exports"
    drawn = (exports / "full.svg").read_text(encoding="utf-8")
    assert text in drawn and "Part drawing" in drawn and "Not specified" in drawn
    pdf = _export(ex, "t", "full", "PDF")
    assert pdf.ok, pdf.error
    assert _checks(pdf)["pdf_vector_only"]["status"] == "pass"
    assert pdf_text(text) in read_pdf((exports / "full.pdf").read_bytes())["text"]
    dxf = _export(ex, "t", "full", "DXF")
    assert dxf.ok, dxf.error
    assert text in read_dxf((exports / "full.dxf").read_bytes()).texts


def test_notes_never_overlap_views(ex, base) -> None:  # noqa: F811
    # One note: views with their caption end at 276. The plate is 80 high: 240 + 40 + 6 is above that.
    run(ex, "add_view", _view("high", "top", 330, 240), base, "h")
    out = ex.execute("add_annotation", NOTE, source_document="h", document_name="x1")
    assert out.error.details["reason"] == "note_overlaps_view"
    assert out.error.details["views"] == ["high"]
    run(ex, "add_annotation", NOTE, base, "n")
    late = _view("high", "top", 330, 240)
    out = ex.execute("add_view", late, source_document="n", document_name="x2")
    assert out.error.details["reason"] == "note_overlaps_view"


def test_refusals_match_the_mock(ex, base) -> None:  # noqa: F811
    run(ex, "add_view", _view("front", "front", 210, 100), base, "f")
    run(ex, "add_view", _view("iso", "isometric", 340, 150), "f", "i")
    run(ex, "add_annotation", MARKS, "i", "c")
    for i, (view_id, reason) in enumerate(
        [
            ("front", "no_holes_to_mark"),
            ("iso", "view_not_plain"),
            ("top", "already_marked"),
        ]
    ):
        out = ex.execute(
            "add_annotation",
            {**MARKS, "view_id": view_id},
            source_document="c",
            document_name=f"r{i}",
        )
        assert out.error.details["reason"] == reason


def _read(ex, name):  # noqa: F811
    """Open the saved drawing in a new FreeCAD process and read its views."""
    script = ex.workspace_root / f"read_{name}.py"
    result = ex.workspace_root / f"read_{name}.json"
    source = ex.workspace_root / "documents" / f"{name}.FCStd"
    script.write_text(
        "import json\n"
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(source)!r})\n"
        "out = {}\n"
        "for o in doc.Objects:\n"
        "    if o.TypeId.startswith('TechDraw::DrawView') and hasattr(o, 'Direction'):\n"
        "        circles = []\n"
        "        for e in o.getVisibleEdges():\n"
        "            if type(e.Curve).__name__ == 'Circle' and e.isClosed():\n"
        "                c = e.Curve\n"
        "                circles.append([c.Center.x, -c.Center.y, c.Radius])\n"
        "        out[o.Name] = {'direction': list(o.Direction), 'x': list(o.XDirection),\n"
        "                       'edges': len(o.getVisibleEdges()), 'circles': circles}\n"
        f"open({str(result)!r}, 'w').write(json.dumps(out))\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the file it writes is the evidence, not the exit code
    )
    return json.loads(result.read_text(encoding="utf-8"))


def test_saved_view_objects_carry_guarded_names(ex, base) -> None:  # noqa: F811
    """Naming guard 6a: ``view_<id>`` survives a save and a reopen; ``detA`` never reaches FreeCAD."""
    long_id = "a" + "9_" * 15 + "z"
    run(ex, "add_view", _view(long_id, "front", 210, 100), base, "g")
    saved = _read(ex, "g")
    assert set(saved) == {"view_top", f"view_{long_id}"}
    assert all(v["edges"] > 0 for v in saved.values())
    real, started = ex.launcher, []

    class Counting:
        def __getattr__(self, name):
            started.append(name)
            return getattr(real, name)

    ex.launcher = Counting()
    out = ex.execute(
        "add_view",
        _view("detA", "front", 100, 100),
        source_document="g",
        document_name="bad",
    )
    assert out.error.details["problems"][0]["reason"] == "bad_object_name"
    assert started == []
    assert not (ex.workspace_root / "documents" / "bad.FCStd").exists()


def test_the_left_view_looks_from_the_left(ex, base) -> None:  # noqa: F811
    run(ex, "add_view", _view("left", "left", 90, 80), base, "l")
    saved = _read(ex, "l")["view_left"]
    assert saved["direction"] == pytest.approx([-1, 0, 0], abs=1e-9)
    assert saved["x"] == pytest.approx([0, -1, 0], abs=1e-9)
    # Seen from the left, +Y points left. The hole at y = 60 is 20 left of the middle (y = 40); the part is
    # 30 high with the boss, so z = 5 is 10 below the middle (z = 15).
    ((x, y, r),) = saved["circles"]
    assert (x, y, r) == pytest.approx((-20, -10, 2.5), abs=1e-3)
    # The app agrees, and its own check of the marks does too.
    run(ex, "add_annotation", {**MARKS, "view_id": "left"}, "l", "m")
    out = _export(ex, "m", "left")
    assert out.ok, out.error
    assert _checks(out)["view_left_center_marks"]["status"] == "pass"
    path = ex.workspace_root / "exports" / "left.svg"
    groups = [
        g.get("id")
        for g in ET.parse(path).getroot().iter("{http://www.w3.org/2000/svg}g")
        if (g.get("id") or "").startswith("centermark_left-")
    ]
    lines = [p for g in groups for p in _polylines(path, g)]
    for p in lines:
        mid = ((p[0][0] + p[1][0]) / 2, 297 - (p[0][1] + p[1][1]) / 2)
        assert mid == pytest.approx((70, 70), abs=0.01)
    assert len(lines) == 2
