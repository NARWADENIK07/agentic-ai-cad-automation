"""A value is kept only when the text really states it for that field, with that unit.

Every case is a mistake a real model made (llama3.1:8b, 2026-12-25) or one step away from it.
"""

from __future__ import annotations

import pytest

from agent_core.requirements import ExtractionResult, build_requirements

PLATE, BOX = "create_mounting_plate", "create_box"


def extract(intent: str, request: str, *fields: tuple):
    rows = [
        dict(zip(("field", "value", "unit", "source_span"), f, strict=True))
        for f in fields
    ]
    found, issues = build_requirements(
        intent, ExtractionResult.model_validate({"fields": rows}), request=request
    )
    return {k: v.value for k, v in found.items()}, {i.field: i.reason for i in issues}


def test_a_unit_the_user_did_not_write_becomes_a_question():
    values, asks = extract(
        BOX, "Box 50 x 30 x 20", ("length", 50, "mm", "50"), ("height", 20, "mm", "20")
    )
    assert values == {} and asks == {
        "length": "unit_missing",
        "height": "unit_missing",
    }


def test_a_changed_unit_is_never_used():
    values, _ = extract(BOX, "Box 5 cm x 3 cm x 2 cm", ("length", 5, "mm", "5 cm"))
    assert "length" not in values


@pytest.mark.parametrize(
    "request_text",
    [
        "Box 50 x 30 x 20 mm",
        "Box 50 by 30 by 20 mm",
        "Box 50 x 30 x 20. All dimensions in mm.",
    ],
)
def test_one_unit_for_several_numbers_is_understood(request_text):
    values, asks = extract(
        BOX, request_text, ("length", 50, "mm", "50"), ("width", 30, "mm", "30")
    )
    assert values == {"length": 50.0, "width": 30.0} and asks == {}


def test_a_distance_from_the_edges_is_not_a_size():
    text = "Mounting plate 120 mm x 80 mm with four holes, 10 mm from the corners."
    values, _ = extract(
        PLATE,
        text,
        ("hole_diameter", 10, "mm", "10 mm from the corners"),
        ("plate_thickness", 10, "mm", "10 mm"),
    )
    assert "hole_diameter" not in values and "plate_thickness" not in values


def test_the_plate_thickness_is_not_also_the_hole_diameter():
    text = (
        "Mounting plate 120 mm x 80 mm x 10 mm with four holes, 10 mm from the corners."
    )
    values, _ = extract(
        PLATE,
        text,
        ("plate_thickness", 10, "mm", "10 mm"),
        ("hole_diameter", 10, "mm", "10 mm"),
    )
    assert values == {"plate_thickness": 10.0}


def test_equal_sizes_that_are_both_written_are_kept():
    text = "Plate 120 mm x 80 mm x 8 mm with four 8 mm holes, 10 mm from the edges."
    values, _ = extract(
        PLATE,
        text,
        ("plate_thickness", 8, "mm", "8 mm"),
        ("hole_diameter", 8, "mm", "8 mm holes"),
    )
    assert values["plate_thickness"] == values["hole_diameter"] == 8.0


def test_a_cube_uses_one_number_for_three_sizes():
    fields = [(n, 20, "mm", "20 mm cube") for n in ("length", "width", "height")]
    values, _ = extract(BOX, "Make a 20 mm cube.", *fields)
    assert values == {"length": 20.0, "width": 20.0, "height": 20.0}


def test_a_number_written_as_text_is_read():
    values, _ = extract(BOX, "Box length 50 mm", ("length", "50", "mm", "length 50 mm"))
    assert values == {"length": 50.0}


def test_text_that_is_not_purely_a_number_is_still_refused():
    values, _ = extract(BOX, "Box length 50 mm", ("length", "50*2", "mm", "50 mm"))
    assert values == {}


def test_a_written_distance_from_the_edges_states_the_reference():
    values, _ = extract(PLATE, "Plate with four holes 10 mm from the edges.")
    assert values == {"hole_reference": "plate_edges"}


def test_equally_spaced_from_the_edges_still_asks():
    values, _ = extract(PLATE, "Plate with four holes equally spaced from the edges.")
    assert values == {}
