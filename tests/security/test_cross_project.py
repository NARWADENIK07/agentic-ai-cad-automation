"""F30: object-level authorization. Real ids of one organization used through another organization's project.

``tests/api/test_auth.py`` sweeps every route with made-up sub-ids, so a 404 there could come from the missing id and not
from the authorization check. Here alice owns real objects (request, job, document, revision, workflow) and bob, who has
his own project, asks for them by their real ids, through his project and through hers. Every answer must be the same
`NOT_FOUND` that an id which never existed gets, and nothing of alice's data may appear in any body.
"""

from __future__ import annotations

from typing import Any

import pytest
from api_support import V1, Api, fcstd_bytes
from workflows_support import body_from_request, finished_flagship

BODIES: dict[str, Any] = {
    "approve": {"plan_hash": "x" * 16},
    "reject": {},
    "clarifications": {"answers": {}},
    "edit": {"answers": {"a": "b"}},
    "export": {"format": "FCStd"},
    "rollback": {"confirm_name": "plate"},
    "dry-run": {"values": {}},
    "runs": {"values": {}},
    "macro": {"values": {}},
    "search": {"query": "x"},
    "layout": {"base_revision_id": "rev_x", "notes": ["x"]},
    "drawing-sheets": {
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "views": [
            {
                "id": "top",
                "kind": "orthographic",
                "direction": "top",
                "show_hidden": False,
            }
        ],
    },
}
SKIP_SUFFIX = (
    "/import",
)  # raw upload routes are covered by the sweeps in tests/api/test_auth.py


class World:
    """Alice's real objects and the id substitution table."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self.project = api.project("alice-plates")
        self.request_id = finished_flagship(api, self.project)
        view = api.client.get(
            f"{V1}/projects/{self.project}/requests/{self.request_id}"
        ).json()
        self.job_id = view["job_id"]
        uploaded = api.client.post(
            f"{V1}/projects/{self.project}/documents/plate/import",
            content=fcstd_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert uploaded.status_code == 201, uploaded.text
        self.document = "plate"
        self.revision_id = uploaded.json()["revision"]["revision_id"]
        created = api.client.post(
            f"{V1}/projects/{self.project}/workflows",
            json=body_from_request(api, self.project, self.request_id),
        )
        assert created.status_code in (200, 201), created.text
        self.workflow_id = created.json()["id"]
        self.bob = api.sign_in("bob@example.test")
        self.bob_project = self.bob.post(
            f"{V1}/projects", json={"name": "bobs"}
        ).json()["id"]
        self.alice_ids = {
            self.project,
            self.request_id,
            self.job_id,
            self.revision_id,
            self.workflow_id,
        }

    def fill(self, path: str, project: str) -> str:
        return (
            path.replace("{project_id}", project)
            .replace("{request_id}", self.request_id)
            .replace("{job_id}", self.job_id)
            .replace("{revision_id}", self.revision_id)
            .replace("{name}", self.document)
            .replace("{workflow_id}", self.workflow_id)
            .replace("{adapter_id}", "mock")
            .replace("{artifact_id}", "art_" + "0" * 32)
            .replace("{change_id}", "chg_" + "0" * 32)
            .replace("{drawing_id}", "art_" + "0" * 32)
            .replace("{document_id}", "art_" + "0" * 32)
            .replace("{batch_id}", "bat_" + "0" * 32)
            .replace("{rule_pack_id}", "art_" + "0" * 32)
            .replace("{export_id}", "art_" + "0" * 32)
        )


def body_for(path: str) -> dict | None:
    last = path.rstrip("/").split("/")[-1]
    return BODIES.get(last)


def routes(api: Api) -> list[tuple[str, str]]:
    return [
        (m, p)
        for p, ops in api.app.openapi()["paths"].items()
        for m in ops
        if m in {"get", "post", "put", "delete", "patch"}
    ]


@pytest.fixture
def world(api: Api) -> World:
    return World(api)


def test_alices_objects_exist_for_alice(world: World):
    """Sanity: the ids really are valid for their owner, so a 404 for bob means the check, not a bad id."""
    c, p = world.api.client, world.project
    assert c.get(f"{V1}/projects/{p}/requests/{world.request_id}").status_code == 200
    assert c.get(f"{V1}/projects/{p}/jobs/{world.job_id}").status_code == 200
    assert c.get(f"{V1}/projects/{p}/documents/{world.document}").status_code == 200
    assert c.get(f"{V1}/projects/{p}/workflows/{world.workflow_id}").status_code == 200


@pytest.mark.parametrize("through", ["alices_project", "bobs_project"])
def test_real_ids_of_another_organization_are_not_found_on_every_get(
    world: World, through: str
):
    project = world.project if through == "alices_project" else world.bob_project
    checked = 0
    for method, path in routes(world.api):
        if (
            method != "get"
            or "{project_id}" not in path
            or any(path.endswith(s) for s in SKIP_SUFFIX)
        ):
            continue
        if (
            not any(
                t in path
                for t in (
                    "{request_id}",
                    "{job_id}",
                    "{revision_id}",
                    "{name}",
                    "{workflow_id}",
                )
            )
            and through == "bobs_project"
        ):
            continue  # a project-level list through bob's own project is bob's own data
        url = world.fill(path, project)
        response = world.bob.get(url)
        assert response.status_code in (404, 405), (
            url,
            response.status_code,
            response.text[:200],
        )
        if response.status_code == 404:
            code = response.json()["error"]["code"]
            # through alice's project the project itself is hidden; through bob's own project a missing object may use its kind's code
            assert code == "NOT_FOUND" or (
                through == "bobs_project" and code in ("DOCUMENT_NOT_FOUND",)
            ), (url, code)
        for secret in (world.request_id, world.job_id, world.revision_id):
            assert (
                secret not in response.text
                or through == "bobs_project"
                and secret in url
            ), (url, "id echoed")
        assert "alice" not in response.text.lower(), url
        checked += 1
    assert checked >= 12


def test_actions_on_another_organizations_objects_change_nothing(world: World):
    before = world.api.client.get(
        f"{V1}/projects/{world.project}/documents/{world.document}/revisions"
    ).json()["items"]
    for through in (world.project, world.bob_project):
        for method, path in routes(world.api):
            if (
                method == "get"
                or "{project_id}" not in path
                or any(path.endswith(s) for s in SKIP_SUFFIX)
            ):
                continue
            if (
                path.endswith("/projects/{project_id}")
                or path.endswith("/members")
                or "/bridge" in path
            ):
                continue
            if through == world.bob_project and not any(
                t in path
                for t in (
                    "{request_id}",
                    "{job_id}",
                    "{revision_id}",
                    "{name}",
                    "{workflow_id}",
                )
            ):
                continue  # a project-level action in bob's own project is bob's own business
            url = world.fill(path, through)
            response = world.bob.request(
                method.upper(),
                url,
                json=body_for(path) if method in ("post", "put", "patch") else None,
            )
            assert response.status_code in (404, 405, 422), (
                method,
                url,
                response.status_code,
                response.text[:200],
            )
    after = world.api.client.get(
        f"{V1}/projects/{world.project}/documents/{world.document}/revisions"
    ).json()["items"]
    assert [r["id"] for r in after] == [r["id"] for r in before]
    assert (
        world.api.client.get(
            f"{V1}/projects/{world.project}/workflows/{world.workflow_id}"
        ).status_code
        == 200
    )
    assert (
        world.api.client.get(
            f"{V1}/projects/{world.project}/requests/{world.request_id}"
        ).json()["status"]
        == "completed"
    )


def test_a_missing_id_and_a_foreign_id_look_the_same(world: World):
    """No oracle: bob cannot tell 'exists in another organization' from 'never existed'."""
    c = world.bob
    for kind, real, fake in (
        ("requests", world.request_id, "req_" + "0" * 32),
        ("jobs", world.job_id, "job_" + "0" * 32),
    ):
        a = c.get(f"{V1}/projects/{world.bob_project}/{kind}/{real}")
        b = c.get(f"{V1}/projects/{world.bob_project}/{kind}/{fake}")
        assert a.status_code == b.status_code == 404
        assert a.json()["error"]["code"] == b.json()["error"]["code"]
        assert set(a.json()["error"]) == set(b.json()["error"])
    a = c.get(
        f"{V1}/projects/{world.project}/requests/{world.request_id}"
    )  # alice's real project id
    b = c.get(
        f"{V1}/projects/proj_{'0' * 32}/requests/{world.request_id}"
    )  # a project id that never existed
    assert a.status_code == b.status_code == 404
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "NOT_FOUND"


def test_every_route_with_a_project_parameter_is_in_the_sweep(world: World):
    """A new route that takes an id this file cannot fill fails here, so it is not silently skipped."""
    known = {
        "{project_id}",
        "{request_id}",
        "{job_id}",
        "{revision_id}",
        "{name}",
        "{workflow_id}",
        "{adapter_id}",
        "{artifact_id}",
        "{change_id}",
        "{drawing_id}",
        "{document_id}",
        "{batch_id}",
        "{rule_pack_id}",
        "{export_id}",
        "{device_id}",
        "{user_id}",
        "{token_id}",
    }  # the last three are user-level routes with their own tests: below, and test_assistant_tokens.py
    import re

    unknown = {
        (m, p, t)
        for m, p in routes(world.api)
        for t in re.findall(r"\{[a-z_]+\}", p)
        if t not in known
    }
    assert not unknown, (
        f"routes with parameters the sweep cannot fill: {sorted(unknown)}"
    )


def test_bob_cannot_revoke_or_see_alices_bridge_device(world: World):
    from datetime import UTC, datetime, timedelta

    from backend.app.database.models import BridgeDevice

    device_id = "dev_" + "a" * 28
    with world.api.runtime.session_factory.begin() as session:
        session.add(
            BridgeDevice(
                id=device_id,
                user_id=world.api.user_id,
                name="alice-pc",
                secret_hash="f" * 64,
                expires_at=(datetime.now(UTC) + timedelta(days=30)).isoformat(),
            )
        )
    assert device_id in str(world.api.client.get(f"{V1}/bridge/devices").json())
    assert device_id not in str(world.bob.get(f"{V1}/bridge/devices").json())
    gone = world.bob.delete(f"{V1}/bridge/devices/{device_id}")
    assert gone.status_code == 404, gone.text
    never = world.bob.delete(f"{V1}/bridge/devices/dev_{'b' * 28}")
    assert (
        never.status_code == gone.status_code
        and never.json()["error"]["code"] == gone.json()["error"]["code"]
    )
    with world.api.runtime.session_factory() as session:
        assert session.get(BridgeDevice, device_id).revoked_at is None


def test_bob_cannot_change_roles_in_alices_organization(world: World):
    me = world.api.client.get(f"{V1}/organization").json()
    alice = world.api.user_id
    reply = world.bob.patch(
        f"{V1}/organization/members/{alice}", json={"role": "viewer"}
    )
    assert reply.status_code in (403, 404), reply.text
    after = world.api.client.get(f"{V1}/organization").json()
    assert after == me, "alice's organization changed"


def test_a_viewer_cannot_promote_themselves_or_add_members(world: World):
    from sqlalchemy import delete

    from backend.app.database.models import Membership, Project

    viewer = world.api.add_member(world.project, "carol@example.test", "viewer")
    carol = viewer.get(f"{V1}/auth/me").json()["id"]
    with (
        world.api.runtime.session_factory.begin() as session
    ):  # /organization acts on the caller's first membership (F18 issue), so leave only alice's
        alices_org = session.get(Project, world.project).organization_id
        session.execute(
            delete(Membership).where(
                Membership.user_id == carol, Membership.organization_id != alices_org
            )
        )
    assert (
        viewer.patch(
            f"{V1}/organization/members/{carol}", json={"role": "owner"}
        ).status_code
        == 403
    )
    assert (
        viewer.post(
            f"{V1}/organization/members",
            json={"email": "bob@example.test", "role": "owner"},
        ).status_code
        == 403
    )
    roles = {
        m["user_id"] if "user_id" in m else m.get("id"): m["role"]
        for m in world.api.client.get(f"{V1}/organization").json()["members"]
    }
    assert roles.get(carol) == "viewer"
