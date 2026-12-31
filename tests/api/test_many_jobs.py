"""F13-JOB-500: a request finds its own job, however many other jobs its project has.

No luck is involved: the other jobs get ids that always sort before a real one (``job_000...``), so in a list by id the
job of the request is always the last. With 500 others it is number 501.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from api_support import ANSWERS, V1, Api
from jobs_support import SlowAdapter
from test_jobs import wait_for

from backend.app.database.models import ExecutionJob
from backend.app.repositories.base import Scope
from backend.app.services.jobs import JobService
from mcp_server.views import request_state


def crowd(api: Api, project: str, job_id: str, others: int = 500) -> None:
    """Add finished jobs of other work to the project, all with a lower id than ``job_id``."""
    ids = [f"job_{n:032x}" for n in range(others)]
    assert max(ids) < job_id
    with api.runtime.session_factory.begin() as session:
        session.add_all(
            ExecutionJob(id=i, project_id=project, status="completed") for i in ids
        )


def send(api: Api, project: str, state: dict[str, Any], action: str, body: dict):  # noqa: ANN201
    return api.client.post(
        f"{V1}/projects/{project}/requests/{state['id']}/{action}", json=body
    )


def job_status(api: Api, project: str, job_id: str) -> str:
    return api.client.get(f"{V1}/projects/{project}/jobs/{job_id}").json()["status"]


# ---- decisions ------------------------------------------------------------------------
def test_an_answer_is_accepted_when_the_job_is_number_501(api: Api):
    project = api.project()
    state = api.submit_settled(project)
    assert state["awaiting"] == "clarification"
    crowd(api, project, state["job_id"])
    sent = send(api, project, state, "clarifications", {"answers": ANSWERS})
    assert sent.status_code == 202, sent.text
    assert sent.json()["job_id"] == state["job_id"]
    assert api.settle(project, state["id"])["awaiting"] == "approval"


def test_a_drawing_confirmation_is_accepted_when_the_job_is_number_501(api: Api):
    pytest.importorskip("pypdf")
    from test_drawings_api import start, upload

    project = api.project()
    state = start(api, project, upload(api, project).json()["id"])
    pending = state["drawing_confirmation"]["pending"]
    crowd(api, project, state["job_id"])
    decisions = [{"item_id": p["item_id"], "action": "accept"} for p in pending]
    sent = send(
        api, project, state, "drawing-confirmations", {"confirmations": decisions}
    )
    assert sent.status_code == 202, sent.text
    after = api.settle(project, state["id"])
    assert after["awaiting"] == "clarification"
    assert after["requirements"]["plate_length"]["confirmed"] is True


@pytest.mark.parametrize("others", [499, 500])
def test_an_approval_is_accepted_when_the_job_is_number_500_and_501(
    api: Api, others: int
):
    project = api.project()
    state = api.to_approval(project)
    crowd(api, project, state["job_id"], others)
    plan_hash = state["approval"]["plan_hash"]
    sent = send(api, project, state, "approve", {"plan_hash": plan_hash})
    assert sent.status_code == 202, sent.text
    done = api.settle(project, state["id"])
    assert done["status"] == "completed" and done["job_status"] == "completed"
    assert len(api.adapter.recorded) == 3  # the plan ran once


def test_a_rejection_is_accepted_when_the_job_is_number_501(api: Api):
    project = api.project()
    state = api.to_approval(project)
    crowd(api, project, state["job_id"])
    sent = send(api, project, state, "reject", {})
    assert sent.status_code == 202, sent.text
    after = api.settle(project, state["id"])
    assert after["status"] == "rejected" and api.adapter.recorded == []


def test_an_edit_is_accepted_when_the_job_is_number_501(api: Api):
    project = api.project()
    state = api.to_approval(project)
    crowd(api, project, state["job_id"])
    sent = send(api, project, state, "edit", {"answers": {"hole_edge_offset": "12 mm"}})
    assert sent.status_code == 202, sent.text
    after = api.settle(project, state["id"])
    assert after["awaiting"] == "approval" and api.adapter.recorded == []
    assert after["approval"]["plan_hash"] != state["approval"]["plan_hash"]


# ---- what is shown ----------------------------------------------------------------------
def test_a_request_shows_its_job_and_status_when_the_job_is_number_501(api: Api):
    project = api.project()
    state = api.to_approval(project)
    crowd(api, project, state["job_id"])
    shown = api.client.get(f"{V1}/projects/{project}/requests/{state['id']}").json()
    assert (shown["job_id"], shown["job_status"]) == (
        state["job_id"],
        "approval_required",
    )


def test_a_failed_request_still_says_that_it_failed(tmp_path: Path):
    """The chat shows the error card only for ``job_status: failed``."""
    slow = Api(tmp_path, adapter=SlowAdapter(tmp_path, hang=False))
    try:
        project = slow.project()
        state = slow.to_approval(project)
        slow.adapter.crash = True
        assert slow.post_settled(project, state["id"], "approve")["job_status"]
        assert job_status(slow, project, state["job_id"]) == "failed"
        crowd(slow, project, state["job_id"])
        shown = slow.client.get(
            f"{V1}/projects/{project}/requests/{state['id']}"
        ).json()
        assert shown["job_status"] == "failed"
    finally:
        slow.runtime.close()


def test_an_assistant_does_not_see_a_running_or_a_finished_request_as_failed(
    api: Api, tmp_path: Path
):
    """The status as the assistant's server (F58) makes it from the request view."""

    def told(server: Api, project: str, request_id: str) -> str:
        view = server.client.get(f"{V1}/projects/{project}/requests/{request_id}")
        return request_state(view.json(), "http://localhost").status

    project = api.project()
    state = api.to_approval(project)
    api.post_settled(project, state["id"], "approve")
    crowd(api, project, state["job_id"])
    finished = told(api, project, state["id"])

    slow = Api(tmp_path / "slow", adapter=SlowAdapter(tmp_path / "slow"))
    try:
        project = slow.project()
        state = slow.to_approval(project)
        crowd(slow, project, state["job_id"], 499)  # approving still works before
        assert send(slow, project, state, "approve", {}).status_code == 202
        wait_for(slow.adapter.in_cad.is_set)
        with slow.runtime.session_factory.begin() as session:  # one job more
            session.add(
                ExecutionJob(
                    id=f"job_{499:032x}", project_id=project, status="completed"
                )
            )
        assert job_status(slow, project, state["job_id"]) == "started"
        running = told(slow, project, state["id"])
        slow.client.post(f"{V1}/projects/{project}/jobs/{state['job_id']}/cancel")
        wait_for(lambda: job_status(slow, project, state["job_id"]) == "cancelled")
    finally:
        slow.runtime.close()
    assert (running, finished) == ("working", "completed")


# ---- the rules that stay ------------------------------------------------------------------
def test_of_two_jobs_of_a_request_the_newest_is_used(api: Api):
    project = api.project()
    state = api.submit_settled(project)
    low, high = f"job_{'0' * 32}", f"job_{'f' * 32}"
    old, new = "2000-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00"
    service = JobService(api.runtime, api.user_id)
    scope = Scope(api.user_id, project)

    def add(job_id: str, created_at: str) -> None:
        with api.runtime.session_factory.begin() as session:
            session.add(
                ExecutionJob(
                    id=job_id,
                    project_id=project,
                    request_id=state["id"],
                    status="completed",
                    created_at=created_at,
                )
            )

    add(high, old)  # the highest id, but older
    assert service.for_request(scope, state["id"]).id == state["job_id"]
    add(low, new)  # the lowest id, but newer
    assert service.for_request(scope, state["id"]).id == low


def test_a_job_of_another_project_is_never_found(api: Api):
    mine, other = api.project("Mine"), api.project("Other")
    state = api.submit_settled(mine)
    with api.runtime.session_factory.begin() as session:
        session.add(
            ExecutionJob(
                id=f"job_{'f' * 32}",
                project_id=other,
                request_id=state["id"],
                status="completed",
                created_at="2999-01-01T00:00:00+00:00",
            )
        )
        session.add(
            ExecutionJob(
                id=f"job_{'e' * 32}", project_id=other, request_id="req_only_there"
            )
        )
    service = JobService(api.runtime, api.user_id)
    scope = Scope(api.user_id, mine)
    assert service.for_request(scope, state["id"]).id == state["job_id"]
    assert service.for_request(scope, "req_only_there") is None
