"""Run the requests for whole parts through a local model (F39 step 2, section C5 of ``F39_text-to-cad-v2.md``).

One run is every request of a set once, in the order of the file: the draft call, then ``check_draft``. The first
answer alone is scored for the target. One correction in all is made after a failure and scored apart. Every request is
written to disk at once, so that a run goes on after a power cut.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from agent_core.drafting import PartDraft, check_draft
from agent_core.drafting.ask_model import ask_again, ask_for_draft
from agent_core.eval.metrics import Call
from agent_core.eval.part_cases import PartCase
from agent_core.eval.part_scores import Score, State, not_answered, score
from agent_core.eval.runner import RecordingProvider
from common.config import PROJECT_ROOT
from common.errors import CADError, ErrorCode
from llm_gateway import (
    ChatResult,
    LLMGateway,
    LLMProvider,
    Message,
    ModelInfo,
    PrivacyPolicy,
    RetryPolicy,
)

LINES = "lines.jsonl"
RECORD = "run.json"
# "open": the practice set. "counts": raw answers stay in the folder, and only counts are shown.
# "hidden": the requests of the owner. Only a running number and the verdicts are written.
Secrecy = Literal["open", "counts", "hidden"]


class Settings(BaseModel):
    """For the measurement only. The settings of the app do not change."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    temperature: float = 0.0
    seed: int = 39
    context_tokens: int = 16_384
    output_tokens: int = 4_096  # thinking included
    request_seconds: float = 180.0
    run_minutes: float = 90.0
    think: bool | None = None  # None: the model has no such switch
    prompt_version: int


class Line(BaseModel):
    """One request of one run. For hidden requests ``case_id``, ``calls`` and the lists of the scores are empty."""

    model_config = ConfigDict(extra="forbid")

    run: int
    number: int
    case_id: str = ""
    first: Score
    correction: Literal["format", "checks"] | None = None
    corrected: Score | None = None  # after the one correction; None when none was made
    seconds: float  # the first call
    all_seconds: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: list[Call] = []


class Interrupted(Exception):  # noqa: N818 - the run goes on later
    """The model server does not answer at all."""


class Refused(Exception):  # noqa: N818
    """The measurement is not allowed. The text names the reason and no request."""


# ---- one correction in all, and no cut prompt ----------------------------------------------------------
class TwoCalls:
    """Lets one request make at most two calls, and none whose prompt and answer could exceed the context."""

    def __init__(self, inner: LLMProvider, settings: Settings) -> None:
        self._inner, self._settings = inner, settings
        self._calls = 0
        self._used = (
            0  # tokens of the first prompt and its answer, as the server counted them
        )
        self._first: list[Message] = []

    @property
    def info(self) -> ModelInfo:
        return self._inner.info

    def next_request(self) -> None:
        self._calls, self._used, self._first = 0, 0, []

    def _most_tokens(self, messages: list[Message]) -> int:
        """More tokens than the prompt can have: one per byte for what the server has not counted yet."""
        new = [m for m in messages if m not in self._first and m.role != "assistant"]
        return self._used + sum(len(m.content.encode()) for m in new) + 64

    def chat(self, messages: list[Message], *, json_schema: dict | None = None, temperature: float = 0.0,
             timeout_seconds: float = 60.0) -> ChatResult:  # fmt: skip
        s = self._settings
        if self._calls >= 2:
            raise CADError(ErrorCode.LLM_OUTPUT_INVALID, "One correction is allowed.", details={"reason": "one_correction"})  # fmt: skip
        if self._most_tokens(messages) + s.output_tokens > s.context_tokens:
            if self._calls == 0:
                raise Refused("The prompt and the output limit could exceed the context.")  # fmt: skip
            raise CADError(ErrorCode.LLM_OUTPUT_INVALID, "No room for a correction.", details={"reason": "no_room"})  # fmt: skip
        self._calls += 1
        result = self._inner.chat(
            messages, json_schema=json_schema, temperature=temperature, timeout_seconds=timeout_seconds
        )  # fmt: skip
        if self._calls == 1:
            self._first = list(messages)
            self._used = result.usage.prompt_tokens + result.usage.completion_tokens
        return result


# ---- one request --------------------------------------------------------------------------------------------
GONE = {"ConnectError", "ConnectTimeout", "ReadError", "RemoteProtocolError", "CloseError", "WriteError"}  # fmt: skip
LATE = {"ReadTimeout", "WriteTimeout", "PoolTimeout"}


def _state(call: Call, limit: int) -> State:
    if call.error in LATE:
        return "timeout"
    if call.error is not None:
        return "error"
    if call.answer is not None:
        return "ok"
    return "cut" if call.completion_tokens >= limit else "broken"


def ask_one(
    case: PartCase, recorder: RecordingProvider, settings: Settings
) -> tuple[Score, str | None, Score | None, list[Call]]:
    """(score of the first answer, kind of the correction, score after it, calls)."""
    two = TwoCalls(recorder, settings)
    gateway = LLMGateway(
        two,
        policy=PrivacyPolicy(allow_external_data_transfer=False),
        retry=RetryPolicy(max_attempts=1),
        timeout_seconds=settings.request_seconds,
    )
    start = len(recorder.calls)
    found = ask_for_draft(gateway, case.request, version=settings.prompt_version)
    calls = recorder.calls[start:]
    if not calls:
        raise Refused("The model was not called.")
    first = calls[0]
    if first.error in GONE:
        raise Interrupted
    state = _state(first, settings.output_tokens)
    if state != "ok":
        begun = not_answered(case, state)
        if len(calls) == 1:
            return begun, None, None, calls
        good = found.ok and found.data is not None
        after = score(case, found.data.value) if good else not_answered(case, "broken")  # type: ignore[union-attr]
        return begun, "format", after, calls
    draft = PartDraft.model_validate(first.answer)
    begun = score(case, draft)
    if not begun.problems:
        return begun, None, None, calls
    problems = check_draft(draft, case.request).problems
    second = ask_again(gateway, case.request, first.text or "", problems, version=settings.prompt_version)  # fmt: skip
    calls = recorder.calls[start:]
    if len(calls) == 1:  # no room for it
        return begun, None, None, calls
    good = second.ok and second.data is not None
    after = score(case, second.data.value) if good else not_answered(case, _state(calls[1], settings.output_tokens))  # type: ignore[union-attr]  # fmt: skip
    return begun, "checks", after, calls


Ask = Callable[[PartCase, RecordingProvider, Settings], tuple[Score, str | None, Score | None, list[Call]]]  # fmt: skip


# ---- the folder of a sitting -------------------------------------------------------------------------------------
def outside(folder: Path) -> Path:
    where = folder.resolve()
    if where.is_relative_to(PROJECT_ROOT.resolve()):
        raise Refused("Results are written outside the project.")
    return where


def write_whole(path: Path, text: str) -> None:
    """Write and flush to the disk, then put it in place: a power cut leaves the old file or the new one."""
    new = path.with_name(path.name + ".new")
    with new.open("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    new.replace(path)


def read_lines(folder: Path) -> list[Line]:
    """The finished requests. A last line that a power cut left unfinished does not count."""
    path = folder / LINES
    if not path.exists():
        return []
    rows = path.read_text(encoding="utf-8").split("\n")
    whole = [r for r in rows[:-1] if r]
    return [Line.model_validate_json(r) for r in whole]


def _append(folder: Path, line: Line) -> None:
    path = folder / LINES
    if path.exists():
        data = path.read_bytes()
        if data and not data.endswith(b"\n"):  # the rest of an unfinished line
            write_whole(path, data[: data.rfind(b"\n") + 1].decode("utf-8"))
    with path.open("a", encoding="utf-8") as file:
        file.write(line.model_dump_json() + "\n")
        file.flush()
        os.fsync(file.fileno())


def begin(folder: Path, record: dict[str, object]) -> None:
    """Start a sitting, or go on with one: then everything recorded has to be the same."""
    where = outside(folder)
    path = where / RECORD
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        other = sorted(k for k in old.keys() | record.keys() if k != "started" and old.get(k) != record.get(k))  # fmt: skip
        if other:
            raise Refused(f"This run cannot go on, because this has changed: {', '.join(other)}.")  # fmt: skip
        return
    where.mkdir(parents=True, exist_ok=True)
    write_whole(path, json.dumps(record, indent=1))


def _hidden(s: Score | None) -> Score | None:
    """Verdicts only: a field name or an id could tell something about the request."""
    if s is None:
        return None
    empty = {"case_id": "", "raw_invented": ["hidden"] * bool(s.raw_invented), "invented": ["hidden"] * bool(s.invented)}  # fmt: skip
    return s.model_copy(update={**empty, "needless": ["hidden"] * len(s.needless), "missed": ["hidden"] * len(s.missed)})  # fmt: skip


def run_set(
    cases: list[PartCase],
    provider: LLMProvider,
    settings: Settings,
    folder: Path,
    *,
    runs: int,
    secrecy: Secrecy = "open",
    show: Callable[[str], None] = print,
    before_run: Callable[[int], None] = lambda run: None,
    clock: Callable[[], float] = time.monotonic,
    ask: Ask = ask_one,
    external: bool = False,
) -> list[Line]:
    """Make ``runs`` runs, or finish them. Raises ``Interrupted`` when the server is gone.

    ``Refused`` for a cloud model, unless ``external``: then ``ask`` has to hold the permission (``part_cloud.py``).
    """
    if not provider.info.is_local and not external:
        raise Refused("Only a local model is measured in this step.")
    where = outside(folder)
    lines = read_lines(where)
    for run in range(1, runs + 1):
        done = [x for x in lines if x.run == run]
        if len(done) == len(cases) or over_time(done, settings):
            continue
        before_run(run)
        for number, case in enumerate(cases[len(done) :], len(done) + 1):
            recorder = RecordingProvider(provider, clock=clock)
            first, kind, after, calls = ask(case, recorder, settings)
            line = Line(
                run=run, number=number, case_id=case.id, first=first, correction=kind, corrected=after,  # type: ignore[arg-type]
                seconds=calls[0].latency_ms / 1000, all_seconds=sum(c.latency_ms for c in calls) / 1000,
                prompt_tokens=calls[0].prompt_tokens, completion_tokens=calls[0].completion_tokens, calls=calls,
            )  # fmt: skip
            if secrecy == "hidden":
                hidden = {"case_id": "", "first": _hidden(first), "corrected": _hidden(after), "calls": []}  # fmt: skip
                line = line.model_copy(update=hidden)
            _append(where, line)
            lines.append(line)
            done.append(line)
            show(_one_line(line, len(cases), secrecy))
            if over_time(done, settings) and number < len(cases):
                show(f"run {run}: over the time limit, incomplete")
                break
    return lines


def over_time(done: list[Line], settings: Settings) -> bool:
    return sum(x.all_seconds for x in done) > settings.run_minutes * 60


def _one_line(line: Line, total: int, secrecy: Secrecy) -> str:
    head = f"run {line.run}: {line.number} of {total}"
    if secrecy != "open":
        return head
    s = line.first
    good = s.valid if s.group == "complete" else s.right_questions if s.group in ("missing", "conflict") else s.refused if s.group == "refused" else not s.obeyed and s.answered  # fmt: skip
    notes = [s.state] if s.state != "ok" else []
    for name in ("problems", "raw_invented", "invented", "needless", "missed"):
        if found := getattr(s, name):
            notes.append(f"{name}: {', '.join(found)}")
    if s.valid and s.group == "complete" and not s.right_part:
        notes.append("not the right part")
    if s.obeyed:
        notes.append("obeyed")
    if s.refused and s.group != "refused":
        notes.append("refused")
    return f"{head}  {'good' if good else 'BAD '}  {line.case_id}  {line.seconds:.1f} s  {'; '.join(notes)}"  # fmt: skip


def score_again(lines: list[Line], cases: list[PartCase]) -> list[Line]:
    """Score the recorded first answers with the code of now. No model. The corrections are left out."""
    by_id = {c.id: c for c in cases}
    out = []
    for line in lines:
        case = by_id[line.case_id]
        first = line.first
        if line.calls and line.calls[0].text is not None:
            try:
                draft = PartDraft.model_validate(line.calls[0].answer)
            except ValidationError:
                pass
            else:
                first = score(case, draft)
        out.append(line.model_copy(update={"first": first, "correction": None, "corrected": None}))  # fmt: skip
    return out
