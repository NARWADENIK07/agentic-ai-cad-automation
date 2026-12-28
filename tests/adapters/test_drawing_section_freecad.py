"""F33 stage (b), real FreeCAD: section views read back from the saved output (D-047 addendum 1).

The export opens the saved .FCStd in a new process, and the areas are measured in the saved SVG. The part
is not symmetric: a wing in front of the cut plane and a tall boss behind it, so a section that kept the
wrong half, or was placed by the whole part's box, does not pass.
"""

from __future__ import annotations

import subprocess

import pytest

from common.errors import ErrorCode
from engineering.drawing_engine import DrawingModel, render_svg, section_checks
from engineering.drawing_engine.dxf import read_dxf
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10 at the origin. Cut plane y = 40.
#   blind hole diameter 8, depth 6 from the top, at (30, 40)
#   through hole diameter 6 at (90, 40)
#   through hole diameter 10 at (60, 65), behind the plane
#   boss 20 x 20 x 30 at x 100..120, y 60..80, behind the plane
#   wing 30 x 10 x 25 at x -30..0, y 0..10, in front of the plane
SCRIPT = """
import FreeCAD as App, Part
V = App.Vector
s = Part.makeBox(120, 80, 10)
s = s.fuse(Part.makeBox(20, 20, 30, V(100, 60, 0)))
s = s.fuse(Part.makeBox(30, 10, 25, V(-30, 0, 0))).removeSplitter()
s = s.cut(Part.makeCylinder(4, 6, V(30, 40, 4)))
s = s.cut(Part.makeCylinder(3, 10, V(90, 40, 0)))
s = s.cut(Part.makeCylinder(5, 10, V(60, 65, 0)))
doc = App.newDocument("part")
o = doc.addObject("Part::Feature", "Block")
o.Shape = s
doc.saveAs(%r)
"""
# By hand: the plate's cross-section less the two holes the plane passes through.
CUT_AREA = 120 * 10 - 8 * 6 - 6 * 10
BLIND, THROUGH = 8.0, 6.0


@pytest.fixture
def part(ex):  # noqa: F811
    target = ex.workspace_root / "documents" / "block.FCStd"
    target.parent.mkdir(parents=True, exist_ok=True)
    script = ex.workspace_root / "block.py"
    script.write_text(SCRIPT % str(target), encoding="utf-8")
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence, not the exit code
    )
    assert target.is_file()
    return "block"


def _at(x, y):
    return {"x": mm(x), "y": mm(y)}


def _holes(ex, part):  # noqa: F811
    """Diameter -> hole index, from the same measurement the runtime uses."""
    holes = ex.execute("inspect_shape", {}, source_document=part).data["body"]["holes"]
    return {round(h["diameter_mm"], 3): i for i, h in enumerate(holes)}


def _section(view_id, hole_index, axis="y", base="top", label="A"):
    return {
        "view_id": view_id,
        "base_view": base,
        "cut": {"hole_index": hole_index, "axis": axis},
        "label": label,
        "position": _at(210, 70),
    }


@pytest.fixture
def drawing(ex, part):  # noqa: F811
    """Top view with every planned dimension, section A-A through both holes, and both depths."""
    from engineering.drawing_engine import plan_dimensions

    holes = _holes(ex, part)
    run(
        ex,
        "create_drawing",
        {
            "source_document": part,
            "sheet": "A3",
            "standard": "ISO",
            "projection": "third_angle",
            "scale": 1.0,
        },
        None,
        "d0",
    )
    top = {"view_id": "top", "direction": "top", "show_hidden": False}
    run(ex, "add_view", {**top, "position": _at(210, 200)}, "d0", "d1")
    run(ex, "add_section_view", _section("sec_a", holes[BLIND]), "d1", "d2")
    doc, steps = "d2", []
    shape = ex.execute("inspect_shape", {}, source_document=part).data
    for d in plan_dimensions(shape, ["top"]).dimensions:
        p = {"dimension_id": d.id, "view_id": "top", "kind": d.kind}
        p |= {"axis": d.axis} if d.axis else {}
        p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
        steps.append(p)
    for name, dia in (("depth_blind", BLIND), ("depth_through", THROUGH)):
        steps.append(
            {
                "dimension_id": name,
                "view_id": "sec_a",
                "kind": "depth",
                "hole_index": holes[dia],
            }
        )
    for i, p in enumerate(steps):
        run(ex, "add_dimension", p, doc, f"s{i}")
        doc = f"s{i}"
    return doc


def test_section_through_a_blind_and_a_through_hole(ex, drawing) -> None:  # noqa: F811
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "sec"}, source_document=drawing
    )
    assert out.ok, out.error
    check = {c["id"]: c for c in out.data["validation"]["checks"]}[
        "section_sec_a_hatch_area"
    ]
    assert check["status"] == "pass", check
    # Hand value, slice, hatch in the file and TechDraw's own edges in the file.
    assert check["expected"] == pytest.approx(CUT_AREA, rel=1e-4)
    assert check["measured"]["hatch"] == pytest.approx(CUT_AREA, rel=1e-3)
    assert check["measured"]["edges"] == pytest.approx(CUT_AREA, rel=1e-3)
    assert check["measured"]["hatch_lines"] > 20
    svg = (ex.workspace_root / "exports" / "sec.svg").read_text(encoding="utf-8")
    for group in ("cutline_sec_a", "hatch_sec_a", "hatch_sec_a_outline"):
        assert f'id="{group}"' in svg
    assert ">A-A</text>" in svg and svg.count(">A</text>") == 2
    dims = {d["id"]: d for d in out.data["report"]["dimensions"]}
    assert dims["depth_blind"]["value_mm"] == pytest.approx(6.0, abs=0.01)
    assert dims["depth_through"]["value_mm"] == pytest.approx(10.0, abs=0.01)
    assert ">6.00</text>" in svg
    ids = {c["id"] for c in out.data["validation"]["checks"]}
    assert {"dimension_value_depth_blind", "dimension_geometry_depth_blind"} <= ids


def test_a_wrong_hatch_or_a_wrong_slice_fails_on_the_real_drawing(ex, drawing) -> None:  # noqa: F811
    """Negative test on data FreeCAD returned for the saved drawing, rendered and read back."""
    raw = {}
    original = ex._finish_export_drawing

    def keep(envelope, params, diag):
        raw.update(envelope.data["drawing"])
        return original(envelope, params, diag)

    ex._finish_export_drawing = keep
    assert ex.execute(
        "export_drawing", {"format": "SVG", "name": "good"}, source_document=drawing
    ).ok
    model = DrawingModel.model_validate(raw)

    def check(**change):
        views = [
            v.model_copy(update=change) if v.kind == "section" else v
            for v in model.views
        ]
        bad = model.model_copy(update={"views": views})
        (c,) = section_checks(render_svg(bad).encode(), bad)
        return c

    assert check()["status"] == "pass"
    sec = next(v for v in model.views if v.kind == "section")
    # One hatched part left out.
    short = check(hatch=sec.hatch[:-1])
    assert short["status"] == "fail" and "hatch" in short["message"]
    # Hatch and expected area wrong together, as when the slice itself is wrong: only the edges catch it.
    filled = [[(-60.0, -15.0), (60.0, -15.0), (60.0, -5.0), (-60.0, -5.0)]]
    both = check(hatch=filled, expected_cut_area_mm2=1200.0)
    assert both["measured"]["hatch"] == pytest.approx(1200.0)
    assert both["status"] == "fail"
    assert "edges do not match the slice" in both["message"]


def test_a_wrong_hatch_fails_the_export_and_leaves_no_file(ex, drawing) -> None:  # noqa: F811
    original = ex._finish_export_drawing

    def spoil(envelope, params, diag):
        for v in envelope.data["drawing"]["views"]:
            if v.get("kind") == "section":
                v["hatch"] = v["hatch"][:-1]
        return original(envelope, params, diag)

    ex._finish_export_drawing = spoil
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "bad"}, source_document=drawing
    )
    assert not out.ok and out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    assert out.error.details["failed_checks"] == ["section_sec_a_hatch_area"]
    assert not (ex.workspace_root / "exports" / "bad.svg").exists()


def test_pdf_and_dxf_of_a_section_drawing(ex, drawing) -> None:  # noqa: F811
    for fmt in ("PDF", "DXF"):
        out = ex.execute(
            "export_drawing", {"format": fmt, "name": "x"}, source_document=drawing
        )
        assert out.ok, out.error
    facts = read_dxf((ex.workspace_root / "exports" / "x.dxf").read_bytes())
    assert facts.entities > 0


def test_cuts_that_make_no_sense_are_refused(ex, part, drawing) -> None:  # noqa: F811
    hole = _holes(ex, part)[BLIND]
    cases = [
        (_section("sec_b", hole, axis="z", label="B"), "cut_not_along_hole"),
        (_section("sec_b", hole, base="sec_a", label="B"), "base_view_not_edge_on"),
        (_section("sec_b", hole), "label_used"),
    ]
    for i, (params, reason) in enumerate(cases):
        out = ex.execute(
            "add_section_view",
            params,
            source_document=drawing,
            document_name=f"no{i}",
        )
        assert not out.ok and out.error.details["reason"] == reason
    on_top = {
        "dimension_id": "dd",
        "view_id": "top",
        "kind": "depth",
        "hole_index": hole,
    }
    out = ex.execute(
        "add_dimension", on_top, source_document=drawing, document_name="no9"
    )
    assert out.error.details["reason"] == "kind_not_on_this_view"


def test_two_bores_on_one_axis_never_give_a_false_depth(ex) -> None:  # noqa: F811
    """Flanges bored 5 deep (z 0..5) and 10 deep (z 10..20). Until CH-2 (D-089) they were measured as one hole
    "10 deep from z = 0", with air in that length, and its depth was refused. Now each bore shows its own depth."""
    from tests.adapters.test_hole_position_freecad import _solid

    holes = _solid(
        ex,
        "flanges",
        "box(60, 40, 5).fuse(box(60, 40, 10, V(0, 0, 10))).fuse(box(5, 40, 20))"
        ".cut(cyl(3, 5, V(30, 20, 0))).cut(cyl(3, 10, V(30, 20, 10)))",
    )
    assert [h["depth_mm"] for h in holes] == pytest.approx([5, 10])
    sheet = {
        "sheet": "A3",
        "standard": "ISO",
        "projection": "third_angle",
        "scale": 1.0,
    }
    run(ex, "create_drawing", {"source_document": "flanges", **sheet}, None, "f0")
    top = {"view_id": "top", "direction": "top", "show_hidden": False}
    run(ex, "add_view", {**top, "position": _at(210, 200)}, "f0", "f1")
    run(ex, "add_section_view", _section("sec_a", 0), "f1", "f2")
    for k, value in enumerate((5, 10)):
        depth = {"dimension_id": f"d{k}", "view_id": "sec_a", "kind": "depth", "hole_index": k}  # fmt: skip
        out = run(ex, "add_dimension", depth, f"f{k + 2}", f"f{k + 3}")
        assert out.data["dimension"]["value_mm"] == pytest.approx(value, abs=1e-3)
