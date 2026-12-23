"""F33 Step 2c: layout by arrangement, overrides and collision rules.

Expected positions are worked out by hand in each test from the stated inputs (not by calling the code
under test). Constants used by hand: A3 usable area (10, 30, 410, 287) mm; GAP 25 mm; a view box is
inflated by 25 mm on each side for the inside rule; boxes overlap only if their interiors meet.
"""

from __future__ import annotations

import pytest

from engineering.drawing_engine.layout import (
    LayoutError,
    check_layout,
    layout_views,
    place_views,
)

SIZE = (120.0, 80.0, 10.0)  # x, y, z in model mm; plate 120 x 80 x 10


def _close(
    actual: dict[str, tuple[float, float]], expected: dict[str, tuple[float, float]]
) -> None:
    assert set(actual) == set(expected)
    for vid, (ex, ey) in expected.items():
        ax, ay = actual[vid]
        assert ax == pytest.approx(ex, abs=1e-9), vid
        assert ay == pytest.approx(ey, abs=1e-9), vid


# Hand values, A3, scale 1:1, all three orthographic views.
# Usable 400 x 257. Widths: front 120, top 120, right 80. total_w = 120 + 25 + 80 = 225, x0 = 10 + 87.5 = 97.5.
# total_h = front 10 + 25 + top 80 = 115, y0 = 30 + 71 = 101.
THIRD_ALL = {"front": (157.5, 106.0), "top": (157.5, 176.0), "right": (282.5, 106.0)}
FIRST_ALL = {"front": (262.5, 211.0), "top": (262.5, 141.0), "right": (137.5, 211.0)}
# Hand values, A3, front and top only. total_w = 120, x0 = 150.
THIRD_FT = {"front": (210.0, 106.0), "top": (210.0, 176.0)}
FIRST_FT = {"front": (210.0, 211.0), "top": (210.0, 141.0)}


def test_third_angle_places_top_above_and_right_view_right_of_front() -> None:
    centers = place_views(
        "A3", SIZE, ["front", "top", "right"], 1.0, projection="third_angle"
    )
    _close(centers, THIRD_ALL)


def test_first_angle_places_top_below_and_right_view_left_of_front() -> None:
    centers = place_views(
        "A3", SIZE, ["front", "top", "right"], 1.0, projection="first_angle"
    )
    _close(centers, FIRST_ALL)


def test_front_and_top_only_third_and_first_angle() -> None:
    _close(
        place_views("A3", SIZE, ["front", "top"], 1.0, projection="third_angle"),
        THIRD_FT,
    )
    _close(
        place_views("A3", SIZE, ["front", "top"], 1.0, projection="first_angle"),
        FIRST_FT,
    )


def test_the_f24_form_has_the_f24_positions_and_no_projection_of_its_own() -> None:
    # F24 always drew third-angle; those hand values stay. D-057: the projection must be named.
    first = layout_views("A3", SIZE, ["front", "top"], 1.0, projection="first_angle")
    _close(first or {}, FIRST_FT)
    with pytest.raises(TypeError):
        layout_views("A3", SIZE, ["front", "top"], 1.0)
    _close(
        layout_views("A3", SIZE, ["front", "top"], 1.0, projection="third_angle") or {},
        THIRD_FT,
    )


def test_exact_fit_is_allowed_and_one_millimetre_more_is_not() -> None:
    # A3 usable width 400 mm; total = width + 2 * 25 mm gap. Width 350 fits exactly; 351 does not.
    exact = layout_views(
        "A3", (350.0, 80.0, 10.0), ["front", "top"], 1.0, projection="third_angle"
    )
    assert exact is not None
    assert exact["front"] == pytest.approx((210.0, 106.0))
    assert (
        layout_views(
            "A3", (351.0, 80.0, 10.0), ["front", "top"], 1.0, projection="third_angle"
        )
        is None
    )


def test_views_that_do_not_fit_raise_views_do_not_fit() -> None:
    # A4 usable width 277 mm; a 400 mm plate cannot fit even before any gap.
    with pytest.raises(LayoutError) as info:
        place_views(
            "A4", (400.0, 80.0, 10.0), ["front", "top"], 1.0, projection="third_angle"
        )
    assert info.value.reason == "views_do_not_fit"
    assert (
        layout_views(
            "A4", (400.0, 80.0, 10.0), ["front", "top"], 1.0, projection="third_angle"
        )
        is None
    )


def test_override_that_overlaps_another_view_is_refused_with_both_ids() -> None:
    # Front moved to (100, 200): box x 40..160, y 195..205. Top (third, centre 210,176) box x 150..270, y 136..216.
    with pytest.raises(LayoutError) as info:
        place_views(
            "A3",
            SIZE,
            ["front", "top"],
            1.0,
            projection="third_angle",
            overrides={"front": (100.0, 200.0)},
        )
    assert info.value.reason == "views_overlap"
    assert info.value.view_ids == ["front", "top"]


def test_override_that_pushes_a_view_outside_the_sheet_is_refused() -> None:
    # Front moved to x = 5: its inflated box starts at 5 - 60 - 25 = -80, left of the usable edge 10.
    with pytest.raises(LayoutError) as info:
        place_views(
            "A3",
            SIZE,
            ["front", "top"],
            1.0,
            projection="third_angle",
            overrides={"front": (5.0, 106.0)},
        )
    assert info.value.reason == "view_outside_sheet"
    assert info.value.view_ids == ["front"]


def test_override_naming_a_view_not_placed_is_refused() -> None:
    with pytest.raises(LayoutError) as info:
        place_views(
            "A3",
            SIZE,
            ["front", "top"],
            1.0,
            projection="third_angle",
            overrides={"right": (300.0, 100.0)},
        )
    assert info.value.reason == "unknown_view"
    assert info.value.view_ids == ["right"]


def test_valid_override_is_applied() -> None:
    # Top moved to (300, 176): box x 240..360, y 136..216; the front box x 150..270, y 101..111 do not meet it.
    centers = place_views(
        "A3",
        SIZE,
        ["front", "top"],
        1.0,
        projection="third_angle",
        overrides={"top": (300.0, 176.0)},
    )
    assert centers["top"] == pytest.approx((300.0, 176.0))
    assert centers["front"] == pytest.approx((210.0, 106.0))


def test_isometric_takes_the_top_right_free_corner_inset_by_the_gap() -> None:
    # Isometric 100 x 100 mm. Top-right candidate: centre (410 - 25 - 50, 287 - 25 - 50) = (335, 212), box
    # x 285..385, y 162..262. The third-angle top box is x 150..270, so the corner is free.
    centers = place_views(
        "A3",
        SIZE,
        ["front", "top", "isometric"],
        1.0,
        projection="third_angle",
        isometric_mm=(100.0, 100.0),
    )
    assert centers["isometric"] == pytest.approx((335.0, 212.0))


def test_isometric_that_fits_no_free_corner_is_refused() -> None:
    # 300 x 100 mm isometric: every corner box meets the front or top view, so no corner is free.
    with pytest.raises(LayoutError) as info:
        place_views(
            "A3",
            SIZE,
            ["front", "top", "isometric"],
            1.0,
            projection="third_angle",
            isometric_mm=(300.0, 100.0),
        )
    assert info.value.reason == "views_do_not_fit"
    assert info.value.view_ids == ["isometric"]


def test_check_layout_direct_inside_and_overlap_rules() -> None:
    # A box at x 5..15 is outside once inflated (5 - 25 < 10). A box that touches another edge is not an overlap.
    with pytest.raises(LayoutError) as info:
        check_layout("A3", {"a": (5.0, 100.0, 15.0, 110.0)})
    assert info.value.reason == "view_outside_sheet"
    check_layout(
        "A3", {"a": (100.0, 100.0, 200.0, 150.0), "b": (200.0, 100.0, 300.0, 150.0)}
    )  # touching only
    with pytest.raises(LayoutError) as info:
        check_layout(
            "A3", {"a": (100.0, 100.0, 200.0, 150.0), "b": (190.0, 100.0, 300.0, 150.0)}
        )
    assert info.value.reason == "views_overlap"


# Left side view (D-046 amendment). Hand values, A3, scale 1:1, all four views.
# Side widths: right and left are both 80 mm (y). Blocks: 80 + 25 = 105 each side, total_w = 105 + 120 + 105 = 330,
# x0 = 10 + (400 - 330) / 2 = 45. Column left edge = 45 + 105 = 150, column centre x = 210.
THIRD_ALL_LEFT = {
    "front": (210.0, 106.0),
    "top": (210.0, 176.0),
    "right": (335.0, 106.0),  # right block on the right: 150 + 120 + 25 + 40
    "left": (85.0, 106.0),  # left block on the left: 45 + 40
}
FIRST_ALL_LEFT = {
    "front": (210.0, 211.0),
    "top": (210.0, 141.0),
    "right": (85.0, 211.0),  # first angle: right view on the left
    "left": (335.0, 211.0),  # first angle: left view on the right
}


def test_four_views_third_angle_puts_left_on_the_left_and_right_on_the_right() -> None:
    centers = place_views(
        "A3", SIZE, ["front", "top", "right", "left"], 1.0, projection="third_angle"
    )
    _close(centers, THIRD_ALL_LEFT)


def test_four_views_first_angle_mirrors_the_side_views() -> None:
    centers = place_views(
        "A3", SIZE, ["front", "top", "right", "left"], 1.0, projection="first_angle"
    )
    _close(centers, FIRST_ALL_LEFT)


def test_front_and_left_only_third_angle_is_centred_in_height() -> None:
    # Only the front column (height 10): y0 = 30 + (257 - 10) / 2 = 153.5, front centre y = 158.5.
    # Width 105 + 120 = 225, x0 = 97.5. Left centre x = 97.5 + 40 = 137.5; column centre x = 97.5 + 105 + 60 = 262.5.
    centers = place_views("A3", SIZE, ["front", "left"], 1.0, projection="third_angle")
    _close(centers, {"front": (262.5, 158.5), "left": (137.5, 158.5)})


# ---- room for the notes (D-046 addendum 5)


def test_notes_move_the_views_down_by_half_the_reserved_strip() -> None:
    # Two notes: 9 + 4 + 2 = 15 mm strip. Usable height 257 -> 242, so the centred stack drops 7.5 mm.
    centers = place_views(
        "A3", SIZE, ["front", "top"], 1.0, projection="third_angle", note_count=2
    )
    _close(centers, {"front": (210.0, 98.5), "top": (210.0, 168.5)})


def test_no_notes_changes_nothing() -> None:
    _close(
        place_views(
            "A3", SIZE, ["front", "top"], 1.0, projection="third_angle", note_count=0
        ),
        THIRD_FT,
    )


def test_a_view_placed_over_the_notes_is_refused() -> None:
    # Top view 80 mm high, inflated by 25: with its centre at y = 222 its top is 287, the frame top.
    at = {"front": (210.0, 90.0), "top": (210.0, 222.0)}
    views = ["front", "top"]
    place_views("A3", SIZE, views, 1.0, projection="third_angle", overrides=at)
    with pytest.raises(LayoutError) as err:
        place_views(
            "A3",
            SIZE,
            views,
            1.0,
            projection="third_angle",
            overrides=at,
            note_count=1,
        )
    assert err.value.reason == "view_outside_sheet" and err.value.view_ids == ["top"]


def test_every_drawn_note_stays_inside_the_reserved_strip() -> None:
    from engineering.drawing_engine.models import frame_rect, usable_rect
    from engineering.drawing_engine.primitives import build_primitives
    from tests.unit.test_drawing_render_v2 import _model

    model = _model().model_copy(update={"notes": ["a", "b", "c"]})
    texts = [t for t in build_primitives(model).texts if t.group == "notes"]
    assert len(texts) == 4  # the heading and three notes
    bottom = usable_rect(model.sheet, 3)[3]
    assert all(bottom < t.y < frame_rect(model.sheet)[3] for t in texts)
