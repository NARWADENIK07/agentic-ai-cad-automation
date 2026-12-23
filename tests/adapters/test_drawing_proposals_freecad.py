"""Real FreeCAD: a proposed section can be drawn exactly as proposed (F33 Step 4 part 3).

The proposals named the front view as the base of a cut along y, which that view cannot show, and cut every
hole along y, also one that runs along y. FreeCAD's runtime refused both.
"""

from __future__ import annotations

import pytest

from common.errors import ErrorCode
from engineering.drawing_engine import plan_dimensions
from engineering.drawing_engine.proposals import propose_views
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_drawing_hidden_holes_freecad import SIDES
from tests.adapters.test_features_freecad import mm, run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

BLIND = [s for s in SIDES if "," not in s]


def _at(x: float, y: float) -> dict:
    return {"x": mm(x), "y": mm(y)}


def _drawing(ex, view: str) -> str:  # noqa: F811
    """An A3 sheet of ``part`` with one plain view, named like its direction. Returns the document."""
    sheet = {
        "source_document": "part", "sheet": "A3", "standard": "ISO",
        "projection": "third_angle", "scale": 1.0,
    }  # fmt: skip
    run(ex, "create_drawing", sheet, None, "d0")
    params = {"view_id": view, "direction": view, "show_hidden": False}
    run(ex, "add_view", {**params, "position": _at(150, 180)}, "d0", "d1")
    return "d1"


def _section(cut: str, base: str, hole_index: int = 0) -> dict:
    return {
        "view_id": "sec_a", "base_view": base, "label": "A", "position": _at(300, 180),
        "cut": {"hole_index": hole_index, "axis": cut},
    }  # fmt: skip


@pytest.mark.parametrize("side", BLIND)
def test_the_proposed_section_of_a_blind_hole_is_drawn_and_passes(ex, side) -> None:  # noqa: F811
    """Block 40 x 40 x 40 with a bore of 6 mm, 10 deep, from each of its six sides."""
    _solid(ex, "part", SIDES[side])
    part = ex.execute("inspect_shape", {}, source_document="part").data
    (found,) = propose_views(part, sheet_scale=1.0).of("section", "proposed")
    index = int(found.feature.removeprefix("hole_"))
    doc = _drawing(ex, found.base_view)
    cut = found.params["cut"]["axis"]
    run(ex, "add_section_view", _section(cut, found.base_view, index), doc, "s0")
    dims = [
        {"dimension_id": d.id, "view_id": d.view, "kind": d.kind}
        | ({"axis": d.axis} if d.axis else {})
        | ({"hole_index": d.hole_index} if d.hole_index is not None else {})
        for d in plan_dimensions(part, [found.base_view]).dimensions
    ]
    dims.append(
        {"dimension_id": "depth", "view_id": "sec_a", "kind": "depth", "hole_index": index}
    )  # fmt: skip
    doc = "s0"
    for k, params in enumerate(dims, start=1):
        run(ex, "add_dimension", params, doc, f"s{k}")
        doc = f"s{k}"
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "x"}, source_document=doc
    )
    assert out.ok, out.error
    checks = {c["id"]: c for c in out.data["validation"]["checks"]}
    area = checks["section_sec_a_hatch_area"]
    assert area["status"] == "pass"
    assert area["expected"] == pytest.approx(40 * 40 - 6 * 10, rel=1e-6)
    depth = next(d for d in out.data["report"]["dimensions"] if d["kind"] == "depth")
    assert depth["value_mm"] == pytest.approx(10.0, abs=0.01)


@pytest.mark.parametrize(
    ("side", "cut", "base", "reason"),
    [
        ("+z", "y", "front", "base_view_not_edge_on"),
        ("+y", "y", "top", "cut_not_along_hole"),
    ],
)
def test_what_was_proposed_before_is_refused(ex, side, cut, base, reason) -> None:  # noqa: F811
    _solid(ex, "part", SIDES[side])
    doc = _drawing(ex, base)
    out = ex.execute(
        "add_section_view", _section(cut, base), document_name="s", source_document=doc
    )
    assert not out.ok and out.error.code == ErrorCode.INVALID_PARAMETERS
    assert out.error.details["reason"] == reason
