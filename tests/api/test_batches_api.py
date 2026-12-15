"""F27 batches over HTTP with the MockAdapter: confirmation, per-item results, a failing item, cancel, recovery."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from api_support import V1, Api
from workflows_support import NEW, definition

from backend.app.database.models import BatchItem, BatchRun
from cad_adapters.base import OperationRequest
from cad_adapters.mock import MockAdapter
from common.errors import ErrorCode
from common.results import ResultEnvelope


def wf_url(project: str) -> str:
    return f"{V1}/projects/{project}/workflows"


def b_url(project: str) -> str:
    return f"{V1}/projects/{project}/batches"


def sizes(n: int) -> list[dict[str, Any]]:
    return [{"values": {**NEW, "plate_length": 100.0 + 10 * i}} for i in range(n)]


def make_workflow(api: Api, project: str) -> str:
    return api.client.post(wf_url(project), json={"definition": definition()}).json()[
        "id"
    ]


def create(
    api: Api, project: str, items: list | None = None, client=None, **extra: Any
):  # noqa: ANN001, ANN201
    wid = extra.pop("workflow_id", None) or make_workflow(api, project)
    return (client or api.client).post(
        b_url(project),
        json={
            "workflow_id": wid,
            "items": items if items is not None else sizes(5),
            "document_prefix": "p",
            **extra,
        },
    )


def confirm(api: Api, project: str, batch: dict, client=None, **over: Any):  # noqa: ANN001, ANN201
    body = {
        "batch_hash": batch["batch_hash"],
        "confirm_item_count": batch["item_count"],
        **over,
    }
    return (client or api.client).post(
        f"{b_url(project)}/{batch['id']}/confirm", json=body
    )


def wait(
    api: Api,
    project: str,
    batch_id: str,
    until: tuple[str, ...] = (
        "completed",
        "completed_with_errors",
        "failed",
        "cancelled",
    ),
    timeout: float = 20.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        view = api.client.get(f"{b_url(project)}/{batch_id}").json()
        if view["status"] in until:
            return view
        assert time.monotonic() < deadline, (
            f"batch did not finish: {view['status']} {view['counts']}"
        )
        time.sleep(0.02)


class FailsOneItem(MockAdapter):
    """The ``add_hole`` of the document named ``*_003`` fails; everything else works."""

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        if (
            operation.operation == "add_hole"
            and (operation.target_name or "").endswith("_s2")
            and self.fail_tag in (operation.target_name or "")
        ):
            self.recorded.append(operation)
            return ResultEnvelope.fail(
                ErrorCode.EXECUTION_FAILED, "Injected failure.", retryable=False
            )
        return super().execute_operation(operation)

    fail_tag = ""


def failing_third(tmp_path: Path) -> tuple[Api, FailsOneItem]:
    adapter = FailsOneItem()
    api = Api(tmp_path, adapter=adapter)
    return api, adapter


def test_create_expands_items_and_runs_nothing(api: Api) -> None:
    project = api.project()
    r = create(api, project)
    assert r.status_code == 201, r.text
    batch = r.json()
    assert (
        batch["id"].startswith("bat_")
        and batch["status"] == "awaiting_confirmation"
        and batch["risk"] == "high"
    )
    assert (
        batch["policy"]["explicit_confirmation"] is True
        and batch["item_count"] == 5
        and len(batch["batch_hash"]) == 64
    )
    assert [i["document"] for i in batch["items"]] == [
        f"p_00{n}" for n in range(1, 6)
    ] and {i["status"] for i in batch["items"]} == {"queued"}
    assert (
        api.adapter.recorded == []
        and api.client.get(f"{V1}/projects/{project}/jobs").json()["items"] == []
    )
    assert api.client.get(b_url(project)).json()["items"][0]["id"] == batch["id"]
    assert str(api.runtime.workspace) not in r.text


def test_one_bad_item_refuses_the_whole_batch_and_says_which(api: Api) -> None:
    project = api.project()
    items = sizes(4)
    items[2] = {"values": {**NEW, "plate_length": 1}}  # below its minimum
    r = create(api, project, items)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_PARAMETERS"
    missing = create(api, project, [*sizes(1), {"values": {"plate_length": 100}}])
    assert (
        missing.status_code == 422
        and missing.json()["error"]["code"] == "MISSING_REQUIRED_PARAMETER"
    )
    assert api.client.get(b_url(project)).json()["items"] == []


def test_item_count_and_names_are_checked(api: Api) -> None:
    project = api.project()
    assert create(api, project, []).status_code == 422
    assert create(api, project, sizes(201)).status_code == 422
    twice = [
        {"values": NEW, "document_name": "same"},
        {"values": NEW, "document_name": "same"},
    ]
    assert create(api, project, twice).status_code == 422
    assert api.client.get(b_url(project)).json()["items"] == []


def test_confirmation_needs_the_hash_the_count_and_the_right_role(api: Api) -> None:
    project = api.project()
    engineer = api.add_member(project, "eng@example.test", "engineer")
    reviewer = api.add_member(project, "rev@example.test", "reviewer")
    viewer = api.add_member(project, "view@example.test", "viewer")
    batch = create(api, project, client=engineer).json()
    wrong_hash = confirm(api, project, batch, client=reviewer, batch_hash="0" * 64)
    assert (
        wrong_hash.status_code == 409
        and wrong_hash.json()["error"]["code"] == "APPROVAL_REQUIRED"
    )
    wrong_count = confirm(api, project, batch, client=reviewer, confirm_item_count=4)
    assert (
        wrong_count.status_code == 422
        and wrong_count.json()["error"]["code"] == "INVALID_PARAMETERS"
    )
    assert (
        confirm(api, project, batch, client=engineer).status_code == 403
    )  # an engineer cannot confirm their own batch
    assert confirm(api, project, batch, client=viewer).status_code == 403
    assert (
        api.adapter.recorded == []
        and api.client.get(f"{b_url(project)}/{batch['id']}").json()["status"]
        == "awaiting_confirmation"
    )
    assert confirm(api, project, batch, client=reviewer).status_code == 202
    assert wait(api, project, batch["id"])["status"] == "completed"
    again = confirm(api, project, batch, client=reviewer)
    assert again.status_code == 409  # a batch is confirmed once


def test_an_admin_can_confirm_and_a_batch_created_by_someone_else_runs(
    api: Api,
) -> None:
    project = api.project()
    engineer = api.add_member(project, "eng2@example.test", "engineer")
    admin = api.add_member(project, "adm@example.test", "admin")
    batch = create(api, project, sizes(2), client=engineer).json()
    assert confirm(api, project, batch, client=admin).status_code == 202
    done = wait(api, project, batch["id"])
    assert done["status"] == "completed" and done["confirmed_by"] != done["created_by"]
    audit = [
        e
        for e in api.client.get(f"{V1}/projects/{project}/audit?limit=200").json()[
            "items"
        ]
        if e["kind"] == "batch_confirmed"
    ]
    assert audit[0]["data"]["self_confirmed"] is False


def test_a_confirmed_batch_runs_every_item_and_reports_each(api: Api) -> None:
    project = api.project()
    batch = create(api, project).json()
    assert (
        confirm(api, project, batch).status_code == 202
    )  # the owner may confirm; the audit marks it
    done = wait(api, project, batch["id"])
    assert (
        done["status"] == "completed"
        and done["counts"]["completed"] == 5
        and done["confirmed_by"] == api.user_id
    )
    assert [i["status"] for i in done["items"]] == ["completed"] * 5 and all(
        i["finished_at"] for i in done["items"]
    )
    assert len(api.adapter.recorded) == 15
    widths = [
        r.params["geometry"][0]["width"]["value"]
        for r in api.adapter.recorded
        if r.operation == "create_sketch"
    ]
    assert widths == [100.0, 110.0, 120.0, 130.0, 140.0]
    job = api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()
    assert (
        job["kind"] == "batch_run"
        and job["status"] == "completed"
        and job["result"]["batch_status"] == "completed"
    )
    events = api.client.get(
        f"{V1}/projects/{project}/jobs/{done['job_id']}/events"
    ).json()["items"]
    phases = [e["payload"] for e in events if e["payload"].get("phase") == "batch_item"]
    assert [(p["index"], p["status"]) for p in phases] == [
        (i, s) for i in range(5) for s in ("running", "completed")
    ]
    audit = [
        e
        for e in api.client.get(f"{V1}/projects/{project}/audit?limit=200").json()[
            "items"
        ]
        if e["kind"] == "batch_confirmed"
    ]
    assert audit and audit[0]["data"]["self_confirmed"] is True


def test_a_failing_item_is_reported_and_the_others_keep_their_results(
    tmp_path: Path,
) -> None:
    api, adapter = failing_third(tmp_path)
    try:
        project = api.project()
        batch = create(api, project).json()
        with (
            api.runtime.session_factory() as session
        ):  # the documents of a run are tagged by their plan id
            plan = (
                session.query(BatchItem)
                .filter_by(batch_id=batch["id"], idx=2)
                .one()
                .plan
            )
        adapter.fail_tag = plan["plan_id"].removeprefix("plan_")[:12]
        confirm(api, project, batch)
        done = wait(api, project, batch["id"])
        assert done["status"] == "completed_with_errors"
        assert [i["status"] for i in done["items"]] == [
            "completed",
            "completed",
            "failed",
            "completed",
            "completed",
        ]
        assert (
            done["items"][2]["error"]["code"] == "EXECUTION_FAILED"
            and done["items"][0]["error"] is None
        )
        assert done["counts"] == {
            "queued": 0,
            "running": 0,
            "completed": 4,
            "failed": 1,
            "cancelled": 0,
            "skipped": 0,
        }
        assert (
            api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()[
                "status"
            ]
            == "completed"
        )
        ran = [(r.operation, r.target_name) for r in adapter.recorded]
        assert (
            len([1 for op, _ in ran if op == "create_sketch"]) == 5
        )  # the batch went on after the failure
    finally:
        api.runtime.close()


def test_stop_on_first_failure_skips_the_rest(tmp_path: Path) -> None:
    api, adapter = failing_third(tmp_path)
    try:
        project = api.project()
        batch = create(api, project, stop_on_first_failure=True).json()
        with api.runtime.session_factory() as session:
            adapter.fail_tag = (
                session.query(BatchItem)
                .filter_by(batch_id=batch["id"], idx=2)
                .one()
                .plan["plan_id"]
                .removeprefix("plan_")[:12]
            )
        confirm(api, project, batch)
        done = wait(api, project, batch["id"])
        assert [i["status"] for i in done["items"]] == [
            "completed",
            "completed",
            "failed",
            "skipped",
            "skipped",
        ]
        assert done["status"] == "completed_with_errors"
    finally:
        api.runtime.close()


def test_a_batch_where_nothing_completes_is_failed(api: Api) -> None:
    project = api.project()
    api.adapter.inject_failure(
        "create_sketch", ErrorCode.EXECUTION_FAILED, "Injected failure."
    )
    batch = create(api, project, sizes(3)).json()
    confirm(api, project, batch)
    done = wait(api, project, batch["id"])
    assert (
        done["status"] == "failed"
        and [i["status"] for i in done["items"]] == ["failed"] * 3
    )
    job = api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()
    assert job["status"] == "failed" and job["error"]["code"] == "EXECUTION_FAILED"


class Gate(MockAdapter):
    """Blocks the first operation of the document named by ``hold`` until ``release`` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.hold = ""
        self.entered = threading.Event()
        self.release = threading.Event()

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        if (
            self.hold
            and self.hold in (operation.target_name or "")
            and operation.operation == "create_sketch"
        ):
            self.entered.set()
            self.release.wait(10)
        return super().execute_operation(operation)


def test_cancel_stops_after_the_running_item_and_keeps_finished_ones(
    tmp_path: Path,
) -> None:
    gate = Gate()
    api = Api(tmp_path, adapter=gate)
    try:
        project = api.project()
        batch = create(api, project).json()
        with api.runtime.session_factory() as session:
            gate.hold = (
                session.query(BatchItem)
                .filter_by(batch_id=batch["id"], idx=2)
                .one()
                .plan["plan_id"]
                .removeprefix("plan_")[:12]
            )
        confirm(api, project, batch)
        assert gate.entered.wait(10)
        cancelled = api.client.post(f"{b_url(project)}/{batch['id']}/cancel")
        assert cancelled.status_code == 200
        gate.release.set()
        done = wait(api, project, batch["id"])
        assert done["status"] == "cancelled"
        assert [i["status"] for i in done["items"]] == [
            "completed",
            "completed",
            "cancelled",
            "cancelled",
            "cancelled",
        ]
        assert (
            api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()[
                "status"
            ]
            == "cancelled"
        )
        assert (
            api.client.post(f"{b_url(project)}/{batch['id']}/cancel").status_code == 409
        )
    finally:
        gate.release.set()
        api.runtime.close()


def test_cancelling_before_confirmation_runs_nothing(api: Api) -> None:
    project = api.project()
    batch = create(api, project).json()
    assert (
        api.client.post(f"{b_url(project)}/{batch['id']}/cancel").json()["status"]
        == "cancelled"
    )
    assert (
        confirm(api, project, batch).status_code == 409 and api.adapter.recorded == []
    )


def test_a_deferred_batch_can_be_cancelled_while_it_waits(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    api = Api(tmp_path, schedule_tick_seconds=0.05)
    try:
        project = api.project()
        later = (datetime.now(UTC) + timedelta(seconds=3)).isoformat()
        batch = create(api, project, run_at=later).json()
        confirm(api, project, batch)
        assert (
            api.client.get(f"{b_url(project)}/{batch['id']}").json()["status"]
            == "queued"
        )
        assert (
            api.client.post(f"{b_url(project)}/{batch['id']}/cancel").json()["status"]
            == "cancelled"
        )
        assert api.adapter.recorded == []
    finally:
        api.runtime.close()


def test_a_restart_settles_a_batch_that_was_running(api: Api) -> None:
    project = api.project()
    batch = create(api, project, sizes(4)).json()
    confirm(api, project, batch)
    done = wait(api, project, batch["id"])
    # Rewind to the state a crash leaves: item 0 finished, item 1 running, the rest queued, the job "started".
    with api.runtime.session_factory.begin() as session:
        row = session.get(BatchRun, batch["id"])
        row.status, row.finished_at = "running", None
        for item in session.query(BatchItem).filter_by(batch_id=batch["id"]):
            item.status, item.finished_at = (
                (
                    "completed"
                    if item.idx == 0
                    else "running"
                    if item.idx == 1
                    else "queued"
                ),
                None,
            )
    from backend.app.database.models import ExecutionJob

    with api.runtime.session_factory.begin() as session:
        session.get(ExecutionJob, done["job_id"]).status = "started"
    assert api.runtime.job_queue().recover() == 1
    view = api.client.get(f"{b_url(project)}/{batch['id']}").json()
    assert [i["status"] for i in view["items"]] == [
        "completed",
        "failed",
        "skipped",
        "skipped",
    ] and view["status"] == "completed_with_errors"
    assert view["items"][1]["error"]["message"].startswith("The worker stopped")
    assert (
        api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()[
            "status"
        ]
        == "failed"
    )


def test_roles_isolation_and_idempotency(api: Api) -> None:
    project = api.project()
    viewer = api.add_member(project, "v@example.test", "viewer")
    outsider = api.sign_in("o@example.test")
    assert create(api, project, client=viewer).status_code == 403
    first = create(api, project, **{"workflow_id": make_workflow(api, project)})
    batch = first.json()
    assert viewer.get(f"{b_url(project)}/{batch['id']}").status_code == 200
    assert outsider.get(f"{b_url(project)}/{batch['id']}").status_code == 404
    assert api.anonymous().get(b_url(project)).status_code == 401
    wid = make_workflow(api, project)
    body = {"workflow_id": wid, "items": sizes(2), "document_prefix": "q"}
    a = api.client.post(b_url(project), json=body, headers={"Idempotency-Key": "b-1"})
    b = api.client.post(b_url(project), json=body, headers={"Idempotency-Key": "b-1"})
    assert a.status_code == 201 and b.status_code == 200 and a.json() == b.json()
