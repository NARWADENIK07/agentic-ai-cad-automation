"""A value is kept only when the text really states it for that field, with that unit.

Every case is a mistake a real model made (llama3.1:8b, 2026-12-25) or one step away from it.
"""

from __future__ import annotations

import time

import pytest

from agent_core.requirements import ExtractionResult, build_requirements
from agent_core.requirements.numbers import written_lengths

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


# --- found in the review of the first version of these checks (CH-6) ----------------------------------


@pytest.mark.parametrize(
    ("request_text", "span"),
    [
        ("Box 50-mm long", "50-mm long"),
        ("Box 50 ±0.1 mm long", "50 ±0.1 mm long"),
        ("Box 50 x 30 x 20 in mm", "50 x 30 x 20 in mm"),
        ("Box 50 x 30 x 20, in mm", "50 x 30 x 20"),
        ("Box, length in mm: 50", "length in mm: 50"),
        ("Box, dimensions (mm): 50 x 30 x 20", "50 x 30 x 20"),
        ("Box with sides 50, 30 and 20 mm", "50, 30 and 20 mm"),
        ("Box 30mm,50mm,20mm", "50mm"),
        ("Box 50 mm from end to end", "50 mm from end to end"),
        ("Box 50 mm from one side to the other", "50 mm"),
    ],
)
def test_other_ways_to_write_a_size_are_understood(request_text, span):
    values, asks = extract(BOX, request_text, ("length", 50, "mm", span))
    assert values == {"length": 50.0} and asks == {}


def test_in_mm_is_not_inches():
    values, _ = extract(
        BOX, "Box 50 x 30 x 20 in mm", ("length", 50, "in", "50 x 30 x 20 in")
    )
    assert values == {}


@pytest.mark.parametrize("value", ["1,000", 1])
def test_one_thousand_is_never_read_as_one(value):
    values, _ = extract(BOX, "Box 1,000 mm long", ("length", value, "mm", "1,000 mm"))
    assert values == {}


def test_a_new_value_may_be_a_distance_from_the_edges():
    values, _ = extract(
        "modify_parameter",
        "In plate_a set hole_edge_offset to 15 mm from the edges",
        ("new_value", 15, "mm", "15 mm from the edges"),
    )
    assert values == {"new_value": 15.0}


def test_the_hole_size_is_not_the_thickness_and_the_hole_keeps_it():
    values, _ = extract(
        PLATE,
        "Plate 120 mm by 80 mm with four 8 mm holes",
        ("plate_thickness", 8, "mm", "8 mm holes"),
        ("hole_diameter", 8, "mm", "8 mm holes"),
        ("hole_edge_offset", 8, "mm", "8 mm holes"),
    )
    assert values == {"hole_diameter": 8.0}


def test_the_thickness_is_not_a_hole_size():
    values, _ = extract(
        PLATE,
        "Plate 10 mm thick with four holes",
        ("hole_diameter", 10, "mm", "10 mm thick"),
        ("hole_edge_offset", 10, "mm", "10 mm thick"),
    )
    assert values == {}


def test_the_plate_thickness_is_not_also_the_distance():
    values, _ = extract(
        PLATE,
        "Plate 120 mm x 80 mm x 10 mm with four 8 mm holes",
        ("plate_thickness", 10, "mm", "10 mm"),
        ("hole_edge_offset", 10, "mm", "10 mm"),
    )
    assert values == {"plate_thickness": 10.0}


def test_the_plate_width_is_not_also_the_thickness():
    values, _ = extract(
        PLATE,
        "Plate 120 mm by 80 mm with four 8 mm holes",
        ("plate_width", 80, "mm", "80 mm"),
        ("plate_thickness", 80, "mm", "80 mm"),
    )
    assert values == {"plate_width": 80.0}


def test_a_square_plate_uses_one_number_for_two_sides():
    values, _ = extract(
        PLATE,
        "Plate 80 mm square",
        ("plate_length", 80, "mm", "80 mm square"),
        ("plate_width", 80, "mm", "80 mm square"),
    )
    assert values == {"plate_length": 80.0, "plate_width": 80.0}


def test_equal_sizes_are_kept_when_only_the_plate_says_which_is_which():
    values, _ = extract(
        PLATE,
        "Plate 10 mm thick, four holes with a diameter of 10 mm",
        ("plate_thickness", 10, "mm", "10 mm thick"),
        ("hole_diameter", 10, "mm", "diameter of 10 mm"),
    )
    assert values == {"plate_thickness": 10.0, "hole_diameter": 10.0}


@pytest.mark.parametrize("words", ["in from the edges", "from the top-left corner"])
def test_more_ways_to_write_a_distance_are_not_a_diameter(words):
    values, _ = extract(
        PLATE,
        f"Plate, four holes 0.75 inches {words}",
        ("hole_diameter", 0.75, "inches", f"0.75 inches {words}"),
    )
    assert "hole_diameter" not in values


@pytest.mark.parametrize(
    ("text", "span", "expected"),
    [
        ("Two holes at (10, 10) and (90, 50)", "(10, 10) and (90, 50)", None),
        ("Two 6 mm holes at (10, 10) and (90, 50)", "6 mm holes at (10, 10) and (90, 50)", None),
        ("Two holes at (10, 10) and (90, 50) cm", "(10, 10) and (90, 50) cm", None),
        ("Two holes at (10, 10) and (90, 50) mm", "(10, 10) and (90, 50)", True),
        ("Two holes at (10 mm, 10 mm) and (90 mm, 50 mm)", "(10 mm, 10 mm) and (90 mm, 50 mm)", True),
        ("All dimensions in mm. Two holes at (10, 10) and (90, 50)", "(10, 10) and (90, 50)", True),
    ],
)  # fmt: skip
def test_the_unit_of_hole_positions_must_be_written(text, span, expected):
    pairs = [[10, 10], [90, 50]]
    values, _ = extract(PLATE, text, ("hole_positions", pairs, "mm", span))
    assert values.get("hole_positions") == (pairs if expected else None)


@pytest.mark.parametrize(
    "text",
    [
        "Plate 120 mm from edge to edge with four holes",
        "Holes at (10, 10) mm from the center, label 5 mm from the edges",
        "Holes 10 mm from the edges, slot 5 mm from the corner",
    ],
)
def test_the_reference_is_asked_when_the_words_do_not_settle_it(text):
    assert extract(PLATE, text)[0] == {}


def test_two_references_from_the_model_stay_a_conflict():
    values, asks = extract(
        PLATE,
        "Holes 10 mm from the edges or the corner",
        ("hole_reference", "plate_edges", None, "from the edges"),
        ("hole_reference", "plate_corner", None, "the corner"),
    )
    assert values == {} and asks == {"hole_reference": "conflict"}


@pytest.mark.parametrize("words", ["10 millimeters from the edges", "1 in in from each edge"])  # fmt: skip
def test_the_reference_is_read_with_other_units(words):
    assert extract(PLATE, f"Holes {words}")[0] == {"hole_reference": "plate_edges"}


@pytest.mark.parametrize(
    ("choice", "span"),
    [("plate_edges", "from the center"), ("plate_center", "from the lower-left corner")],
)  # fmt: skip
def test_the_center_is_never_confused_with_the_edges(choice, span):
    values, _ = extract(
        PLATE,
        f"Holes at (10, 10) mm {span}",
        ("hole_reference", choice, None, span),
    )
    assert values == {}


def test_a_hole_size_borrowed_inside_an_attachment_is_dropped_too():
    rows = [
        {"field": f, "value": 10, "unit": "mm", "source_span": "10 mm"}
        for f in ("plate_thickness", "hole_diameter")
    ]
    found, _ = build_requirements(
        PLATE,
        ExtractionResult.model_validate({"fields": rows}),
        request="Build the plate in the note.",
        attachments=[("note.txt", "Plate 120 mm x 80 mm x 10 mm with four holes")],
    )
    assert list(found) == ["plate_thickness"]


def test_a_hostile_chain_of_numbers_is_cheap():
    text = "1 x " * 20_000
    started = time.monotonic()
    assert all(w.unit is None for w in written_lengths(None, text, text))
    assert time.monotonic() - started < 5  # it took minutes without the limit


@pytest.mark.xfail(strict=True, reason="known limit, older than CH-6: asked again")
@pytest.mark.parametrize(
    ("text", "span"), [("Box 30x50x20 mm", "30x50x20 mm"), ("Box, side Ø50 mm", "Ø50 mm")]
)  # fmt: skip
def test_numbers_glued_to_a_letter_are_read(text, span):
    assert extract(BOX, text, ("length", 50, "mm", span))[0] == {"length": 50.0}
