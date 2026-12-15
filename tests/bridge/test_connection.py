"""The WebSocket side (F19): authentication, limits, allowlist, revocation. Real server, real client, real sockets."""

from __future__ import annotations

import json
import time
from contextlib import ExitStack

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

from bridge_support import FAST, Api, Live, RunningBridge, auth_events, eventually
from common import bridge_protocol as proto


@pytest.fixture
def live(tmp_path):  # noqa: ANN001, ANN201
    api = Api(tmp_path, bridge_options=dict(FAST))
    with Live(api) as server:
        yield server


def hello(secret: str, **extra) -> str:  # noqa: ANN003
    frame = dict(
        v=1,
        type="hello",
        device_secret=secret,
        bridge_version="test",
        protocol_versions=[1],
        adapter_id="mock",
    )
    frame.update(extra)
    return json.dumps(frame)


def raw_connect(live: Live):  # noqa: ANN201
    return ws_connect(live.ws, max_size=2 * 1024 * 1024, open_timeout=5)


def read_until_closed(ws, limit: int = 20) -> tuple[list[dict], int | None]:  # noqa: ANN001
    frames: list[dict] = []
    try:
        for _ in range(limit):
            frames.append(json.loads(ws.recv(timeout=5)))
    except ConnectionClosed as exc:
        return frames, exc.rcvd.code if exc.rcvd else None
    return frames, None


def welcome(ws, secret: str) -> dict:  # noqa: ANN001
    ws.send(hello(secret))
    frame = json.loads(ws.recv(timeout=5))
    assert frame["type"] == "welcome", frame
    return frame


@pytest.fixture
def device(live: Live):  # noqa: ANN201
    http = live.http()
    return http, live.pair(http)


# ---- credentials -------------------------------------------------------------------------
def test_the_device_secret_is_reusable_for_every_reconnect(live: Live, device):  # noqa: ANN001
    _, paired = device
    sessions = []
    for _ in range(3):
        with raw_connect(live) as ws:
            sessions.append(welcome(ws, paired["device_secret"])["session_id"])
    assert len(set(sessions)) == 3  # a new session each time, same secret
    assert len(auth_events(live.api, "bridge_connected")) == 3


@pytest.mark.parametrize(
    "secret",
    ["cbs_" + "x" * 43, "not-a-secret-at-all-xx", "cbs_short-but-long-enough-1"],
)
def test_a_wrong_secret_is_refused_and_audited(live: Live, secret: str):
    with raw_connect(live) as ws:
        ws.send(hello(secret))
        frames, code = read_until_closed(ws)
    assert (
        frames[0]["type"] == "error"
        and frames[0]["code"] == "AUTHENTICATION_REQUIRED"
        and code == 1008
    )
    assert auth_events(live.api, "bridge_connect_failed")


def test_a_revoked_device_cannot_connect_and_a_live_one_is_disconnected(
    live: Live, device, tmp_path
):  # noqa: ANN001
    http, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        assert http.delete(f"/bridge/devices/{paired['device_id']}").status_code == 204
        frames, code = read_until_closed(ws)
    assert code == 4401 and frames and frames[0]["type"] == "revoked"
    with raw_connect(live) as ws:
        ws.send(hello(paired["device_secret"]))
        frames, code = read_until_closed(ws)
    assert frames[0]["code"] == "AUTHENTICATION_REQUIRED" and code == 1008


def test_revocation_by_another_process_is_noticed_within_one_heartbeat(
    live: Live, device
):  # noqa: ANN001
    """Revoke straight in the database (as a second server process would): the hub's periodic check closes the socket."""
    from backend.app.database.base import utc_now
    from backend.app.database.models import BridgeDevice

    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        with live.api.runtime.session_factory.begin() as session:
            session.get(BridgeDevice, paired["device_id"]).revoked_at = utc_now()
        started = time.monotonic()
        frames, code = read_until_closed(ws)
    assert (
        code == 4401 and time.monotonic() - started < 3 * FAST["heartbeat_seconds"] + 1
    )


def test_an_expired_device_secret_is_refused(live: Live, device):  # noqa: ANN001
    from backend.app.database.models import BridgeDevice

    _, paired = device
    with live.api.runtime.session_factory.begin() as session:
        session.get(
            BridgeDevice, paired["device_id"]
        ).expires_at = "2020-01-01T00:00:00+00:00"
    with raw_connect(live) as ws:
        ws.send(hello(paired["device_secret"]))
        frames, code = read_until_closed(ws)
    assert frames[0]["code"] == "AUTHENTICATION_REQUIRED" and code == 1008


# ---- unauthenticated sockets ---------------------------------------------------------------
def test_a_socket_that_never_says_hello_is_closed(live: Live):
    started = time.monotonic()
    with raw_connect(live) as ws:
        frames, code = read_until_closed(ws)
    assert code == 1008 and frames[0]["type"] == "error"
    assert (
        FAST["hello_timeout"] - 0.1
        <= time.monotonic() - started
        < FAST["hello_timeout"] + 3
    )
    assert any(
        e.data["reason"] == "hello_timeout"
        for e in auth_events(live.api, "bridge_message_rejected")
    )


def test_an_oversize_or_binary_first_frame_is_refused(live: Live):
    with raw_connect(live) as ws:
        ws.send(hello("x" * 20, bridge_version="v" * 5000))
        _, code = read_until_closed(ws)
    assert code == 1008
    with raw_connect(live) as ws:
        ws.send(b"\x00\x01binary")
        _, code = read_until_closed(ws)
    assert code == 1008
    reasons = {
        e.data["reason"] for e in auth_events(live.api, "bridge_message_rejected")
    }
    assert {"frame_too_large", "binary_frame"} <= reasons


def test_any_first_frame_but_hello_is_refused(live: Live):
    with raw_connect(live) as ws:
        ws.send(json.dumps({"v": 1, "type": "heartbeat"}))
        _, code = read_until_closed(ws)
    assert code == 1008
    assert any(
        e.data["reason"] == "hello_required"
        for e in auth_events(live.api, "bridge_message_rejected")
    )


def test_the_number_of_waiting_unauthenticated_sockets_is_capped_per_address(tmp_path):  # noqa: ANN001
    api = Api(
        tmp_path,
        bridge_options={
            **FAST,
            "hello_timeout": 3.0,
            "max_unauthenticated_per_client": 2,
        },
    )
    with Live(api) as server:
        with ExitStack() as stack:
            for _ in range(2):
                stack.enter_context(raw_connect(server))
            with raw_connect(server) as extra:
                frames, code = read_until_closed(extra)
            assert code == 1008 and frames[0]["code"] == "RATE_LIMITED"
            assert any(
                e.data["reason"] == "too_many_unauthenticated"
                for e in auth_events(api, "bridge_message_rejected")
            )
        eventually(
            lambda: server.api.runtime.bridge()._waiting == 0, what="slots released"
        )
        with raw_connect(server) as again:  # slots are freed when the sockets go away
            again.send(hello("cbs_" + "y" * 40))
            frames, _ = read_until_closed(again)
            assert frames[0]["code"] == "AUTHENTICATION_REQUIRED"


# ---- allowlist -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "frame,reason",
    [
        ("not json at all", "bad_json"),
        (json.dumps({"v": 1, "type": "run_shell", "cmd": "calc"}), "type_not_allowed"),
        (
            json.dumps({"v": 1, "type": "command", "id": "c", "command": "connect"}),
            "type_not_allowed",
        ),  # a server frame from the bridge
        (json.dumps({"v": 1, "type": "welcome"}), "type_not_allowed"),
        (
            json.dumps(
                {"v": 1, "type": "result", "id": "unknown", "envelope": {"ok": True}}
            ),
            "unknown_command_id",
        ),
        (json.dumps({"v": 1, "type": "result", "id": "x"}), "schema_invalid"),
        (
            json.dumps(
                {
                    "v": 1,
                    "type": "hello",
                    "device_secret": "x" * 20,
                    "bridge_version": "1",
                    "protocol_versions": [1],
                    "adapter_id": "m",
                }
            ),
            "already_authenticated",
        ),
        (
            json.dumps(
                {"v": 1, "type": "file_chunk", "id": "nope", "seq": 0, "data": ""}
            ),
            "unknown_command_id",
        ),
    ],
)
def test_a_message_outside_the_allowlist_is_rejected_and_audited(
    live: Live, device, frame: str, reason: str
):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        ws.send(frame)
        answer = json.loads(ws.recv(timeout=5))
        assert answer["type"] == "error" and answer["code"] == "INVALID_PARAMETERS"
        ws.send(
            json.dumps({"v": 1, "type": "heartbeat"})
        )  # the session is still usable after one rejection
    events = auth_events(live.api, "bridge_message_rejected")
    assert [e.data["reason"] for e in events] == [reason]
    assert all(
        "calc" not in json.dumps(e.data) for e in events
    )  # content never reaches the audit trail


def test_the_type_name_of_a_rejected_frame_is_audited_truncated(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        ws.send(json.dumps({"v": 1, "type": "x" * 500}))
        ws.recv(timeout=5)
    (event,) = auth_events(live.api, "bridge_message_rejected")
    assert event.data["message_type"] == "x" * 40 and event.user_id == live.api.user_id


def test_three_rejections_close_the_session(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        for _ in range(3):
            ws.send("garbage")
        frames, code = read_until_closed(ws)
    assert code == 1008 and len(auth_events(live.api, "bridge_message_rejected")) == 3
    eventually(
        lambda: not live.api.runtime.bridge().online_devices(), what="session end"
    )


def test_an_oversize_frame_after_login_is_rejected(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        ws.send(
            json.dumps(
                {"v": 1, "type": "heartbeat", "pad": "x" * (proto.MAX_FRAME_BYTES + 10)}
            )
        )
        _, code = read_until_closed(ws)
    assert code in (1008, 1009)


def test_a_silent_bridge_is_dropped_after_three_heartbeat_intervals(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        welcome(ws, paired["device_secret"])
        started = time.monotonic()
        _, code = read_until_closed(ws)
    assert (
        code == 1001
        and time.monotonic() - started >= 3 * FAST["heartbeat_seconds"] - 0.1
    )


def test_a_newer_connection_of_a_device_replaces_the_older_one(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as first:
        welcome(first, paired["device_secret"])
        with raw_connect(live) as second:
            welcome(second, paired["device_secret"])
            _, code = read_until_closed(first)
            assert code == 1000
            assert live.api.runtime.bridge().online_devices() == {paired["device_id"]}


def test_an_unsupported_protocol_version_is_refused(live: Live, device):  # noqa: ANN001
    _, paired = device
    with raw_connect(live) as ws:
        ws.send(hello(paired["device_secret"], protocol_versions=[99]))
        frames, code = read_until_closed(ws)
    assert frames[0]["code"] == "CAD_VERSION_UNSUPPORTED" and code == 1008


# ---- devices api with a live bridge --------------------------------------------------------
def test_the_device_list_shows_online_status_and_hello_facts(
    live: Live, device, tmp_path
):  # noqa: ANN001
    http, paired = device
    with RunningBridge(live, paired, tmp_path / "b") as bridge:
        bridge.wait_for("connected")
        eventually(
            lambda: (
                http.get("/bridge/devices").json()["items"][0]["status"] == "online"
            ),
            what="online",
        )
        item = http.get("/bridge/devices").json()["items"][0]
        assert (
            item["adapter_id"] == "mock"
            and item["cad_version"]
            and item["bridge_version"]
        )
        assert {i["id"]: i for i in http.get("/adapters").json()["items"]}["bridge"][
            "available"
        ] is True
        assert (
            http.get("/adapters/bridge/capabilities").json()["features"]["via_bridge"]
            is True
        )
    eventually(
        lambda: http.get("/bridge/devices").json()["items"][0]["status"] == "offline",
        what="offline",
    )
    eventually(
        lambda: http.get("/bridge/sessions").json()["items"][0]["ended_at"] is not None,
        what="session end",
    )  # written just after
    assert len(http.get("/bridge/sessions").json()["items"]) == 1
    other = live.http("bob@example.test")
    assert (
        other.get("/bridge/devices").json()["items"] == []
        and other.get("/bridge/sessions").json()["items"] == []
    )
