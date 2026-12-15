"""F12: the whole agent flow over HTTP with the MockAdapter, plus pagination, jobs and system routes."""

from __future__ import annotations

import json

from api_support import FLAGSHIP, V1, Api, flagship_script


def test_create_project_submit_clarify_plan_approve_result(api: Api):
    project = api.project()
    accepted = api.submit(project)
    assert accepted.status_code == 202 and accepted.json()["job_id"].startswith("job_")
    view = api.settle(project, accepted.json()["id"])
    assert (
        view["awaiting"] == "clarification" and view["status"] == "needs_clarification"
    )
    assert {q["field"] for q in view["questions"]} >= {"hole_edge_offset"}
    rid = view["id"]

    pending = api.post_settled(
        project,
        rid,
        "clarifications",
        {"answers": {"hole_edge_offset": "10 mm", "hole_reference": "corner"}},
    )
    assert (
        pending["awaiting"] == "approval"
        and pending["job_status"] == "approval_required"
    )

    plan = api.client.get(f"{V1}/projects/{project}/requests/{rid}/plan").json()
    assert (
        plan["plan_hash"]
        and plan["plan"]["steps"]
        and plan["status"] == "awaiting_approval"
    )

    body = api.post_settled(project, rid, "approve", {"plan_hash": plan["plan_hash"]})
    assert body["job_status"] == "completed"
    assert body["status"] == "completed" and body["awaiting"] is None
    assert body["report"]["outcome"].startswith("Completed")
    assert any(v["status"] in ("pass", "warn") for v in body["report"]["validated"])

    again = api.client.get(f"{V1}/projects/{project}/requests/{rid}").json()
    assert again["status"] == "completed"
    listed = api.client.get(f"{V1}/projects/{project}/requests").json()
    assert [i["id"] for i in listed["items"]] == [rid] and listed["next_cursor"] is None


def test_responses_carry_no_server_paths(api: Api, tmp_path):
    project = api.project()
    state = api.to_approval(project)
    done = api.post_settled(project, state["id"], "approve")
    text = json.dumps([state, done])
    assert (
        str(tmp_path) not in text
        and "/home/" not in text
        and '"path"' not in text
        and '"file"' not in text
    )


def test_a_stale_plan_hash_is_refused_and_nothing_runs(api: Api):
    project = api.project()
    state = api.to_approval(project)
    response = api.client.post(
        f"{V1}/projects/{project}/requests/{state['id']}/approve",
        json={"plan_hash": "0" * 64},
    )
    assert (
        response.status_code == 409
        and response.json()["error"]["code"] == "APPROVAL_REQUIRED"
    )
    assert (
        api.client.get(f"{V1}/projects/{project}/requests/{state['id']}").json()[
            "awaiting"
        ]
        == "approval"
    )
    assert api.adapter.recorded == []


def test_reject_ends_without_execution(api: Api):
    project = api.project()
    state = api.to_approval(project)
    done = api.post_settled(project, state["id"], "reject", {"reason": "no"})
    assert (
        done["status"] == "rejected"
        and done["job_status"] == "completed"
        and api.adapter.recorded == []
    )


def test_decisions_need_a_pending_question_or_approval(api: Api):
    project = api.project()
    state = api.to_approval(project)
    wrong = api.client.post(
        f"{V1}/projects/{project}/requests/{state['id']}/clarifications",
        json={"answers": {"x": "1"}},
    )
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "CONFLICT"


def test_clarification_can_be_cancelled(api: Api):
    project = api.project()
    first = api.submit_settled(project)
    done = api.post_settled(project, first["id"], "clarifications", {"answers": None})
    assert done["status"] == "cancelled" and done["job_status"] == "cancelled"


def test_a_request_is_invisible_in_another_project(api: Api):
    a, b = api.project("A"), api.project("B")
    rid = api.submit(a).json()["id"]
    for method, path in (("get", ""), ("get", "/plan"), ("get", "/artifacts")):
        response = getattr(api.client, method)(
            f"{V1}/projects/{b}/requests/{rid}{path}"
        )
        assert (
            response.status_code == 404
            and response.json()["error"]["code"] == "NOT_FOUND"
        )
    assert api.client.get(f"{V1}/projects/{b}/requests").json()["items"] == []


def test_pagination_returns_items_and_cursor(api: Api):
    ids = sorted(api.project(f"P{i}") for i in range(3))
    first = api.client.get(f"{V1}/projects?limit=2").json()
    assert [p["id"] for p in first["items"]] == ids[:2] and first["next_cursor"] == ids[
        1
    ]
    second = api.client.get(
        f"{V1}/projects?limit=2&cursor={first['next_cursor']}"
    ).json()
    assert [p["id"] for p in second["items"]] == ids[2:] and second[
        "next_cursor"
    ] is None


def test_system_routes_and_adapters(api: Api):
    assert api.client.get(f"{V1}/health").json()["status"] == "ok"
    diag = api.client.get(f"{V1}/diagnostics").json()
    assert diag["database"] == "ok" and diag["adapters"] == ["mock"]
    assert diag["model"] == {"id": "fake-model", "is_local": True}
    assert api.client.get(f"{V1}/adapters").json()["items"][0]["id"] == "mock"
    caps = api.client.get(f"{V1}/adapters/mock/capabilities").json()
    assert caps["adapter_id"] == "mock" and "create_box" in caps["operations"]
    unknown = api.client.get(f"{V1}/adapters/nope/capabilities")
    assert (
        unknown.status_code == 404
        and unknown.json()["error"]["code"] == "ADAPTER_NOT_FOUND"
    )


def test_a_job_is_invisible_in_another_project(api: Api):
    project = api.project()
    api.provider.queue(*flagship_script())
    job = api.client.post(
        f"{V1}/projects/{project}/jobs", json={"text": FLAGSHIP}
    ).json()
    assert job["id"].startswith("job_") and job["kind"] == "agent_request"
    assert (
        api.client.get(f"{V1}/projects/{project}/jobs").json()["items"][0]["id"]
        == job["id"]
    )
    other = api.project("other")
    assert api.client.get(f"{V1}/projects/{other}/jobs/{job['id']}").status_code == 404
    api.settle(project, job["request_id"])


def test_request_views_carry_the_text_and_conversation_for_a_reloaded_chat(api: Api):
    """F16: the web app rebuilds a conversation from the list and the view."""
    project = api.project()
    accepted = api.submit(project)
    assert accepted.json()["conversation_id"].startswith("conv_")
    view = api.settle(project, accepted.json()["id"])
    assert (
        view["text"] == FLAGSHIP
        and view["conversation_id"] == accepted.json()["conversation_id"]
    )
    item = api.client.get(f"{V1}/projects/{project}/requests").json()["items"][0]
    assert item["text"] == FLAGSHIP and item["title"] == FLAGSHIP[:80]
    # a follow-up in the same conversation
    api.provider.queue(*flagship_script())
    second = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={
            "text": "Make it again.",
            "conversation_id": accepted.json()["conversation_id"],
        },
    )
    assert (
        second.status_code == 202
        and second.json()["conversation_id"] == accepted.json()["conversation_id"]
    )
    api.settle(project, second.json()["id"])
    texts = {
        i["id"]: i["text"]
        for i in api.client.get(f"{V1}/projects/{project}/requests").json()["items"]
    }
    assert (
        texts[second.json()["id"]] == "Make it again."
        and texts[accepted.json()["id"]] == FLAGSHIP
    )


def test_diagnostics_reports_the_release_version(api) -> None:
    """F31: the public readiness route carries the version from the VERSION file."""
    from common.version import app_version

    assert api.client.get(f"{V1}/diagnostics").json()["version"] == app_version()
