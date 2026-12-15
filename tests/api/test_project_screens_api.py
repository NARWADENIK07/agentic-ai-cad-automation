"""F18: revision diff, rollback, audit read, members, environment diagnostics and role in views."""

from __future__ import annotations

import pytest
from api_support import V1, Api, fcstd_bytes
from test_documents import upload

from backend.app.database.models import CadRevision


def make_head_differ(api: Api, project: str) -> tuple[str, str]:
    """r1 imported; r2 made by a second import path is not available, so copy r1 into r2 through rollback after r1 moves."""
    r1 = upload(api, project, "plate", fcstd_bytes()).json()["revision"]["revision_id"]
    # A rollback to head is refused, so first make a second revision by hand-promoting through the store.
    store = api.runtime.workspace / "store"
    from backend.app.repositories.revision_store import DbRevisionStore

    s = DbRevisionStore(api.runtime.session_factory, store, api.user_id)
    r2 = s.rollback_to(project, "plate", r1, actor=api.user_id).revision_id
    return r1, r2


def set_report(api: Api, revision_id: str, report: dict) -> None:
    with api.runtime.session_factory.begin() as session:
        session.get(CadRevision, revision_id).validation_report = report


def test_views_carry_the_callers_role(api: Api):
    project = api.project()
    assert api.client.get(f"{V1}/projects/{project}").json()["role"] == "owner"
    assert api.client.get(f"{V1}/projects").json()["items"][0]["role"] == "owner"
    upload(api, project, "plate", fcstd_bytes())
    assert (
        api.client.get(f"{V1}/projects/{project}/documents/plate").json()["role"]
        == "owner"
    )
    viewer = api.add_member(project, "v@example.test", "viewer")
    assert viewer.get(f"{V1}/projects/{project}").json()["role"] == "viewer"
    assert (
        viewer.get(f"{V1}/projects/{project}/documents").json()["items"][0]["role"]
        == "viewer"
    )


def test_diff_compares_stored_reports(api: Api):
    project = api.project()
    r1, r2 = make_head_differ(api, project)
    set_report(
        api,
        r1,
        {
            "status": "pass",
            "checks": [
                {
                    "id": "bbox_x",
                    "expected": 120,
                    "measured": 120.0,
                    "status": "pass",
                    "unit": "mm",
                },
                {"id": "hole_count", "expected": 4, "measured": 4, "status": "pass"},
            ],
        },
    )
    set_report(
        api,
        r2,
        {
            "status": "warn",
            "checks": [
                {
                    "id": "bbox_x",
                    "expected": 120,
                    "measured": 121.0,
                    "status": "fail",
                    "unit": "mm",
                },
                {"id": "hole_count", "expected": 4, "measured": 4, "status": "pass"},
                {
                    "id": "volume",
                    "expected": 1,
                    "measured": None,
                    "status": "unmeasured",
                },
            ],
        },
    )
    response = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/diff",
        params={"from": r1, "to": r2},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    changed = {c["id"]: c["changed"] for c in body["checks"]}
    assert changed == {"bbox_x": True, "hole_count": False, "volume": True}
    assert (
        body["parameters"] == "not_recorded"
        and body["from"]["number"] == 1
        and body["to"]["number"] == 2
    )
    missing = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/diff",
        params={"from": r1, "to": "rev_nope"},
    )
    assert missing.status_code == 404


def test_rollback_creates_a_new_revision_and_is_audited(api: Api):
    project = api.project()
    r1, r2 = make_head_differ(api, project)
    url = f"{V1}/projects/{project}/documents/plate/revisions/{r1}/rollback"
    assert api.client.post(url, json={"confirm_name": "wrong"}).status_code == 422
    assert (
        api.client.post(
            f"{V1}/projects/{project}/documents/plate/revisions/{r2}/rollback",
            json={"confirm_name": "plate"},
        ).json()["error"]["code"]
        == "INVALID_OPERATION"
    )  # already head
    done = api.client.post(
        url, json={"confirm_name": "plate"}, headers={"Idempotency-Key": "rb-1"}
    )
    assert done.status_code == 201, done.text
    assert (
        done.json()["revision"]["number"] == 3
        and done.json()["revision"]["kind"] == "rollback"
    )
    again = api.client.post(
        url, json={"confirm_name": "plate"}, headers={"Idempotency-Key": "rb-1"}
    )
    assert again.status_code == 200 and again.headers["Idempotent-Replay"] == "true"
    revisions = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions"
    ).json()["items"]
    assert [r["number"] for r in revisions] == [1, 2, 3]
    events = api.client.get(
        f"{V1}/projects/{project}/audit", params={"kind": "document.rollback"}
    ).json()["items"]
    assert (
        len(events) == 1
        and events[0]["data"]["rolled_back_to"] == r1
        and events[0]["actor"] == api.user_id
    )


@pytest.mark.parametrize(
    "role,allowed", [("viewer", False), ("reviewer", False), ("engineer", True)]
)
def test_rollback_needs_an_engineer(api: Api, role, allowed):
    project = api.project()
    r1, _ = make_head_differ(api, project)
    other = api.add_member(project, f"{role}@example.test", role)
    response = other.post(
        f"{V1}/projects/{project}/documents/plate/revisions/{r1}/rollback",
        json={"confirm_name": "plate"},
    )
    assert (response.status_code == 201) is allowed, response.text
    if not allowed:
        assert (
            response.status_code == 403
            and response.json()["error"]["code"] == "PERMISSION_DENIED"
        )


def test_audit_filters_pagination_and_roles(api: Api):
    project = api.project()
    r1, _ = make_head_differ(api, project)
    for key in ("a", "b", "c"):
        # three rollbacks need a non-head target each time
        head = api.client.get(f"{V1}/projects/{project}/documents/plate").json()[
            "head_revision_id"
        ]
        target = r1 if head != r1 else None
        assert target
        api.client.post(
            f"{V1}/projects/{project}/documents/plate/revisions/{target}/rollback",
            json={"confirm_name": "plate"},
            headers={"Idempotency-Key": key},
        )
    page1 = api.client.get(f"{V1}/projects/{project}/audit", params={"limit": 2}).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = api.client.get(
        f"{V1}/projects/{project}/audit",
        params={"limit": 2, "cursor": page1["next_cursor"]},
    ).json()
    assert {i["id"] for i in page1["items"]}.isdisjoint(i["id"] for i in page2["items"])
    stamps = [i["timestamp"] for i in page1["items"] + page2["items"]]
    assert stamps == sorted(stamps, reverse=True)
    none = api.client.get(
        f"{V1}/projects/{project}/audit", params={"actor": "usr_other"}
    ).json()
    assert none["items"] == []
    assert (
        api.client.get(
            f"{V1}/projects/{project}/audit",
            params={"until": "2000-01-01T00:00:00+00:00"},
        ).json()["items"]
        == []
    )
    viewer = api.add_member(project, "v@example.test", "viewer")
    assert viewer.get(f"{V1}/projects/{project}/audit").status_code == 403
    reviewer = api.add_member(project, "r@example.test", "reviewer")
    assert reviewer.get(f"{V1}/projects/{project}/audit").status_code == 200


def test_new_routes_hide_other_organizations(api: Api):
    project = api.project()
    r1, _ = make_head_differ(api, project)
    stranger = api.sign_in("stranger@example.test")
    base = f"{V1}/projects/{project}"
    assert stranger.get(f"{base}/audit").status_code == 404
    assert (
        stranger.get(
            f"{base}/documents/plate/revisions/diff", params={"from": r1, "to": r1}
        ).status_code
        == 404
    )
    assert (
        stranger.post(
            f"{base}/documents/plate/revisions/{r1}/rollback",
            json={"confirm_name": "plate"},
        ).status_code
        == 404
    )


def test_new_routes_need_authentication(api: Api):
    anon = api.anonymous()
    for method, url in (
        ("get", "/organization"),
        ("post", "/organization/members"),
        ("get", "/diagnostics/environment"),
        ("get", "/projects/prj_x/audit"),
    ):
        assert getattr(anon, method)(f"{V1}{url}").status_code == 401


def test_members_list_add_and_change_role(api: Api):
    org = api.client.get(f"{V1}/organization").json()
    assert org["role"] == "owner" and [m["email"] for m in org["members"]] == [
        "alice@example.test"
    ]
    bob = api.sign_in("bob@example.test")
    bob_id = bob.get(f"{V1}/auth/me").json()["id"]
    assert (
        api.client.post(
            f"{V1}/organization/members",
            json={"email": "nobody@example.test", "role": "viewer"},
        ).status_code
        == 404
    )
    assert (
        api.client.post(
            f"{V1}/organization/members",
            json={"email": "bob@example.test", "role": "wizard"},
        ).status_code
        == 422
    )
    added = api.client.post(
        f"{V1}/organization/members",
        json={"email": "BOB@example.test", "role": "viewer"},
    )
    assert (
        added.status_code == 201
        and {m["email"]: m["role"] for m in added.json()["members"]}["bob@example.test"]
        == "viewer"
    )
    assert (
        api.client.post(
            f"{V1}/organization/members",
            json={"email": "bob@example.test", "role": "viewer"},
        ).status_code
        == 409
    )
    changed = api.client.patch(
        f"{V1}/organization/members/{bob_id}", json={"role": "engineer"}
    )
    assert changed.status_code == 200
    # bob's first organization is his own personal one, so he sees himself as owner there
    assert bob.get(f"{V1}/organization").json()["role"] == "owner"


def join_only(api: Api, email: str, role: str):  # noqa: ANN201
    """A signed-in user whose only membership is ``role`` in alice's organization."""
    from sqlalchemy import delete

    from backend.app.database.models import Membership

    client = api.sign_in(email)
    uid = client.get(f"{V1}/auth/me").json()["id"]
    alice_org = api.client.get(f"{V1}/organization").json()["id"]
    with api.runtime.session_factory.begin() as session:
        session.execute(delete(Membership).where(Membership.user_id == uid))
        session.add(Membership(organization_id=alice_org, user_id=uid, role=role))
    return client, uid


@pytest.mark.parametrize("role", ["viewer", "reviewer", "engineer"])
def test_only_admins_manage_members(api: Api, role):
    client, uid = join_only(api, f"{role}@example.test", role)
    assert (
        client.get(f"{V1}/organization").status_code == 200
    )  # everyone reads the member list
    assert (
        client.post(
            f"{V1}/organization/members",
            json={"email": "alice@example.test", "role": "viewer"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{V1}/organization/members/{uid}", json={"role": "owner"}
        ).status_code
        == 403
    )
    assert client.get(f"{V1}/diagnostics/environment").status_code == 403


def test_admin_manages_members_but_not_owners_and_last_owner_stays(api: Api):
    admin, admin_id = join_only(api, "admin@example.test", "admin")
    api.sign_in("new@example.test")
    ok = admin.post(
        f"{V1}/organization/members",
        json={"email": "new@example.test", "role": "viewer"},
    )
    assert ok.status_code == 201
    assert (
        admin.post(
            f"{V1}/organization/members",
            json={"email": "alice@example.test", "role": "owner"},
        ).status_code
        == 409
    )
    assert (
        admin.patch(
            f"{V1}/organization/members/{api.user_id}", json={"role": "viewer"}
        ).status_code
        == 403
    )  # owner role: owners only
    last = api.client.patch(
        f"{V1}/organization/members/{api.user_id}", json={"role": "viewer"}
    )
    assert last.status_code == 409 and last.json()["error"]["code"] == "CONFLICT"
    assert (
        api.client.patch(
            f"{V1}/organization/members/usr_missing", json={"role": "viewer"}
        ).status_code
        == 404
    )


def test_environment_diagnostics_are_for_admins(api: Api, monkeypatch):
    import backend.app.api.v1.system as system

    monkeypatch.setattr(
        system,
        "_doctor_report",
        lambda: {
            "status": "READY",
            "failed_checks": 0,
            "warning_checks": 0,
            "checks": [{"id": "freecad", "name": "FreeCAD", "status": "PASS"}],
        },
    )
    assert api.client.get(f"{V1}/diagnostics/environment").json()["status"] == "READY"


def test_environment_report_shape_and_no_secret_keys():
    from backend.app.api.v1.system import _doctor_report

    report = _doctor_report()
    assert report["status"] in ("READY", "NOT READY") and report["checks"]
    assert all(
        set(c)
        <= {
            "id",
            "name",
            "status",
            "required",
            "version",
            "bundled_python_version",
            "executable",
            "message",
        }
        for c in report["checks"]
    )
