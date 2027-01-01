"""F39 step 3: the recorded practice answers of a local model go through the whole conversation.

They show that the code works with what a real model writes. They say nothing about how good a model is: the prompt was
tuned on these requests (D-103). Nothing of the held-out requests is here.
"""

from __future__ import annotations

import json

import pytest
from part_talk_support import ANSWERS, Talk, recorded, said

from agent_core.drafting.vocabulary import VALUES
from agent_core.eval.part_cases import load_parts
from agent_core.eval.suites import SUITE_DIR
from agent_core.graph import resume_request

CASES = {p.id: p for p in load_parts(SUITE_DIR / "parts_practice.yaml")}
TALKED = [k for k, p in CASES.items() if p.outcome != "refused"]
# The model gave "thread" as a value here, also after its correction. Step 2 counted both as failed, and so does this.
FAULTY = {"practice_clearance_holes", "practice_m6_holes_unclear"}
CHOICES = {"legs_measured": "outside", "sizes": "outside", "use": "clearance"}


def reply(question: dict, types: dict[str, str]) -> str:
    """A made-up person: the first choice, a small size, an angle or a count."""
    feature, _, key = question["field"].partition(".")
    if question["choices"]:
        return CHOICES.get(key, question["choices"][0])
    return {"length": "5 mm", "angle": "90 degrees", "count": "4"}[VALUES[types[feature]][key]]  # fmt: skip


def test_the_file_holds_the_practice_set_and_nothing_else():
    data = json.loads(ANSWERS.read_text(encoding="utf-8"))
    assert list(data["answers"]) == list(CASES)
    assert (data["model"], data["prompt"], data["set"]) == ("qwen3:14b", "draft_part.v6", "practice")  # fmt: skip


@pytest.mark.parametrize("case", sorted(FAULTY))
def test_a_recorded_draft_that_stays_faulty_is_refused(tmp_path, case):
    talk = Talk(tmp_path, [said("create_cylinder"), *recorded()[case]])
    result = talk.start(CASES[case].request)
    assert result.status == "failed" and result.plan is None
    assert result.error["code"] == "PLAN_INVALID"


@pytest.mark.parametrize("case", [k for k in TALKED if k not in FAULTY])
def test_a_recorded_answer_ends_in_the_expected_way(tmp_path, case):
    talk = Talk(tmp_path, [said("create_cylinder"), *recorded()[case]], auto_run=True)
    result = talk.start(CASES[case].request)
    expected = "awaiting_approval" if CASES[case].outcome == "plan" else "needs_clarification"  # fmt: skip
    assert result.status == expected, (result.error, result.questions)
    assert result.revision is None


@pytest.mark.parametrize(
    "case", [k for k in TALKED if CASES[k].outcome == "asked" and k not in FAULTY]
)
def test_answers_lead_from_a_recorded_draft_to_a_plan(tmp_path, case):
    talk = Talk(tmp_path, [said("create_cylinder"), *recorded()[case]])
    result = talk.start(CASES[case].request)
    types = {f["id"]: f["type"] for f in json.loads(recorded()[case][-1])["features"]}
    rounds = 0
    while result.status == "needs_clarification":
        rounds += 1
        answers = {q["field"]: reply(q, types) for q in result.questions}
        result = resume_request(talk.graph, result.request_id, answers)
    assert result.status == "awaiting_approval", (result.error, case)
    assert 1 <= rounds <= 3
