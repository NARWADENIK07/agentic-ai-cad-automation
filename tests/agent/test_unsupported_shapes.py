"""CH-7: a shape that the studio cannot build is refused, never built as a box or a cylinder.

The model answers are the recorded ones of ``llama3.1:8b`` (branch ``eval/ollama-baseline``, run 1, cases D03 to D05).
Before CH-7, D04 was built as a solid 60 x 40 x 5 mm block and reported as completed; D03 and D05 asked for a
cylinder's missing value, and an answer led to a cylinder.
"""

from __future__ import annotations

import json

import pytest
from exec_support import IDS, Env

from agent_core.graph import resume_approval, resume_request, start_request


def fields(*rows: tuple) -> dict:
    names = ("field", "value", "unit", "source_span")
    return {"fields": [dict(zip(names, r, strict=True)) for r in rows]}


CASES = {
    "D03": (
        "Make a hollow tube, 50 mm outer diameter, 40 mm inner diameter, 100 mm long.",
        {
            "intent": "create_cylinder",
            "confidence": 1,
            "reason": "The request describes creating a cylindrical shape with specific dimensions.",
        },
        fields(
            ("diameter", 50, "mm", "50 mm outer diameter"),
            ("diameter", 40, "mm", "40 mm inner diameter"),
            ("height", 100, "mm", "100 mm long"),
        ),
        {"diameter": "50 mm"},
    ),
    "D04": (
        "Create an L-shaped bracket, 60 mm by 40 mm, 5 mm thick.",
        {
            "intent": "create_box",
            "confidence": 0.9,
            "reason": "The request describes a rectangular block with specific dimensions.",
        },
        fields(
            ("length", 60, "mm", "60 mm"),
            ("width", 40, "mm", "40 mm"),
            ("height", 5, "mm", "5 mm"),
        ),
        {},
    ),
    "D05": (
        "Model a sphere 50 mm in diameter.",
        {
            "intent": "create_cylinder",
            "confidence": 0.9,
            "reason": "A sphere is a special case of a cylinder with a circular cross-section.",
        },
        fields(("diameter", 50, "mm", "50 mm in diameter.")),
        {"height": "50 mm"},
    ),
}


@pytest.mark.parametrize("case", CASES)
def test_the_recorded_case_is_refused_and_nothing_is_built(tmp_path, case):
    request, classified, extracted, answers = CASES[case]
    env = Env(tmp_path, script=[classified, extracted])
    result = start_request(env.graph, user_request=request, **IDS)
    # Play the helpful person: answer every question and approve every plan.
    if result.status == "needs_clarification":
        result = resume_request(env.graph, result.request_id, answers)
    if result.status == "awaiting_approval":
        result = resume_approval(env.graph, result.request_id, "approve")
    assert result.revision is None, "a wrong part was built and saved"
    assert result.status == "failed" and result.plan is None
    assert result.error["code"] == "CAPABILITY_UNSUPPORTED"
    assert result.error["details"]["reason"] == "unsupported_shape"
    assert not result.questions
    assert (
        result.audit_context["llm_calls"] == 1
    )  # refused before anything is extracted


def test_the_message_names_the_words_and_what_can_be_built(tmp_path):
    request, classified, extracted, _ = CASES["D04"]
    env = Env(tmp_path, script=[classified, extracted])
    result = start_request(env.graph, user_request=request, **IDS)
    message = json.dumps(result.error)
    for part in ("L-shaped", "box", "cylinder", "plate"):
        assert part in message
