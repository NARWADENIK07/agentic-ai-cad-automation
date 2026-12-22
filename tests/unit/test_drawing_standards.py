"""F33 Step 2b: projection arrangements, callout text and allowed projections.

Every expected value is written out by hand here, from the spec (F33 section 6) and ISO 5456-2 / ASME
Y14.3 practice. None is derived by calling the code under test.
"""

from __future__ import annotations

import pytest

from engineering.drawing_engine.standards import (
    ARRANGEMENTS,
    arrangement,
    hole_callout,
    projection_allowed,
)


def test_first_angle_top_is_below_the_front_and_the_right_side_view_is_left_of_it() -> (
    None
):
    a = arrangement("first_angle")
    assert a.top == "below_front"
    assert a.right_side == "left_of_front"


def test_third_angle_top_is_above_the_front_and_the_right_side_view_is_right_of_it() -> (
    None
):
    a = arrangement("third_angle")
    assert a.top == "above_front"
    assert a.right_side == "right_of_front"


def test_only_the_two_projection_methods_have_an_arrangement() -> None:
    assert set(ARRANGEMENTS) == {"first_angle", "third_angle"}


@pytest.mark.parametrize(
    ("standard", "projection", "allowed"),
    [
        ("ISO", "first_angle", True),
        ("ISO", "third_angle", True),
        ("ASME", "third_angle", True),
        ("ASME", "first_angle", False),
    ],
)
def test_projection_allowed_by_standard(
    standard: str, projection: str, allowed: bool
) -> None:
    assert projection_allowed(standard, projection) is allowed  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("standard", "count", "diameter", "text"),
    [
        ("ISO", 4, 8.0, "4× Ø8"),
        ("ASME", 4, 8.0, "4X Ø8"),
        ("ISO", 1, 8.0, "Ø8"),
        ("ASME", 1, 8.0, "Ø8"),
        ("ISO", 2, 6.5, "2× Ø6.5"),
    ],
)
def test_hole_callout_text_per_standard(
    standard: str, count: int, diameter: float, text: str
) -> None:
    assert hole_callout(standard, count, diameter) == text  # type: ignore[arg-type]


def test_hole_callout_refuses_zero_count_and_zero_diameter() -> None:
    with pytest.raises(ValueError):
        hole_callout("ISO", 0, 8.0)
    with pytest.raises(ValueError):
        hole_callout("ISO", 4, 0.0)


def test_left_side_view_is_on_the_opposite_side_to_the_right_side_view() -> None:
    # First angle: right view left of front, so the left-side view is right of front (hand-stated).
    assert arrangement("first_angle").left_side == "right_of_front"
    # Third angle: right view right of front, so the left-side view is left of front (hand-stated).
    assert arrangement("third_angle").left_side == "left_of_front"


def test_projection_label_text_is_tied_to_the_arrangement_rule() -> None:
    from engineering.drawing_engine.standards import projection_label

    # Label written by hand. "FIRST" must follow the first-angle arrangement (top below the front view).
    assert projection_label("first_angle") == "FIRST ANGLE PROJECTION"
    assert projection_label("third_angle") == "THIRD ANGLE PROJECTION"
    for projection in ("first_angle", "third_angle"):
        says_first = projection_label(projection).startswith("FIRST")  # type: ignore[arg-type]
        assert says_first == (arrangement(projection).top == "below_front")  # type: ignore[arg-type]
