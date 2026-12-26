"""F36: running the evaluation with a scripted model. Nothing is sent anywhere."""

from __future__ import annotations

import pytest
from eval_support import perfect_answers

from agent_core.eval.__main__ import main
from agent_core.eval.report import Measurement, render
from agent_core.eval.runner import RecordingProvider, run_cases
from agent_core.eval.suites import load_suite
from common.errors import CADError, ErrorCode
from llm_gateway import FakeProvider, Price, RetryPolicy

BOX = next(c for c in load_suite("golden") if c.id == "box_complete")
PRICE = Price(input_usd_per_mtok=1, output_usd_per_mtok=1, as_of="2026-12-26")


def test_calls_are_recorded_with_cost():
    provider = RecordingProvider(FakeProvider(perfect_answers(BOX)), price=PRICE)
    outcomes, complete = run_cases([BOX], provider)
    calls = outcomes[0].calls
    assert complete and [c.step for c in calls] == [
        "IntentClassification",
        "ExtractionResult",
    ]
    assert all(c.answer and c.prompt_tokens and c.cost_microusd for c in calls)
    assert provider.spent_microusd == sum(c.cost_microusd for c in calls)
    assert outcomes[0].prompts == ["classify_intent.v1", "extract_requirements.v1"]


def test_the_cost_limit_stops_before_the_call():
    fake = FakeProvider(perfect_answers(BOX) * 5)
    provider = RecordingProvider(
        fake, price=PRICE, max_cost_microusd=11_000, max_output_tokens=8000
    )
    outcomes, complete = run_cases([BOX], provider, runs=5)
    assert not complete and 0 < len(outcomes) < 5
    assert provider.spent_microusd <= 11_000
    tight = RecordingProvider(
        FakeProvider([]), price=PRICE, max_cost_microusd=10, max_output_tokens=8000
    )
    assert run_cases([BOX], tight) == ([], False)


def test_a_failed_call_counts_with_its_tokens_and_the_run_goes_on():
    refused = CADError(
        ErrorCode.LLM_OUTPUT_INVALID,
        "refused",
        retryable=False,
        details={
            "reason": "model_refused",
            "usage": {"prompt_tokens": 100, "completion_tokens": 5},
        },
    )
    provider = RecordingProvider(
        FakeProvider([refused, *perfect_answers(BOX)]), price=PRICE
    )
    outcomes, complete = run_cases([BOX], provider, runs=2)
    assert complete and outcomes[0].error_code == "LLM_OUTPUT_INVALID"
    assert outcomes[0].calls[0].error == "model_refused"
    assert outcomes[0].calls[0].cost_microusd == 105
    assert outcomes[1].status == "classified"


def test_a_crash_of_the_agent_is_a_failed_case_not_the_end():
    provider = RecordingProvider(
        FakeProvider([RuntimeError("secret text"), *perfect_answers(BOX)])
    )
    outcomes, complete = run_cases([BOX], provider, runs=2)
    assert complete and outcomes[0].exception == "RuntimeError"
    assert "secret text" not in outcomes[0].model_dump_json()
    assert outcomes[1].status == "classified"


def test_an_external_model_gets_nothing_without_the_permission():
    fake = FakeProvider(perfect_answers(BOX), is_local=False)
    run_cases([BOX], RecordingProvider(fake), retry=RetryPolicy(max_attempts=1))
    assert fake.calls == []


@pytest.fixture
def lines(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return []


def _refuse(*_a, **_k):
    raise AssertionError("a provider was called")


@pytest.mark.parametrize(
    "argv,words",
    [
        (["--provider", "anthropic"], "--allow-external"),
        (["--provider", "anthropic", "--allow-external"], "ANTHROPIC_API_KEY"),
        (["--provider", "anthropic", "--allow-external", "--model", "x"], "own entry"),
        (["--provider", "nope"], "Unknown LLM provider"),
    ],
)
def test_the_command_refuses_before_sending(argv, words, lines, monkeypatch):
    monkeypatch.setattr("httpx.Client.post", _refuse)
    assert main(argv, print_fn=lines.append) == 2
    assert words in lines[-1]


def test_the_command_writes_a_report_that_can_be_made_again(lines, tmp_path):
    answers = [a for c in load_suite("golden") for a in _script(c)]
    out = tmp_path / "r.md"
    code = main(
        ["--suite", "golden", "--out", str(out)],
        print_fn=lines.append,
        provider_factory=lambda name, config: FakeProvider(answers),
    )
    assert code == 0 and "22 of 22 passed" in lines[-1]
    text = out.read_text()
    assert (
        "Every case passed in every run." in text and "| Cases passed | 22/22" in text
    )
    again = tmp_path / "again.md"
    raw = str(out.with_suffix(".json"))
    assert main(["--render", raw, raw, "--out", str(again)]) == 0
    assert again.read_text().count("### Suite `golden`") == 2


def test_an_incomplete_run_says_so():
    m = Measurement(
        provider="p", model="m", is_local=False, started_at="t", commit="c",
        suite="golden", runs=3, complete=False, outcomes=[],
    )  # fmt: skip
    assert "incomplete" in render([m])


def _script(case):
    """The graph asks for no extraction when the intent is unsupported."""
    answers = perfect_answers(case)
    return answers if case.supported else answers[:1]
