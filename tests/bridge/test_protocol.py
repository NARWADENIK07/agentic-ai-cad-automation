"""Frames and grants (common/bridge_protocol.py): pure unit tests."""

from __future__ import annotations

import json

import pytest

from common import bridge_protocol as proto

KEY = proto.new_grant_key()
BODY = {
    "operation": "create_box",
    "params": {},
    "source": {"name": "plate_s1"},
    "target_name": "plate_s2",
}


def grant(**overrides):  # noqa: ANN201
    fields = dict(
        session_id="s1",
        user_id="usr_a",
        project_id="proj_a",
        command="execute_operation",
        body=BODY,
    )
    fields.update(overrides)
    return proto.sign_grant(KEY, **fields)


def verify(g, **overrides):  # noqa: ANN001, ANN201
    args = dict(session_id="s1", command="execute_operation", body=BODY, seen_nonces={})
    args.update(overrides)
    proto.verify_grant(KEY, g, **args)


def test_a_fresh_grant_verifies_once_and_a_replay_fails():
    g, seen = grant(), {}
    verify(g, seen_nonces=seen)
    with pytest.raises(proto.GrantError) as err:
        verify(g, seen_nonces=seen)
    assert err.value.reason == "replayed"


def test_expired_and_future_grants_fail():
    assert (
        pytest.raises(
            proto.GrantError,
            verify,
            grant(now=1000),
            now=1000 + proto.GRANT_TTL_SECONDS + 100,
        ).value.reason
        == "expired"
    )
    assert (
        pytest.raises(
            proto.GrantError, verify, grant(now=100000), now=1000
        ).value.reason
        == "expired"
    )


def test_tampering_with_any_field_breaks_the_mac():
    g = grant()
    for field, value in (
        ("project_id", "proj_b"),
        ("user_id", "usr_b"),
        ("documents", ["other"]),
        ("exp", g.exp + 1),
        ("nonce", "f" * 32),
        ("command", "export_document"),
    ):
        forged = g.model_copy(update={field: value})
        with pytest.raises(proto.GrantError) as err:
            verify(forged)
        assert err.value.reason == "bad_mac", field


def test_a_grant_from_another_key_or_session_fails():
    other = proto.sign_grant(
        proto.new_grant_key(),
        session_id="s1",
        user_id="u",
        project_id="p",
        command="execute_operation",
        body=BODY,
    )
    assert pytest.raises(proto.GrantError, verify, other).value.reason == "bad_mac"
    assert (
        pytest.raises(proto.GrantError, verify, grant(), session_id="s2").value.reason
        == "wrong_session"
    )


def test_the_body_may_name_only_the_documents_of_the_grant():
    g = grant()
    assert (
        pytest.raises(
            proto.GrantError, verify, g, body={**BODY, "target_name": "elsewhere"}
        ).value.reason
        == "document_out_of_scope"
    )
    assert (
        pytest.raises(
            proto.GrantError, verify, g, body={**BODY, "source": None}
        ).value.reason
        == "document_out_of_scope"
    )
    assert (
        pytest.raises(
            proto.GrantError, verify, g, body={**BODY, "target_name": "../x"}
        ).value.reason
        == "bad_document"
    )
    assert (
        pytest.raises(
            proto.GrantError, verify, g, command="export_document"
        ).value.reason
        == "wrong_command"
    )


def test_a_bad_document_name_cannot_be_granted():
    with pytest.raises(ValueError):
        grant(body={**BODY, "target_name": "..\\evil"})


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("not json", "bad_json"),
        ("[]", "not_an_object"),
        ('{"v":1}', "missing_type"),
        (
            '{"v":1,"type":"command"}',
            "type_not_allowed",
        ),  # a server frame sent by the bridge
        ('{"v":1,"type":"run_shell"}', "type_not_allowed"),
        ('{"v":1,"type":"result","id":"x"}', "schema_invalid"),
        ('{"v":2,"type":"heartbeat"}', "schema_invalid"),
        ('{"v":1,"type":"heartbeat","extra":1}', "schema_invalid"),
    ],
)
def test_bridge_frames_outside_the_allowlist_or_schema_are_rejected(raw, reason):
    with pytest.raises(proto.FrameError) as err:
        proto.parse_bridge_frame(raw)
    assert err.value.reason == reason


def test_oversize_frames_are_rejected_by_limit():
    with pytest.raises(proto.FrameError) as err:
        proto.parse_bridge_frame(
            json.dumps({"v": 1, "type": "heartbeat", "pad": "x" * 5000}),
            proto.MAX_HELLO_BYTES,
        )
    assert err.value.reason == "frame_too_large"


def test_server_frames_are_checked_on_the_bridge_side_too():
    with pytest.raises(proto.FrameError):
        proto.parse_server_frame('{"v":1,"type":"hello","device_secret":"x"}')
    assert isinstance(
        proto.parse_server_frame('{"v":1,"type":"cancel","id":"c1"}'), proto.Cancel
    )


def test_the_protocol_module_imports_no_framework_or_cad_library():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).parents[2]
    code = (
        f"import sys; sys.path.insert(0, {root.as_posix()!r}); import common.bridge_protocol; "
        "bad = [m for m in ('fastapi','starlette','sqlalchemy','FreeCAD','websockets','cad_adapters','cad_engine') if m in sys.modules]; print(bad)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"
