"""F12: the whole agent flow over HTTP with the MockAdapter, plus pagination, jobs and system routes."""

from __future__ import annotations

import json

from api_support import V1, Api


def test_create_project_submit_clarify_plan_approve_result(api: Api):
    project = api.project()
    first = api.submit(project)
    assert first.status_code == 201
    view = first.json()
    assert view["awaiting"] == "clarification" and view["status"] == "needs_clarification"
    assert {q["field"] for q in view["questions"]} >= {"hole_edge_offset"}
    rid = view["id"]

    pending = api.client.post(f"{V1}/projects/{project}/requests/{rid}/clarifications", json={"answers": {
        "hole_edge_offset": "10 mm", "hole_reference": "corner"}})
    assert pending.status_code == 200 and pending.json()["awaiting"] == "approval"

    plan = api.client.get(f"{V1}/projects/{project}/requests/{rid}/plan").json()
    assert plan["plan_hash"] and plan["plan"]["steps"] and plan["status"] == "awaiting_approval"

    done = api.client.post(f"{V1}/projects/{project}/requests/{rid}/approve", json={"plan_hash": plan["plan_hash"]})
    assert done.status_code == 200, done.text
    body = done.json()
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
    done = api.client.post(f"{V1}/projects/{project}/requests/{state['id']}/approve", json={}).json()
    text = json.dumps([state, done])
    assert str(tmp_path) not in text and "/home/" not in text and '"path"' not in text and '"file"' not in text


def test_a_stale_plan_hash_is_refused_and_nothing_runs(api: Api):
    project = api.project()
    state = api.to_approval(project)
    response = api.client.post(f"{V1}/projects/{project}/requests/{state['id']}/approve", json={"plan_hash": "0" * 64})
    assert response.status_code == 409 and response.json()["error"]["code"] == "APPROVAL_REQUIRED"
    assert api.client.get(f"{V1}/projects/{project}/requests/{state['id']}").json()["awaiting"] == "approval"
    assert api.adapter.recorded == []


def test_reject_ends_without_execution(api: Api):
    project = api.project()
    state = api.to_approval(project)
    done = api.client.post(f"{V1}/projects/{project}/requests/{state['id']}/reject", json={"reason": "no"}).json()
    assert done["status"] == "rejected" and api.adapter.recorded == []


def test_decisions_need_a_pending_question_or_approval(api: Api):
    project = api.project()
    state = api.to_approval(project)
    wrong = api.client.post(f"{V1}/projects/{project}/requests/{state['id']}/clarifications", json={"answers": {"x": "1"}})
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "CONFLICT"


def test_clarification_can_be_cancelled(api: Api):
    project = api.project()
    first = api.submit(project).json()
    done = api.client.post(f"{V1}/projects/{project}/requests/{first['id']}/clarifications", json={"answers": None}).json()
    assert done["status"] == "cancelled"


def test_a_request_is_invisible_in_another_project(api: Api):
    a, b = api.project("A"), api.project("B")
    rid = api.submit(a).json()["id"]
    for method, path in (("get", ""), ("get", "/plan"), ("get", "/artifacts")):
        response = getattr(api.client, method)(f"{V1}/projects/{b}/requests/{rid}{path}")
        assert response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND"
    assert api.client.get(f"{V1}/projects/{b}/requests").json()["items"] == []


def test_pagination_returns_items_and_cursor(api: Api):
    ids = sorted(api.project(f"P{i}") for i in range(3))
    first = api.client.get(f"{V1}/projects?limit=2").json()
    assert [p["id"] for p in first["items"]] == ids[:2] and first["next_cursor"] == ids[1]
    second = api.client.get(f"{V1}/projects?limit=2&cursor={first['next_cursor']}").json()
    assert [p["id"] for p in second["items"]] == ids[2:] and second["next_cursor"] is None


def test_system_routes_and_adapters(api: Api):
    assert api.client.get(f"{V1}/health").json()["status"] == "ok"
    diag = api.client.get(f"{V1}/diagnostics").json()
    assert diag["database"] == "ok" and diag["adapters"] == ["mock"]
    assert api.client.get(f"{V1}/adapters").json()["items"][0]["id"] == "mock"
    caps = api.client.get(f"{V1}/adapters/mock/capabilities").json()
    assert caps["adapter_id"] == "mock" and "create_box" in caps["operations"]
    unknown = api.client.get(f"{V1}/adapters/nope/capabilities")
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "ADAPTER_NOT_FOUND"


def test_jobs_are_stubbed_as_queued_with_a_c10_event(api: Api):
    project = api.project()
    job = api.client.post(f"{V1}/projects/{project}/jobs", json={}).json()
    assert job["status"] == "queued" and job["id"].startswith("job_")
    events = api.client.get(f"{V1}/projects/{project}/jobs/{job['id']}/events").json()["items"]
    assert [(e["sequence"], e["type"]) for e in events] == [(1, "queued")]
    assert api.client.get(f"{V1}/projects/{project}/jobs").json()["items"][0]["id"] == job["id"]
    other = api.project("other")
    assert api.client.get(f"{V1}/projects/{other}/jobs/{job['id']}").status_code == 404
