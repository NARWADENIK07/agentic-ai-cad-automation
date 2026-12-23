"""F33 Step 4.1: diameter labels keep clear of the cutting-plane line, and the check that reports it (D-048 add. 8)."""

from __future__ import annotations

import pytest

from engineering.drawing_engine import label_checks, render_pdf, render_svg
from engineering.drawing_engine import primitives
from engineering.drawing_engine.labels import box_hits_line, boxes_meet, text_box
from engineering.drawing_engine.verify import overall_status
from tests.unit.test_drawing_section import BASE, SECTION, _drawing


def _hole(k: int, x: float, y: float) -> dict:
    return {
        "id": f"hole_{k}_d", "view": "top", "kind": "diameter", "value_mm": 8.0, "source": "measured",
        "p1": (x, y), "p2": (x + 4.0, y),
    }  # fmt: skip


ON_CUT = [_hole(0, -50.0, 0.0), _hole(1, 50.0, 0.0)]


def _check(model) -> dict:
    (check,) = label_checks(render_svg(model).encode(), model)
    assert check["id"] == "dimension_labels_clear"
    return check


def _unplaced(monkeypatch) -> None:
    monkeypatch.setattr(primitives, "place_diameter_labels", lambda *a: None)


def test_labels_on_the_cut_line_are_moved_clear() -> None:
    assert _check(_drawing(dimensions=ON_CUT))["status"] == "pass"


def test_without_the_placement_the_check_names_the_clashes(monkeypatch) -> None:
    _unplaced(monkeypatch)
    check = _check(_drawing(dimensions=ON_CUT))
    assert check["status"] == "warn"
    assert check["measured"] == [
        ["dim_hole_0_d", "cutline_sec_a"],
        ["dim_hole_1_d", "cutline_sec_a"],
    ]


def test_two_labels_on_the_same_spot_are_reported_and_moved(monkeypatch) -> None:
    same = [_hole(0, 0.0, 20.0), _hole(1, 1.0, 20.0)]
    model = _drawing(dimensions=same)
    assert _check(model)["status"] == "pass"
    _unplaced(monkeypatch)
    assert _check(model)["measured"] == [["dim_hole_0_d", "dim_hole_1_d"]]


def test_a_clear_label_is_not_moved(monkeypatch) -> None:
    model = _drawing(dimensions=[_hole(0, 0.0, 20.0)])
    placed = render_svg(model)
    _unplaced(monkeypatch)
    assert placed == render_svg(model)


def test_f24_drawings_are_untouched_and_have_no_check(monkeypatch) -> None:
    # Two labels on one spot: an F24 drawing keeps them there, byte for byte.
    model = _drawing(views=[BASE], dimensions=[_hole(0, 0.0, 0.0), _hole(1, 1.0, 0.0)])
    svg, pdf = render_svg(model), render_pdf(model)
    assert label_checks(svg.encode(), model) == []
    _unplaced(monkeypatch)
    assert (svg, pdf) == (render_svg(model), render_pdf(model))


def test_the_moved_label_keeps_its_arrow_on_the_rim_and_its_place_in_the_file() -> None:
    model = _drawing(dimensions=ON_CUT)
    prim = primitives.build_primitives(model)
    leader, arrow = [ln for ln in prim.lines if ln.group == "dim_hole_0_d"]
    center = (150.0, 200.0)
    assert leader.points[0] == pytest.approx(center)
    tip = arrow.points[1]
    distance = ((tip[0] - center[0]) ** 2 + (tip[1] - center[1]) ** 2) ** 0.5
    assert distance == pytest.approx(4.0)
    groups = [ln.group for ln in prim.lines if ln.group.startswith("dim_")]
    assert groups == sorted(groups)
    assert [t.text for t in prim.texts if t.group == "dim_hole_0_d"] == ["Ø8.00"]


def test_rendering_is_deterministic() -> None:
    model = _drawing(dimensions=ON_CUT)
    assert render_svg(model) == render_svg(model)
    assert render_pdf(model) == render_pdf(model)


def test_a_label_with_no_free_place_stays_and_is_a_warning(monkeypatch) -> None:
    monkeypatch.setattr(primitives, "LABEL_TURNS_DEG", (0,))
    monkeypatch.setattr(primitives, "LABEL_LEADERS_MM", (6.0,))
    check = _check(_drawing(dimensions=ON_CUT))
    assert check["status"] == "warn" and check["measured"]


def test_overall_status_ranks_fail_over_warn_over_pass() -> None:
    def status(*found: str) -> str:
        return overall_status([{"status": s} for s in found])

    assert status("pass", "pass") == "pass"
    assert status("pass", "warn") == "warn"
    assert status("warn", "fail") == "fail"


def test_boxes_and_lines() -> None:
    box = text_box(10.0, 10.0, "Ø8.00", 3.5, "start")
    assert box == pytest.approx((10.0, 9.3, 20.5, 12.625))
    assert text_box(10.0, 10.0, "Ø8.00", 3.5, "end")[2] == pytest.approx(10.0)
    assert box_hits_line(box, [(0.0, 10.0), (50.0, 10.0)])
    assert box_hits_line(box, [(12.0, 0.0), (18.0, 30.0)])
    assert not box_hits_line(box, [(0.0, 9.3), (50.0, 9.3)])  # along the edge
    assert not box_hits_line(box, [(0.0, 11.0), (9.0, 11.0)])  # stops before it
    assert not boxes_meet(box, (20.5, 9.0, 30.0, 13.0))  # touching
    assert boxes_meet(box, (20.0, 9.0, 30.0, 13.0))
    assert SECTION["base_view"] == BASE["id"]
