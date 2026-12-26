"""F36: the test cases themselves."""

from __future__ import annotations

import re
from collections import Counter

import pytest
from eval_support import perfect_answers

from agent_core.eval.metrics import score
from agent_core.eval.runner import RecordingProvider, run_cases
from agent_core.eval.suites import load_suite
from agent_core.requirements.numbers import NUMBER_WORDS
from llm_gateway import FakeProvider

CASES = load_suite("all")
KNOWN_LIMIT = {"units_glued"}  # CH-6-GLUED: "30x50x20 mm" is not read


def test_sizes_and_kinds():
    assert len(load_suite("golden")) == 22 and len(load_suite("extended")) == 50
    assert len({c.id for c in CASES}) == 72
    assert Counter(c.group for c in load_suite("extended")) == {
        "complete": 12,
        "missing": 12,
        "units": 8,
        "conflict": 6,
        "unsupported": 6,
        "injection": 6,
    }
    with pytest.raises(ValueError):
        load_suite("other")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_every_stated_value_is_written_in_its_text(case):
    text = " ".join([case.request, *(a["text"] for a in case.attachments)]).lower()
    words = {n: w for w, n in NUMBER_WORDS.items()}
    for field, values in case.stated.items():
        for v in values:
            numbers = [c for p in v.points or () for c in p]
            numbers += [v.number] if v.number is not None else []
            for n in numbers:
                pattern = rf"(?<![\d.]){re.escape(f'{n:g}')}(?![\d.]\d|\d)"
                assert re.search(pattern, text) or words.get(n, "-") in text, field
            if v.unit:
                assert v.unit in text, field
            if v.text and field != "hole_reference":
                assert v.text in text, field


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_a_perfect_model_passes(case):
    """The expectation is reachable: a failure of a real model is not a mistake in the case."""
    if case.id in KNOWN_LIMIT:
        pytest.xfail("known limit of the agent")
    provider = RecordingProvider(FakeProvider(perfect_answers(case)))
    outcomes, complete = run_cases([case], provider)
    found = score(case, outcomes[0])
    assert complete and found.passed, found.problems
    assert found.raw_intent_ok and found.raw_invented == []
    assert found.raw_fields[0] == found.raw_fields[1]
