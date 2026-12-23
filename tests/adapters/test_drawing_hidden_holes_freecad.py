"""Real FreeCAD: a hole drilled from the underside is a declared, reported skip (F33 stage e, D-050).

Every step is its own FreeCAD process, so each export reads the saved drawing back.
"""

from __future__ import annotations

import pytest

from cad_engine.executor import primitives
from engineering.drawing_engine import hidden_hole_checks, plan_dimensions
from tests.adapters.test_drawing_concentric_freecad import FROM_BELOW, _top_view
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

# Bores into a block 40 x 40 x 40, one per side, and one through along Z. Name: (solid, open sides).
BLOCK = "box(40, 40, 40)"
SIDES = {
    "+x": f"{BLOCK}.cut(cyl(3, 10, V(30, 20, 20), V(1, 0, 0)))",
    "-x": f"{BLOCK}.cut(cyl(3, 10, V(0, 20, 20), V(1, 0, 0)))",
    "+y": f"{BLOCK}.cut(cyl(3, 10, V(20, 30, 20), V(0, 1, 0)))",
    "-y": f"{BLOCK}.cut(cyl(3, 10, V(20, 0, 20), V(0, 1, 0)))",
    "+z": f"{BLOCK}.cut(cyl(3, 10, V(20, 20, 30)))",
    "-z": f"{BLOCK}.cut(cyl(3, 10, V(20, 20, 0)))",
    "+z,-z": f"{BLOCK}.cut(cyl(3, 40, V(20, 20, 0)))",
}


def _draw_plan(ex) -> str:  # noqa: F811
    """Draw every planned dimension on the top view ``v``. Returns the last document."""
    part = ex.execute("inspect_shape", {}, source_document="part").data
    doc = "v"
    for i, d in enumerate(plan_dimensions(part, ["top"]).dimensions):
        p = {"dimension_id": d.id, "view_id": "top", "kind": d.kind}
        p |= {"axis": d.axis} if d.axis else {}
        p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
        run(ex, "add_dimension", p, doc, f"dim{i}")
        doc = f"dim{i}"
    return doc


@pytest.mark.parametrize("sides", SIDES)
def test_the_open_sides_are_measured_on_the_solid(ex, sides) -> None:  # noqa: F811
    (hole,) = _solid(ex, "part", SIDES[sides])
    assert sorted(hole["visible_from"]) == sorted(sides.split(","))


def test_a_hole_from_the_underside_is_skipped_reported_and_checked(
    ex,  # noqa: F811
    monkeypatch,
) -> None:
    index = _top_view(ex, FROM_BELOW)
    bore, hidden = index[6.0], index[12.0]
    caught = {}

    def keep(svg, model, source):
        caught.update(svg=svg, model=model, source=source)
        return hidden_hole_checks(svg, model, source)

    monkeypatch.setattr(primitives, "hidden_hole_checks", keep)
    doc = _draw_plan(ex)
    for fmt in ("SVG", "PDF", "DXF"):
        out = ex.execute(
            "export_drawing", {"format": fmt, "name": "x"}, source_document=doc
        )
        assert out.ok, (fmt, out.error)
        skipped = {s["id"]: s["reason"] for s in out.data["report"]["skipped"]}
        assert "section view" in skipped[f"hole_{hidden}"]
        assert f"hole_{bore}" not in skipped
        checks = {c["id"]: c["status"] for c in out.data["validation"]["checks"]}
        assert checks[f"hole_{hidden}_hidden"] == "pass"
        codes = [w.code for w in out.warnings]
        assert "DRAWING_OMITS_HOLES" in codes
        assert ("DXF_OMITS_TITLE_BLOCK" in codes) == (fmt == "DXF")

    # The same saved drawing with a wrong declaration: the 6 mm bore, which TechDraw does draw.
    source = caught["source"]
    holes = [dict(h) for h in source["body"]["holes"]]
    holes[hidden]["diameter_mm"] = 6.0
    wrong = {**source, "body": {**source["body"], "holes": holes}}
    (check,) = hidden_hole_checks(caught["svg"], caught["model"], wrong)
    assert check["id"] == f"hole_{hidden}_hidden" and check["status"] == "fail"


def test_an_undeclared_missing_dimension_still_fails(ex) -> None:  # noqa: F811
    """Only the view, no dimensions: the hidden hole is excused, the bore and the overall sizes are not."""
    index = _top_view(ex, FROM_BELOW)
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "x"}, source_document="v"
    )
    assert not out.ok
    failed = out.error.details["failed_checks"]
    assert f"dimension_present_hole_{index[6.0]}_d" in failed
    assert "dimension_present_overall_x" in failed
    assert not [f for f in failed if f"hole_{index[12.0]}" in f]
