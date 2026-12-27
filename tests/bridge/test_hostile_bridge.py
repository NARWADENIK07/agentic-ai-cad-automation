"""A misbehaving or compromised bridge cannot make the server read a path, accept a bad file or hang a job (F19)."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

from bridge_support import FAST, Api, Live, auth_events, eventually
from common import bridge_protocol as proto
from common.errors import CADError

EXPORT = {"document": {"name": "plate"}, "target_format": "STEP"}


@pytest.fixture
def live(tmp_path):  # noqa: ANN001, ANN201
    api = Api(tmp_path, bridge_options={**FAST, "max_file_bytes": 1000})
    with Live(api) as server:
        yield server


class Hostile:
    """A raw bridge connection plus a thread that asks the hub to run one command on it."""

    def __init__(self, live: Live, paired: dict[str, Any]) -> None:
        self.live, self.paired = live, paired
        self._connection = ws_connect(live.ws, max_size=2 * 1024 * 1024, open_timeout=5)
        self.ws = self._connection.__enter__()
        self.ws.send(
            json.dumps(
                dict(
                    v=1,
                    type="hello",
                    device_secret=paired["device_secret"],
                    bridge_version="x",
                    protocol_versions=[1],
                    adapter_id="mock",
                )
            )
        )
        self.welcome = json.loads(self.ws.recv(timeout=5))
        assert self.welcome["type"] == "welcome"
        self.result: list[dict[str, Any]] = []
        self.thread: threading.Thread | None = None

    def ask(
        self,
        command: str = "export_document",
        body: dict | None = None,
        timeout: float = 20,
    ) -> dict[str, Any]:
        """Start ``hub.call`` in a thread; return the command frame the bridge receives."""
        hub = self.live.api.runtime.bridge()
        user = self.live.api.user_id
        self.thread = threading.Thread(
            target=lambda: self.result.append(
                hub.call(
                    self.paired["device_id"],
                    user,
                    "proj_a",
                    command,
                    body or EXPORT,
                    timeout,
                )
            ),
            daemon=True,
        )
        self.thread.start()
        while True:
            frame = json.loads(self.ws.recv(timeout=5))
            if frame["type"] == "command":
                return frame

    def send(self, **frame: Any) -> None:
        self.ws.send(json.dumps({"v": 1, **frame}))

    def answer(self, command_id: str, envelope: dict[str, Any]) -> dict[str, Any]:
        self.send(type="result", id=command_id, envelope=envelope)
        return self.outcome()

    def outcome(self) -> dict[str, Any]:
        assert self.thread is not None
        self.thread.join(timeout=15)
        assert self.result, "hub.call did not return"
        return self.result[0]

    def send_file(
        self,
        command_id: str,
        data: bytes,
        *,
        sha: str | None = None,
        size: int | None = None,
        name: str = "plate.step",
    ) -> None:
        self.send(
            type="file_begin",
            id=command_id,
            name=name,
            size=len(data) if size is None else size,
            sha256=sha or hashlib.sha256(data).hexdigest(),
        )
        for seq, start in enumerate(range(0, len(data), 300)):
            self.send(
                type="file_chunk",
                id=command_id,
                seq=seq,
                data=base64.b64encode(data[start : start + 300]).decode(),
            )
        self.send(type="file_end", id=command_id)

    @contextmanager
    def heartbeats(self) -> Iterator[None]:
        """Send heartbeats like the real bridge does while a command runs, twice per interval."""
        done = threading.Event()

        def beat() -> None:
            while not done.wait(self.welcome["heartbeat_seconds"] / 2):
                self.send(type="heartbeat")

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join(timeout=5)

    def close(self) -> None:
        self._connection.__exit__(None, None, None)


def ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data, "error": None, "warnings": [], "diagnostics": {}}


@pytest.fixture
def bridge(live: Live):  # noqa: ANN001, ANN201
    http = live.http()
    hostile = Hostile(live, live.pair(http))
    yield hostile
    hostile.close()


def test_a_result_can_never_name_a_file_on_the_server(bridge: Hostile):
    frame = bridge.ask(
        "execute_operation",
        {"operation": "create_box", "params": {}, "target_name": "plate"},
    )
    outcome = bridge.answer(frame["id"], ok(file="/etc/hostname", bbox={"x": 1}))
    assert (
        outcome["ok"] is True
        and "file" not in outcome["data"]
        and outcome["data"]["bbox"] == {"x": 1}
    )


def test_a_valid_file_is_written_into_the_cache_and_verified(
    bridge: Hostile, live: Live
):
    payload = bytes(range(256)) * 3
    frame = bridge.ask()
    bridge.send_file(frame["id"], payload)
    outcome = bridge.answer(
        frame["id"],
        ok(
            file_transferred=True,
            sha256=hashlib.sha256(payload).hexdigest(),
            size_bytes=len(payload),
            file="C:/Users/me/plate.step",
        ),
    )
    path = Path(outcome["data"]["file"])
    assert outcome["ok"] and path.read_bytes() == payload
    assert (
        live.api.runtime.workspace / "bridge_cache"
    ).resolve() in path.resolve().parents
    assert outcome["data"]["sha256"] == hashlib.sha256(payload).hexdigest()


def test_a_file_that_does_not_match_its_hash_is_refused(bridge: Hostile):
    frame = bridge.ask()
    bridge.send_file(frame["id"], b"real bytes", sha="0" * 64)
    outcome = bridge.answer(frame["id"], ok(file_transferred=True))
    assert outcome["ok"] is False and outcome["error"]["code"] == "EXPORT_FAILED"


def test_a_result_that_contradicts_the_received_file_is_refused(bridge: Hostile):
    frame = bridge.ask()
    bridge.send_file(frame["id"], b"real bytes")
    outcome = bridge.answer(frame["id"], ok(file_transferred=True, sha256="1" * 64))
    assert outcome["error"]["code"] == "EXPORT_FAILED"


def test_a_file_over_the_limit_is_refused_before_any_byte_is_stored(
    bridge: Hostile, live: Live
):
    frame = bridge.ask()
    bridge.send(
        type="file_begin", id=frame["id"], name="plate.step", size=5000, sha256="a" * 64
    )
    outcome = bridge.outcome()
    assert outcome["error"]["code"] == "EXPORT_FAILED"
    assert not list((live.api.runtime.workspace / "bridge_cache").rglob("*.step"))
    # The hub answers first and writes the log entry a moment later.
    eventually(
        lambda: any(
            e.data["reason"] == "file_refused"
            for e in auth_events(live.api, "bridge_message_rejected")
        ),
        what="the log entry of the refused file",
    )


def test_more_bytes_than_declared_and_bad_names_are_refused(bridge: Hostile):
    frame = bridge.ask()
    bridge.send(
        type="file_begin",
        id=frame["id"],
        name="../../evil.step",
        size=10,
        sha256="a" * 64,
    )
    assert bridge.outcome()["error"]["code"] == "EXPORT_FAILED"
    bridge.result.clear()
    frame = bridge.ask()
    bridge.send(
        type="file_begin", id=frame["id"], name="plate.step", size=4, sha256="a" * 64
    )
    bridge.send(
        type="file_chunk",
        id=frame["id"],
        seq=0,
        data=base64.b64encode(b"too many bytes").decode(),
    )
    assert bridge.outcome()["error"]["code"] == "EXPORT_FAILED"


def test_a_result_that_promises_a_file_but_sends_none_fails(bridge: Hostile):
    frame = bridge.ask()
    outcome = bridge.answer(frame["id"], ok(file_transferred=True))
    assert outcome["error"]["code"] == "EXPORT_FAILED"


def test_chunks_out_of_order_or_bad_base64_are_refused(bridge: Hostile):
    frame = bridge.ask()
    bridge.send(
        type="file_begin", id=frame["id"], name="plate.step", size=4, sha256="a" * 64
    )
    bridge.send(
        type="file_chunk",
        id=frame["id"],
        seq=5,
        data=base64.b64encode(b"abcd").decode(),
    )  # skipped chunks
    eventually(
        lambda: bool(auth_events(bridge.live.api, "bridge_message_rejected")),
        what="rejection",
    )
    assert (
        auth_events(bridge.live.api, "bridge_message_rejected")[0].data["reason"]
        == "file_out_of_order"
    )
    bridge.send(type="file_chunk", id=frame["id"], seq=0, data="***not base64***")
    assert bridge.outcome()["error"]["code"] == "EXPORT_FAILED"


def test_a_malformed_result_envelope_is_not_trusted(bridge: Hostile):
    frame = bridge.ask("health_check", {})
    outcome = bridge.answer(frame["id"], {"ok": True, "error": {"code": "x"}})
    assert outcome["ok"] is False and outcome["error"]["code"] == "CAD_PROCESS_FAILED"


def test_a_disconnect_fails_the_command_with_a_retryable_error(bridge: Hostile):
    frame = bridge.ask("health_check", {})
    assert frame["grant"]["command"] == "health_check"
    bridge.close()
    outcome = bridge.outcome()
    assert (
        outcome["error"]["code"] == "SESSION_UNAVAILABLE"
        and outcome["error"]["retryable"] is True
    )


def test_a_revoked_device_fails_its_in_flight_command(bridge: Hostile, live: Live):
    http = live.http()
    bridge.ask("health_check", {})
    assert (
        http.delete(f"/bridge/devices/{bridge.paired['device_id']}").status_code == 204
    )
    outcome = bridge.outcome()
    assert outcome["error"]["code"] == "SESSION_UNAVAILABLE"
    with pytest.raises(ConnectionClosed):
        for _ in range(10):
            bridge.ws.recv(timeout=5)
    assert not live.api.runtime.bridge().online_devices()


def test_a_bridge_that_never_answers_times_out_and_is_told_to_cancel(
    bridge: Hostile, live: Live, monkeypatch
):  # noqa: ANN001
    import backend.app.bridge.hub as hub_module

    monkeypatch.setattr(hub_module, "CANCEL_GRACE_SECONDS", 0.3)
    # Alive but never answering. Without heartbeats the hub drops the bridge as silent after 3 x 0.2 s, the same
    # 0.6 s as timeout plus grace, and chance decides which of the two errors comes first (CH-5).
    with bridge.heartbeats():
        frame = bridge.ask("health_check", {}, timeout=0.3)
        cancel = json.loads(bridge.ws.recv(timeout=5))
        assert cancel == {"v": 1, "type": "cancel", "id": frame["id"]}
        outcome = bridge.outcome()
    assert outcome["error"]["code"] == "EXECUTION_TIMEOUT"
    assert outcome["error"]["retryable"] is True
    assert outcome["error"]["details"]["reason"] == "bridge_timeout"
    # The command timed out, not the connection.
    assert live.api.runtime.bridge().is_online(bridge.paired["device_id"])


def test_the_number_of_commands_in_flight_is_bounded(live: Live):
    http = live.http()
    bridge = Hostile(live, live.pair(http))
    hub = live.api.runtime.bridge()
    try:

        def call() -> None:
            try:
                hub.call(
                    bridge.paired["device_id"],
                    live.api.user_id,
                    "proj_a",
                    "health_check",
                    {},
                    3,
                )
            except CADError:
                pass  # the bridge goes away at the end of the test

        threads = [
            threading.Thread(target=call, daemon=True) for _ in range(hub.max_pending)
        ]
        for thread in threads:
            thread.start()
        eventually(
            lambda: (
                len(hub._connections[bridge.paired["device_id"]].pending)
                == hub.max_pending
            ),
            what="pending commands",
        )
        extra = hub.call(
            bridge.paired["device_id"],
            live.api.user_id,
            "proj_a",
            "health_check",
            {},
            3,
        )
        assert extra["error"]["code"] == "RATE_LIMITED"
    finally:
        bridge.close()


def test_every_command_carries_a_grant_for_exactly_that_scope(bridge: Hostile):
    frame = bridge.ask("export_document", EXPORT)
    grant = frame["grant"]
    assert (
        grant["project_id"] == "proj_a" and grant["user_id"] == bridge.live.api.user_id
    )
    assert (
        grant["documents"] == ["plate"]
        and grant["command"] == "export_document"
        and grant["session_id"] == bridge.welcome["session_id"]
    )
    assert (
        0 < grant["exp"] - bridge.welcome["server_time"] <= proto.GRANT_TTL_SECONDS + 5
    )
    assert "grant_key" not in json.dumps(frame)  # the key never travels with a command
    proto.verify_grant(
        bridge.welcome["grant_key"],
        proto.Grant(**grant),
        session_id=bridge.welcome["session_id"],
        command="export_document",
        body=frame["body"],
        seen_nonces={},
    )
