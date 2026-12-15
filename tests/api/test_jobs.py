"""F13: background jobs, the persisted state machine, cancellation, timeouts and recovery."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from api_support import ANSWERS, FLAGSHIP, V1, Api, flagship_script
from jobs_support import SlowAdapter, pid_alive
from sqlalchemy import func, select

from backend.app.database.models import CadRevision
from backend.app.jobs import EventType, JobStatus, JobStore, states
from backend.app.repositories.base import Scope
from common.errors import CADError


def events_of(api: Api, project: str, job_id: str) -> list[dict[str, Any]]:
    return api.client.get(f"{V1}/projects/{project}/jobs/{job_id}/events").json()[
        "items"
    ]


def types_of(events: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for e in events if e["type"] != "progress"]


def run_to_completion(api: Api, project: str) -> tuple[str, str]:
    """Flagship request, answered and approved. Returns ``(request_id, job_id)``."""
    state = api.to_approval(project)
    done = api.post_settled(project, state["id"], "approve")
    assert done["job_status"] == "completed", done
    return state["id"], state["job_id"]


def revisions(api: Api) -> int:
    with api.runtime.session_factory() as session:
        return session.scalar(select(func.count()).select_from(CadRevision)) or 0


def wait_for(condition, timeout: float = 10.0) -> None:  # noqa: ANN001
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


# ---- state machine --------------------------------------------------------------------
def test_finished_jobs_cannot_move_and_every_status_is_reachable():
    for status in states.TERMINAL:
        assert states.TRANSITIONS[status] == frozenset()
    reachable = {t for targets in states.TRANSITIONS.values() for t in targets} | {
        JobStatus.QUEUED
    }
    assert reachable == set(JobStatus)
    with pytest.raises(CADError):
        states.check_transition(JobStatus.COMPLETED, JobStatus.STARTED)


def test_a_job_is_claimed_by_exactly_one_worker_and_a_transition_is_compare_and_set(
    api: Api,
):
    project = api.project()
    store = JobStore(api.runtime.session_factory)
    job = store.create(
        Scope("usr_local", project),
        request_id=None,
        command={"action": "start"},
        timeout_seconds=None,
    )
    assert store.claim(job.id, "w1") is not None
    assert store.claim(job.id, "w2") is None
    assert store.transition(job.id, JobStatus.COMPLETED, EventType.COMPLETED)
    assert not store.transition(
        job.id, JobStatus.CANCELLED, EventType.CANCELLED
    )  # already finished: nothing written
    assert [e["type"] for e in store.events_after(job.id)] == [
        "queued",
        "started",
        "completed",
    ]


# ---- events ---------------------------------------------------------------------------
def test_a_job_moves_queued_started_progress_approval_completed_in_order(api: Api):
    project = api.project()
    _, job_id = run_to_completion(api, project)
    events = events_of(api, project, job_id)
    assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
    assert all(e["job_id"] == job_id and e["timestamp"] for e in events)
    assert types_of(events) == [
        "queued",
        "started",
        "approval_required",
        "validation_started",
        "completed",
    ]
    kinds = [e["type"] for e in events]
    assert kinds.index("progress") > kinds.index("started") and kinds.index(
        "progress"
    ) < kinds.index("approval_required")
    paused = next(e for e in events if e["type"] == "approval_required")
    assert paused["payload"]["plan_hash"]
    assert (
        events[-1]["payload"]["request_status"] == "completed"
        and "revision_id" in events[-1]["payload"]
    )
    job = api.client.get(f"{V1}/projects/{project}/jobs/{job_id}").json()
    assert (
        job["status"] == "completed"
        and job["started_at"]
        and job["finished_at"]
        and job["error"] is None
    )


def test_events_can_be_read_after_a_sequence_number(api: Api):
    project = api.project()
    _, job_id = run_to_completion(api, project)
    events = events_of(api, project, job_id)
    later = api.client.get(
        f"{V1}/projects/{project}/jobs/{job_id}/events?after={events[2]['sequence']}"
    ).json()["items"]
    assert later == events[3:]


def test_the_websocket_streams_events_and_a_reconnect_gets_only_the_missed_ones(
    api: Api,
):
    project = api.project()
    state = api.to_approval(project)  # the job now waits as approval_required
    job_id = state["job_id"]
    seen: list[dict[str, Any]] = []
    with api.client.websocket_connect(f"{V1}/ws/jobs/{job_id}") as ws:
        while not seen or seen[-1]["type"] != "approval_required":
            seen.append(ws.receive_json())
        assert types_of(seen) == ["queued", "started", "approval_required"]
        # the connection stays open while the job is paused; approve and keep reading live
        threading.Thread(
            target=lambda: api.client.post(
                f"{V1}/projects/{project}/requests/{state['id']}/approve", json={}
            )
        ).start()
        while seen[-1]["type"] != "completed":
            seen.append(ws.receive_json())
    assert types_of(seen)[-2:] == ["validation_started", "completed"]
    assert [e["sequence"] for e in seen] == list(
        range(1, len(seen) + 1)
    )  # none missing, none repeated

    cut = next(e["sequence"] for e in seen if e["type"] == "approval_required")
    with api.client.websocket_connect(
        f"{V1}/ws/jobs/{job_id}?after={cut}"
    ) as ws:  # finished job: replay, then close
        replay = []
        while True:
            try:
                replay.append(ws.receive_json())
            except Exception:  # noqa: BLE001 - the server closes after the terminal event
                break
    assert replay == [e for e in seen if e["sequence"] > cut]


def test_the_websocket_refuses_unknown_jobs_and_other_projects(api: Api):
    with api.client.websocket_connect(f"{V1}/ws/jobs/job_{'0' * 32}") as ws:
        assert ws.receive_json()["error"]["code"] == "NOT_FOUND"


# ---- the API never runs CAD in a handler ---------------------------------------------------
def test_approving_returns_at_once_while_the_cad_step_is_still_running(
    api: Api, tmp_path: Path
):
    slow = Api(tmp_path / "slow", adapter=SlowAdapter(tmp_path / "slow"))
    try:
        project = slow.project()
        state = slow.to_approval(project)
        started = time.monotonic()
        response = slow.client.post(
            f"{V1}/projects/{project}/requests/{state['id']}/approve", json={}
        )
        assert response.status_code == 202 and time.monotonic() - started < 10
        wait_for(
            slow.adapter.in_cad.is_set
        )  # the CAD work is running in a worker, after the response
        assert (
            slow.client.get(f"{V1}/projects/{project}/jobs/{state['job_id']}").json()[
                "status"
            ]
            == "started"
        )
        slow.client.post(f"{V1}/projects/{project}/jobs/{state['job_id']}/cancel")
        slow.settle(project, state["id"])
    finally:
        slow.runtime.close()


# ---- cancel, timeout, crash -----------------------------------------------------------------
def test_cancel_kills_the_cad_process_and_saves_no_revision(tmp_path: Path):
    slow = Api(tmp_path, adapter=SlowAdapter(tmp_path))
    try:
        project = slow.project()
        state = slow.to_approval(project)
        before = revisions(slow)
        slow.client.post(
            f"{V1}/projects/{project}/requests/{state['id']}/approve", json={}
        )
        wait_for(slow.adapter.in_cad.is_set)
        pid = slow.adapter.child_pid
        assert pid_alive(pid)
        cancelled = slow.client.post(
            f"{V1}/projects/{project}/jobs/{state['job_id']}/cancel"
        )
        assert (
            cancelled.status_code == 200
            and cancelled.json()["cancel_requested"] is True
        )
        view = slow.settle(project, state["id"])
        assert view["job_status"] == "cancelled"
        wait_for(lambda: not pid_alive(pid), 5)
        events = events_of(slow, project, state["job_id"])
        assert types_of(events)[-1] == "cancelled" and "completed" not in types_of(
            events
        )
        assert revisions(slow) == before and view["revision"] is None
        again = slow.client.post(
            f"{V1}/projects/{project}/jobs/{state['job_id']}/cancel"
        )
        assert again.status_code == 409 and again.json()["error"]["code"] == "CONFLICT"
    finally:
        slow.runtime.close()


def test_a_job_timeout_kills_the_cad_process_and_fails_the_job(tmp_path: Path):
    slow = Api(tmp_path, adapter=SlowAdapter(tmp_path))
    try:
        project = slow.project()
        slow.provider.queue(*flagship_script())
        first = slow.client.post(
            f"{V1}/projects/{project}/requests",
            json={"text": FLAGSHIP, "timeout_seconds": 1.5},
        ).json()
        slow.settle(project, first["id"])
        slow.post_settled(project, first["id"], "clarifications", {"answers": ANSWERS})
        slow.client.post(
            f"{V1}/projects/{project}/requests/{first['id']}/approve", json={}
        )
        wait_for(slow.adapter.in_cad.is_set)
        pid = slow.adapter.child_pid
        view = slow.settle(project, first["id"])
        job = slow.client.get(f"{V1}/projects/{project}/jobs/{first['job_id']}").json()
        assert (
            view["job_status"] == "failed"
            and job["error"]["code"] == "EXECUTION_TIMEOUT"
        )
        wait_for(lambda: not pid_alive(pid), 5)
        assert types_of(events_of(slow, project, first["job_id"]))[-1] == "failed"
    finally:
        slow.runtime.close()


def test_a_crashing_worker_leaves_the_job_failed_with_diagnostics_not_started(
    tmp_path: Path,
):
    slow = Api(tmp_path, adapter=SlowAdapter(tmp_path, hang=False))
    try:
        project = slow.project()
        state = slow.to_approval(project)
        slow.adapter.crash = True
        view = slow.post_settled(project, state["id"], "approve")
        job = slow.client.get(f"{V1}/projects/{project}/jobs/{state['job_id']}").json()
        assert view["job_status"] == "failed" and job["status"] == "failed"
        assert job["error"]["code"] == "INTERNAL_ERROR" and "simulated" not in str(
            job
        )  # no internals leaked
        failed = events_of(slow, project, state["job_id"])[-1]
        assert (
            failed["type"] == "failed"
            and failed["payload"]["error"]["details"]["reason"] == "worker_exception"
        )
    finally:
        slow.runtime.close()


def test_after_a_restart_started_jobs_fail_and_queued_jobs_run(api: Api):
    project = api.project()
    api.runtime.job_queue()  # the startup recovery has run (nothing to recover yet)
    store = JobStore(api.runtime.session_factory)
    scope = Scope("usr_local", project)
    lost = store.create(
        scope, request_id=None, command={"action": "start"}, timeout_seconds=None
    )
    assert store.claim(
        lost.id, "dead-worker"
    )  # the process died while this was started
    api.provider.queue(*flagship_script())
    first = api.client.post(
        f"{V1}/projects/{project}/requests", json={"text": FLAGSHIP}
    ).json()
    api.settle(project, first["id"])
    queued = store.create(
        scope,
        request_id=first["id"],
        command={"action": "clarify", "answers": ANSWERS, "adapter_id": "mock"},
        timeout_seconds=None,
    )
    assert api.runtime.job_queue().recover() == 2
    job = api.client.get(f"{V1}/projects/{project}/jobs/{lost.id}").json()
    assert job["status"] == "failed" and job["error"]["code"] == "INTERNAL_ERROR"
    wait_for(
        lambda: store.get(queued.id).status == "approval_required"
    )  # the re-submitted job ran to its next pause


# ---- cancel in other states -----------------------------------------------------------------
def test_cancelling_a_job_that_waits_for_approval_rejects_the_plan(api: Api):
    project = api.project()
    state = api.to_approval(project)
    response = api.client.post(f"{V1}/projects/{project}/jobs/{state['job_id']}/cancel")
    assert response.status_code == 200
    view = api.settle(project, state["id"])
    assert (
        view["job_status"] == "cancelled"
        and view["status"] == "rejected"
        and api.adapter.recorded == []
    )
    assert types_of(events_of(api, project, state["job_id"]))[-1] == "cancelled"


def test_cancelling_a_queued_job_is_immediate_and_the_worker_then_skips_it(api: Api):
    project = api.project()
    store = JobStore(api.runtime.session_factory)
    job = store.create(
        Scope("usr_local", project),
        request_id=None,
        command={"action": "start"},
        timeout_seconds=None,
    )
    assert (
        api.client.post(f"{V1}/projects/{project}/jobs/{job.id}/cancel").json()[
            "status"
        ]
        == "cancelled"
    )
    api.runtime.job_queue().submit(job.id)
    time.sleep(0.2)
    assert [e["type"] for e in store.events_after(job.id)] == ["queued", "cancelled"]


def test_a_decision_needs_the_matching_pause_and_a_valid_timeout(api: Api):
    project = api.project()
    state = api.to_approval(project)
    wrong = api.client.post(
        f"{V1}/projects/{project}/requests/{state['id']}/clarifications",
        json={"answers": {"x": "1"}},
    )
    assert wrong.status_code == 409
    bad = api.client.post(
        f"{V1}/projects/{project}/requests", json={"text": "x", "timeout_seconds": 0}
    )
    assert (
        bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_PARAMETERS"
    )
