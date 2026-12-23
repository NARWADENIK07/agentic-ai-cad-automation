"""Grouped hole callouts on real FreeCAD (D-056): every hole of a group is measured in the part and in the view."""

from __future__ import annotations

import pytest

from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10: four Ø8 through, one Ø6 through, one Ø8 blind from the top, one Ø8 blind from below.
MIXED = (
    "box(120, 80, 10)"
    + "".join(f".cut(cyl(4, 10, V({x}, {y}, 0)))" for x in (10, 110) for y in (10, 70))
    + ".cut(cyl(3, 10, V(60, 40, 0))).cut(cyl(4, 5, V(60, 20, 5))).cut(cyl(4, 5, V(60, 60, 0)))"
)


def _sheet(ex, standard: str) -> str:  # noqa: F811
    sheet = {
        "source_document": "part", "sheet": "A3", "standard": standard,
        "projection": "third_angle", "scale": 1.0,
    }  # fmt: skip
    run(ex, "create_drawing", sheet, None, f"{standard}0")
    view = {"view_id": "top", "direction": "top", "show_hidden": False,
            "position": {"x": mm(200), "y": mm(170)}}  # fmt: skip
    run(ex, "add_view", view, f"{standard}0", f"{standard}1")
    return f"{standard}1"


def _add(ex, doc: str, target: str, **over):  # noqa: F811
    params = {"dimension_id": target.lower(), "view_id": "top", "kind": "diameter"}
    return ex.execute("add_dimension", params | over, document_name=target, source_document=doc)  # fmt: skip


def test_a_group_is_measured_and_a_hole_that_does_not_belong_is_refused(ex) -> None:  # noqa: F811
    holes = _solid(ex, "part", MIXED)
    at = {tuple(round(c) for c in h["center_mm"][:2]): k for k, h in enumerate(holes)}
    corners = [at[p] for p in ((10, 10), (10, 70), (110, 10), (110, 70))]
    doc = _sheet(ex, "ISO")

    good = _add(ex, doc, "g", hole_indexes=corners, expected_mm=8.0)
    assert good.ok, good.error
    assert good.data["dimension"]["count"] == 4
    assert good.data["dimension"]["value_mm"] == pytest.approx(8, abs=0.01)
    row = _add(ex, doc, "r", kind="position", axis="y", hole_indexes=[corners[0], corners[2]])  # fmt: skip
    assert row.ok and row.data["dimension"]["value_mm"] == pytest.approx(10, abs=0.01)

    for name, extra, reason in (
        ("a", at[60, 40], "holes_differ"),  # Ø6
        ("b", at[60, 20], "holes_differ"),  # blind, 5 deep
        ("c", at[60, 60], "hole_not_visible"),  # from below
    ):
        out = _add(ex, doc, name, hole_indexes=[*corners, extra])
        assert not out.ok and out.error.details["reason"] == reason, out.error
        assert out.error.details["hole_index"] == extra
    out = _add(ex, doc, "e", kind="position", axis="y", hole_indexes=corners[:2])
    assert not out.ok and out.error.details["what"] == "position_mm"
    assert not _add(ex, doc, "f", hole_indexes=[corners[0], 99]).ok


def test_an_inspection_says_which_holes_were_not_fully_measured(ex) -> None:  # noqa: F811
    """20 holes: all are listed; the side that sees a hole is measured for 16 of them."""
    grid = "".join(
        f".cut(cyl(2, 10, V({x}, {y}, 0)))" for x in range(10, 60, 10) for y in range(10, 50, 10)
    )  # fmt: skip
    holes = _solid(ex, "part", f"box(120, 80, 10){grid}")
    assert len(holes) == 20 and all(h["depth_mm"] == 10 for h in holes)
    assert [("visible_from" in h) for h in holes] == [True] * 16 + [False] * 4
    body = ex.execute("inspect_shape", {}, source_document="part").data["body"]
    assert body["holes_truncated"] == {
        "field": "visible_from",
        "measured": 16,
        "total": 20,
    }
    _solid(ex, "few", MIXED)
    few = ex.execute("inspect_shape", {}, source_document="few").data["body"]
    assert "holes_truncated" not in few
