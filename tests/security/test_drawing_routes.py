"""F33: object-level authorization of every drawing route, with a real drawing behind the ids.

The all-routes sweeps (``tests/api/test_auth.py``, ``test_cross_project.py``) call these routes too, but their ``plate``
is no drawing. Here every id is real, so a 404 comes from the authorization and not from a missing object. The list
of routes is compared with the OpenAPI schema: a new drawing route that is not in it fails this file.
"""

from __future__ import annotations

from typing import Any

import pytest
import test_auth
import test_cross_project
from api_support import V1
from drawing_support import Shop, body

from backend.app.api.v1.schemas import DrawingSheetCreate, ExportBody, RollbackBody
from engineering.drawing_engine.layout_patch import LayoutPatch

BASE = "/api/v1/projects/{project_id}/documents/{name}"
# Route -> does it use the part or the drawing.
OWN = {
    ("get", f"{BASE}/drawing-options"): "plate",
    ("post", f"{BASE}/drawing-sheets"): "plate",
    ("get", f"{BASE}/sheet"): "plate_drw",
    ("get", f"{BASE}/sheet/preview.svg"): "plate_drw",
    ("put", f"{BASE}/layout"): "plate_drw",
}
SHARED = {  # older routes that now serve drawings
    ("get", BASE): "plate_drw",
    ("get", f"{BASE}/inspect"): "plate_drw",
    ("get", f"{BASE}/revisions"): "plate_drw",
    ("post", f"{BASE}/export"): "plate_drw",
    ("get", f"{BASE}/exports/{{export_id}}/download"): "plate_drw",
    ("get", f"{BASE}/revisions/{{revision_id}}/download"): "plate_drw",
    ("post", f"{BASE}/revisions/{{revision_id}}/rollback"): "plate_drw",
    ("get", "/api/v1/projects/{project_id}/jobs/{job_id}"): "plate_drw",
    ("get", "/api/v1/projects/{project_id}/jobs/{job_id}/events"): "plate_drw",
    ("post", "/api/v1/projects/{project_id}/jobs/{job_id}/cancel"): "plate_drw",
}
MODELS = {
    "drawing-sheets": DrawingSheetCreate,
    "layout": LayoutPatch,
    "export": ExportBody,
    "rollback": RollbackBody,
}


class World:
    """alice's drawing with two revisions, an export and its job; bob with a project of his own."""

    def __init__(self, tmp_path) -> None:
        self.shop = shop = Shop(tmp_path)
        self.api, self.project = shop.api, shop.project
        first = shop.drawing()
        self.first, self.job = first["result"]["revision_id"], first["id"]
        out = shop.client.put(
            f"{shop.documents}/plate_drw/layout",
            json={"base_revision_id": self.first, "notes": ["Changed by alice."]},
        )
        self.head = shop.finished(out.json()["job_id"])["result"]["revision_id"]
        self.export = shop.client.post(
            f"{shop.documents}/plate_drw/export", json={"format": "PDF"}
        ).json()["export_id"]
        self.bob = self.api.sign_in("bob@example.test")
        self.bobs = self.bob.post(f"{V1}/projects", json={"name": "x"}).json()["id"]
        self.other = self.api.project("second of alice")

    def send(self, client, method: str, path: str, project: str, name: str) -> Any:
        url = (
            path.replace("{project_id}", project)
            .replace("{name}", name)
            .replace("{revision_id}", self.first)
            .replace("{export_id}", self.export)
            .replace("{job_id}", self.job)
        )
        bodies = {
            "drawing-sheets": body(drawing_name="stolen"),
            "layout": {"base_revision_id": self.head, "notes": ["stolen"]},
            "export": {"format": "PDF"},
            "rollback": {"confirm_name": name},
        }
        payload = bodies.get(path.rsplit("/", 1)[-1]) if method != "get" else None
        return client.request(method.upper(), url, json=payload)

    def state(self) -> tuple:
        root = self.api.runtime.workspace
        files = sorted(p.as_posix() for p in root.rglob("*") if p.is_file())
        client, project = self.api.client, f"{V1}/projects/{self.project}"
        return (
            files,
            client.get(f"{project}/documents").json(),
            client.get(f"{project}/jobs").json(),
            len(self.shop.made),
        )


@pytest.fixture
def world(tmp_path):
    made = World(tmp_path)
    yield made
    made.api.runtime.close()


def _paths(world) -> dict:
    return world.api.app.openapi()["paths"]


def test_the_list_of_drawing_routes_is_complete(world) -> None:
    paths = _paths(world)
    tagged = {
        (method, path)
        for path, operations in paths.items()
        for method, operation in operations.items()
        if "Drawing sheets" in operation.get("tags", [])
    }
    assert tagged == set(OWN)
    for method, path in SHARED:
        assert method in paths[path], path


def test_both_sweeps_call_every_drawing_route_with_a_valid_body(world) -> None:
    """A body that does not fit its schema would be a 422 before the authorization is looked at."""
    for sweep in (test_auth.openapi_routes(world.api), test_cross_project.routes(world.api)):  # fmt: skip
        assert set(OWN) | set(SHARED) <= set(sweep)
    for method, path in {**OWN, **SHARED}:
        model = MODELS.get(path.rsplit("/", 1)[-1])
        if method != "get" and model is not None:
            for body_for in (test_auth.body_for, test_cross_project.body_for):
                model.model_validate(body_for(path))


def test_the_owner_reaches_every_route(world) -> None:
    """The ids are real: what follows is refused because of who asks."""
    for (method, path), name in {**OWN, **SHARED}.items():
        out = world.send(world.api.client, method, path, world.project, name)
        assert out.status_code in (200, 201, 202, 409), (path, out.text)
        if out.status_code == 409:  # a finished job cannot be cancelled
            assert path.endswith("/cancel")
        if out.status_code == 202 and "job_id" in out.json():
            world.shop.finished(out.json()["job_id"])


def test_nobody_else_reaches_any_route(world) -> None:
    before = world.state()
    secrets = (world.first, world.head, world.export, world.job, "alice", "SAMPLE-001")
    anonymous = world.api.anonymous()
    for (method, path), name in {**OWN, **SHARED}.items():
        out = world.send(anonymous, method, path, world.project, name)
        assert out.status_code == 401, (path, out.text)
        assert out.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

        hidden = world.send(world.bob, method, path, world.project, name)
        never = world.send(world.bob, method, path, "proj_" + "0" * 32, name)
        own = world.send(world.bob, method, path, world.bobs, name)
        # alice herself, with the ids of one project through another of her projects
        wrong = world.send(world.api.client, method, path, world.other, name)
        for answer in (hidden, never, own, wrong):
            assert answer.status_code == 404, (path, answer.text)
            assert answer.headers["content-type"].startswith("application/json")
            assert not [s for s in secrets if s in answer.text], (path, answer.text)
        # bob cannot tell alice's project from one that never existed
        same = ("code", "message", "retryable")
        a, b = hidden.json()["error"], never.json()["error"]
        assert {k: a[k] for k in same} == {k: b[k] for k in same}, path
        assert a["code"] == "NOT_FOUND"
    assert world.state() == before


@pytest.mark.parametrize(
    "bad", ["../plate_drw", "..%2F..%2Fetc%2Fpasswd", "%00", "plate_drw%00", "a" * 300]
)
def test_a_name_that_is_a_path_reaches_nothing(world, bad) -> None:
    before = world.state()
    for method, path in OWN:
        out = world.send(world.api.client, method, path, world.project, bad)
        assert out.status_code in (404, 405, 422), (path, out.status_code)
        assert "passwd" not in out.text and "Traceback" not in out.text
    for route in ("sheet", "sheet/preview.svg"):
        url = f"{world.shop.documents}/plate_drw/{route}?revision={bad[:48]}"
        assert world.api.client.get(url).status_code in (404, 422)
    assert world.state() == before
