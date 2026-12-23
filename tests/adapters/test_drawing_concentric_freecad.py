"""Real FreeCAD: a hole gets its own circle, not another one with the same center (D-049 addendum 1)."""

from __future__ import annotations

import pytest

from engineering.drawing_engine import plan_dimensions
from tests.adapters.test_drawing_freecad import ex, pos, workspace  # noqa: F401
from tests.adapters.test_features_freecad import run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10. Counterbore at (60, 60): bore 6 through, 12 wide and 4 deep from the top.
COUNTERBORE = (
    "box(120, 80, 10).cut(cyl(3, 10, V(60, 60, 0))).cut(cyl(6, 4, V(60, 60, 6)))"
)
# The same from the underside: the top view shows only the 6 mm circle.
FROM_BELOW = (
    "box(120, 80, 10).cut(cyl(3, 10, V(60, 60, 0))).cut(cyl(6, 4, V(60, 60, 0)))"
)
PLAIN = "box(120, 80, 10).cut(cyl(3, 10, V(60, 60, 0)))"


def _top_view(ex, shape) -> dict[float, int]:  # noqa: F811
    """Save the part and a 1:1 top view ``v``; returns diameter -> hole index."""
    holes = _solid(ex, "part", shape)
    sheet = {"sheet": "A3", "standard": "ISO", "projection": "third_angle"}
    params = {"source_document": "part", "scale": 1.0, **sheet}
    run(ex, "create_drawing", params, None, "s")
    view = {"view_id": "top", "direction": "top", "show_hidden": False}
    run(ex, "add_view", {**view, "position": pos(210, 160)}, "s", "v")
    return {round(h["diameter_mm"], 6): k for k, h in enumerate(holes)}


def _dimension(kind, hole_index, **over):
    return {
        "dimension_id": f"d_{kind}_{hole_index}",
        "view_id": "top",
        "kind": kind,
        "hole_index": hole_index,
        **over,
    }


@pytest.mark.parametrize("diameter", [6.0, 12.0])
def test_each_diameter_of_a_counterbore_is_dimensioned(ex, diameter) -> None:  # noqa: F811
    index = _top_view(ex, COUNTERBORE)
    assert set(index) == {6.0, 12.0}
    out = run(ex, "add_dimension", _dimension("diameter", index[diameter]), "v", "d")
    assert out.data["dimension"]["value_mm"] == pytest.approx(diameter, abs=1e-6)


@pytest.mark.parametrize(
    ("shape", "diameters"), [(COUNTERBORE, [6.0, 12.0]), (PLAIN, [6.0])]
)
def test_the_whole_plan_is_drawn_and_exported(ex, shape, diameters) -> None:  # noqa: F811
    _top_view(ex, shape)
    part = ex.execute("inspect_shape", {}, source_document="part").data
    doc = "v"
    for i, d in enumerate(plan_dimensions(part, ["top"]).dimensions):
        p = {"dimension_id": d.id, "view_id": "top", "kind": d.kind}
        p |= {"axis": d.axis} if d.axis else {}
        p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
        run(ex, "add_dimension", p, doc, f"dim{i}")
        doc = f"dim{i}"
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "x"}, source_document=doc
    )
    assert out.ok, out.error
    drawn = [d for d in out.data["report"]["dimensions"] if d["kind"] == "diameter"]
    assert sorted(d["value_mm"] for d in drawn) == pytest.approx(diameters, abs=1e-6)


def test_a_hole_without_its_own_circle_is_refused(ex) -> None:  # noqa: F811
    index = _top_view(ex, FROM_BELOW)
    run(ex, "add_dimension", _dimension("diameter", index[6.0]), "v", "bore")
    detail = {
        "view_id": "det_a",
        "base_view": "top",
        "anchor": {"hole_index": index[12.0]},
        "radius_mm": 10.0,
        "ratio": 5,
        "label": "A",
        "position": pos(350, 100),
    }
    hidden = index[12.0]
    for i, (operation, params) in enumerate(
        [
            ("add_dimension", _dimension("diameter", hidden)),
            ("add_dimension", _dimension("position", hidden, axis="x")),
            ("add_detail_view", detail),
        ]
    ):
        out = ex.execute(operation, params, source_document="v", document_name=f"no{i}")
        assert not out.ok and out.error.details["reason"] == "hole_not_visible"
