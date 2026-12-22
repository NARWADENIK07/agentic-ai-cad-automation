"""F33 Step 2f: the feature dimension plan (grouped holes, side holes, depth on the section).

Inspections are hand-written C15 dicts. Expected dimensions are worked out by hand in each test from the
body's lower corner and the hole centres. ``plan_feature_dimensions`` is the F33 planner; the F24
``plan_dimensions`` is not changed by it.
"""

from __future__ import annotations

from engineering.drawing_engine.plan import plan_feature_dimensions

BLOCK = {
    "min": [200.0, 0.0, 0.0],
    "max": [240.0, 30.0, 20.0],
    "size": [40.0, 30.0, 20.0],
}
PLATE = {
    "min": [0.0, 0.0, 0.0],
    "max": [120.0, 80.0, 10.0],
    "size": [120.0, 80.0, 10.0],
}


def _insp(bbox, holes):
    return {"body": {"bounding_box_mm": bbox, "holes": holes}, "features": []}


def _by_id(plan):
    return {d.id: d for d in plan.dimensions}


# Block 40 x 30 x 20. Blind Ø6 at centre (220, 15, 8), axis Z, depth 12 (span z 8..20; body z 0..20).
BLIND = {
    "diameter_mm": 6.0,
    "center_mm": [220.0, 15.0, 8.0],
    "axis": [0.0, 0.0, 1.0],
    "depth_mm": 12.0,
}


def test_blind_hole_positions_are_from_the_lower_corner_and_depth_needs_a_section() -> (
    None
):
    plan = plan_feature_dimensions(_insp(BLOCK, [BLIND]), ["front", "top"])
    dims = _by_id(plan)
    # Overall: X 40 and Y 30 on top, Z 20 on front. Hole: Ø6 group; positions 220-200 = 20 and 15-0 = 15 on top.
    assert dims["overall_x"].expected_mm == 40.0
    assert dims["overall_y"].expected_mm == 30.0
    assert dims["overall_z"].expected_mm == 20.0
    assert dims["hole_group_0_d"].expected_mm == 6.0
    assert dims["hole_group_0_d"].count == 1
    assert dims["hole_0_x"].expected_mm == 20.0
    assert dims["hole_0_x"].view == "top"
    assert dims["hole_0_y"].expected_mm == 15.0
    assert "hole_0_depth" not in dims
    assert [s.reason for s in plan.skipped if s.id == "hole_0_depth"] == [
        "a blind hole's depth needs a section view"
    ]


def test_blind_hole_depth_goes_on_the_section_view_when_there_is_one() -> None:
    plan = plan_feature_dimensions(
        _insp(BLOCK, [BLIND]), ["front", "top"], section_view="sec_a"
    )
    depth = _by_id(plan)["hole_0_depth"]
    assert depth.kind == "depth"
    assert depth.view == "sec_a"
    assert depth.expected_mm == 12.0
    assert depth.axis is None


def test_four_equal_through_holes_are_one_grouped_callout_with_count_four() -> None:
    holes = [
        {
            "diameter_mm": 8.0,
            "center_mm": [x, y, 0.0],
            "axis": [0.0, 0.0, 1.0],
            "depth_mm": 10.0,
        }
        for x, y in [(10.0, 10.0), (110.0, 10.0), (10.0, 70.0), (110.0, 70.0)]
    ]
    plan = plan_feature_dimensions(_insp(PLATE, holes), ["front", "top"])
    groups = [d for d in plan.dimensions if d.kind == "diameter"]
    assert len(groups) == 1
    assert groups[0].expected_mm == 8.0
    assert groups[0].count == 4
    assert [
        d.expected_mm
        for d in plan.dimensions
        if d.id.startswith("hole_") and d.id.endswith("_x")
    ] == [
        10.0,
        110.0,
        10.0,
        110.0,
    ]
    assert [
        d.expected_mm
        for d in plan.dimensions
        if d.id.startswith("hole_") and d.id.endswith("_y")
    ] == [
        10.0,
        10.0,
        70.0,
        70.0,
    ]
    # Hand count: 3 overall + 1 group + 4 x positions + 4 y positions = 12. No hole is dimensioned twice.
    assert len(plan.dimensions) == 12
    assert plan.warnings == []


def test_a_hole_along_y_is_dimensioned_on_the_front_view_round_face() -> None:
    # Plate 120 x 80 x 10. Hole along Y, lower end centre (60, 0, 5), depth 80 (spans the whole Y extent: through).
    side = {
        "diameter_mm": 4.0,
        "center_mm": [60.0, 0.0, 5.0],
        "axis": [0.0, 1.0, 0.0],
        "depth_mm": 80.0,
    }
    plan = plan_feature_dimensions(_insp(PLATE, [side]), ["front", "top", "right"])
    dims = _by_id(plan)
    assert dims["hole_group_0_d"].view == "front"
    assert dims["hole_0_x"].view == "front"
    assert dims["hole_0_x"].expected_mm == 60.0  # front drawn x = model x: 60 - 0
    assert dims["hole_0_y"].expected_mm == 5.0  # front drawn y = model z: 5 - 0
    assert "hole_0_depth" not in dims  # through, so no depth


def test_a_side_hole_is_skipped_with_a_reason_when_its_view_is_not_in_the_drawing() -> (
    None
):
    side = {
        "diameter_mm": 4.0,
        "center_mm": [60.0, 0.0, 5.0],
        "axis": [0.0, 1.0, 0.0],
        "depth_mm": 80.0,
    }
    plan = plan_feature_dimensions(_insp(PLATE, [side]), ["top"])
    assert [s.reason for s in plan.skipped if s.id == "hole_0"] == [
        "the front view, which shows this hole round, is not in the drawing"
    ]
    assert not any(d.id.startswith("hole_0") for d in plan.dimensions)


def test_a_hole_that_is_not_axis_aligned_is_skipped_with_a_reason() -> None:
    tilted = {
        "diameter_mm": 4.0,
        "center_mm": [60.0, 40.0, 5.0],
        "axis": [0.6, 0.0, 0.8],
        "depth_mm": 10.0,
    }
    plan = plan_feature_dimensions(_insp(PLATE, [tilted]), ["front", "top", "right"])
    assert [s.reason for s in plan.skipped if s.id == "hole_0"] == [
        "the hole axis is not along X, Y or Z"
    ]


def test_more_than_25_dimensions_adds_a_density_warning_without_dropping_any() -> None:
    # Nine through holes, each a different diameter (nine groups). 3 overall + 9 groups + 9 x + 9 y = 30.
    holes = [
        {
            "diameter_mm": float(d),
            "center_mm": [10.0 * d, 10.0, 0.0],
            "axis": [0.0, 0.0, 1.0],
            "depth_mm": 10.0,
        }
        for d in range(1, 10)
    ]
    plan = plan_feature_dimensions(_insp(PLATE, holes), ["front", "top"])
    assert len(plan.dimensions) == 30
    assert plan.warnings == ["30 dimensions: above 25, the sheet may be dense"]


def test_without_a_bounding_box_only_the_skip_reason_remains() -> None:
    plan = plan_feature_dimensions(_insp(None, [BLIND]), ["front", "top"])
    assert plan.dimensions == []
    assert [s.id for s in plan.skipped] == ["overall"]
