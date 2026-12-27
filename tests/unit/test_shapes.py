"""CH-7: the words of the request decide whether the chosen intent can build it."""

from __future__ import annotations

import time

import pytest

from agent_core.requirements.shapes import (
    refused_build,
    refused_new_part,
    shape_problem,
)

PLATE, BOX, ROUND = "create_mounting_plate", "create_box", "create_cylinder"


@pytest.mark.parametrize(
    ("intent", "text", "words"),
    [
        (BOX, "Create an L-shaped bracket, 60 mm by 40 mm, 5 mm thick.", "L-shaped"),
        (BOX, "An L shaped block, 60 x 40 x 5 mm", "L shaped"),
        (BOX, "L-bracket 60 x 40 x 5 mm", "L-bracket"),
        (BOX, "Block in the shape of a T, 60 x 40 x 5 mm", "in the shape of a T"),
        (BOX, "Make a star-shaped plate 60 x 40 x 5 mm", "star-shaped"),
        (BOX, "Create a bracket 60 x 40 x 5 mm", "bracket"),
        (BOX, "A hollow box 60 x 40 x 30 mm", "hollow"),
        (BOX, "Box 60 x 40 x 30 mm with a 2 mm wall thickness", "wall thickness"),
        (BOX, "Box 60 x 40 x 30 mm with a slot", "slot"),
        (BOX, "Box 60 x 40 x 30 mm with 2 mm chamfers", "chamfers"),
        (BOX, "Box 60 x 40 x 30 mm with a 10 mm hole", "hole"),
        (BOX, "A box 60 x 40 x 30 mm with a cylinder on top", "cylinder"),
        (BOX, "A round plate 60 mm across, 5 mm thick", "round"),
        (ROUND, "Make a hollow tube, 50 mm outer diameter", "hollow"),
        (ROUND, "Tube 50 mm outer diameter, 100 mm long", "Tube"),
        (ROUND, "Cylinder 50 mm diameter, inner diameter 40 mm", "inner diameter"),
        (ROUND, "Model a sphere 50 mm in diameter.", "sphere"),
        (ROUND, "A tapered cylinder 50 mm in diameter", "tapered"),
        (ROUND, "Cylinder 20 mm in diameter with an M6 threaded hole", "threaded"),
        (PLATE, "Plate 100 x 60 x 5 mm, rounded corners, four 6 mm holes", "rounded"),
        (PLATE, "Plate 100 x 60 x 5 mm with four countersunk holes", "countersunk"),
        (PLATE, "Circular plate 100 mm with four 6 mm holes", "Circular"),
        (PLATE, "Plate for a motor with a slot and four 6 mm holes", "slot"),
    ],
)  # fmt: skip
def test_what_cannot_be_built_is_named(intent, text, words):
    problem = shape_problem(intent, text)
    assert problem is not None and problem.words == words
    assert f'"{words}"' in problem.message


@pytest.mark.parametrize(
    ("intent", "text"),
    [
        (BOX, "Create a box with length 100 mm, width 60 mm and height 30 mm"),
        (BOX, "Give me a solid block: 75 mm long, 45 mm wide, 25 mm high."),
        (BOX, "Make a plate 60 x 40 x 5 mm without holes or slots"),
        (BOX, "A solid cube of 20 mm, not hollow"),
        (BOX, "A rectangular shaped block 60 x 40 x 5 mm"),
        (BOX, "Block 60 x 40 x 5 mm for a gear motor"),
        (BOX, "Box two and a half inches long, 1 in wide and 1 in high, just in case"),
        (ROUND, "Make me a round bar, 32 mm diameter and 110 mm high."),
        (ROUND, "I need a cylinder, not too big."),
        (ROUND, "Steel shaft 20 mm in diameter, 1.5 m long, no keyway"),
        (PLATE, "Mounting plate 120 x 80 x 10 mm, four 8 mm bolt holes, 10 mm from the edges"),
        (PLATE, "Plate 120 x 80 x 10 mm with four round 8 mm holes"),
        (PLATE, "A plate to hold a pipe, 120 x 80 x 10 mm, with four 8 mm holes"),
        (PLATE, "Block 120 x 80 x 10 mm with four cylindrical through holes of 8 mm"),
    ],
)  # fmt: skip
def test_what_can_be_built_passes(intent, text):
    assert shape_problem(intent, text) is None


@pytest.mark.parametrize("text", ["Make a gizmo 60 x 40 x 5 mm", "60 x 40 x 5 mm", ""])
def test_a_text_that_names_no_known_shape_is_refused(text):
    problem = shape_problem(BOX, text)
    assert problem is not None and problem.words == ""
    assert "does not name a shape" in problem.message


def test_other_intents_are_not_checked():
    text = "Change the inner diameter of the hollow tube 'sleeve' to 20 mm"
    assert shape_problem("modify_parameter", text) is None
    assert shape_problem("inspect_document", "Describe my L-shaped bracket") is None


def test_an_attachment_is_read_only_when_the_request_names_no_shape():
    build = "Build the part in the file"
    assert shape_problem(BOX, build, ["Box 60 x 40 x 5 mm"]) is None
    assert shape_problem(BOX, build, ["L-shaped part 60 x 40 x 5 mm"]).words == "L-shaped"  # fmt: skip
    assert shape_problem(BOX, build, ["60 x 40 x 5 mm"]).words == ""
    assert shape_problem(BOX, "Build the box in the file", ["Notes on slots"]) is None


def test_a_drawing_need_not_be_named_but_another_shape_is_refused():
    assert shape_problem(PLATE, "Build this drawing", drawing=True) is None
    assert shape_problem(PLATE, "Build this L-shaped part", drawing=True) is not None


def test_a_long_text_is_checked_quickly():
    for text in ("no a or " * 6000, "for " * 12000, "a-" * 24000, "round 8 mm " * 4000):
        start = time.perf_counter()
        shape_problem(BOX, text)
        assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Design an L-shaped bracket 100 mm long.", "L-shaped"),
        ("could you please make me a sphere?", "sphere"),
        ("I want to build a hollow box", "hollow"),
        ("Design a car.", ""),
    ],
)
def test_an_order_to_build_something_else_is_recognised(text, words):
    assert refused_build(text).words == words


@pytest.mark.parametrize(
    "text",
    [
        "Create a box 10 mm x 20 mm x 30 mm",  # can be built
        "Make a list of the shop rules",
        "Design rules for holes",
        "What do we do with a bracket?",
        "How is a gear stored?",
    ],
)
def test_what_is_no_order_to_build_something_else(text):
    assert refused_build(text) is None


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Design an L-shaped bracket 100 mm long.", "L-shaped"),
        ("make me a hollow box", "hollow"),
        ("Make a slot in document plate", "slot"),
        ("Make a part in the shape of an egg", "in the shape of an egg"),
        ("Make the slot wider in document plate", None),
        ("Make a change to the slot in document plate", None),
        ("Make a small adjustment, the slot is too wide", None),
        ("Make a hole in the bracket bigger", None),
        ("Make the bracket 100 mm long", None),
        ("In document bracket_plate change plate_width to 95 mm.", None),
        ("Create a box 10 mm x 20 mm x 30 mm", None),
        ("Describe the bracket", None),
    ],
)
def test_a_new_part_that_the_model_calls_a_change(text, words):
    """D-086: the refusal must not swallow a change of an existing part."""
    problem = refused_new_part(text)
    assert (problem.words if problem else None) == words
