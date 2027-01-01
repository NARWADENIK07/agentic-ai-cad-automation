"""F39 step 3: the three shapes that exist before F39 keep their plan, its hash and the text that the model reads.

The numbers below were written down on the code before step 3 (commit ``cfbd820``). A person approves a plan by its hash,
so another hash for the same request would make every open approval worthless.
"""

from __future__ import annotations

import hashlib
import itertools
import json

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, Env, flagship_script

from agent_core.graph import resume_request, start_request

BOX = "Box 80 mm long, 50 mm wide and 20 mm high."
CYLINDER = "Cylinder 30 mm in diameter and 60 mm high."


def _script(intent: str, *rows: tuple[str, float, str]) -> list[dict]:
    fields = [{"field": f, "value": v, "unit": "mm", "source_span": s} for f, v, s in rows]  # fmt: skip
    return [{"intent": intent, "confidence": 0.9, "reason": "test"}, {"fields": fields}]


CASES = {
    "plate": (FLAGSHIP, flagship_script(), FLAGSHIP_ANSWERS),
    "box": (
        BOX,
        _script("create_box", ("length", 80, "80 mm long"), ("width", 50, "50 mm wide"), ("height", 20, "20 mm high")),
        None,
    ),
    "cylinder": (
        CYLINDER,
        _script("create_cylinder", ("diameter", 30, "30 mm in diameter"), ("height", 60, "60 mm high")),
        None,
    ),
}  # fmt: skip
HASHES = {
    "plate": "7e128a14317f9ae9b9af90b6f84c9faead993ce26fde8f8740fc815c896aa401",
    "box": "cf3d50d3e8b224117c20a790497fdde3f9a81e7b858323909807d7f74c3101eb",
    "cylinder": "055e534cabc11bd930c107b6eb1a5fe34461f9f6e5192034c5f9c36401c92ff2",
}
CLASSIFY_TEXT = "2e2a229ad212066191d0f4e05e593aba0fec0444f8085cb683b87c0e20afa5dd"


def planned(tmp_path, monkeypatch, case: str):
    """The pending approval. Ids are counted instead of drawn, so the hash depends on the plan only."""
    request, script, answers = CASES[case]
    count = itertools.count(1)
    monkeypatch.setattr("agent_core.planning.plan.new_id", lambda prefix: f"{prefix}_{next(count)}")  # fmt: skip
    env = Env(tmp_path, script=script)
    result = start_request(env.graph, user_request=request, request_id="req_fixed", **IDS)  # fmt: skip
    if answers:
        result = resume_request(env.graph, result.request_id, answers)
    assert result.status == "awaiting_approval", result.error
    return env, result


@pytest.mark.parametrize("case", CASES)
def test_the_plan_hash_is_the_one_from_before_step_3(tmp_path, monkeypatch, case):
    _, result = planned(tmp_path, monkeypatch, case)
    assert result.approval["plan_hash"] == HASHES[case]


@pytest.mark.parametrize("case", CASES)
def test_the_plan_has_no_new_field(tmp_path, monkeypatch, case):
    _, result = planned(tmp_path, monkeypatch, case)
    assert set(result.plan) == {
        "plan_id", "request_id", "intent", "document_name", "risk", "summary", "parameters", "steps", "expectations",
        "expected_outputs", "assumptions", "limitations",
    }  # fmt: skip
    for p in result.plan["parameters"]:
        assert set(p) == {"id", "name", "value", "unit", "source", "confirmed"}


def test_the_text_for_the_classification_is_unchanged(tmp_path, monkeypatch):
    env, _ = planned(tmp_path, monkeypatch, "box")
    first = env.provider.calls[0]
    sent = json.dumps([[m.role, m.content] for m in first.messages] + [first.json_schema], sort_keys=True)  # fmt: skip
    assert hashlib.sha256(sent.encode()).hexdigest() == CLASSIFY_TEXT
