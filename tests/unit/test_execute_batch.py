"""F37, D-088: ``PrimitiveExecutor.execute_batch`` with real processes on a scripted FreeCAD (``scripted_freecad``)."""

from __future__ import annotations

import json
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from cad_engine.executor import batch, process
from cad_engine.executor.batch import BatchCall
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.process import LaunchResult, SubprocessLauncher
from common.cancellation import CancelToken, use_call_timeout, use_token
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from tests.unit.scripted_freecad import SLOW_SECONDS, content, events, scripted

SHEET = {
    "source_document": "part",
    "sheet": "A3",
    "standard": "ISO",
    "projection": "first_angle",
    "scale": 1.0,
}


def chain(count: int = 4, tag: str = "s", **over) -> list[BatchCall]:
    """A new sheet and notes on it, each step on the document of the step before."""
    calls = [BatchCall("create_drawing", SHEET, new_id(IdPrefix.OPERATION), f"{tag}0")]
    for k in range(1, count):
        params = {"kind": "note", "text": f"note {k}"}
        calls.append(BatchCall("add_annotation", params, new_id(IdPrefix.OPERATION), f"{tag}{k}", f"{tag}{k - 1}"))  # fmt: skip
    return calls


def executor(tmp_path: Path, script=None, **over) -> PrimitiveExecutor:
    command = scripted(tmp_path / "cad", script)
    return PrimitiveExecutor(tmp_path / "ws", command, **over)


def documents(tmp_path: Path) -> list[str]:
    folder = tmp_path / "ws" / "documents"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def names(*numbers: int, tag: str = "s") -> list[str]:
    return [f"{tag}{k}.FCStd" for k in numbers]


def starts(tmp_path: Path) -> int:
    return events(tmp_path / "cad").count("start")


def shape(envelope) -> dict:
    """An envelope without what differs from run to run."""
    data = envelope.model_dump(mode="json")
    data["diagnostics"].pop("duration_ms")
    if data["error"]:
        data["error"]["details"].pop("step", None)
        data["error"]["details"].pop("stderr_tail", None)
    return data


def one_by_one(ex: PrimitiveExecutor, calls: list[BatchCall]) -> list:
    out = []
    for c in calls:
        out.append(ex.execute(c.operation, c.params, c.operation_id, c.document_name, c.source_document))  # fmt: skip
        if not out[-1].ok:
            break
    return out


# ---- the same answers as step by step
KEEPS_REFUSED = pytest.mark.needs_v1_single_calls(
    reason="a v1 call keeps the document whose report was refused, a batch removes it (D-088); with this option the "
    "single call is a batch too, so there is no v1 call to compare with"
)


@pytest.mark.parametrize(
    "script",
    [
        {},
        *({at: do} for at in (0, 2, 3) for do in ("fail", "error", "crash", "wait_fails")),
        *(pytest.param({at: "bad_report"}, marks=KEEPS_REFUSED) for at in (0, 2, 3)),
    ],
)  # fmt: skip
def test_the_envelopes_are_those_of_single_calls(tmp_path, script) -> None:
    calls = chain()
    together = executor(tmp_path / "a", script).execute_batch(calls)
    # Step by step every process counts from 0, so the script goes to the one call it is meant for.
    alone, ex = [], executor(tmp_path / "b")
    for k, call in enumerate(calls):
        scripted(tmp_path / "b" / "cad", {0: script[k]} if k in script else {})
        alone += one_by_one(ex, [call])
        if not alone[-1].ok:
            break
    root_a, root_b = str(tmp_path / "a"), str(tmp_path / "b")
    text = json.dumps([shape(e) for e in together]).replace(root_a, root_b)
    assert json.loads(text) == [shape(e) for e in alone]
    records = [sorted(p.name for p in (tmp_path / x / "ws" / "idempotency").glob("*")) for x in "ab"]  # fmt: skip
    assert records[0] == records[1]
    # A single call leaves the document that it refused; a batch keeps only what was accepted (D-088).
    refused = [f"s{k}.FCStd" for k, do in script.items() if do == "bad_report"]
    assert documents(tmp_path / "a") + refused == documents(tmp_path / "b")


def test_a_chain_takes_one_process(tmp_path) -> None:
    seen: list[tuple[int, bool]] = []
    ex = executor(tmp_path)
    out = ex.execute_batch(chain(6), lambda k, e: seen.append((k, e.ok)))
    assert [e.ok for e in out] == [True] * 6 and seen == [(k, True) for k in range(6)]
    assert starts(tmp_path) == 1 and documents(tmp_path) == names(*range(6))
    assert len(content(tmp_path / "ws" / "documents" / "s5.FCStd")) == 6
    assert list((tmp_path / "ws" / "runs").iterdir()) == []


def test_a_result_is_told_while_the_next_step_still_runs(tmp_path) -> None:
    told: list[float] = []
    ex = executor(tmp_path, {1: "slow"})
    ex.execute_batch(chain(2), lambda k, e: told.append(time.perf_counter()))
    assert told[1] - told[0] > SLOW_SECONDS / 2


def test_more_than_two_hundred_steps_take_another_process(tmp_path, monkeypatch):
    monkeypatch.setattr(batch, "MAX_BATCH_STEPS", 3)
    assert len(executor(tmp_path).execute_batch(chain(6))) == 6
    assert starts(tmp_path) == 2


# ---- what cannot share a process
def mm(value: float) -> dict:
    return {"value": value, "unit": "mm"}


def test_other_operations_get_a_process_of_their_own(tmp_path) -> None:
    calls = chain(4)
    calls.insert(2, BatchCall("inspect_document", {}, source_document="s1"))
    out = executor(tmp_path).execute_batch(calls)
    assert [e.ok for e in out] == [True] * 5 and starts(tmp_path) == 3


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        (BatchCall("add_annotation", {"kind": "note"}, None, "x", "s1"), ErrorCode.INVALID_PARAMETERS),
        (BatchCall("run_macro", {"code": "import os"}, None, "x", "s1"), ErrorCode.UNKNOWN_OPERATION),
        (BatchCall("add_annotation", {"kind": "note", "text": "n"}, None, "../x", "s1"), ErrorCode.INVALID_PARAMETERS),
        (BatchCall("add_annotation", {"kind": "note", "text": "n"}, None, "x", "../../b/part"), ErrorCode.INVALID_PARAMETERS),
        (BatchCall("add_annotation", {"kind": "note", "text": "n"}, None, "x", "ghost"), ErrorCode.DOCUMENT_NOT_FOUND),
        (BatchCall("add_annotation", {"kind": "note", "text": "n", "code": "x"}, None, "x", "s1"), ErrorCode.INVALID_PARAMETERS),
    ],
)  # fmt: skip
def test_the_steps_before_a_bad_one_run_first(tmp_path, bad, code) -> None:
    calls = [*chain(2), bad, *chain(2, "t")]
    out = executor(tmp_path).execute_batch(calls)
    assert [e.ok for e in out] == [True, True, False] and out[2].error.code == code
    assert documents(tmp_path) == names(0, 1) and starts(tmp_path) == 1


def test_a_document_that_exists_is_a_conflict_and_stays(tmp_path) -> None:
    ex = executor(tmp_path)
    ex._document_path("s2").parent.mkdir(parents=True)
    ex._document_path("s2").write_bytes(b"somebody else's")
    out = ex.execute_batch(chain())
    assert [e.ok for e in out] == [True, True, False]
    assert out[2].error.code == ErrorCode.CONFLICT
    assert ex._document_path("s2").read_bytes() == b"somebody else's"


def test_without_freecad_the_first_step_says_so(tmp_path) -> None:
    ex = PrimitiveExecutor(tmp_path / "ws", tmp_path / "no_such_file")
    out = ex.execute_batch(chain())
    assert [e.error.code for e in out] == [ErrorCode.CAD_NOT_INSTALLED]
    assert executor(tmp_path).execute_batch([]) == []


# ---- replay
def test_finished_steps_are_replayed_after_a_failure(tmp_path) -> None:
    calls = chain()
    first = executor(tmp_path, {2: "crash"}).execute_batch(calls)
    assert [e.ok for e in first] == [True, True, False]
    again = executor(tmp_path).execute_batch(calls)
    assert [e.ok for e in again] == [True] * 4
    assert [[w.code for w in e.warnings] for e in again] == [["IDEMPOTENT_REPLAY"]] * 2 + [[], []]  # fmt: skip
    assert again[0].data == first[0].data
    third = executor(tmp_path).execute_batch(calls)
    assert all(e.warnings[0].code == "IDEMPOTENT_REPLAY" for e in third)
    assert starts(tmp_path) == 2


def test_an_operation_id_with_other_input_is_a_conflict(tmp_path) -> None:
    calls = chain()
    executor(tmp_path).execute_batch(calls)
    other = BatchCall("add_annotation", {"kind": "note", "text": "other"}, calls[2].operation_id, "x", "s1")  # fmt: skip
    out = executor(tmp_path).execute_batch([*calls[:2], other])
    assert out[2].error.code == ErrorCode.CONFLICT


# ---- crash
@pytest.mark.parametrize("at", [0, 2, 3])
def test_a_crash_keeps_the_steps_before_it_and_names_the_step(tmp_path, at) -> None:
    out = executor(tmp_path, {at: "crash"}).execute_batch(chain())
    assert [e.ok for e in out] == [True] * at + [False]
    assert out[-1].error.code == ErrorCode.CAD_PROCESS_FAILED
    assert out[-1].error.details["step"] == at
    assert documents(tmp_path) == names(*range(at))


def test_the_index_counts_from_the_first_call_also_in_a_later_process(tmp_path) -> None:
    calls = [*chain(2, "a"), BatchCall("inspect_document", {}, source_document="a1"), *chain(3, "b")]  # fmt: skip
    # The crash is in the third process only: it is the only one with a second and third operation left.
    out = executor(tmp_path, {2: "crash"}).execute_batch(calls)
    assert len(out) == 6 and out[-1].error.details["step"] == 5


def test_the_last_result_needs_exit_code_zero(tmp_path) -> None:
    """The end line is there, but FreeCAD ended abnormally: only the last step is not trusted, as in a single call."""
    seen = []
    ex = executor(tmp_path, {1: "exit_3"})
    out = ex.execute_batch(chain(), lambda k, e: seen.append((k, e.ok)))
    assert seen == [(0, True), (1, True), (2, True), (3, False)]
    assert out[-1].error.code == ErrorCode.CAD_PROCESS_FAILED
    assert out[-1].error.details["step"] == 3
    assert documents(tmp_path) == names(0, 1, 2)
    assert len(list((tmp_path / "ws" / "idempotency").iterdir())) == 3


class Writes:
    """A launcher that writes the given text as ``results.jsonl`` and the documents of the first ``made`` steps."""

    def __init__(self, text: str, made: int = 0, code: int = 0) -> None:
        self.text, self.made, self.code = text, made, code

    def launch(self, command, *, env, cwd, timeout_seconds, watch):
        import zipfile

        request = json.loads(Path(env["CADSTUDIO_REQUEST_FILE"]).read_text())
        for step in request["steps"][: self.made]:
            path = Path(step["document_path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("x", "x")
        (cwd / "results.jsonl").write_text(self.text)
        return LaunchResult(self.code, "", "", False, 0.1)


def good(number: int) -> str:
    report = {"status": "pass", "checks": [{"id": "c", "status": "pass"}]}
    response = {"protocol_version": 1, "ok": True, "data": {"validation": report}}
    return json.dumps({"step": number, "response": response}) + "\n"


END = '{"end": true}\n'


@pytest.mark.parametrize(
    ("text", "made", "accepted"),
    [
        ("", 3, 0),
        (good(0), 3, 1),
        (good(0) + good(1)[:-9], 3, 1),  # half a line
        (good(0) + good(1) + good(2), 3, 2),  # no end line
        (good(0) + "not json\n" + good(1), 3, 1),
        (good(0) + good(2) + END, 3, 1),
        (END, 3, 0),
        (
            good(0) + good(1) + good(2) + END,
            1,
            1,
        ),  # it says so, but there is no document
        (good(0) + good(1) + good(2) + END, 3, 3),
    ],
)
def test_only_whole_expected_lines_with_a_document_count(
    tmp_path, text, made, accepted
) -> None:
    ex = executor(tmp_path, launcher=Writes(text, made))
    out = ex.execute_batch(chain(3))
    assert sum(e.ok for e in out) == accepted
    assert documents(tmp_path) == names(*range(accepted))
    if accepted < 3:
        assert not out[-1].ok and len(out) == accepted + 1


# ---- time limits: those of a single call, for every step
def test_every_step_gets_the_whole_limit_and_not_the_batch(tmp_path) -> None:
    script = {k: "slow" for k in range(6)}
    limit = SLOW_SECONDS * 5  # shorter than the batch, longer than every step
    out = executor(tmp_path, script, timeout_seconds=limit).execute_batch(chain(6))
    assert [e.ok for e in out] == [True] * 6


@pytest.mark.parametrize("at", [0, 2, 3])
def test_a_step_over_its_limit_is_killed(tmp_path, at) -> None:
    ex = executor(tmp_path, {at: "hang"}, timeout_seconds=2.0)
    start = time.perf_counter()
    out = ex.execute_batch(chain())
    assert time.perf_counter() - start < 10
    assert [e.ok for e in out] == [True] * at + [False]
    assert out[-1].error.code == ErrorCode.EXECUTION_TIMEOUT and out[-1].error.retryable
    assert "2 s" in out[-1].error.message
    assert documents(tmp_path) == names(*range(at))


def test_the_tighter_limit_of_the_caller_holds(tmp_path) -> None:
    ex = executor(tmp_path, {1: "hang"}, timeout_seconds=60)
    with use_call_timeout(2.0):
        out = ex.execute_batch(chain())
    assert "2 s" in out[1].error.message


def test_a_slow_caller_does_not_loosen_the_limit(tmp_path) -> None:
    """While the caller handles step 0, step 1 takes longer than its limit: it is late, though nobody was looking."""
    limit = SLOW_SECONDS * 0.75
    ex = executor(tmp_path, timeout_seconds=30)
    scripted(tmp_path / "cad", {1: "slow"})

    def handle(index: int, envelope) -> None:
        if index == 0:
            time.sleep(SLOW_SECONDS * 2)

    # FreeCAD's start belongs to step 0 and may take longer here, so only the rest gets the short limit.
    original = batch._Group._one

    def one(self, response, arrived):
        original(self, response, arrived)
        self.limit = limit

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(batch._Group, "_one", one)
        out = ex.execute_batch(chain(3), handle)
    assert [e.ok for e in out] == [True, False]
    assert out[1].error.code == ErrorCode.EXECUTION_TIMEOUT
    assert documents(tmp_path) == names(0)


def test_a_slow_caller_costs_the_next_step_nothing(tmp_path) -> None:
    ex = executor(tmp_path, {}, timeout_seconds=2.0)
    out = ex.execute_batch(chain(3), lambda k, e: time.sleep(2.2 if k == 0 else 0))
    assert [e.ok for e in out] == [True] * 3


def test_a_process_that_ended_while_the_caller_was_busy_was_in_time(tmp_path) -> None:
    """Step 1 still runs when the caller gets result 0; all is done long before the caller is."""
    ex = executor(tmp_path, {1: "slow"}, timeout_seconds=2.0)
    out = ex.execute_batch(chain(3), lambda k, e: time.sleep(2.5 if k == 0 else 0))
    assert [e.ok for e in out] == [True] * 3


@pytest.mark.parametrize(("limit", "late"), [(0.4, True), (3.0, False)])
def test_an_end_that_nobody_saw_is_measured_and_not_forgiven(
    tmp_path, limit, late
) -> None:
    """The process ends 1 s after the last result, while the caller is busy for 1.5 s."""
    calls: list[float] = []

    def watch() -> float:
        if not calls:
            calls.append(time.perf_counter())
            time.sleep(1.5)
        return calls[0]

    command = [sys.executable, "-c", "import time; time.sleep(1)"]
    result = SubprocessLauncher().launch(
        command, env={}, cwd=tmp_path, timeout_seconds=limit, watch=watch
    )
    assert result.timed_out is late
    assert result.returncode == (None if late else 0)


# ---- cancel
@pytest.mark.parametrize("do", ["hang", "hang_in_save"])
def test_a_cancel_kills_the_process_and_keeps_the_steps_before(tmp_path, do) -> None:
    token, ex = CancelToken(), executor(tmp_path, {2: do})

    def on_result(index: int, envelope) -> None:
        if index == 1:
            threading.Timer(0.3, token.cancel).start()

    with use_token(token):
        out = ex.execute_batch(chain(), on_result)
    assert [e.ok for e in out] == [True, True, False]
    assert out[2].error.code == ErrorCode.EXECUTION_FAILED
    assert out[2].error.details["reason"] == "cancelled"
    assert documents(tmp_path) == names(0, 1)


def test_a_cancel_before_the_start_starts_nothing(tmp_path) -> None:
    token = CancelToken()
    token.cancel()
    with use_token(token):
        out = executor(tmp_path).execute_batch(chain())
    assert [e.error.details["reason"] for e in out] == ["cancelled"]
    assert starts(tmp_path) == 0


@pytest.fixture
def unkillable(monkeypatch) -> list[int]:
    """Every kill is refused, as AppArmor refuses it for the Snap FreeCAD; the process runs on to its own end."""
    refused: list[int] = []

    def refuse(group: int, _signal: int) -> None:
        refused.append(group)
        raise PermissionError("refused")

    monkeypatch.setattr(process.os, "killpg", refuse)
    kill = process.kill_process_tree
    monkeypatch.setattr(process, "kill_process_tree", lambda p: kill(p, attempts=10))
    return refused


def only_the_first_two(tmp_path: Path, calls: list[BatchCall]) -> None:
    """Documents and records of steps 0 and 1, nothing of the others, although the process did them all."""
    assert f"save s{len(calls) - 1}" in events(tmp_path / "cad")
    assert documents(tmp_path) == names(0, 1)
    stored = sorted(p.stem for p in (tmp_path / "ws" / "idempotency").iterdir())
    assert stored == sorted(c.operation_id for c in calls[:2])
    assert list((tmp_path / "ws" / "runs").iterdir()) == []


@pytest.mark.parametrize("busy", [0, 1.5])
def test_nothing_is_accepted_after_a_cancel_when_the_kill_is_refused(
    tmp_path, unkillable, busy
) -> None:
    """Found on real FreeCAD. ``busy``: all results have already arrived when the caller cancels."""
    calls, token = chain(6), CancelToken()
    seen: list[int] = []

    def on_result(index: int, envelope) -> None:
        seen.append(index)
        if index == 1:
            time.sleep(busy)
            token.cancel()

    with use_token(token):
        out = executor(tmp_path, {} if busy else {2: "slow"}).execute_batch(calls, on_result)  # fmt: skip
    assert [e.ok for e in out] == [True, True, False] and seen == [0, 1, 2]
    assert out[2].error.code == ErrorCode.EXECUTION_FAILED
    assert out[2].error.details["reason"] == "cancelled"
    assert unkillable or busy  # busy: it had ended, so there was nothing to kill
    only_the_first_two(tmp_path, calls)


def test_nothing_is_accepted_after_the_time_of_the_job_when_the_kill_is_refused(
    tmp_path, unkillable
) -> None:
    calls, token = chain(6), CancelToken()

    def on_result(index: int, envelope) -> None:
        if index == 1:  # the time of the job ends while step 2 runs
            token._deadline = time.monotonic() + 0.1

    with use_token(token):
        out = executor(tmp_path, {2: "slow"}).execute_batch(calls, on_result)
    assert [e.ok for e in out] == [True, True, False] and unkillable
    assert out[2].error.code == ErrorCode.EXECUTION_TIMEOUT
    only_the_first_two(tmp_path, calls)


def test_nothing_is_accepted_after_the_time_limit_when_the_kill_is_refused(
    tmp_path, unkillable
) -> None:
    """Step 2 takes 3 s, its limit is 2 s; it and the steps after it still end while the kill is refused."""
    calls = chain(6)
    out = executor(tmp_path, {2: "very_slow"}, timeout_seconds=2.0).execute_batch(calls)
    assert [e.ok for e in out] == [True, True, False] and unkillable
    assert out[2].error.code == ErrorCode.EXECUTION_TIMEOUT
    only_the_first_two(tmp_path, calls)


def test_a_result_that_came_after_the_decision_to_stop_does_not_count(tmp_path) -> None:
    """In time for its own limit, but the launcher had already decided to stop the process."""

    class Decided(SubprocessLauncher):
        def launch(self, *args, watch=None, **kwargs) -> LaunchResult:
            decided = time.perf_counter()
            done = super().launch(*args, **kwargs)
            return replace(done, returncode=None, timed_out=True, stopped_at=decided)

    out = executor(tmp_path, launcher=Decided()).execute_batch(chain(3))
    assert [e.ok for e in out] == [False]
    assert out[0].error.code == ErrorCode.EXECUTION_TIMEOUT
    assert events(tmp_path / "cad").count("close") and documents(tmp_path) == []


# ---- the caller raises
@pytest.mark.parametrize("error", [CADError(ErrorCode.CONFLICT, "Stop."), OSError("disk"), KeyboardInterrupt()])  # fmt: skip
@pytest.mark.parametrize("do", ["hang", "hang_in_save"])
def test_when_the_caller_raises_nothing_of_the_running_step_remains(
    tmp_path, error, do
) -> None:
    """Condition of the owner: no partial files, and the steps accepted before stay."""
    calls, ws = chain(), tmp_path / "ws"
    ex = executor(tmp_path, {2: do})

    def on_result(index: int, envelope) -> None:
        if index == 1:
            half = ws / "documents" / "s2.FCStd"
            while do == "hang_in_save" and not (half.exists() and Path(f"{half}.a1b2").exists()):  # fmt: skip
                time.sleep(0.01)  # step 2 is in the middle of its save
            raise error

    with pytest.raises(type(error)) as caught:
        ex.execute_batch(calls, on_result)
    assert caught.value is error
    assert documents(tmp_path) == names(0, 1)
    assert list((ws / "runs").iterdir()) == []
    stored = sorted(p.stem for p in (ws / "idempotency").iterdir())
    assert stored == sorted(c.operation_id for c in calls[:2])
    # What was accepted can be read, and the same calls go on from there.
    assert len(content(ws / "documents" / "s1.FCStd")) == 2
    again = executor(tmp_path).execute_batch(calls)
    assert [e.ok for e in again] == [True] * 4
    assert [bool(e.warnings) for e in again] == [True, True, False, False]


def test_steps_that_ended_while_the_caller_was_about_to_raise_are_not_kept(
    tmp_path,
) -> None:
    def on_result(index: int, envelope) -> None:
        last = tmp_path / "ws" / "documents" / "s3.FCStd"
        while not last.exists():
            time.sleep(0.01)
        raise CADError(ErrorCode.CONFLICT, "Stop.")

    with pytest.raises(CADError):
        executor(tmp_path).execute_batch(chain(), on_result)
    assert documents(tmp_path) == names(0)


# ---- closed: no code, no other workspace
def test_a_batch_cannot_carry_code(tmp_path) -> None:
    mark = tmp_path / "mark"
    text = f"__import__('os').system('touch {mark}')"
    calls = chain(2)
    calls.append(BatchCall("add_annotation", {"kind": "note", "text": text}, None, "x", "s1"))  # fmt: skip
    out = executor(tmp_path).execute_batch(calls)
    assert out[2].ok and not mark.exists()
    saved = content(tmp_path / "ws" / "documents" / "x.FCStd")
    assert saved[2] == ["add_annotation", {"kind": "note", "text": text}]


def test_the_batch_of_one_job_cannot_reach_the_workspace_of_another(tmp_path) -> None:
    executor(tmp_path / "b").execute_batch(chain(2, "part"))
    other = tmp_path / "b" / "ws"
    before = {p: p.read_bytes() for p in other.rglob("*") if p.is_file()}
    note = {"kind": "note", "text": "n"}
    (tmp_path / "a" / "ws" / "documents").mkdir(parents=True)
    link = tmp_path / "a" / "ws" / "documents" / "link.FCStd"
    link.symlink_to(other / "documents" / "part1.FCStd")
    outside = str(other / "documents" / "part1")
    for name in ("../../../b/ws/documents/part1", outside, "link"):
        for call in (
            BatchCall("add_annotation", note, None, "x", name),
            BatchCall("add_annotation", note, None, name, "s1"),
        ):
            out = executor(tmp_path / "a").execute_batch([*chain(2), call])
            assert [e.ok for e in out] == [True, True, False]
            assert out[2].error.code == ErrorCode.INVALID_PARAMETERS
            for path in names(0, 1):
                (tmp_path / "a" / "ws" / "documents" / path).unlink()
    assert {p: p.read_bytes() for p in other.rglob("*") if p.is_file()} == before
