"""F39: the one spending record of all cloud runs. The highest possible cost counts before a call is sent."""

from __future__ import annotations

import json

import pytest

from agent_core.eval import part_spending as ps
from agent_core.eval.part_runner import Refused
from common.config import PROJECT_ROOT
from llm_gateway import ChatResult, Message, ModelInfo, Price, Usage

PRICE = Price(input_usd_per_mtok=1, output_usd_per_mtok=10, as_of="2027-01-01")
ASK = [Message(role="system", content="s" * 1000), Message(role="user", content="é" * 500)]  # fmt: skip
WORST = (1000 + 1000 + ps.ROOM_TOKENS + len('{"a": 1}')) * 1 + 100 * 10  # micro-dollars


class Provider:
    def __init__(self, *answers) -> None:
        self.answers, self.seen = list(answers), []
        self.info = ModelInfo(provider_id="fake", model_id="m", context_size=100_000, is_local=False)  # fmt: skip
        self.before_send = lambda: None

    def chat(self, messages, **kwargs) -> ChatResult:
        self.before_send()
        self.seen.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return ChatResult(text="{}", usage=answer, model_id="m-served")


def metered(root, *answers, limit=ps.LIMIT_MICROUSD) -> tuple[ps.Metered, Provider, ps.Spending]:  # fmt: skip
    inner, spending = Provider(*answers), ps.Spending(root, limit)
    return ps.Metered(inner, PRICE, 100, spending, "folder"), inner, spending


def call(m: ps.Metered) -> ChatResult:
    return m.chat(ASK, json_schema={"a": 1}, timeout_seconds=5)


def test_the_limit_is_fifteen_dollars():
    assert ps.LIMIT_MICROUSD == 15_000_000


def test_the_highest_cost_is_on_disk_before_the_call_and_the_real_cost_after_it(tmp_path):  # fmt: skip
    m, inner, _ = metered(tmp_path, Usage(prompt_tokens=300, completion_tokens=20))
    during: list[int] = []
    inner.before_send = lambda: during.append(ps.Spending(tmp_path).total())
    assert call(m).model_id == "m-served"
    assert during == [WORST]
    assert ps.Spending(tmp_path).total() == 300 + 200
    (entry,) = ps.Spending(tmp_path).entries()
    assert (entry.folder, entry.model, entry.served, entry.settled) == ("folder", "m", "m-served", True)  # fmt: skip


@pytest.mark.parametrize("fault", [KeyboardInterrupt(), RuntimeError("gone"), ps.CADError(ps.ErrorCode.LLM_OUTPUT_INVALID, "cut", details={"usage": {"prompt_tokens": 1}})])  # fmt: skip
def test_a_call_without_an_answer_keeps_the_full_amount(fault, tmp_path):
    m, _, _ = metered(tmp_path, fault)
    with pytest.raises(type(fault)):
        call(m)
    assert ps.Spending(tmp_path).total() == WORST
    assert not ps.Spending(tmp_path).entries()[0].settled


@pytest.mark.parametrize("usage", [Usage(), Usage(prompt_tokens=5), Usage(completion_tokens=5)])  # fmt: skip
def test_an_answer_that_does_not_say_its_tokens_keeps_the_full_amount(usage, tmp_path):
    m, _, _ = metered(tmp_path, usage)
    call(m)
    assert ps.Spending(tmp_path).total() == WORST


def test_a_real_cost_above_the_expected_highest_one_is_not_hidden(tmp_path):
    m, _, _ = metered(tmp_path, Usage(prompt_tokens=50_000, completion_tokens=100))
    call(m)
    assert ps.Spending(tmp_path).total() == 51_000 > WORST


def test_a_call_that_could_pass_the_limit_is_not_sent(tmp_path):
    m, inner, spending = metered(tmp_path, Usage(prompt_tokens=300, completion_tokens=20), limit=WORST + 499)  # fmt: skip
    call(m)
    with pytest.raises(ps.LimitReached):
        call(m)
    assert len(inner.seen) == 1 and spending.total() == 500


def test_exactly_the_limit_is_allowed(tmp_path):
    m, inner, _ = metered(tmp_path, Usage(prompt_tokens=1, completion_tokens=1), limit=WORST)  # fmt: skip
    call(m)
    assert len(inner.seen) == 1


def test_all_runs_and_models_share_one_record(tmp_path):
    one, _, _ = metered(tmp_path, RuntimeError())
    with pytest.raises(RuntimeError):
        call(one)
    other = ps.Metered(Provider(Usage(prompt_tokens=1, completion_tokens=1)), PRICE, 100, ps.Spending(tmp_path, WORST + 1), "other")  # fmt: skip
    with pytest.raises(ps.LimitReached):
        call(other)


def test_a_prompt_longer_than_the_price_holds_for_is_not_sent(tmp_path):
    m, inner, _ = metered(tmp_path, Usage())
    with pytest.raises(Refused, match="too long"):
        m.chat([Message(role="user", content="x" * 100_000)])
    assert not inner.seen and ps.Spending(tmp_path).total() == 0


# ---- power cuts, damage and a second program ------------------------------------------------------------------
def test_a_line_that_a_power_cut_left_unfinished(tmp_path):
    """An unfinished first line means that nothing was sent. An unfinished second line leaves the full amount."""
    m, _, spending = metered(tmp_path, Usage(prompt_tokens=300, completion_tokens=20))
    call(m)
    path = tmp_path / ps.SPENDING_FILE
    whole = path.read_text()
    path.write_text(whole[:-5])
    assert ps.Spending(tmp_path).total() == WORST
    path.write_text(whole + '{"id": "x", "mic')
    assert ps.Spending(tmp_path).total() == 500
    m2, _, _ = metered(tmp_path, Usage(prompt_tokens=300, completion_tokens=20))
    call(m2)
    assert ps.Spending(tmp_path).total() == 1000
    assert all(json.loads(x) for x in path.read_text().splitlines())


@pytest.mark.parametrize("line", ["nonsense", '{"id": "a", "state": "settled", "microusd": 1}', '{"id": "a", "state": "reserved", "microusd": -5, "at": "", "model": "", "folder": "", "run": 0}'])  # fmt: skip
def test_a_damaged_record_stops_everything(line, tmp_path):
    (tmp_path / ps.SPENDING_FILE).write_text(line + "\n")
    with pytest.raises(Refused, match="damaged"):
        ps.Spending(tmp_path).total()


def test_a_lost_record_is_not_read_as_nothing_spent(tmp_path):
    (tmp_path / "20270101-run").mkdir()
    (tmp_path / "20270101-run" / "run.json").write_text("{}")
    with pytest.raises(Refused, match="missing"):
        ps.Spending(tmp_path)


def test_two_cloud_runs_at_the_same_time_are_refused(tmp_path):
    with ps.alone(tmp_path), pytest.raises(Refused, match="Another cloud run"), ps.alone(tmp_path):  # fmt: skip
        pass
    with ps.alone(tmp_path):
        pass


def test_the_record_is_never_inside_the_project():
    with pytest.raises(Refused, match="outside"):
        ps.Spending(PROJECT_ROOT / "output")
