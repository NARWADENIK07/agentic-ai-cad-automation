"""CH-8 (D-072): code reads which dimension gets which length; what it cannot read for sure it does not guess."""

from __future__ import annotations

import time

import pytest

from agent_core.requirements import FIELDS, apply_answers
from agent_core.requirements.change_text import (
    is_no_name,
    number_from_words,
    read_changes,
    said_part,
    written_document,
)


def pairs(text: str) -> list[tuple[str | None, float | None]]:
    return [
        (c.name, None if c.value_mm is None else round(c.value_mm, 6))
        for c in read_changes(text)
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Length: 120 mm\nWidth: 80 mm", [("length", 120), ("width", 80)]),
        ("length = 12 in, width = 5 cm", [("length", 304.8), ("width", 50)]),
        ("120 mm long, 80 mm wide", [("length", 120), ("width", 80)]),
        ("40 mm height 120 mm length", [("height", 40), ("length", 120)]),
        ("height 40 mm length 120 mm", [("height", 40), ("length", 120)]),
        ("Length (mm): 120\nWidth (mm): 80", [("length", 120), ("width", 80)]),
        ("length 120, width 80, all in mm", [("length", 120), ("width", 80)]),
        ("length and width to 100 mm", [("length", 100), ("width", 100)]),
        ("length and width to 120 and 80 mm", [("length", 120), ("width", 80)]),
        ("length from 100 mm to 120 mm", [("length", 120)]),
        ("length 100 -> 120 mm", [("length", 120)]),
        ("the width from 60 to 50 mm", [("width", 50)]),
        ("height of the box to 40 mm", [("box height", 40)]),
        ("set box_length to 120 mm", [("box_length", 120)]),
        ("base_pad.length to 40 mm", [("base_pad.length", 40)]),
        ("length of this one 120 mm", [("length", 120)]),
        ("length two hundred mm, width ninety-five mm", [("length", 200), ("width", 95)]),
    ],
)  # fmt: skip
def test_a_length_belongs_to_the_word_beside_it(text, expected):
    assert pairs(text) == expected


@pytest.mark.parametrize(
    ("text", "expected", "why"),
    [
        ("change to 45 mm", (None, 45), ""),
        ("increase the length by 20 mm", ("length", None), "difference"),
        ("make it 20 mm longer", ("length", None), "difference"),
        ("length to 1,000 mm", ("length", None), "certain"),
        ("length to twenty thirty mm", ("length", None), "certain"),
        ("length to 4 and 1/2 in", ("length", None), "certain"),
        ("length to 120", ("length", None), "without a unit"),
        ("length to 0 mm", ("length", None), "greater than zero"),
        ("length to -5 mm", ("length", None), "greater than zero"),
    ],
)
def test_what_is_not_certain_has_no_value_and_says_why(text, expected, why):
    (only,) = read_changes(text)
    assert (only.name, only.value_mm) == expected and why in only.note


def test_a_list_that_does_not_fit_its_names_gives_no_value():
    read = read_changes("length and width to 100 mm, 80 mm and 40 mm")
    assert [c.name for c in read] == ["length", "width"]
    assert all(c.value_mm is None and "which value" in c.note for c in read)


def test_the_word_that_owns_a_dimension_is_kept():
    (slot,), (pad,) = (
        read_changes("slot length 20 mm"),
        read_changes("length of base_pad to 4 mm"),
    )
    assert (slot.owner, slot.name) == ("slot", "length")
    assert (pad.owner, pad.name) == ("base_pad", "length")


@pytest.mark.parametrize(
    ("words", "value"),
    [
        ("forty", 40), ("one hundred and twenty", 120), ("a hundred", 100), ("ninety-nine", 99),
        ("nine hundred and ninety-nine", 999), ("hundred", 100), ("twenty thirty", None),
        ("one thousand", None), ("two point five", None), ("twenty hundred", None), ("forty and fifty", None),
    ],
)  # fmt: skip
def test_number_words(words, value):
    assert number_from_words(words) == value


def test_documents_are_named_only_for_sure():
    known = ["box", "box_2", "bracket"]
    assert written_document("In document box set it", known) == "box"
    assert written_document("Set the length of box_2", known) == "box_2"
    assert written_document("Modify the existing box", known) is None
    assert written_document("change box_2 and document box", known) == "box"
    assert said_part("the existing box") == "box" and said_part("box or plate") is None


@pytest.mark.parametrize("raw", ["mm", "MM", "45", "45 mm", "1.5", "inches"])
def test_a_unit_or_a_value_is_no_parameter_name(raw):
    assert is_no_name(raw)
    reqs, issues = apply_answers("modify_parameter", {}, {"parameter_name": raw})
    assert reqs == {} and issues[0].question.endswith(FIELDS["parameter_name"].question)


def test_a_name_is_a_name():
    assert not any(is_no_name(n) for n in ("length", "x0", "base_pad.length", "m_1"))


def test_a_hostile_text_stays_cheap():
    start = time.perf_counter()
    for text in (
        "length " * 3000 + "5 mm " * 1000,
        "one " * 5000,
        "1," * 5000,
        "from " * 3000 + "1 by " * 2000,
    ):
        read_changes(text)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize(
    ("text", "wanted"),
    [
        ("hole diameter to 10 mm", "hole diameter"),
        ("length of base_pad to 10 mm", "base_pad.length"),
        ("box_2 length to 10 mm", "length"),  # box_2 is a document
        ("length of box_2 to 10 mm", "length"),
        ("base length to 10 mm", "length"),  # not base_pad.length, the height
        ("slot length to 10 mm", "slot length"),
    ],
)
def test_what_is_looked_up_in_the_document(text, wanted):
    from agent_core.change_targets import lookup_name

    (target,) = read_changes(text)
    assert lookup_name(target, ["box", "box_2"]) == wanted


def test_hole_diameter_finds_the_diameter_of_the_holes():
    from engineering.change_intelligence import find_dimension, find_parameter

    part = {
        "features": [
            {"id": "mount_holes_sketch", "type": "sketch", "upstream": [], "parameters": {"dimensions": {"diameter": 8.0, "x0": 10.0}}},
            {"id": "base_pad", "type": "pad", "upstream": [], "parameters": {"length_mm": 10.0}},
        ]
    }  # fmt: skip
    assert find_dimension(part, "hole diameter") is None
    (found,) = find_parameter(part, "hole diameter")
    assert (found["feature_id"], found["parameter"]) == (
        "mount_holes_sketch",
        "diameter",
    )
    assert find_parameter(part, "slot length") == []
