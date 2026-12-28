"""``FreeCADLiveAdapter`` and the add-on's socket: refusals, lost answers, files that do not match (F57, C23)."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from pathlib import Path

import pytest
from conformance import SKETCH, mm
from live_addon_fake import FakeLauncher, start_fake_addon

from cad_adapters.base.models import AdapterConfig, DocumentRef, OperationRequest
from cad_adapters.freecad_live import FreeCADLiveAdapter, LiveWindow, client
from cad_adapters.freecad_live.client import (
    MAX_LINE_BYTES,
    REINSTALL_TEXT,
    runtime_sha256,
)
from cad_engine.executor.primitives import PrimitiveExecutor
from common.cancellation import CancelToken, use_token
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id


@pytest.fixture
def home(tmp_path: Path) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    return path


@pytest.fixture
def start(home: Path):
    running = []

    def go(digest: str | None = None, seconds: float = 0.0):
        running.append(start_fake_addon(home, digest or runtime_sha256(), seconds))
        return running[-1]

    yield go
    for process in running:
        process.kill()
        process.wait()


def make(tmp_path: Path, home: Path, timeout: float = 20.0) -> FreeCADLiveAdapter:
    cmd = tmp_path / "freecadcmd"
    cmd.touch()
    executor = PrimitiveExecutor(
        tmp_path / "ws",
        freecad_cmd=cmd,
        launcher=FakeLauncher(),
        timeout_seconds=timeout,
    )
    return FreeCADLiveAdapter(executor=executor, window=LiveWindow(home))


@pytest.fixture
def adapter(tmp_path, home, start) -> FreeCADLiveAdapter:
    start()
    made = make(tmp_path, home)
    assert made.connect(AdapterConfig(workspace_root=str(tmp_path / "ws"))).ok
    return made


def sketch(target: str = "a_s0", **more) -> OperationRequest:
    return OperationRequest(
        operation="create_sketch", params=SKETCH, target_name=target, **more
    )


def pad(source: str = "a_s0", target: str = "a_s1") -> OperationRequest:
    return OperationRequest(
        operation="add_pad",
        params={"feature_id": "p", "sketch_id": "base_sketch", "length": mm(10)},
        source=DocumentRef(name=source),
        target_name=target,
    )


def talk(home: Path, *lines: bytes) -> list[dict]:
    """Send raw lines on one connection and return every answer until the window closes it."""
    port = json.loads((home / "session.json").read_text())["port"]
    with socket.create_connection(("127.0.0.1", port), 5) as sock:
        for line in lines:
            sock.sendall(line)
        return [json.loads(x) for x in sock.makefile("rb")]


def hello(home: Path, **change) -> bytes:
    token = json.loads((home / "session.json").read_text())["token"]
    message = {"v": 1, "type": "hello", "token": token, "runtime_sha256": runtime_sha256()}  # fmt: skip
    return json.dumps({**message, **change}).encode() + b"\n"


# -------------------------------------------------------------------- socket
def test_wrong_token_unknown_message_and_oversized_line_are_refused(home, start):
    start()
    (bad,) = talk(home, hello(home, token="wrong"))
    assert bad["error"]["code"] == "AUTHENTICATION_REQUIRED"
    ok, unknown = talk(home, hello(home), b'{"v":1,"type":"open_file"}\n')
    assert ok["ok"] and unknown["error"]["code"] == "UNKNOWN_OPERATION"
    ok, large = talk(home, hello(home), b"x" * (MAX_LINE_BYTES + 2))
    assert ok["ok"] and large["error"]["code"] == "INVALID_PARAMETERS"


def test_a_second_client_is_refused_and_a_silent_one_is_dropped(home, start):
    start()
    port = json.loads((home / "session.json").read_text())["port"]
    with socket.create_connection(("127.0.0.1", port), 5) as silent:
        time.sleep(0.1)
        (second,) = talk(home, hello(home))
        assert second["error"]["code"] == "RATE_LIMITED"
        assert LiveWindow(home).status() == (True, None)  # busy, but there
        assert silent.recv(100) == b""  # no hello within the limit
    LiveWindow(home).hello()


def test_a_client_waits_its_turn(home, start):
    start()
    port = json.loads((home / "session.json").read_text())["port"]
    first = socket.create_connection(("127.0.0.1", port), 5)
    timer = threading.Timer(0.4, first.close)
    timer.start()
    assert LiveWindow(home).hello()["cad_version"] == "1.1.fake"


# --------------------------------------------------------------- connecting
def test_no_window_says_what_to_do(tmp_path, home, start):
    result = make(tmp_path, home).connect(AdapterConfig(workspace_root=str(tmp_path)))
    assert result.error.code == ErrorCode.SESSION_UNAVAILABLE
    assert result.error.message == "Start FreeCAD with the CAD Studio Live add-on."
    assert LiveWindow(home).status() == (False, result.error.message)
    (home / "session.json").write_text("{broken")
    assert LiveWindow(home).status()[0] is False
    (home / "session.json").unlink()
    start().kill()  # FreeCAD crashed and left its session file
    assert LiveWindow(home).status()[0] is False


def test_an_add_on_with_other_handlers_is_refused(tmp_path, home, start):
    start(digest="b" * 64)
    result = make(tmp_path, home).connect(AdapterConfig(workspace_root=str(tmp_path)))
    assert result.error.code == ErrorCode.CAD_VERSION_UNSUPPORTED
    assert "Run the install script again" in result.error.message
    # In plain words, and from the app: the text of an old add-on cannot be changed (D-087).
    assert result.error.message == REINSTALL_TEXT
    assert "must be reinstalled" in REINSTALL_TEXT and len(REINSTALL_TEXT) <= 300
    assert LiveWindow(home).status() == (False, REINSTALL_TEXT)


def test_capabilities_fail_once_the_window_is_gone(tmp_path, home, start):
    process = start()
    adapter = make(tmp_path, home)
    assert adapter.connect(AdapterConfig(workspace_root=str(tmp_path))).ok
    caps = adapter.get_capabilities().data
    assert {o for o, s in caps.operations.items() if s == "native"} == {
        "create_sketch", "add_pad", "add_pocket", "add_hole", "create_fillet", "create_chamfer", "inspect_document",
    }  # fmt: skip
    process.kill()
    process.wait()
    assert adapter.get_capabilities().error.code == ErrorCode.SESSION_UNAVAILABLE


# -------------------------------------------------------------------- steps
def test_a_chain_lands_in_the_workspace_and_ends_at_the_first_inspection(
    adapter, tmp_path, home
):
    first, second = (
        adapter.execute_operation(sketch()),
        adapter.execute_operation(pad()),
    )
    assert first.ok and second.ok, second.error
    assert (
        second.data["file"]
        == (tmp_path / "ws/documents/a_s1.FCStd").resolve().as_posix()
    )
    assert len(list((home / "documents").iterdir())) == 2
    assert len(adapter.inspect_document(DocumentRef(name="a_s1")).data["features"]) == 2
    assert [p.name for p in (home / "documents").iterdir()] == ["a_s1.FCStd"]
    assert not list((tmp_path / "ws/documents").glob(".*"))


def test_only_parts_of_this_window_can_be_continued(adapter, tmp_path):
    (tmp_path / "ws/documents").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ws/documents/old.FCStd").write_bytes(b"x")
    refused = adapter.execute_operation(pad(source="old"))
    assert refused.error.code == ErrorCode.INVALID_OPERATION
    missing = adapter.execute_operation(pad(source="nothing"))
    assert missing.error.code == ErrorCode.DOCUMENT_NOT_FOUND


def test_a_repeated_operation_id_returns_the_stored_result(adapter):
    op = new_id(IdPrefix.OPERATION)
    first = adapter.execute_operation(sketch(operation_id=op))
    again = adapter.execute_operation(sketch(operation_id=op))
    assert first.data == again.data
    assert [w.code for w in again.warnings] == ["IDEMPOTENT_REPLAY"]
    other = adapter.execute_operation(sketch(target="b_s0", operation_id=op))
    assert other.error.code == ErrorCode.CONFLICT


def test_a_step_is_drawn_once_when_its_answer_came_too_late(tmp_path, home, start):
    start(seconds=0.6)
    adapter = make(tmp_path, home, timeout=0.2)
    assert adapter.connect(AdapterConfig(workspace_root=str(tmp_path / "ws"))).ok
    request = sketch(operation_id=new_id(IdPrefix.OPERATION))
    late = adapter.execute_operation(request)
    assert late.error.code == ErrorCode.EXECUTION_TIMEOUT and late.error.retryable
    adapter._executor.timeout_seconds = 5
    done = adapter.execute_operation(request)
    assert done.ok, done.error
    features = adapter.inspect_document(DocumentRef(name="a_s0")).data["features"]
    assert len(features) == 1


@pytest.mark.parametrize("fault", ["changed", "missing", "short"])
def test_a_file_that_is_not_the_reported_one_is_refused(
    adapter, tmp_path, home, monkeypatch, fault
):
    take = adapter._take_file

    def tampered(file, target, target_path):
        saved = home / "documents" / f"{target}.FCStd"
        content = saved.read_bytes()
        if fault == "missing":
            saved.unlink()
        elif fault == "short":
            saved.write_bytes(content[:-1])
        else:
            saved.write_bytes(content[:-1] + b"\x01")
        take(file, target, target_path)

    monkeypatch.setattr(adapter, "_take_file", tampered)
    result = adapter.execute_operation(sketch())
    assert result.error.code == ErrorCode.CAD_PROCESS_FAILED
    assert result.error.details == {"reason": "file_mismatch"}
    assert list((tmp_path / "ws/documents").iterdir()) == []


def test_bad_parameters_never_reach_the_window(adapter, monkeypatch):
    monkeypatch.setattr(adapter._window, "link", lambda: pytest.fail("sent"))
    bare = OperationRequest(
        operation="create_sketch", params={"sketch_id": "a", "width": 4}
    )
    assert not adapter.execute_operation(bare).ok
    box = OperationRequest(operation="create_box", params={})
    refused = adapter.execute_operation(box)
    assert refused.error.code == ErrorCode.CAPABILITY_UNSUPPORTED


def test_a_cancelled_job_stops_waiting_and_stops_the_run(tmp_path, home, start):
    start(seconds=0.8)
    adapter = make(tmp_path, home)
    assert adapter.connect(AdapterConfig(workspace_root=str(tmp_path / "ws"))).ok
    token = CancelToken()
    threading.Timer(0.2, token.cancel).start()
    begun = time.monotonic()
    with use_token(token):
        result = adapter.execute_operation(sketch())
    assert result.error.details["reason"] == "cancelled"
    assert time.monotonic() - begun < 0.7
    assert not (tmp_path / "ws/documents/a_s0.FCStd").exists()


@pytest.mark.parametrize(
    "answer",
    [
        b"no json\n",
        b'{"v":1,"ok":true,"data":{},"error":{"code":"X","message":"m","details":{}},"warnings":[]}\n',
        b'{"v":1,"ok":true}\n',
        b"x" * (MAX_LINE_BYTES + 70000),
    ],
)
def test_a_window_that_answers_nonsense_is_not_believed(home, answer):
    server = socket.create_server(("127.0.0.1", 0))
    session = {"v": 1, "port": server.getsockname()[1], "token": "t" * 43}
    (home / "session.json").write_text(json.dumps(session))

    def serve():
        peer, _ = server.accept()
        with peer:
            peer.recv(65536)
            try:
                peer.sendall(answer)
                peer.recv(1)
            except OSError:
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    with pytest.raises(CADError) as caught:
        LiveWindow(home).hello()
    assert caught.value.code == ErrorCode.CAD_PROCESS_FAILED
    thread.join(5)
    server.close()


def test_no_token_or_path_is_logged(adapter, home, caplog):
    caplog.set_level(logging.DEBUG)
    assert adapter.execute_operation(sketch()).ok
    adapter.inspect_document(DocumentRef(name="a_s0"))
    token = json.loads((home / "session.json").read_text())["token"]
    assert token not in caplog.text and str(home) not in caplog.text


def test_there_is_no_default_folder_and_a_home_sign_is_expanded(monkeypatch, tmp_path):
    """The owner's condition in D-070: without the setting the server never looks for a window."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SNAP_REAL_HOME", str(tmp_path))
    monkeypatch.delenv(client.HOME_ENV, raising=False)
    with pytest.raises(CADError) as refused:
        client.live_home()
    assert refused.value.code == ErrorCode.SESSION_UNAVAILABLE
    monkeypatch.setenv(client.HOME_ENV, "~/CADStudioLive")
    assert client.live_home() == tmp_path / "CADStudioLive"
