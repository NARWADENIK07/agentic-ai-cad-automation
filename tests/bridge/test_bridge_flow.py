"""The whole request flow through a bridge, and the commands a bridge may be asked to run (F19)."""

from __future__ import annotations

import hashlib
import json
import logging
import threading

import pytest

from backend.app.bridge.service import BridgeService  # noqa: F401  (documented dependency)
from bridge_support import (
    ANSWERS,
    FAST,
    FLAGSHIP,
    V1,
    Api,
    Live,
    RunningBridge,
    auth_events,
    eventually,
    flagship_script,
)
from common.errors import CADError


@pytest.fixture
def live(tmp_path):  # noqa: ANN001, ANN201
    api = Api(tmp_path, bridge_options=dict(FAST))
    with Live(api) as server:
        yield server


def submit(live: Live, project: str, adapter_id: str = "bridge"):  # noqa: ANN201
    live.api.provider.queue(*flagship_script())
    response = live.api.client.post(
        f"{V1}/projects/{project}/requests",
        json={"text": FLAGSHIP, "adapter_id": adapter_id},
    )
    assert response.status_code == 202, response.text
    return live.api.settle(project, response.json()["id"])


def approve_flow(live: Live, project: str, adapter_id: str = "bridge") -> dict:
    view = submit(live, project, adapter_id)
    assert view["awaiting"] == "clarification", view
    view = live.api.post_settled(
        project, view["id"], "clarifications", {"answers": ANSWERS}
    )
    assert view["awaiting"] == "approval", view
    return live.api.post_settled(project, view["id"], "approve")


def test_a_request_runs_on_the_bridge_and_the_revision_file_comes_from_it(
    live: Live, tmp_path
):  # noqa: ANN001
    http = live.http()  # alice, the same user as live.api.client
    paired = live.pair(http)
    project = live.api.project()
    with RunningBridge(live, paired, tmp_path / "bridge") as bridge:
        bridge.wait_for("connected")
        done = approve_flow(live, project)
        assert done["status"] == "completed" and done["job_status"] == "completed", done
        assert done["report"]["outcome"].startswith("Completed")
        artifacts = live.api.client.get(
            f"{V1}/projects/{project}/requests/{done['id']}/artifacts"
        ).json()["items"]
        kinds = {a["kind"]: a for a in artifacts}
        assert {"native_revision", "step", "preview_mesh"} <= set(kinds)
        # the bytes the server stored are the bytes the bridge exported (checked by hash, end to end)
        bridge_side = next((tmp_path / "bridge" / "files" / project).glob("*.FCStd"))
        assert (
            kinds["native_revision"]["sha256"]
            == hashlib.sha256(bridge_side.read_bytes()).hexdigest()
        )
        download = live.api.client.get(
            f"{V1}/projects/{project}/requests/{done['id']}/artifacts/{kinds['native_revision']['id']}/download"
        )
        assert (
            download.status_code == 200
            and hashlib.sha256(download.content).hexdigest()
            == kinds["native_revision"]["sha256"]
        )
        # the work happened on the bridge's adapter, not on the server's
        assert any(
            r.operation.startswith("create_") or r.operation == "add_hole"
            for r in bridge.adapters[project].recorded
        )
        assert live.api.adapter.recorded == []
        assert "bridge_cache" not in json.dumps(done) and str(
            tmp_path
        ) not in json.dumps(done)  # no server paths in views
    documents = live.api.client.get(f"{V1}/projects/{project}/documents").json()[
        "items"
    ]
    assert documents and documents[0]["adapter_id"] in ("mock", "bridge")
    assert (live.api.runtime.workspace / "bridge_cache").is_dir()


def test_without_a_bridge_online_the_request_fails_retryably(live: Live):
    project = live.api.project()
    view = submit(live, project)
    assert view["job_status"] == "failed", view
    job = live.api.client.get(f"{V1}/projects/{project}/jobs/{view['job_id']}").json()
    assert (
        job["error"]["code"] == "SESSION_UNAVAILABLE"
        and job["error"]["retryable"] is True
    )
    assert "offline" in job["error"]["message"]


def test_cancelling_the_job_sends_cancel_to_the_bridge(live: Live, tmp_path):  # noqa: ANN001
    http = live.http()
    paired = live.pair(http)
    project = live.api.project()
    started, release, saw_cancel = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )

    from web_backend import GeometryStubAdapter

    class Slow(GeometryStubAdapter):
        def execute_operation(self, operation):  # noqa: ANN001, ANN201
            from common.cancellation import current_token

            started.set()
            token = current_token()
            while (
                token is not None and not token.stop_reason() and not release.wait(0.02)
            ):
                pass
            from common.errors import ErrorCode
            from common.results import ResultEnvelope

            if token is not None and token.stop_reason():
                saw_cancel.set()
            return ResultEnvelope.fail(
                ErrorCode.EXECUTION_FAILED, "stopped", details={"reason": "cancelled"}
            )

    with RunningBridge(
        live,
        paired,
        tmp_path / "bridge",
        adapter=lambda project_id: Slow(tmp_path / "files" / project_id),
    ) as bridge:
        bridge.wait_for("connected")
        view = submit(live, project)
        view = live.api.post_settled(
            project, view["id"], "clarifications", {"answers": ANSWERS}
        )
        approved = live.api.client.post(
            f"{V1}/projects/{project}/requests/{view['id']}/approve", json={}
        )
        assert approved.status_code == 202
        assert started.wait(10), "the command never reached the bridge"
        job_id = approved.json()["job_id"]
        assert live.api.client.post(
            f"{V1}/projects/{project}/jobs/{job_id}/cancel"
        ).status_code in (200, 202)
        eventually(
            lambda: (
                live.api.client.get(f"{V1}/projects/{project}/jobs/{job_id}").json()[
                    "status"
                ]
                == "cancelled"
            ),
            20,
            "cancelled job",
        )
        release.set()
        assert saw_cancel.wait(5), "the bridge never received the cancel"
        assert (
            live.api.client.get(f"{V1}/projects/{project}/documents").json()["items"]
            == []
        )  # no revision was saved


def test_another_users_device_is_denied(live: Live, tmp_path):  # noqa: ANN001
    alice = live.http()
    paired = live.pair(alice)
    bob_client = live.api.sign_in("bob@example.test")
    bob_id = bob_client.get(f"{V1}/auth/me").json()["id"]
    with RunningBridge(live, paired, tmp_path / "bridge") as bridge:
        bridge.wait_for("connected")
        hub = live.api.runtime.bridge()
        # naming alice's device: it does not exist for bob
        with pytest.raises(CADError) as err:
            live.api.runtime.bridge_adapter(
                bob_id, "proj_b", f"bridge:{paired['device_id']}"
            )
        assert err.value.code.value == "NOT_FOUND"
        # bob has no bridge online, so plain `bridge` never finds alice's
        assert (
            live.api.runtime.bridge_adapter(bob_id, "proj_b", "bridge").device_id
            is None
        )
        # even a direct call with the right device id is refused and audited
        with pytest.raises(CADError) as err:
            hub.call(paired["device_id"], bob_id, "proj_b", "health_check", {}, 5)
        assert err.value.code.value == "PERMISSION_DENIED"
        assert auth_events(live.api, "bridge_grant_denied")
        # a request in bob's own project naming alice's device fails; nothing reaches her bridge
        bob_project = bob_client.post(f"{V1}/projects", json={"name": "Bob"}).json()[
            "id"
        ]
        live.api.provider.queue(*flagship_script())
        response = bob_client.post(
            f"{V1}/projects/{bob_project}/requests",
            json={"text": FLAGSHIP, "adapter_id": f"bridge:{paired['device_id']}"},
        )
        assert response.status_code == 202
        eventually(
            lambda: (
                bob_client.get(
                    f"{V1}/projects/{bob_project}/jobs/{response.json()['job_id']}"
                ).json()["status"]
                == "failed"
            ),
            15,
            "failed job",
        )
        job = bob_client.get(
            f"{V1}/projects/{bob_project}/jobs/{response.json()['job_id']}"
        ).json()
        assert job["error"]["code"] == "NOT_FOUND"
        assert bridge.adapters == {} or all(
            not a.recorded for a in bridge.adapters.values()
        )
    assert bob_client.get(f"{V1}/bridge/devices").json()["items"] == []


def test_the_bridge_keeps_each_project_in_its_own_folder_and_refuses_ungranted_documents(
    tmp_path,
):  # noqa: ANN001
    """Executor level: a grant for project A cannot read project B's documents, nor other documents of A."""
    from cad_bridge.executor import BridgeExecutor
    from cad_adapters.mock import MockAdapter
    from common import bridge_protocol as proto
    from common.cancellation import CancelToken

    key = proto.new_grant_key()
    executor = BridgeExecutor(tmp_path / "ws", lambda project: MockAdapter())
    executor.bind("s1", key)

    def run(project: str, command: str, body: dict, sign_body: dict | None = None):  # noqa: ANN202
        grant = proto.sign_grant(
            key,
            session_id="s1",
            user_id="usr_a",
            project_id=project,
            command=command,
            body=sign_body or body,
        )
        frame = proto.Command(id="c1", grant=grant, command=command, body=body)
        return executor.execute(frame, CancelToken()).envelope

    box = {
        "operation": "create_box",
        "params": {
            "length": {"value": 10, "unit": "mm"},
            "width": {"value": 10, "unit": "mm"},
            "height": {"value": 10, "unit": "mm"},
        },
        "target_name": "part",
    }
    assert run("proj_a", "execute_operation", box)["ok"] is True
    assert run("proj_a", "inspect_document", {"name": "part"})["ok"] is True
    assert (tmp_path / "ws" / "proj_a").is_dir() and not (
        tmp_path / "ws" / "proj_b"
    ).exists()
    # a body that names a document the grant does not cover
    other = run(
        "proj_a", "inspect_document", {"name": "secret_doc"}, sign_body={"name": "part"}
    )
    assert (
        other["ok"] is False
        and other["error"]["code"] == "PERMISSION_DENIED"
        and other["error"]["details"]["reason"] == "document_out_of_scope"
    )
    # a replayed frame
    grant = proto.sign_grant(
        key,
        session_id="s1",
        user_id="usr_a",
        project_id="proj_a",
        command="health_check",
        body={},
    )
    frame = proto.Command(id="c2", grant=grant, command="health_check", body={})
    assert executor.execute(frame, CancelToken()).envelope["ok"] is True
    replay = executor.execute(frame, CancelToken()).envelope
    assert replay["error"]["details"]["reason"] == "replayed"
    # a grant for project A presented with project B's id is a forged MAC
    forged = grant.model_copy(update={"project_id": "proj_b", "nonce": "e" * 32})
    result = executor.execute(
        proto.Command(id="c3", grant=forged, command="health_check", body={}),
        CancelToken(),
    ).envelope
    assert result["error"]["details"]["reason"] == "bad_mac"
    # a command nobody is allowed to send
    bad = proto.Command.model_construct(
        v=1,
        type="command",
        id="c4",
        grant=grant,
        command="run_macro",
        body={"code": "import os"},
    )
    assert (
        executor.execute(bad, CancelToken()).envelope["error"]["code"]
        == "PERMISSION_DENIED"
    )
    # project B, never used, has no `part`
    assert run("proj_b", "inspect_document", {"name": "part"})["ok"] is False


def test_logs_and_audit_never_hold_a_secret_a_code_or_a_grant(
    live: Live, tmp_path, caplog
):  # noqa: ANN001
    caplog.set_level(logging.DEBUG)
    http = live.http()
    code = http.post("/bridge/pairings").json()["code"]
    paired = (
        live.anonymous().post("/bridge/pair", json={"code": code, "name": "PC"}).json()
    )
    project = live.api.project()
    with RunningBridge(live, paired, tmp_path / "bridge") as bridge:
        bridge.wait_for("connected")
        approve_flow(live, project)
        grant_key = live.api.runtime.bridge()._connections[paired["device_id"]].key
    with RunningBridge(
        live, {**paired, "device_secret": "cbs_wrong" + "x" * 30}, tmp_path / "bad"
    ) as bad:
        eventually(lambda: bad.error is not None, what="refusal")
    secrets_ = [
        paired["device_secret"],
        code,
        code.replace("-", ""),
        grant_key,
        "cbs_wrong",
    ]
    haystack = caplog.text
    for kind in (
        "bridge_pairing_created",
        "bridge_paired",
        "bridge_connected",
        "bridge_disconnected",
        "bridge_pair_failed",
        "bridge_connect_failed",
    ):
        for event in auth_events(live.api, kind):
            haystack += json.dumps(event.data) + str(event.client)
    for secret in secrets_:
        assert secret not in haystack, secret[:6]


def test_redaction_knows_the_new_secret_keys():
    from common.logging import redact

    assert redact(
        {
            "grant": "x",
            "grant_key": "y",
            "pairing_code": "z",
            "device_secret": "s",
            "ok": 1,
        }
    ) == {
        "grant": "[REDACTED]",
        "grant_key": "[REDACTED]",
        "pairing_code": "[REDACTED]",
        "device_secret": "[REDACTED]",
        "ok": 1,
    }
