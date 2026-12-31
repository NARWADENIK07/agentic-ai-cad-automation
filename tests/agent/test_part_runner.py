"""F39 step 2: the runner (section C5), with scripted answers. No model and no server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from drafting_support import changed, plus, v
from test_practice_drafts import CASES, _draft

from agent_core.eval.part_runner import (
    LINES,
    Interrupted,
    Refused,
    Settings,
    begin,
    read_lines,
    run_set,
    score_again,
)
from common.config import PROJECT_ROOT
from common.errors import CADError, ErrorCode
from llm_gateway import ChatResult, Message, ModelInfo, Usage

PROMPT_TEXT = "Copy. {{features}}"
A, B, C = "spacer_long", "flange_no_thickness", "round_cup"
SET = [CASES[n] for n in (A, B, C)]
GOOD = [_draft(c.id.removeprefix("practice_"), c) for c in SET]


@pytest.fixture(autouse=True)
def prompt(monkeypatch, tmp_path_factory):
    folder = tmp_path_factory.mktemp("prompts")
    (folder / "draft_part.v1.md").write_text(PROMPT_TEXT, encoding="utf-8")
    monkeypatch.setattr("agent_core.prompts.PROMPT_DIR", folder)


class Model:
    """Gives the prepared answers one after another. An exception in the list is raised."""

    def __init__(self, *answers: Any, local: bool = True, tokens: int = 100, prompt: int = 500) -> None:  # fmt: skip
        self.answers, self.tokens, self.prompt = list(answers), tokens, prompt
        self.info = ModelInfo(provider_id="fake", model_id="m", context_size=16_384, is_local=local)  # fmt: skip
        self.asked: list[list[Message]] = []
        self.kwargs: list[dict[str, Any]] = []

    def chat(self, messages: list[Message], **kwargs: Any) -> ChatResult:
        self.asked.append(messages)
        self.kwargs.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        usage = Usage(prompt_tokens=self.prompt, completion_tokens=self.tokens, calls=1)
        return ChatResult(text=text, usage=usage, model_id="m")


def gone(reason: str) -> CADError:
    return CADError(ErrorCode.LLM_UNAVAILABLE, "no answer", retryable=True, details={"reason": reason})  # fmt: skip


def go(model: Model, folder: Path, cases=SET, runs: int = 1, said: list[str] | None = None, **more: Any):  # fmt: skip
    settings = Settings(prompt_version=1, **more.pop("settings", {}))
    return run_set(cases, model, settings, folder, runs=runs, show=(said if said is not None else []).append, **more)  # fmt: skip


def test_every_request_once_in_the_order_of_the_file(tmp_path):
    model = Model(*GOOD, *GOOD)
    lines = go(model, tmp_path, runs=2)
    assert [(x.run, x.number, x.case_id) for x in lines] == [
        (r, i, c.id) for r in (1, 2) for i, c in enumerate(SET, 1)
    ]
    assert [x.first.valid for x in lines[:3]] == [True, False, True]
    assert lines[1].first.right_questions
    assert read_lines(tmp_path) == lines
    for messages, case in zip(model.asked, SET * 2, strict=True):
        assert [m.role for m in messages] == ["system", "user"]
        assert (
            messages[-1].content == f"<user_request>\n{case.request}\n</user_request>"
        )
    assert all(k["timeout_seconds"] == 180 and k["temperature"] == 0 for k in model.kwargs)  # fmt: skip


# ---- the first try and one correction ----------------------------------------------------------------------------
BAD_FORMAT = plus(GOOD[0], v("disc.width", 25, "25 mm long"))


def test_a_broken_answer_is_a_failure_and_is_corrected_once(tmp_path):
    model = Model("no json", GOOD[0])
    (line,) = go(model, tmp_path, SET[:1])
    assert line.first.state == "broken" and not line.first.valid
    assert line.correction == "format" and line.corrected.valid
    assert line.calls[0].text == "no json" and len(line.calls) == 2


def test_a_draft_with_a_fault_is_corrected_once(tmp_path):
    model = Model(BAD_FORMAT, GOOD[0])
    (line,) = go(model, tmp_path, SET[:1])
    assert line.first.problems == ["format"] and not line.first.valid
    assert line.correction == "checks" and line.corrected.valid
    second = model.asked[1]
    assert [m.role for m in second] == ["system", "user", "assistant", "user"]
    assert "A disc has these values only" in second[-1].content
    assert SET[0].request not in second[-1].content


@pytest.mark.parametrize("answers", [("no json", BAD_FORMAT), (BAD_FORMAT, "no json"), ("no json", "no json"), (BAD_FORMAT, BAD_FORMAT)])  # fmt: skip
def test_never_two_corrections(answers, tmp_path):
    """Either the repair of the gateway or a second draft after our checks."""
    model = Model(*answers, GOOD[0])
    (line,) = go(model, tmp_path, SET[:1])
    assert len(model.asked) == 2 and not line.corrected.valid


def test_a_question_is_no_fault_of_the_draft(tmp_path):
    model = Model(GOOD[1])
    (line,) = go(model, tmp_path, SET[1:2])
    assert line.correction is None and line.corrected is None


# ---- failures ----------------------------------------------------------------------------------------------------------
def test_a_timeout_is_a_failure_and_is_not_repeated(tmp_path):
    model = Model(gone("ReadTimeout"), GOOD[1], GOOD[2])
    lines = go(model, tmp_path)
    assert lines[0].first.state == "timeout" and len(model.asked) == 3
    assert [x.first.answered for x in lines] == [False, True, True]


def test_an_answer_at_the_output_limit_is_cut(tmp_path):
    (line,) = go(Model('{"features": [', "x", tokens=4096), tmp_path, SET[:1])
    assert line.first.state == "cut"


def test_a_fault_of_the_server_is_a_failure(tmp_path):
    (line,) = go(Model(gone("500")), tmp_path, SET[:1])
    assert line.first.state == "error"


@pytest.mark.parametrize("reason", ["ConnectError", "RemoteProtocolError"])
def test_a_run_goes_on_after_a_power_cut(reason, tmp_path):
    with pytest.raises(Interrupted):
        go(Model(GOOD[0], gone(reason)), tmp_path)
    assert len(read_lines(tmp_path)) == 1
    with (tmp_path / LINES).open("a") as file:
        file.write('{"run": 1, "number": 2, "case')  # the machine stopped while writing
    model = Model(*GOOD[1:])
    lines = go(model, tmp_path)
    assert [x.number for x in lines] == [1, 2, 3] == [x.number for x in read_lines(tmp_path)]  # fmt: skip
    assert len(model.asked) == 2
    assert go(Model(), tmp_path) == lines  # nothing is left to do


def test_a_run_goes_on_only_with_the_same_record(tmp_path):
    folder = tmp_path / "new"
    begin(folder, {"prompt": "a", "digest": "b", "started": "1"})
    begin(folder, {"prompt": "a", "digest": "b", "started": "2"})
    with pytest.raises(Refused, match="digest"):
        begin(folder, {"prompt": "a", "digest": "c", "started": "3"})


# ---- limits ------------------------------------------------------------------------------------------------------------------
class Clock:
    """Every reading is 50 s later, so each call takes 50 s."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 50
        return self.now


def test_a_run_over_the_time_limit_is_incomplete(tmp_path):
    said: list[str] = []
    model = Model(*GOOD, *GOOD)
    lines = go(model, tmp_path, runs=2, said=said, clock=Clock(), settings={"run_minutes": 1.5})  # fmt: skip
    assert [(x.run, x.number) for x in lines] == [(1, 1), (1, 2), (2, 1), (2, 2)]
    assert sum("incomplete" in s for s in said) == 2
    assert go(Model(), tmp_path, runs=2, settings={"run_minutes": 1.5}) == lines


def test_a_prompt_that_could_be_cut_stops_the_run(tmp_path):
    with pytest.raises(Refused, match="context"):
        go(Model(*GOOD), tmp_path, settings={"context_tokens": 4_200})


def test_no_correction_when_it_could_be_cut(tmp_path):
    model = Model("no json", GOOD[0], prompt=12_000)
    (line,) = go(model, tmp_path, SET[:1])
    assert len(model.asked) == 1 and line.corrected is None or not line.corrected.valid


# ---- where and with whom ------------------------------------------------------------------------------------------------------------
def test_a_model_that_is_not_local_is_refused(tmp_path):
    model = Model(*GOOD, local=False)
    with pytest.raises(Refused, match="local"):
        go(model, tmp_path)
    assert not model.asked


def test_nothing_is_written_into_the_project():
    model = Model(*GOOD)
    folder = PROJECT_ROOT / "output" / "never"
    with pytest.raises(Refused, match="outside"):
        go(model, folder)
    with pytest.raises(Refused, match="outside"):
        begin(folder, {})
    assert not model.asked and not folder.exists()


# ---- what is shown and written --------------------------------------------------------------------------------------------------------
def test_the_practice_set_shows_what_failed(tmp_path):
    said: list[str] = []
    go(Model(changed(GOOD[0], "disc.height", unit="cm")), tmp_path, SET[:1], said=said)
    assert "practice_spacer_long" in said[0] and "raw_invented: disc.height" in said[0]


def test_the_held_out_set_shows_counts_only(tmp_path):
    said: list[str] = []
    go(Model(*GOOD), tmp_path, said=said, secrecy="counts")
    assert said == [f"run 1: {i} of 3" for i in (1, 2, 3)]
    assert read_lines(tmp_path)[0].calls[0].text  # the raw answer stays in the folder


def test_of_a_hidden_request_only_a_number_and_verdicts_are_written(tmp_path):
    bad = plus(changed(GOOD[0], "disc.height", unit="cm"), v("disc.radius", 3, "8.4 mm hole"))  # fmt: skip
    said: list[str] = []
    go(Model(bad, GOOD[1], "Zebra", "Zebra"), tmp_path, said=said, secrecy="hidden")
    written = (tmp_path / LINES).read_text()
    for word in ("Zebra", "practice", "spacer", "disc", "quote", "8.4", "height"):
        assert word not in written + " ".join(said), word
    lines = read_lines(tmp_path)
    assert [x.number for x in lines] == [1, 2, 3] and lines[0].first.raw_invented
    assert lines[1].first.right_questions and lines[2].first.state == "broken"


def test_recorded_answers_can_be_scored_again_without_a_model(tmp_path):
    lines = go(Model(*GOOD), tmp_path)
    again = score_again(lines, SET)
    assert [x.first for x in again] == [x.first for x in lines]
