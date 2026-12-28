"""F37, D-088, point 9a: a FreeCAD process that could not be ended is told, for single calls and batches."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from common.cancellation import (
    PROCESS_LEFT_AFTER_CANCEL,
    PROCESS_LEFT_AFTER_TIMEOUT,
    CancelToken,
    use_token,
)
from common.errors import ErrorCode
from tests.unit.process_left_support import refused_kills
from tests.unit.test_execute_batch import chain, documents, events, executor


@pytest.fixture
def refused():
    with refused_kills() as groups:
        yield groups


def test_the_texts_are_those_that_the_owner_accepted() -> None:
    assert PROCESS_LEFT_AFTER_CANCEL == (
        "Stopped, but FreeCAD could not be closed and may still be running in the background. "
        "Nothing it still does will be used."
    )
    assert PROCESS_LEFT_AFTER_TIMEOUT == (
        "FreeCAD did not finish in time and could not be closed. It may still be running in the background. "
        "Nothing it still does will be used."
    )


def stopped(tmp_path: Path, kind: str, why: str, do: str = "hang"):
    """The last envelope of a call that hangs (in a batch: its second step) and is cancelled or runs out of time."""
    token = CancelToken()
    at = 0 if kind == "single" else 1
    ex = executor(tmp_path, {at: do}, timeout_seconds=2.0 if why == "timeout" else 60)

    accepted = threading.Event()

    def cancel() -> None:
        if kind == "single":
            while "start" not in events(tmp_path / "cad"):
                time.sleep(0.01)
        else:
            accepted.wait()  # a cancel before that would refuse step 0 too
        time.sleep(0.2)
        token.cancel()

    if why == "cancel":
        threading.Thread(target=cancel, daemon=True).start()
    calls = chain(3)
    with use_token(token):
        if kind == "single":
            c = calls[0]
            return ex.execute(c.operation, c.params, document_name="s0"), token
        out = ex.execute_batch(calls, lambda k, e: accepted.set())
    assert [e.ok for e in out] == [True, False]
    return out[-1], token


@pytest.mark.parametrize("why", ["cancel", "timeout"])
@pytest.mark.parametrize("kind", ["single", "batch"])
def test_a_process_that_is_left_is_told(tmp_path, refused, kind, why) -> None:
    out, token = stopped(tmp_path, kind, why)
    (group,) = refused
    text, code = {
        "cancel": (PROCESS_LEFT_AFTER_CANCEL, ErrorCode.EXECUTION_FAILED),
        "timeout": (PROCESS_LEFT_AFTER_TIMEOUT, ErrorCode.EXECUTION_TIMEOUT),
    }[why]
    assert (out.error.code, out.error.message) == (code, text)
    assert out.error.details["process_left"] is True
    assert out.error.details["process_id"] == group == token.process_left
    assert documents(tmp_path) == ([] if kind == "single" else ["s0.FCStd"])


@pytest.mark.parametrize("why", ["cancel", "timeout"])
@pytest.mark.parametrize("kind", ["single", "batch"])
def test_a_process_that_was_killed_keeps_the_text_of_before(tmp_path, kind, why):
    out, token = stopped(tmp_path, kind, why)
    assert "was stopped." in out.error.message
    assert "process_left" not in out.error.details and token.process_left is None


def test_a_process_that_ended_by_itself_after_a_refused_kill_is_not_left(
    tmp_path, refused, monkeypatch
) -> None:
    monkeypatch.setattr("cad_engine.executor.process._WAIT_SECONDS", 10)
    monkeypatch.setattr("cad_engine.executor.process._READER_SECONDS", 5)
    out, token = stopped(tmp_path, "single", "timeout", do="very_slow")
    assert refused and out.error.message.endswith("was stopped.")
    assert token.process_left is None


def test_the_job_hears_of_it_when_the_caller_of_a_batch_raises(tmp_path, refused):
    """A cancel seen between two steps: the job stops with an exception, so there is no envelope to carry it."""
    token = CancelToken()

    def on_result(index: int, envelope) -> None:
        raise RuntimeError("the job was stopped")

    with use_token(token), pytest.raises(RuntimeError):
        executor(tmp_path, {1: "hang"}).execute_batch(chain(3), on_result)
    assert {token.process_left} == refused


def test_a_batch_whose_result_came_too_late_tells_it_too(
    tmp_path, refused, monkeypatch
):
    """The late result is noticed before the launcher looks at the clock."""
    from cad_engine.executor import batch

    def late(self, results, until=None):
        if self.lines and events(tmp_path / "cad"):
            raise batch._Overdue
        return None

    monkeypatch.setattr(batch._Group, "take", late)
    (out,) = executor(tmp_path, {0: "hang"}).execute_batch(chain(3))
    assert out.error.message == PROCESS_LEFT_AFTER_TIMEOUT
    assert {out.error.details["process_id"]} == refused


@pytest.mark.parametrize(
    ("details", "expected"),
    [
        ({"process_left": True, "process_id": 4711}, 4711),
        ({"process_left": True, "process_id": "4711"}, None),
        ({"process_left": True, "process_id": True}, None),
        ({"process_left": True, "process_id": -1}, None),
        ({"process_left": True}, None),
        ({"process_left": "yes", "process_id": 4711}, None),
        ({"process_id": 4711}, None),
        ({}, None),
    ],
)
def test_only_a_clear_statement_of_the_bridge_counts(details, expected) -> None:
    from backend.app.bridge.hub import _note_process_left

    token = CancelToken()
    _note_process_left({"ok": False, "error": {"details": details}}, token)
    _note_process_left({"ok": True, "error": None}, token)
    _note_process_left({"error": {"details": details}}, None)
    assert token.process_left == expected
