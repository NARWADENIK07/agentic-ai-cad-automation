"""F36-BOX-NAME: "Box 80 mm long, ... The height should be 35 mm." is a new box, not a change of a document "Box"."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from agent_core.eval.runner import RecordingProvider, run_cases
from agent_core.eval.suites import load_suite
from agent_core.requirements.shapes import new_part_intent
from llm_gateway import FakeProvider


@pytest.mark.parametrize(
    "text,intent",
    [
        ("Box 80 mm long, 50 mm wide and 20 mm high. The height should be 35 mm.", "create_box"),
        ("A block 80 x 50 x 20 mm.", "create_box"),
        ("Please make a box 80 mm long, 50 mm wide, 20 mm high", "create_box"),
        ("Cylinder 30 mm in diameter and 50 mm high, diameter 32 mm.", "create_cylinder"),
        ("Mounting plate 120 mm long, 60 mm wide, 8 mm thick, four 7 mm holes.", "create_mounting_plate"),
    ],
)  # fmt: skip
def test_a_shape_with_all_its_dimensions_is_a_new_part(text, intent):
    assert new_part_intent(text) == intent


@pytest.mark.parametrize(
    "text",
    [
        "Plate 12 mm thick",
        "Box 80 mm long and 50 mm wide",
        "Make the box 80 mm long, 50 mm wide and 20 mm high",
        "Make box 80 mm long, 50 mm wide and 20 mm high",
        "Box 80 mm long, 50 mm wide, 20 mm high: change the height to 35 mm",
        "Box: set length 80 mm, width 50 mm, height 20 mm",
        "In document Box make it 80 mm long, 50 mm wide and 20 mm high",
        "Box 80 mm long, 50 mm wide and 20 mm high now, was 10 mm",
        "The plate must be 150 mm long, 60 mm wide, 8 mm thick",
        "",
    ],
)
def test_words_that_may_mean_a_change_are_left_to_the_model(text):
    assert new_part_intent(text) is None


def test_the_agent_asks_for_the_height_although_the_model_says_change():
    case = next(c for c in load_suite("extended") if c.id == "conflict_box_height")
    answers: list[dict | BaseModel] = [
        {"intent": "modify_parameter", "confidence": 0.9, "reason": "x"},
        {
            "fields": [
                {"field": "length", "value": 80, "unit": "mm", "source_span": "80 mm long"},
                {"field": "width", "value": 50, "unit": "mm", "source_span": "50 mm wide"},
                {"field": "height", "value": 20, "unit": "mm", "source_span": "20 mm high"},
            ]
        },
    ]  # fmt: skip
    outcomes, _ = run_cases([case], RecordingProvider(FakeProvider(answers)))
    assert outcomes[0].intent == "create_box" and outcomes[0].asked == ["height"]
