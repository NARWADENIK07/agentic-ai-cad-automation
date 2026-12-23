"""F33 Step 2d: view proposals (sections, details, hidden lines).

Inspections are hand-written C15 dicts (the fields listed in proposals.py). Expected results are worked out
by hand in each test: through or blind from the body extent, detail scale from 2:1, 5:1, 10:1 and the 5 mm
rule, hidden-line default from the section rule.
"""

from __future__ import annotations

import pytest

from engineering.drawing_engine.proposals import propose_views

BLOCK_BBOX = {
    "min": [200.0, 0.0, 0.0],
    "max": [240.0, 30.0, 20.0],
    "size": [40.0, 30.0, 20.0],
}
PLATE_BBOX = {
    "min": [0.0, 0.0, 0.0],
    "max": [120.0, 80.0, 10.0],
    "size": [120.0, 80.0, 10.0],
}


def _insp(bbox, holes=None, features=None):
    return {
        "body": {"bounding_box_mm": bbox, "holes": holes or []},
        "features": features or [],
    }


# Block 40 x 30 x 20. Blind Ø6, centre (220, 15, 8), axis Z, depth 12: span z 8..20, body z 0..20 -> blind.
BLIND_HOLE = {
    "diameter_mm": 6.0,
    "center_mm": [220.0, 15.0, 8.0],
    "axis": [0.0, 0.0, 1.0],
    "depth_mm": 12.0,
}
# Plate 120 x 80 x 10. Through Ø8 at (10, 10, 0), depth 10: span z 0..10 = body z 0..10 -> through.
THROUGH_HOLE = {
    "diameter_mm": 8.0,
    "center_mm": [10.0, 10.0, 0.0],
    "axis": [0.0, 0.0, 1.0],
    "depth_mm": 10.0,
}


def test_blind_hole_gets_a_section_through_its_centre_with_the_reason() -> None:
    result = propose_views(_insp(BLOCK_BBOX, [BLIND_HOLE]), sheet_scale=1.0)
    sections = result.of("section", "proposed")
    assert len(sections) == 1
    assert sections[0].feature == "hole_0"
    assert sections[0].base_view == "top"  # the front view cannot show a cut along y
    assert sections[0].params["cut"] == {"axis": "y", "feature": "hole_0"}
    assert sections[0].params["through_point_mm"] == [220.0, 15.0, 8.0]
    assert "blind hole diameter 6 mm, depth 12 mm" in sections[0].reason


@pytest.mark.parametrize(
    ("axis", "cut", "base"),
    [
        # The cut plane holds the hole's axis, and the base view shows the plane edge-on.
        ([0.0, 0.0, 1.0], "y", "top"),
        ([1.0, 0.0, 0.0], "y", "top"),
        ([0.0, 1.0, 0.0], "x", "top"),  # a cut along y would cross this hole
        ([0.6, 0.0, 0.8], "y", "top"),
        ([0.0, 0.6, 0.8], "x", "top"),
        ([0.6, 0.8, 0.0], "z", "front"),
    ],
)
def test_the_section_cuts_along_the_hole_and_its_base_view_can_show_it(
    axis, cut, base
) -> None:
    hole = {**BLIND_HOLE, "axis": axis, "depth_mm": 5.0}
    (section,) = propose_views(_insp(BLOCK_BBOX, [hole]), sheet_scale=1.0).of(
        "section", "proposed"
    )
    assert (section.params["cut"]["axis"], section.base_view) == (cut, base)


def test_a_hole_no_main_cut_can_follow_needs_input() -> None:
    hole = {**BLIND_HOLE, "axis": [0.48, 0.6, 0.64], "depth_mm": 5.0}
    result = propose_views(_insp(BLOCK_BBOX, [hole]), sheet_scale=1.0)
    assert result.of("section", "proposed") == []
    assert ["cut_along_the_hole"] in [
        p.missing for p in result.of("section", "needs_input")
    ]


def test_through_hole_gets_no_section() -> None:
    result = propose_views(_insp(PLATE_BBOX, [THROUGH_HOLE]), sheet_scale=1.0)
    assert result.of("section", "proposed") == []


def test_counterbores_are_needs_input_when_holes_are_present() -> None:
    # The Body path does not report counterbores or countersinks: never guessed, always named as missing.
    result = propose_views(_insp(PLATE_BBOX, [THROUGH_HOLE]), sheet_scale=1.0)
    needs = result.of("section", "needs_input")
    assert len(needs) == 1
    assert needs[0].missing == ["counterbore_or_countersink_detection"]


def test_holes_without_a_bounding_box_are_needs_input_not_guessed() -> None:
    result = propose_views(_insp(None, [BLIND_HOLE]), sheet_scale=1.0)
    assert result.of("section", "proposed") == []
    needs = result.of("section", "needs_input")
    assert needs[0].missing == ["body.bounding_box_mm"]


def test_pocket_with_a_depth_is_needs_input_for_its_position() -> None:
    feature = {
        "id": "pocket_1",
        "name": "Pocket",
        "type": "pocket",
        "state": "valid",
        "parameters": {"type": "Length", "length_mm": 5.0},
    }
    result = propose_views(_insp(PLATE_BBOX, features=[feature]), sheet_scale=1.0)
    pocket = [p for p in result.of("section", "needs_input") if p.feature == "pocket_1"]
    assert len(pocket) == 1
    assert pocket[0].missing == ["pocket_position"]


def test_through_all_pocket_gets_no_pocket_proposal() -> None:
    feature = {
        "id": "pocket_1",
        "name": "Pocket",
        "type": "pocket",
        "state": "valid",
        "parameters": {"type": "ThroughAll", "length_mm": 10.0},
    }
    result = propose_views(_insp(PLATE_BBOX, features=[feature]), sheet_scale=1.0)
    assert [p for p in result.proposals if p.feature == "pocket_1"] == []


@pytest.mark.parametrize(
    ("diameter", "sheet_scale", "expected_scale", "expected_base"),
    [
        # Ø1.5 axis Z at 1:2, labels relative to the real part (ISO 5455). Drawn = 1.5 x scale:
        # 2:1 -> 3.0 (under 5 mm), 5:1 -> 7.5 (first at least 5 mm). The sheet scale is not multiplied in.
        (1.5, 0.5, 5.0, "top"),
        # Ø1.5 at 1:1: projected 1.5 mm. 2:1 -> 3.0 (under 5), 5:1 -> 7.5 (first at least 5 mm).
        (1.5, 1.0, 5.0, "top"),
    ],
)
def test_small_hole_gets_the_smallest_enlargement_that_reaches_5_mm(
    diameter: float, sheet_scale: float, expected_scale: float, expected_base: str
) -> None:
    hole = {**THROUGH_HOLE, "diameter_mm": diameter}
    result = propose_views(_insp(PLATE_BBOX, [hole]), sheet_scale=sheet_scale)
    details = result.of("detail", "proposed")
    assert len(details) == 1
    assert details[0].params["anchor"] == "hole_0"
    assert details[0].params["scale"] == expected_scale
    assert details[0].base_view == expected_base


def test_hole_of_8_mm_at_1_to_1_gets_no_detail() -> None:
    result = propose_views(_insp(PLATE_BBOX, [THROUGH_HOLE]), sheet_scale=1.0)
    assert result.of("detail") == []


def test_non_axis_aligned_small_hole_is_detail_needs_input() -> None:
    hole = {**THROUGH_HOLE, "diameter_mm": 1.5, "axis": [0.6, 0.0, 0.8]}
    result = propose_views(_insp(PLATE_BBOX, [hole]), sheet_scale=0.5)
    needs = result.of("detail", "needs_input")
    assert len(needs) == 1
    assert needs[0].missing == ["axis_aligned_base_view"]


def test_hidden_lines_default_on_when_an_internal_feature_has_no_section() -> None:
    feature = {
        "id": "pocket_1",
        "name": "P",
        "type": "pocket",
        "state": "valid",
        "parameters": {"type": "Length", "length_mm": 5.0},
    }
    result = propose_views(_insp(PLATE_BBOX, features=[feature]), sheet_scale=1.0)
    hidden = result.of("hidden_lines")[0]
    assert hidden.params["default"] is True
    assert hidden.reason.startswith("internal features are not covered")


def test_hidden_lines_default_off_when_a_section_covers_the_feature() -> None:
    result = propose_views(_insp(BLOCK_BBOX, [BLIND_HOLE]), sheet_scale=1.0)
    hidden = result.of("hidden_lines")[0]
    assert hidden.params["default"] is False
    assert "shown by a section" in hidden.reason


def test_plain_plate_has_hidden_lines_off() -> None:
    result = propose_views(_insp(PLATE_BBOX, [THROUGH_HOLE]), sheet_scale=1.0)
    assert result.of("hidden_lines")[0].params["default"] is False


def test_sheet_scale_must_be_positive() -> None:
    with pytest.raises(ValueError):
        propose_views(_insp(PLATE_BBOX), sheet_scale=0.0)


def test_detail_label_and_drawn_size_for_a_1_5_mm_hole_at_1_to_2() -> None:
    # Hand computation: Ø1.5 x 5 (label 5:1, real-part ratio) = 7.5 mm drawn. Not 1.5 x 10 = 15 mm (10:1), and
    # not 1.5 x 2.5 (parent-relative 5:1 on a 1:2 sheet, which is not a standard ratio).
    hole = {**THROUGH_HOLE, "diameter_mm": 1.5}
    result = propose_views(_insp(PLATE_BBOX, [hole]), sheet_scale=0.5)
    detail = result.of("detail", "proposed")[0]
    assert detail.params["label"] == "5:1"
    assert detail.params["scale"] == 5.0
    assert detail.params["drawn_mm"] == 7.5
    assert (
        "5 x 1.5" not in detail.reason
    )  # the reason states diameter x scale, in that order
    assert "1.5 x 5 = 7.50 mm" in detail.reason


def test_detail_must_be_larger_than_the_sheet_view() -> None:
    # Ø0.5 at 2:1 sheet: projected 1.0 mm (under 2). Candidates must exceed 2:1: 5:1 draws 2.5 mm (under 5),
    # 10:1 draws 5.0 mm. Label 10:1, drawn 5.0 mm.
    hole = {**THROUGH_HOLE, "diameter_mm": 0.5}
    result = propose_views(_insp(PLATE_BBOX, [hole]), sheet_scale=2.0)
    detail = result.of("detail", "proposed")[0]
    assert detail.params["label"] == "10:1"
    assert detail.params["drawn_mm"] == 5.0


def test_counterbore_notice_is_one_aggregated_notice_per_part() -> None:
    # Three holes, one part: exactly one counterbore/countersink notice, not one per hole.
    holes = [{**THROUGH_HOLE, "center_mm": [x, 10.0, 0.0]} for x in (10.0, 60.0, 110.0)]
    result = propose_views(_insp(PLATE_BBOX, holes), sheet_scale=1.0)
    notices = [
        p
        for p in result.of("section", "needs_input")
        if p.missing == ["counterbore_or_countersink_detection"]
    ]
    assert len(notices) == 1
    assert notices[0].feature is None


# ---- the proposals name views that are on the sheet ----


@pytest.mark.parametrize("side", ["left", "right"])
def test_proposals_name_only_views_of_the_sheet(side) -> None:
    along_x = {**THROUGH_HOLE, "diameter_mm": 1.5, "center_mm": [0.0, 40.0, 5.0],
               "axis": [1.0, 0.0, 0.0], "depth_mm": 120.0, "visible_from": ["-x", "+x"]}  # fmt: skip
    sheet = ["front", "top", side, "isometric"]
    found = propose_views(_insp(PLATE_BBOX, [along_x]), sheet_scale=1.0, views=sheet)
    assert found.of("hidden_lines")[0].params["views"] == ["front", "top", side]
    (detail,) = found.of("detail", "proposed")
    assert detail.base_view == side
    assert found.of("view") == []  # a through hole is seen from both sides


@pytest.mark.parametrize(
    ("side", "other", "opens"), [("left", "right", "+x"), ("right", "left", "-x")]
)
def test_a_hole_on_the_far_side_proposes_the_other_side_view(side, other, opens) -> None:  # fmt: skip
    hole = {**BLIND_HOLE, "center_mm": [200.0, 15.0, 8.0], "axis": [1.0, 0.0, 0.0],
            "visible_from": [opens]}  # fmt: skip
    sheet = ["front", "top", side, "isometric"]
    found = propose_views(_insp(BLOCK_BBOX, [hole]), sheet_scale=1.0, views=sheet)
    (view,) = found.of("view", "proposed")
    assert view.params == {"direction": other}
    assert f"hidden in the {side} view; the {other} view shows it" in view.reason
