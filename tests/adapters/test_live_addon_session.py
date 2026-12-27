"""The rules of the live add-on, message by message, with a manual clock and no socket (F57, C23)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from live_addon_fake import FakeDrawer, LiveSession, Refusal

from cadstudio_live import session as rules

TOKEN, SHA = "t" * 43, "a" * 64


class Window:
    def __init__(self, folder: Path) -> None:
        self.drawer = FakeDrawer()
        self.timers: list = []
        self.notes: list[tuple[str, str]] = []
        self.session = LiveSession(
            self.drawer,
            str(folder),
            SHA,
            TOKEN,
            lambda ms, call: self.timers.append((ms, call)),
            lambda: 400,
            lambda kind, text: self.notes.append((kind, text)),
        )
        self.connection = rules.Connection()

    def raw(self, line: bytes) -> list[tuple[dict, bool]]:
        answers: list = []
        self.session.handle(
            self.connection, line, lambda a, close: answers.append((a, close))
        )
        return answers

    def post(self, kind: str, **fields) -> list[tuple[dict, bool]]:
        return self.raw(json.dumps({"v": 1, "type": kind, **fields}).encode())

    def ask(self, kind: str, **fields) -> dict:
        answers = self.post(kind, **fields)
        self.run_timers()
        assert len(answers) == 1
        return answers[0][0]

    def run_timers(self) -> None:
        while self.timers:
            self.timers.pop(0)[1]()

    def hello(self, token: str = TOKEN, sha: str = SHA) -> dict:
        return self.ask("hello", token=token, runtime_sha256=sha)


def step(n: int = 0, run: str = "run_a", **change) -> dict:
    """Step ``n`` of a run: a sketch, then pads, each continuing from the one before."""
    base = {
        "run_id": run,
        "operation_id": f"op_{run}_{n}",
        "operation": "add_pad" if n else "create_sketch",
        "params": {"feature_id": f"f{n}"},
        "source": f"{run}_s{n - 1}" if n else None,
        "target": f"{run}_s{n}",
        "tolerances": {"linear_mm": 0.01, "volume_relative": 1e-4},
    }
    return {**base, **change}


@pytest.fixture
def window(tmp_path: Path) -> Window:
    w = Window(tmp_path)
    assert w.hello()["ok"] and w.ask("begin_run", run_id="run_a")["ok"]
    return w


def code(answer: dict) -> str:
    assert answer["ok"] is False and answer["data"] is None
    return answer["error"]["code"]


# ------------------------------------------------------------------ messages
def test_nothing_is_done_before_hello(tmp_path):
    w = Window(tmp_path)
    ((answer, close),) = w.post("begin_run", run_id="run_a")
    assert code(answer) == "AUTHENTICATION_REQUIRED" and close
    assert w.drawer.documents == {}


def test_a_wrong_token_or_runtime_is_refused_and_closes(tmp_path):
    w = Window(tmp_path)
    for fields, expected in (
        ({"token": "x", "runtime_sha256": SHA}, "AUTHENTICATION_REQUIRED"),
        ({"token": None, "runtime_sha256": SHA}, "AUTHENTICATION_REQUIRED"),
        ({"token": "é" * 43, "runtime_sha256": SHA}, "AUTHENTICATION_REQUIRED"),
        ({"token": TOKEN, "runtime_sha256": "b" * 64}, "CAD_VERSION_UNSUPPORTED"),
    ):
        ((answer, close),) = w.post("hello", **fields)
        assert code(answer) == expected and close
        assert not w.connection.authenticated
    assert "install script" in answer["error"]["message"]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (b"not json", "INVALID_PARAMETERS"),
        (b"\xff\xfe", "INVALID_PARAMETERS"),
        (b"[" * 100_000, "INVALID_PARAMETERS"),
        (b"[]", "INVALID_PARAMETERS"),
        (b"{}", "UNKNOWN_OPERATION"),
        (b'{"v":1,"type":["hello"]}', "UNKNOWN_OPERATION"),
        (b'{"v":1,"type":"run_python","code":"1"}', "UNKNOWN_OPERATION"),
        (b'{"v":2,"type":"end_run","run_id":"run_a"}', "CAD_VERSION_UNSUPPORTED"),
        (b'{"v":1,"type":"end_run"}', "INVALID_PARAMETERS"),
        (b'{"v":1,"type":"end_run","run_id":"run_a","path":"/x"}', "INVALID_PARAMETERS"),
        (b" " * (rules.MAX_LINE_BYTES + 1), "INVALID_PARAMETERS"),
    ],
)  # fmt: skip
def test_bad_messages_are_refused_and_close(window, line, expected):
    ((answer, close),) = window.raw(line)
    assert code(answer) == expected and close
    assert ("refused", expected) in window.notes  # noted without the content


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"operation": "create_box"}, "UNKNOWN_OPERATION"),
        ({"operation": "exec"}, "UNKNOWN_OPERATION"),
        ({"operation": ["add_pad"]}, "UNKNOWN_OPERATION"),
        ({"target": "../evil"}, "INVALID_PARAMETERS"),
        ({"target": "/tmp/x"}, "INVALID_PARAMETERS"),
        ({"target": "x\n"}, "INVALID_PARAMETERS"),
        ({"params": []}, "INVALID_PARAMETERS"),
        ({"tolerances": {"linear_mm": 50, "volume_relative": 1}}, "INVALID_PARAMETERS"),
        ({"tolerances": {}}, "INVALID_PARAMETERS"),
        ({"source": "someone_elses"}, "INVALID_OPERATION"),
        ({"run_id": "run_unknown"}, "SESSION_UNAVAILABLE"),
    ],
)  # fmt: skip
def test_bad_steps_draw_nothing_and_do_not_end_the_run(window, change, expected):
    assert code(window.ask("step", **step(0, **change))) == expected
    assert window.drawer.drawn == []
    assert window.ask("step", **step(0))["ok"]


# ---------------------------------------------------------------------- runs
def test_steps_are_drawn_in_order_with_a_pause_and_a_checked_file(window, tmp_path):
    answer = window.ask("step", **step(0))
    file = answer["data"]["file"]
    saved = tmp_path / "run_a_s0.FCStd"
    assert file["name"] == "run_a_s0" and file["size_bytes"] == saved.stat().st_size
    window.post("step", **step(1))
    assert window.timers[0][0] == 400
    window.run_timers()
    assert window.drawer.drawn == ["create_sketch", "add_pad"]
    assert window.notes[-1] == ("done", "add_pad: 1 of 1 checks passed")


def test_a_repeated_step_draws_once(window):
    first = window.ask("step", **step(0))
    assert window.ask("step", **step(0)) == first
    assert window.drawer.drawn == ["create_sketch"]
    other = window.ask("step", **step(0, params={"feature_id": "other"}))
    assert code(other) == "CONFLICT"
    assert window.ask("step", **step(1))["ok"]


def test_a_step_repeated_while_it_is_drawn_gets_the_same_answer(window):
    lost, again = window.post("step", **step(0)), window.post("step", **step(0))
    assert lost == again == []
    window.run_timers()
    assert lost == again and lost[0][0]["ok"]
    assert window.drawer.drawn == ["create_sketch"]


def test_a_failed_step_ends_the_run_and_keeps_the_earlier_ones(window):
    assert window.ask("step", **step(0))["ok"]
    window.drawer.fail_next = Refusal("GEOMETRY_VALIDATION_FAILED", "No.")
    assert code(window.ask("step", **step(1))) == "GEOMETRY_VALIDATION_FAILED"
    assert code(window.ask("step", **step(1))) == "GEOMETRY_VALIDATION_FAILED"
    assert window.drawer.documents[1] == ["create_sketch"]
    assert window.ask("begin_run", run_id="run_b")["ok"]  # the next plan may start


def test_an_unexpected_error_says_nothing_about_its_text(window):
    window.drawer.fail_next = RuntimeError("/home/someone/secret")
    answer = window.ask("step", **step(0))
    assert code(answer) == "EXECUTION_FAILED"
    assert "secret" not in json.dumps(answer) + str(window.notes)


def test_an_edit_by_hand_is_a_conflict(window):
    assert window.ask("step", **step(0))["ok"]
    window.drawer.edit(1)
    assert code(window.ask("step", **step(1))) == "CONFLICT"
    assert window.drawer.drawn == ["create_sketch"]


def test_an_edit_while_the_sketch_is_shown_is_a_conflict(window):
    window.drawer.shown = True
    answers = window.post("step", **step(0))
    window.timers.pop(0)[1]()  # drawn; now it is on the screen
    assert answers == [] and window.timers[0][0] == 1200
    window.drawer.edit(1)
    window.run_timers()
    assert code(answers[0][0]) == "CONFLICT"


def test_a_closed_document_is_session_unavailable(window):
    assert window.ask("step", **step(0))["ok"]
    window.drawer.close(1)
    assert code(window.ask("step", **step(1))) == "SESSION_UNAVAILABLE"
    assert code(window.ask("step", **step(1))) == "SESSION_UNAVAILABLE"


def test_an_existing_file_is_never_overwritten(window, tmp_path):
    saved = tmp_path / "run_a_s0.FCStd"
    saved.write_text("mine")
    assert code(window.ask("step", **step(0))) == "CONFLICT"
    assert saved.read_text() == "mine"


def test_one_run_at_a_time_until_it_ends_or_is_left(window):
    assert window.ask("begin_run", run_id="run_a")["ok"]  # the same run again
    assert len(window.drawer.documents) == 1
    assert code(window.ask("begin_run", run_id="run_b")) == "RATE_LIMITED"
    window.session.runs["run_a"].touched -= rules.RUN_IDLE_SECONDS + 1
    assert window.ask("begin_run", run_id="run_b")["ok"]


def test_end_run_keeps_only_the_last_copy(window, tmp_path):
    for n in range(3):
        assert window.ask("step", **step(n))["ok"]
    assert window.ask("end_run", run_id="run_a")["ok"]
    assert [p.name for p in tmp_path.iterdir()] == ["run_a_s2.FCStd"]
    assert code(window.ask("step", **step(3))) == "INVALID_OPERATION"
    assert window.ask("step", **step(2))["ok"]  # a repeated answer is still there


def test_cancel_during_the_pause_draws_nothing_more(window):
    assert window.ask("step", **step(0))["ok"]
    answers = window.post("step", **step(1))
    assert window.post("cancel", run_id="run_a")[0][0]["ok"]
    window.run_timers()
    assert answers[0][0]["error"]["details"] == {"reason": "cancelled"}
    assert window.drawer.drawn == ["create_sketch"]


def test_cancel_between_steps_ends_the_run(window):
    assert window.ask("step", **step(0))["ok"]
    assert window.ask("cancel", run_id="run_a")["ok"]
    assert code(window.ask("step", **step(1))) == "EXECUTION_FAILED"


def test_the_app_and_the_add_on_agree_on_operations_and_version():
    from cad_adapters.freecad_live import adapter, client

    assert rules.LIVE_OPERATIONS == adapter.LIVE_OPERATIONS
    assert rules.PROTOCOL_VERSION == client.PROTOCOL_VERSION
    assert rules.MAX_LINE_BYTES == client.MAX_LINE_BYTES
