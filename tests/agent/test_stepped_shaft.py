"""F39-STEPPED-SHAFT (L-29): while no model is released, "steps" is refused like "stepped".

Before this, "turned shaft with three steps" became a plan for one plain cylinder when the model called it a cylinder.
"""

from __future__ import annotations

from typing import Any

import pytest
from part_talk_support import Talk, said

from agent_core.graph.nodes.classify import refused_build, refused_new_part
from agent_core.requirements.shapes import BUILDABLE, shape_problem

SHAFT = "Turned shaft with three steps, 20 mm in diameter and 90 mm long."
PLAIN = "Cylinder 20 mm in diameter and 90 mm high."
SHAPES = ("create_cylinder", "create_box", "create_mounting_plate")


def fields() -> dict[str, Any]:
    """What a model gives for a cylinder, with the words of either request."""
    rows = (("diameter", 20, "20 mm in diameter"), ("height", 90, "90 mm"))
    return {"fields": [{"field": f, "value": v, "unit": "mm", "source_span": s} for f, v, s in rows]}  # fmt: skip


def sentence(word: str) -> str:
    return (
        f'The studio cannot build this shape yet: the request says "{word}". '
        "It can build a rectangular plate with holes, a box or a plain cylinder. Nothing was built."
    )


def start(tmp_path, request: str, intent: str = "create_cylinder") -> Any:  # noqa: ANN001
    return Talk(tmp_path, [said(intent), fields()], released=False).start(request)


def test_a_shaft_with_steps_is_refused_and_no_cylinder_is_planned(tmp_path):
    result = start(tmp_path, SHAFT)
    assert result.status == "failed" and result.plan is None
    assert result.error["details"]["reason"] == "unsupported_shape"
    assert result.error["message"] == sentence("steps")


def test_the_sentence_is_the_one_that_stepped_gets(tmp_path):
    steps = start(tmp_path / "a", SHAFT).error
    stepped = start(tmp_path / "b", "Stepped shaft, 20 mm in diameter and 90 mm long.").error  # fmt: skip
    assert steps["message"].replace("steps", "Stepped") == stepped["message"]
    assert {k: v for k, v in steps.items() if k != "message"} == {k: v for k, v in stepped.items() if k != "message"}  # fmt: skip


@pytest.mark.parametrize("intent", SHAPES)
@pytest.mark.parametrize(
    "words",
    ["with steps", "with three steps", "with 2 steps", "in three steps of 20, 30 and 40 mm", "that has Steps", "and steps at both ends"],
)  # fmt: skip
def test_steps_of_the_part_are_refused_for_each_shape(words, intent):
    noun = {"create_box": "Box", "create_mounting_plate": "Plate"}.get(intent, "Shaft")
    problem = shape_problem(intent, f"{noun} 90 mm long {words}.")
    assert problem is not None and problem.words.lower() == "steps"
    assert problem.can == BUILDABLE


@pytest.mark.parametrize("intent", ["unsupported", "modify_parameter", "inspect_document"])  # fmt: skip
def test_an_order_is_refused_whatever_the_model_calls_it(tmp_path, intent):
    result = start(tmp_path, "Make a shaft with three steps, 90 mm long.", intent)
    assert result.error["message"] == sentence("steps")


# ---- "steps" for another reason: the check cannot tell them apart, so they are refused too, as with "stepped" --------
REFUSED_TOO = [
    "I will describe the next steps later.",
    "Follow these steps: make it, then export it.",
    "The diameter can change in steps of 5 mm.",
    "It is for a ladder with steps.",
    "It is one of the steps of my project.",
]
NOT_TOUCHED = [
    "It has no steps.",
    "Without steps.",
    "Not stepped, without any steps.",
    "Export it as a STEP file.",
    "Explain it step by step.",
    "This is the first step of my project.",
    "Mind the footsteps.",
]


@pytest.mark.parametrize("words", REFUSED_TOO)
def test_a_plain_cylinder_with_steps_for_another_reason_is_refused(tmp_path, words):
    """Nothing wrong is built: the sentence names the word, so the person can leave it out."""
    result = start(tmp_path, f"{PLAIN} {words}")
    assert result.status == "failed" and result.plan is None
    assert result.error["message"] == sentence("steps")


@pytest.mark.parametrize("words", NOT_TOUCHED)
def test_a_plain_cylinder_stays_a_cylinder(tmp_path, words):
    result = start(tmp_path, f"{PLAIN} {words}")
    assert result.status == "awaiting_approval", result.error
    assert [s["operation"] for s in result.plan["steps"]] == ["create_cylinder"]


def test_a_change_of_a_part_that_is_there_stays_a_change():
    for text in ("Make the steps of the shaft longer.", "Change the three steps to 30 mm.", "Remove the steps."):  # fmt: skip
        assert shape_problem("modify_parameter", text) is None
        assert refused_new_part(text) is None


def test_a_list_of_steps_is_no_shape():
    assert refused_build("Make a list of steps for the assembly.") is None


# ---- what the fix does not cover, written down so that nobody takes it for closed ------------------------------------
@pytest.mark.parametrize(
    "request_",
    [
        "Turned shaft with a step, 20 mm in diameter and 90 mm long.",
        "Shaft with a shoulder, 20 mm in diameter and 90 mm long.",
        "Shaft 20 mm in diameter for 30 mm, then 30 mm in diameter for 60 mm.",
    ],
)
def test_other_wordings_of_a_step_are_not_recognized(request_):
    assert shape_problem("create_cylinder", request_) is None
