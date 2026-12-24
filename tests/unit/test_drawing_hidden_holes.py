"""F33 stage e (D-050): a hole that the chosen views cannot show is a declared skip, and only that may be missing.

Part: plate 120 x 80 x 10 mm with a bore 6 mm through at (60, 60) and a counterbore 12 mm wide, 4 mm deep from the
underside. From above only the 6 mm circle is seen. ``visible_from`` is written by hand here; the real measurement
is tested in ``tests/adapters/test_drawing_hidden_holes_freecad.py``.
"""

from __future__ import annotations

import pytest

from cad_adapters.mock import drawing as mock_drawing
from common.errors import ErrorCode
from engineering.drawing_engine import (
    hidden_hole_checks,
    hole_skip_warning,
    hole_skips,
    plan_dimensions,
)
from engineering.drawing_engine.models import SkippedItem
from engineering.drawing_engine.plan import (
    plan_feature_dimensions,
    plan_grouped_dimensions,
)
from engineering.drawing_engine.proposals import hidden_from, propose_views
from engineering.drawing_engine.svg import render_svg
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, pos
from tests.unit.test_drawing_engine import plate


def _hole(diameter, center, depth, visible_from=None, axis=(0, 0, 1)):
    hole = {
        "diameter_mm": diameter,
        "center_mm": list(center),
        "axis": list(axis),
        "depth_mm": depth,
    }
    return hole if visible_from is None else {**hole, "visible_from": visible_from}


BORE = _hole(6.0, (60, 60, 0), 10.0, ["+z"])
FROM_BELOW = _hole(12.0, (60, 60, 0), 4.0, ["-z"])
HIDDEN_PLATE = [BORE, FROM_BELOW]


@pytest.fixture
def m():
    adapter = mock(simulated=True)
    adapter.documents["plate"] = {"operations": ["create_box"]}
    adapter.inspections["plate"] = plate(HIDDEN_PLATE)
    return adapter


def _draw(m, *, leave_out=()):
    """Front and top views and every planned dimension except ``leave_out``. Returns the last document."""
    sheet = {"sheet": "A3", "standard": "ISO", "projection": "third_angle"}
    steps = [("create_drawing", {"source_document": "plate", "scale": 1.0, **sheet})]
    for view, at in (("front", (110, 80)), ("top", (110, 180))):
        params = {"view_id": view, "direction": view, "show_hidden": False}
        steps.append(("add_view", {**params, "position": pos(*at)}))
    for d in plan_dimensions(m.inspections["plate"], ["front", "top"]).dimensions:
        if d.id not in leave_out:
            p = {"dimension_id": d.id, "view_id": d.view, "kind": d.kind}
            p |= {"axis": d.axis} if d.axis else {}
            p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
            steps.append(("add_dimension", p))
    doc = None
    for i, (operation, params) in enumerate(steps):
        out = call(m, operation, params, doc, f"s{i}")
        assert out.ok, (operation, out.error)
        doc = f"s{i}"
    return doc


def _failed(out) -> list[str]:
    assert not out.ok and out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    checks = out.error.details["validation"]["checks"]
    return [c["id"] for c in checks if c["status"] != "pass"]


def _export(m, doc, fmt="SVG"):
    return call(m, "export_drawing", {"format": fmt, "name": "x"}, doc)


# ---- plan and proposal ----


def test_only_a_measured_hole_is_treated_as_hidden() -> None:
    unmeasured = _hole(12.0, (60, 60, 0), 4.0)
    assert not hidden_from(unmeasured, "top")  # older data: behaves as before
    assert hidden_from(FROM_BELOW, "top")
    assert not hidden_from(BORE, "top")


@pytest.mark.parametrize("planner", [plan_dimensions, plan_feature_dimensions])
def test_the_plan_declares_the_hidden_hole_with_a_reason(planner) -> None:
    plan = planner(plate(HIDDEN_PLATE), ["front", "top"])
    (skip,) = [s for s in plan.skipped if s.id == "hole_1"]
    assert "hidden" in skip.reason and "section view" in skip.reason
    assert {d.hole_index for d in plan.dimensions if d.hole_index is not None} == {0}


@pytest.mark.parametrize("planner", [plan_dimensions, plan_feature_dimensions])
def test_a_hole_seen_from_above_is_still_dimensioned(planner) -> None:
    plan = planner(plate([BORE]), ["front", "top"])
    assert [s for s in plan.skipped if s.id == "hole_0"] == []
    assert [d for d in plan.dimensions if d.kind == "diameter"]


def test_a_section_is_proposed_for_a_second_hidden_hole() -> None:
    # hole_0 is the first blind hole and has its section already; hole_1 opens downwards and gets its own.
    first = _hole(6.0, (20, 20, 4), 6.0, ["+z"])
    found = propose_views(plate([first, FROM_BELOW]), sheet_scale=1.0)
    sections = {p.feature: p for p in found.of("section", "proposed")}
    assert set(sections) == {"hole_0", "hole_1"}
    assert "hidden in the top view" in sections["hole_1"].reason
    assert sections["hole_1"].params["through_point_mm"] == [60, 60, 0]


def test_one_hidden_blind_hole_is_not_proposed_twice() -> None:
    found = propose_views(plate(HIDDEN_PLATE), sheet_scale=1.0)
    assert [p.feature for p in found.of("section", "proposed")] == ["hole_1"]


def test_the_left_view_is_proposed_for_a_hole_that_opens_to_the_left() -> None:
    side = _hole(5.0, (0, 40, 5), 20.0, ["-x"], axis=(1, 0, 0))
    found = propose_views(plate([side]), sheet_scale=1.0)
    (view,) = found.of("view", "proposed")
    assert view.params == {"direction": "left"} and view.feature == "hole_0"
    plan = plan_feature_dimensions(plate([side]), ["front", "top", "right"])
    assert "add the left view" in next(s.reason for s in plan.skipped if s.id == "hole_0")  # fmt: skip


# ---- export: declared skips pass and are reported, everything else fails ----


@pytest.mark.parametrize("fmt", ["SVG", "PDF", "DXF"])
def test_the_export_passes_and_reports_the_declared_skip(m, fmt) -> None:
    out = _export(m, _draw(m), fmt)
    assert out.ok, out.error
    skipped = {s["id"]: s["reason"] for s in out.data["report"]["skipped"]}
    assert "hidden" in skipped["hole_1"]
    checks = {c["id"]: c["status"] for c in out.data["validation"]["checks"]}
    assert checks["hole_1_hidden"] == "pass" and "hole_0_hidden" not in checks
    warnings = {w.code: w.message for w in out.warnings}
    assert "hole_1" in warnings["DRAWING_OMITS_HOLES"]
    assert "hole_0" not in warnings["DRAWING_OMITS_HOLES"]
    assert ("DXF_OMITS_TITLE_BLOCK" in warnings) == (fmt == "DXF")
    assert out.data["report"].get("dxf_title_block") is (False if fmt == "DXF" else None)  # fmt: skip


@pytest.mark.parametrize("left_out", ["hole_0_d", "hole_0_x", "overall_x"])
def test_an_undeclared_missing_dimension_still_fails(m, left_out) -> None:
    out = _export(m, _draw(m, leave_out=[left_out]))
    assert _failed(out) == [f"dimension_present_{left_out}"]


def test_a_wrongly_declared_skip_fails_the_export(m, monkeypatch) -> None:
    """The measurement says hidden, but the view draws the circle: the export is refused."""
    doc = _draw(m)
    real = mock_drawing._view_model
    seen = plate([BORE, {**FROM_BELOW, "visible_from": ["+z", "-z"]}])
    monkeypatch.setattr(
        mock_drawing, "_view_model", lambda insp, state, vid: real(seen, state, vid)
    )
    out = _export(m, doc)
    assert _failed(out) == ["hole_1_hidden"]


def test_the_check_needs_the_same_center_and_the_same_diameter(m, monkeypatch) -> None:
    """The 6 mm circle on the same center, which the view does draw, is not the 12 mm hole."""
    caught = {}

    def keep(svg, model, source):
        caught.update(svg=svg, model=model)
        return hidden_hole_checks(svg, model, source)

    monkeypatch.setattr(mock_drawing, "hidden_hole_checks", keep)
    assert _export(m, _draw(m)).ok
    svg, model = caught["svg"], caught["model"]
    assert svg == render_svg(model).encode()

    def status(hole):
        (check,) = hidden_hole_checks(svg, model, plate([BORE, hole]))
        return check["status"]

    assert status(FROM_BELOW) == "pass"
    assert status({**FROM_BELOW, "center_mm": [20, 20, 0]}) == "pass"
    assert status({**FROM_BELOW, "diameter_mm": 6.0}) == "fail"


def test_a_drawing_without_skipped_holes_has_no_hole_warning() -> None:
    adapter = mock(simulated=True)
    adapter.documents["plate"] = {"operations": ["create_box"]}
    adapter.inspections["plate"] = plate([BORE])
    out = _export(adapter, _draw(adapter))
    assert out.ok, out.error
    assert out.warnings == []


def test_the_warning_covers_every_skipped_hole_but_no_other_skip() -> None:
    """Side holes were skipped without a warning before D-050."""
    side = _hole(5.0, (0, 40, 5), 20.0, axis=(1, 0, 0))
    plan = plan_dimensions(plate([BORE, side]), ["top"])
    assert {s.id for s in plan.skipped} == {"hole_1", "overall_z"}

    class Model:
        hole_limit = 32
        skipped = plan.skipped

    assert hole_skips(Model) == ["hole_1"]
    message = hole_skip_warning(Model)["message"]
    assert "hole_1" in message and "overall_z" not in message


def _warning(skipped: list[tuple[str, str]]) -> str:
    class Model:
        hole_limit = 32

    Model.skipped = [SkippedItem(id=i, reason=why) for i, why in skipped]
    return hole_skip_warning(Model)["message"]


def test_holes_over_the_limit_are_one_range_in_plain_words() -> None:
    holes = [_hole(8.0, (10 + 5 * k, 40, 0), 10.0) for k in range(20)]
    plan = plan_grouped_dimensions(plate(holes), ["front", "top"], limit=16)

    class Model:
        hole_limit = 16
        skipped = plan.skipped

    message = hole_skip_warning(Model)["message"]
    assert message == (
        "4 holes have no dimensions, because a drawing gives dimensions for at most 16 holes. "
        "The diameter of 16 equal holes is not shown, because 4 more like them have no dimensions and the count "
        "would be wrong. Ids: hole_16 to hole_19, hole_group_0."
    )
    # The report still names every hole on its own.
    assert [s.id for s in plan.skipped if s.id.startswith("hole_1")] == [
        f"hole_{k}" for k in range(16, 20)
    ]


def test_each_reason_is_one_sentence_and_following_numbers_are_a_range() -> None:
    message = _warning(
        [("hole_1", "a"), ("hole_2", "a"), ("hole_4", "a"), ("hole_5", "b"), ("hole_9", "b"), ("hole_10", "b"),
         ("hole_group_0", "b"), ("hole_group_1", "b"), ("overall_z", "b")]
    )  # fmt: skip
    assert message == (
        "3 holes have no dimensions (a). 5 holes have no dimensions (b). "
        "Ids: hole_1 to hole_2, hole_4, hole_5, hole_9 to hole_10, hole_group_0, hole_group_1."
    )
    assert (
        _warning([("hole_3", "why")]) == "1 hole has no dimensions (why). Ids: hole_3."
    )
