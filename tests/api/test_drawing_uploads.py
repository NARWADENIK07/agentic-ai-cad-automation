"""F34: an uploaded drawing read by a job, the list of uploaded drawings, and deleting one."""

from __future__ import annotations

import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from api_support import V1, Api
from test_drawings_api import PDF, REST, start, upload

from backend.app.database.models import AuditLog, Project
from backend.app.jobs import drawing_intake
from backend.app.jobs.store import JobStore
from backend.app.repositories.base import Scope
from backend.app.services.drawing_files import DrawingFiles, retain_until


def begin(api: Api, project: str, data: bytes = PDF, client=None, name="plate.pdf", **headers):  # noqa: ANN001, ANN201, ANN003  # fmt: skip
    return (client or api.client).post(
        f"{V1}/projects/{project}/drawings",
        params={"filename": name, "wait": "false"},
        content=data,
        headers={"Content-Type": "application/octet-stream", **headers},
    )


def job_of(api: Api, project: str, job_id: str, *, until=("completed", "failed", "cancelled")) -> dict:  # noqa: ANN001  # fmt: skip
    deadline = time.monotonic() + 15
    while True:
        job = api.client.get(f"{V1}/projects/{project}/jobs/{job_id}").json()
        if job["status"] in until:
            return job
        assert time.monotonic() < deadline, job
        time.sleep(0.02)


def ready(api: Api, project: str, **kwargs) -> dict:  # noqa: ANN003
    accepted = begin(api, project, **kwargs)
    assert accepted.status_code == 202, accepted.text
    assert (
        job_of(api, project, accepted.json()["job_id"], until=("completed",))["status"]
        == "completed"
    )
    return accepted.json()


def listed(api: Api, project: str, client=None, **params) -> dict:  # noqa: ANN001, ANN003
    response = (client or api.client).get(
        f"{V1}/projects/{project}/drawings", params=params
    )
    assert response.status_code == 200, response.text
    return response.json()


def remove(api: Api, project: str, drawing_id: str, client=None):  # noqa: ANN001, ANN201
    return (client or api.client).delete(
        f"{V1}/projects/{project}/drawings/{drawing_id}"
    )


def stored(api: Api) -> list[str]:
    return sorted(p.name for p in (api.runtime.workspace / "drawings").rglob("art_*"))


@pytest.fixture
def held(monkeypatch):  # noqa: ANN001, ANN201
    """The reading stops at the door until ``let_go`` is set."""

    class Held:
        reading, let_go = threading.Event(), threading.Event()

    real = drawing_intake.read_drawing

    def slow(data: bytes, *, name: str):  # noqa: ANN202
        Held.reading.set()
        assert Held.let_go.wait(15)
        return real(data, name=name)

    Held.reading.clear()
    Held.let_go.clear()
    monkeypatch.setattr(drawing_intake, "read_drawing", slow)
    yield Held
    Held.let_go.set()


# ---- the job ----------------------------------------------------------------------------------------


def test_a_job_reads_the_drawing_and_the_values_equal_the_direct_upload(api: Api):
    project = api.project()
    accepted = begin(api, project)
    assert accepted.status_code == 202
    body = accepted.json()
    assert body["status"] == "reading" and body["drawing_id"].startswith("art_")
    job = job_of(api, project, body["job_id"])
    assert job["kind"] == "drawing_intake" and job["status"] == "completed"
    assert job["request_id"] is None and job["result"]["drawing_id"] == body["drawing_id"]  # fmt: skip
    events = api.client.get(
        f"{V1}/projects/{project}/jobs/{body['job_id']}/events"
    ).json()["items"]
    assert [e["payload"]["node"] for e in events if e["type"] == "progress"] == ["read", "save"]  # fmt: skip
    by_job = api.client.get(
        f"{V1}/projects/{project}/drawings/{body['drawing_id']}"
    ).json()
    direct = upload(api, project)
    assert direct.status_code == 201  # unchanged for callers from before F34
    ids = {"id", "source_url"}
    assert {k: v for k, v in by_job.items() if k not in ids} == {
        k: v for k, v in direct.json().items() if k not in ids
    }
    assert by_job["places_shown"] is True
    assert len(by_job["items"]) == job["result"]["value_count"]
    assert str(api.runtime.workspace) not in accepted.text + str(job) + str(events)


def test_the_whole_way_from_a_job_upload_to_a_built_plate(api: Api):
    project = api.project()
    drawing = ready(api, project)
    view = start(api, project, drawing["drawing_id"])
    assert view["drawing_id"] == drawing["drawing_id"]
    assert view["drawing_deleted"] is False
    assert view["drawing_confirmation"]["places_shown"] is True
    confirm = [
        {"item_id": p["item_id"], "action": "accept"}
        for p in view["drawing_confirmation"]["pending"]
    ]
    api.post_settled(project, view["id"], "drawing-confirmations", {"confirmations": confirm})  # fmt: skip
    asked = api.post_settled(
        project, view["id"], "clarifications", {"answers": REST | {"hole_count": "4"}}
    )
    assert asked["awaiting"] == "approval" and api.adapter.recorded == []
    done = api.post_settled(project, view["id"], "approve")
    assert done["status"] == "completed"


def test_two_values_for_one_role_come_back_as_a_notice_and_nothing_is_planned(api: Api):
    project = api.project()
    view = start(api, project, upload(api, project).json()["id"])
    gate = view["drawing_confirmation"]
    length = next(p for p in gate["pending"] if p["field"] == "plate_length")
    other = next(
        i for i in gate["items"] if i["value_mm"] == 80.0 and i["kind"] == "length"
    )
    refused = api.post_settled(
        project,
        view["id"],
        "drawing-confirmations",
        {
            "confirmations": [
                {"item_id": length["item_id"], "action": "accept"},
                {"item_id": other["id"], "action": "accept", "field": "plate_length"},
            ]
        },
    )
    assert refused["awaiting"] == "drawing_confirmation"
    assert "Two different values" in refused["drawing_confirmation"]["notice"]
    assert refused["plan"] is None and refused["requirements"] == {}


@pytest.mark.parametrize("data", [b"", b"GIF89a....", b"%PDF-" + b"0" * (21 * 1024 * 1024)])  # fmt: skip
def test_a_file_that_is_no_drawing_is_refused_before_any_job(api: Api, data):
    project = api.project()
    response = begin(api, project, data)
    assert response.status_code == 422
    assert api.client.get(f"{V1}/projects/{project}/jobs").json()["items"] == []
    assert stored(api) == []


def test_a_failed_reading_keeps_its_reason_and_no_file(api: Api):
    project = api.project()
    accepted = begin(api, project, b"%PDF-1.4\n%%EOF").json()
    job = job_of(api, project, accepted["job_id"])
    assert job["status"] == "failed" and job["error"]["code"] == "INVALID_PARAMETERS"
    assert "PDF" in job["error"]["message"]
    assert stored(api) == [] and listed(api, project)["items"] == []
    request = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={"text": "x", "drawing_id": accepted["drawing_id"]},
    )
    assert request.status_code == 404


def test_a_reading_is_listed_cannot_be_deleted_or_used_and_can_be_stopped(
    api: Api, held
):
    project = api.project()
    accepted = begin(api, project).json()
    assert held.reading.wait(10)
    (entry,) = listed(api, project)["items"]
    assert entry["status"] == "reading" and entry["source_url"] is None
    assert remove(api, project, accepted["drawing_id"]).status_code == 409
    use = {"text": "x", "drawing_id": accepted["drawing_id"]}
    assert (
        api.client.post(f"{V1}/projects/{project}/requests", json=use).status_code
        == 404
    )
    stop = api.client.post(f"{V1}/projects/{project}/jobs/{accepted['job_id']}/cancel")
    assert stop.status_code in (200, 202)
    held.let_go.set()
    assert job_of(api, project, accepted["job_id"])["status"] == "cancelled"
    assert stored(api) == [] and listed(api, project)["items"] == []


def test_a_reading_stopped_while_it_waits_in_the_queue_leaves_no_file(api: Api, held):
    project = api.project()
    begin(api, project), begin(api, project)  # both workers are busy
    waiting = begin(api, project).json()
    before = [n for n in stored(api) if n.startswith(waiting["drawing_id"])]
    assert before
    api.client.post(f"{V1}/projects/{project}/jobs/{waiting['job_id']}/cancel")
    assert job_of(api, project, waiting["job_id"])["status"] == "cancelled"
    assert not [n for n in stored(api) if n.startswith(waiting["drawing_id"])]


def test_a_reading_that_ends_after_its_time_limit_is_not_kept(
    api: Api, held, monkeypatch
):
    from backend.app.services import drawings

    monkeypatch.setattr(drawings, "READ_TIMEOUT_SECONDS", 0.2)
    project = api.project()
    accepted = begin(api, project).json()
    assert held.reading.wait(10)
    time.sleep(0.3)
    held.let_go.set()
    job = job_of(api, project, accepted["job_id"])
    assert job["status"] == "failed" and job["error"]["code"] == "EXECUTION_TIMEOUT"
    assert stored(api) == []


def test_a_reading_cut_off_by_a_server_stop_is_failed_and_can_be_deleted(api: Api):
    project = api.project()
    drawing = ready(api, project)["drawing_id"]
    scope = Scope(api.user_id, project)
    (api.runtime.workspace / "drawings" / project / f"{drawing}.json").unlink()
    (entry,) = listed(api, project)["items"]
    assert entry["status"] == "failed" and entry["name"] == "plate.pdf"
    assert remove(api, project, drawing).status_code == 204
    assert not DrawingFiles(api.runtime, scope).exists(drawing) and stored(api) == []


def test_the_same_key_gives_the_same_reading_and_another_file_is_a_conflict(api: Api):
    project = api.project()
    key = {"Idempotency-Key": "upload-1"}
    first = begin(api, project, **key)
    again = begin(api, project, **key)
    assert first.status_code == 202 and again.status_code == 200
    assert again.headers["Idempotent-Replay"] == "true" and again.json() == first.json()
    assert begin(api, project, PDF + b"\n", **key).status_code == 409
    job_of(api, project, first.json()["job_id"])
    assert len(listed(api, project)["items"]) == 1


# ---- the list ---------------------------------------------------------------------------------------


def test_the_list_is_newest_first_in_pages_and_reads_drawings_from_before_f34(api: Api):
    project = api.project()
    old = upload(api, project, name="old.pdf").json()["id"]
    folder = api.runtime.workspace / "drawings" / project
    (folder / f"{old}.meta.json").unlink()  # F25 stored none
    past = (datetime.now(UTC) - timedelta(days=3)).timestamp()
    os.utime(folder / f"{old}.pdf", (past, past))
    second = upload(api, project, name="second.pdf").json()["id"]
    third = ready(api, project, name="../../third<b>.pdf")["drawing_id"]
    whole = listed(api, project)
    assert [i["id"] for i in whole["items"]] == [third, second, old]
    assert [i["status"] for i in whole["items"]] == ["ready"] * 3
    assert whole["items"][2]["name"] == "old.pdf"  # from the interpretation
    assert whole["items"][0]["name"] == "third" + "b.pdf"  # a label, no path, no tag
    assert whole["retention_days"] is None and whole["next_cursor"] is None
    assert all(i["retain_until"] is None for i in whole["items"])
    page = listed(api, project, limit=2)
    assert [i["id"] for i in page["items"]] == [third, second]
    rest = listed(api, project, limit=2, cursor=page["next_cursor"])
    assert [i["id"] for i in rest["items"]] == [old] and rest["next_cursor"] is None
    assert str(api.runtime.workspace) not in str(whole)


def test_retain_until_is_stored_when_the_project_sets_a_retention(api: Api):
    project = api.project()
    with api.runtime.session_factory.begin() as session:
        session.get(Project, project).retention_days = 30
    upload(api, project), ready(api, project)
    page = listed(api, project)
    assert page["retention_days"] == 30 and len(page["items"]) == 2
    for item in page["items"]:
        kept = datetime.fromisoformat(item["retain_until"]) - datetime.fromisoformat(
            item["uploaded_at"]
        )
        assert kept == timedelta(days=30)


def test_retention_date_is_computed_from_the_days_and_absent_without_them():
    at = datetime(2026, 2, 27, 12, tzinfo=UTC)
    assert retain_until(at, 3) == "2026-03-02T12:00:00+00:00"
    assert retain_until(at, None) is None


# ---- delete -----------------------------------------------------------------------------------------


def test_a_drawing_a_request_waits_for_is_kept_and_later_the_values_stay(api: Api):
    project = api.project()
    drawing = upload(api, project).json()["id"]
    view = start(api, project, drawing)
    refused = remove(api, project, drawing)
    assert refused.status_code == 409 and "request" in refused.json()["error"]["message"]  # fmt: skip
    confirm = [
        {"item_id": p["item_id"], "action": "accept"}
        for p in view["drawing_confirmation"]["pending"]
    ]
    after = api.post_settled(project, view["id"], "drawing-confirmations", {"confirmations": confirm})  # fmt: skip
    assert after["awaiting"] == "clarification"
    assert remove(api, project, drawing).status_code == 204
    gone = api.client.get(f"{V1}/projects/{project}/requests/{view['id']}").json()
    assert gone["drawing_id"] == drawing and gone["drawing_deleted"] is True
    assert gone["requirements"]["plate_length"]["value"] == 120.0
    assert api.client.get(f"{V1}/projects/{project}/drawings/{drawing}/source").status_code == 404  # fmt: skip
    assert remove(api, project, drawing).status_code == 404
    with api.runtime.session_factory() as session:
        (entry,) = [a for a in session.query(AuditLog) if a.kind == "drawing_upload.deleted"]  # fmt: skip
    assert entry.actor == api.user_id and entry.data["drawing_id"] == drawing


def test_a_cancelled_request_lets_its_drawing_go(api: Api):
    project = api.project()
    drawing = upload(api, project).json()["id"]
    view = start(api, project, drawing)
    api.post_settled(project, view["id"], "drawing-confirmations", {"confirmations": None})  # fmt: skip
    assert remove(api, project, drawing).status_code == 204


def test_a_request_without_a_drawing_says_so(api: Api):
    view = api.submit_settled(api.project())
    assert view["drawing_id"] is None and view["drawing_deleted"] is False


def test_who_may_list_and_delete(api: Api):
    first, second = api.project("One"), api.project("Two")
    drawing = upload(api, first).json()["id"]
    viewer = api.add_member(first, "viewer@example.test", "viewer")
    reviewer = api.add_member(first, "reviewer@example.test", "reviewer")
    engineer = api.add_member(first, "engineer@example.test", "engineer")
    bob = api.sign_in("bob@example.test")
    bobs = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    for reader in (viewer, reviewer, engineer):
        assert [i["id"] for i in listed(api, first, reader)["items"]] == [drawing]
    for reader in (viewer, reviewer):
        assert remove(api, first, drawing, reader).status_code == 403
        assert begin(api, first, client=reader).status_code == 403
    assert bob.get(f"{V1}/projects/{first}/drawings").status_code == 404
    assert begin(api, first, client=bob).status_code == 404
    assert listed(api, bobs, bob)["items"] == [] == listed(api, second)["items"]
    for client, project in ((bob, first), (bob, bobs), (api.client, second)):
        assert remove(api, project, drawing, client).status_code == 404
    assert remove(api, first, "art_..", api.client).status_code in (404, 422)
    assert [i["id"] for i in listed(api, first)["items"]] == [drawing]
    assert remove(api, first, drawing, engineer).status_code == 204


def test_a_job_that_cannot_be_made_leaves_no_file(api: Api, monkeypatch):
    def broken(*_a, **_k):  # noqa: ANN002, ANN003, ANN202
        raise RuntimeError("no database")

    project = api.project()
    monkeypatch.setattr(JobStore, "create", broken)
    assert begin(api, project).status_code == 500
    assert stored(api) == []
