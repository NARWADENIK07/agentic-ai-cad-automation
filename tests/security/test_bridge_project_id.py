"""F30-05: the bridge builds a folder from the project id in a signed grant. The signature proves the server sent it, and
``SCOPE_ID_RE`` already refuses path characters, but a name such as ``con`` (a Windows device name) or a 64-character
string without the ``proj_`` prefix still became a folder. The executor now requires the C4 prefix and refuses reserved names.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cad_adapters.mock import MockAdapter
from cad_bridge.executor import BridgeExecutor
from common import bridge_protocol as proto
from common.cancellation import CancelToken

HOSTILE = [
    "..",
    "../x",
    "a/b",
    "a\\b",
    "",
    ".",
    "/abs",
    "x" * 64,
    "PROJ_" + "0" * 32,
    "user_" + "0" * 8,
    "proj_" + "0" * 32 + "/..",
    "con",
    "x\x00y",
]
GOOD = "proj_" + "a" * 32


def run(tmp_path: Path, project: str):  # noqa: ANN202
    key = proto.new_grant_key()
    executor = BridgeExecutor(tmp_path / "ws", lambda p: MockAdapter())
    executor.bind("s1", key)
    grant = proto.sign_grant(
        key,
        session_id="s1",
        user_id="usr_a",
        project_id=project,
        command="connect",
        body={},
    )
    return executor.execute(
        proto.Command(id="c1", grant=grant, command="connect", body={}), CancelToken()
    ).envelope


def folders(tmp_path: Path) -> set[str]:
    return {str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*")}


@pytest.mark.parametrize("project", HOSTILE)
def test_a_hostile_project_id_in_a_valid_grant_is_refused_and_creates_no_folder(
    tmp_path: Path, project: str
):
    before = folders(tmp_path)
    envelope = run(tmp_path, project)
    assert envelope["ok"] is False, envelope
    assert envelope["error"]["code"] in ("INVALID_PARAMETERS", "PERMISSION_DENIED"), (
        envelope["error"]
    )
    created = folders(tmp_path) - before
    assert created <= {"ws"}, f"folders were created: {sorted(created)}"


def test_a_well_formed_project_id_still_connects(tmp_path: Path):
    envelope = run(tmp_path, GOOD)
    assert envelope["ok"] is True, envelope
    assert (tmp_path / "ws" / GOOD).is_dir()
