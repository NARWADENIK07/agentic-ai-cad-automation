"""F27: running a saved workflow as a background job. Same approval and stages as an agent run (MockAdapter)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from api_support import V1, Api
from workflows_support import NEW, definition

from common.errors import ErrorCode


def wf_url(project: str) -> str:
    return f"{V1}/projects/{project}/workflows"


def make(api: Api, project: str) -> str:
    return api.client.post(wf_url(project), json={"definition": definition()}).json()[
        "id"
    ]


def start(api: Api, project: str, wid: str, client=None, **body):  # noqa: ANN001, ANN201
    body.setdefault("values", NEW)
    body.setdefault("document_name", "plate150")
    return (client or api.client).post(f"{wf_url(project)}/{wid}/runs", json=body)


def wait(
    api: Api,
    project: str,
    job_id: str,
    want: set[str] | None = None,
    client=None,
    timeout: float = 15.0,
) -> dict:  # noqa: ANN001
    """Poll the run until it leaves queued/started (or reaches one of ``want``)."""
    deadline = time.monotonic() + timeout
    while True:
        view = (
            (client or api.client)
            .get(f"{V1}/projects/{project}/workflow-runs/{job_id}")
            .json()
        )
        if (
            (view["status"] in want)
            if want
            else view["status"] not in ("queued", "started")
        ):
            return view
        assert time.monotonic() < deadline, f"run did not settle: {view}"
        time.sleep(0.02)


def to_approval(api: Api, project: str) -> tuple[str, dict]:
    accepted = start(api, project, make(api, project))
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["job_id"]
    view = wait(api, project, job_id)
    assert view["status"] == "approval_required", view
    return job_id, view


def test_a_run_waits_for_approval_then_builds_the_changed_plate(api: Api) -> None:
    project = api.project()
    job_id, view = to_approval(api, project)
    assert view["kind"] == "workflow_run" and view["document"] == "plate150"
    assert api.adapter.recorded == []  # nothing executes before approval
    plan = view["approval"]["plan"]
    assert view["approval"]["policy"]["approval_required"] is True
    assert plan["steps"][0]["params"]["geometry"][0]["width"]["value"] == 150.0

    approved = api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    assert approved.status_code == 202
    done = wait(api, project, job_id)
    assert done["status"] == "completed", done
    assert [r.operation for r in api.adapter.recorded] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]
    sketch, pad, holes = (r.params for r in api.adapter.recorded)
    assert (
        sketch["geometry"][0]["width"]["value"] == 150.0
        and pad["length"]["value"] == 12.0
    )
    assert [(p["x"]["value"], p["y"]["value"]) for p in holes["positions"]] == [
        (12, 12),
        (138, 12),
        (12, 78),
        (138, 78),
    ]
    assert (
        done["result"]["document"] == "plate150"
        and done["result"]["report"]["executed"][2]["operation"] == "add_hole"
    )
    types = [
        e["type"]
        for e in api.client.get(f"{V1}/projects/{project}/jobs/{job_id}/events").json()[
            "items"
        ]
    ]
    assert (
        types[0] == "queued"
        and "approval_required" in types
        and "validation_started" in types
        and types[-1] == "completed"
    )
    assert str(api.runtime.workspace) not in str(done)


def test_the_run_is_audited_like_an_agent_run(api: Api) -> None:
    project = api.project()
    job_id, view = to_approval(api, project)
    api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    wait(api, project, job_id)
    kinds = [
        e["kind"]
        for e in api.client.get(f"{V1}/projects/{project}/audit?limit=200").json()[
            "items"
        ]
    ]
    for expected in (
        "workflow_created",
        "workflow_run",
        "plan_created",
        "policy_decided",
        "approval_decided",
        "operation_attempt",
        "validation",
        "workflow_run_approve",
    ):
        assert expected in kinds, (expected, kinds)


def test_a_wrong_plan_hash_runs_nothing_and_the_run_keeps_waiting(api: Api) -> None:
    project = api.project()
    job_id, view = to_approval(api, project)
    r = api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": "0" * 64},
    )
    assert (
        r.status_code == 409
        and r.json()["error"]["code"] == ErrorCode.APPROVAL_REQUIRED.value
    )
    assert (
        api.client.post(
            f"{V1}/projects/{project}/workflow-runs/{job_id}/approve", json={}
        ).status_code
        == 409
    )
    assert (
        api.adapter.recorded == []
        and wait(api, project, job_id)["status"] == "approval_required"
    )


def test_reject_ends_the_run_without_executing(api: Api) -> None:
    project = api.project()
    job_id, _ = to_approval(api, project)
    assert (
        api.client.post(
            f"{V1}/projects/{project}/workflow-runs/{job_id}/reject", json={}
        ).status_code
        == 202
    )
    done = wait(api, project, job_id)
    assert (
        done["status"] == "completed"
        and done["result"] == {"request_status": "rejected"}
        and api.adapter.recorded == []
    )
    assert (
        api.client.post(
            f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
            json={"plan_hash": "x" * 8},
        ).status_code
        == 409
    )


def test_cancel_while_waiting_for_approval(api: Api) -> None:
    project = api.project()
    job_id, _ = to_approval(api, project)
    assert (
        api.client.post(f"{V1}/projects/{project}/jobs/{job_id}/cancel").status_code
        == 200
    )
    assert (
        wait(api, project, job_id, {"cancelled"})["status"] == "cancelled"
        and api.adapter.recorded == []
    )


def test_a_failed_step_is_a_failed_run_with_no_retry_and_no_revision(api: Api) -> None:
    project = api.project()
    api.adapter.inject_failure(
        "add_hole", ErrorCode.EXECUTION_FAILED, "Injected failure."
    )
    job_id, view = to_approval(api, project)
    api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    done = wait(api, project, job_id)
    assert done["status"] == "failed" and done["error"]["code"] == "EXECUTION_FAILED"
    assert [r.operation for r in api.adapter.recorded] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]  # one attempt each
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []


def test_an_adapter_that_lacks_an_operation_fails_before_anything_runs(
    tmp_path: Path,
) -> None:
    from cad_adapters.mock import MockAdapter
    from cad_adapters.mock.adapter import ALL_OPERATIONS

    adapter = MockAdapter(
        operations={
            **{name: "native" for name in ALL_OPERATIONS},
            "add_hole": "unsupported",
        }
    )
    api = Api(tmp_path, adapter=adapter)
    try:
        project = api.project()
        wid = make(api, project)
        dry = api.client.post(
            f"{wf_url(project)}/{wid}/dry-run", json={"values": NEW}
        ).json()
        assert (
            dry["can_run"] is False
            and dry["problem"]["code"] == "CAPABILITY_UNSUPPORTED"
        )
        job_id = start(api, project, wid).json()["job_id"]
        view = wait(api, project, job_id)
        assert (
            view["status"] == "failed"
            and view["error"]["code"] == "CAPABILITY_UNSUPPORTED"
            and adapter.recorded == []
        )
    finally:
        api.runtime.close()


def test_missing_or_bad_values_create_no_job(api: Api) -> None:
    project = api.project()
    wid = make(api, project)
    r = start(api, project, wid, values={"plate_length": 100})
    assert (
        r.status_code == 422
        and r.json()["error"]["code"] == "MISSING_REQUIRED_PARAMETER"
    )
    assert (
        start(api, project, wid, values={**NEW, "plate_length": 1}).status_code == 422
    )
    assert api.client.get(f"{V1}/projects/{project}/jobs").json()["items"] == []


def test_roles_decide_who_runs_and_who_approves(api: Api) -> None:
    project = api.project()
    wid = make(api, project)
    viewer = api.add_member(project, "v@example.test", "viewer")
    reviewer = api.add_member(project, "r@example.test", "reviewer")
    engineer = api.add_member(project, "e@example.test", "engineer")
    outsider = api.sign_in("o@example.test")
    assert start(api, project, wid, client=viewer).status_code == 403
    assert (
        start(api, project, wid, client=reviewer).status_code == 403
    )  # a reviewer reads and decides, never starts
    job_id = start(api, project, wid, client=engineer).json()["job_id"]
    view = wait(api, project, job_id, client=viewer)
    assert view["status"] == "approval_required"
    assert (
        outsider.get(f"{V1}/projects/{project}/workflow-runs/{job_id}").status_code
        == 404
    )
    assert (
        viewer.post(
            f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
            json={"plan_hash": view["approval"]["plan_hash"]},
        ).status_code
        == 403
    )
    ok = reviewer.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    assert ok.status_code == 202 and wait(api, project, job_id)["status"] == "completed"


def test_an_agent_job_is_not_a_workflow_run(api: Api) -> None:
    project = api.project()
    job_id = api.submit(project).json()["job_id"]
    assert (
        api.client.get(f"{V1}/projects/{project}/workflow-runs/{job_id}").status_code
        == 404
    )


def test_idempotency_key_returns_the_same_run(api: Api) -> None:
    project = api.project()
    wid = make(api, project)
    first = api.client.post(
        f"{wf_url(project)}/{wid}/runs",
        json={"values": NEW, "document_name": "p1"},
        headers={"Idempotency-Key": "run-1"},
    )
    again = api.client.post(
        f"{wf_url(project)}/{wid}/runs",
        json={"values": NEW, "document_name": "p1"},
        headers={"Idempotency-Key": "run-1"},
    )
    assert (
        first.status_code == 202
        and again.status_code == 200
        and again.json() == first.json()
    )
    assert len(api.client.get(f"{V1}/projects/{project}/jobs").json()["items"]) == 1


# ---- deferred start ----------------------------------------------------------------------
def soon(seconds: float) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()


def test_a_deferred_run_waits_until_it_is_due(tmp_path: Path) -> None:
    api = Api(tmp_path, schedule_tick_seconds=0.05)
    try:
        project = api.project()
        wid = make(api, project)
        accepted = start(api, project, wid, run_at=soon(0.6))
        assert accepted.status_code == 202 and accepted.json()["not_before"]
        job_id = accepted.json()["job_id"]
        assert api.runtime.queue.scheduled() == [job_id]
        assert (
            api.client.get(f"{V1}/projects/{project}/workflow-runs/{job_id}").json()[
                "status"
            ]
            == "queued"
        )
        assert (
            wait(api, project, job_id)["status"] == "approval_required"
        )  # started when due, then asks for approval
        assert api.runtime.queue.scheduled() == [] and api.adapter.recorded == []
    finally:
        api.runtime.close()


def test_a_deferred_run_survives_a_restart(tmp_path: Path) -> None:
    api = Api(tmp_path, schedule_tick_seconds=0.05)
    try:
        project = api.project()
        job_id = start(api, project, make(api, project), run_at=soon(0.8)).json()[
            "job_id"
        ]
        api.runtime.queue._waiting.clear()  # what a restart loses
        assert api.runtime.queue.scheduled() == []
        assert api.runtime.queue.recover() == 1 and api.runtime.queue.scheduled() == [
            job_id
        ]
        assert wait(api, project, job_id)["status"] == "approval_required"
    finally:
        api.runtime.close()


def test_a_deferred_run_can_be_cancelled_before_it_starts(tmp_path: Path) -> None:
    api = Api(tmp_path, schedule_tick_seconds=0.05)
    try:
        project = api.project()
        job_id = start(api, project, make(api, project), run_at=soon(0.5)).json()[
            "job_id"
        ]
        assert (
            api.client.post(f"{V1}/projects/{project}/jobs/{job_id}/cancel").status_code
            == 200
        )
        time.sleep(0.9)
        assert (
            api.client.get(f"{V1}/projects/{project}/workflow-runs/{job_id}").json()[
                "status"
            ]
            == "cancelled"
        )
        assert api.adapter.recorded == []
    finally:
        api.runtime.close()


def test_run_at_is_checked(api: Api) -> None:
    project = api.project()
    wid = make(api, project)
    for bad in ("tomorrow", "2026-12-20T10:00:00", soon(31 * 24 * 3600)):
        r = start(api, project, wid, run_at=bad)
        assert (
            r.status_code == 422 and r.json()["error"]["code"] == "INVALID_PARAMETERS"
        ), bad
    assert start(api, project, wid, run_at=soon(10 * 24 * 3600)).status_code == 202
