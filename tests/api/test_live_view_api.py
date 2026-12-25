"""F57 through the API with bearer tokens (F58 refuses local mode): the setting, `GET /adapters`, a whole request.

The window is the add-on's real server and session on a loopback socket with a drawer that only counts
(``live_addon_fake``); headless FreeCAD is played by ``FakeLauncher``. The real window is in ``tests/gui``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from api_support import FLAGSHIP, V1, Api, flagship_script

sys.path.append(str(Path(__file__).resolve().parents[1] / "adapters"))

from live_addon_fake import FakeLauncher, start_fake_addon  # noqa: E402

from cad_adapters.freecad_live import FreeCADLiveAdapter  # noqa: E402
from cad_adapters.freecad_live.client import HOME_ENV, runtime_sha256  # noqa: E402
from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402

COMPLETE = {"hole_edge_offset": "10 mm", "hole_reference": "corner"}


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    """A token-auth server whose registry holds the live adapter, built as the server builds it (no window given)."""
    monkeypatch.delenv(HOME_ENV, raising=False)
    cmd = tmp_path / "freecadcmd"
    cmd.touch()
    executor = PrimitiveExecutor(
        tmp_path / "ws" / "cad", freecad_cmd=cmd, launcher=FakeLauncher()
    )
    (tmp_path / "api").mkdir()
    instance = Api(tmp_path / "api")
    instance.runtime.adapters.register_instance(FreeCADLiveAdapter(executor=executor))
    assert instance.runtime.auth_mode == "required"
    yield instance
    instance.runtime.close()


@pytest.fixture
def window(tmp_path: Path):  # noqa: ANN201
    """A running window in ``home``; the server is not told about it."""
    home = tmp_path / "home"
    home.mkdir()
    process = start_fake_addon(home, runtime_sha256())
    yield home
    process.kill()
    process.wait()


def row(api: Api) -> dict:
    items = api.client.get(f"{V1}/adapters").json()["items"]
    return next(i for i in items if i["id"] == "freecad_live")


def ask(api: Api, project: str) -> dict:
    api.provider.queue(*flagship_script())
    response = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={"text": FLAGSHIP, "adapter_id": "freecad_live"},
    )
    assert response.status_code == 202, response.text
    return api.settle(project, response.json()["id"])


def test_without_the_setting_a_running_window_is_not_used(live, window, monkeypatch):
    monkeypatch.setenv("HOME", str(window.parent))  # not even the add-on's own default
    window.rename(window.parent / "CADStudioLive")
    monkeypatch.setenv("SNAP_REAL_HOME", str(window.parent))
    found = row(live)
    assert found["enabled"] is False and found["available"] is False
    assert HOME_ENV in found["reason"]
    project = live.project()
    refused = ask(live, project)
    assert refused["job_status"] == "failed"
    job = f"{V1}/projects/{project}/jobs/{refused['job_id']}"
    error = live.client.get(job).json()["error"]
    assert error["code"] == "SESSION_UNAVAILABLE" and HOME_ENV in error["message"]
    capabilities = live.client.get(f"{V1}/adapters/freecad_live/capabilities")
    assert capabilities.status_code == 503
    window.parent.joinpath("CADStudioLive").rename(window)


@pytest.mark.parametrize("value", ["", "  ", "CADStudioLive"])
def test_an_empty_or_relative_setting_is_refused(live, monkeypatch, value):
    monkeypatch.setenv(HOME_ENV, value)
    found = row(live)
    assert found["available"] is False and HOME_ENV in found["reason"]


def test_with_the_setting_and_no_window_the_reason_says_what_to_do(
    live, tmp_path, monkeypatch
):
    monkeypatch.setenv(HOME_ENV, str(tmp_path / "nobody"))
    assert row(live) == {
        "id": "freecad_live",
        "default": False,
        "known": True,
        "enabled": True,
        "available": False,
        "reason": "Start FreeCAD with the CAD Studio Live add-on.",
    }


def test_a_request_with_a_token_is_drawn_and_saved(live, window, monkeypatch):
    monkeypatch.setenv(HOME_ENV, str(window))
    found = row(live)
    assert found["enabled"] and found["available"] and "reason" not in found
    assert live.anonymous().get(f"{V1}/adapters").status_code == 401

    project = live.project()
    view = ask(live, project)
    rid = view["id"]
    view = live.post_settled(project, rid, "clarifications", {"answers": COMPLETE})
    assert view["awaiting"] == "approval", view["error"]
    assert not list((window / "documents").glob("*.FCStd"))  # nothing before approval

    body = {"plan_hash": view["approval"]["plan_hash"]}
    approve = f"{V1}/projects/{project}/requests/{rid}/approve"
    assert live.anonymous().post(approve, json=body).status_code == 401
    stranger = live.sign_in("mallory@example.test")
    assert stranger.post(approve, json=body).status_code in (403, 404)
    assert not list((window / "documents").glob("*.FCStd"))

    done = live.post_settled(project, rid, "approve", body)
    assert len(list((window / "documents").glob("*.FCStd"))) >= 1  # it was drawn there
    executed = [s["operation"] for s in done["report"]["executed"]]
    assert executed == ["create_sketch", "add_pad", "add_hole"]
