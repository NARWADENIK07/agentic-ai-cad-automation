"""F22 through the API on real FreeCAD (marker ``freecad``): export, re-import as geometry only, corrupt files."""

from __future__ import annotations

import hashlib
import shutil
import uuid

import pytest
from api_support import V1, Api

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad
OCTET = {"Content-Type": "application/octet-stream"}


@pytest.fixture
def world():
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    maker = PrimitiveExecutor(root / "build", timeout_seconds=120)
    run(maker, "add_hole", hole_params(), build_plate(maker), "holed")
    plate = maker._document_path("holed").read_bytes()
    api = Api(
        root / "api",
        adapter=FreeCADAdapter(),
        default_adapter="freecad",
        max_upload_bytes=8 * 1024 * 1024,
    )
    project = api.project()
    up = api.client.post(
        f"{V1}/projects/{project}/documents/plate/import?adapter_id=freecad",
        content=plate,
        headers=OCTET,
    )
    assert up.status_code == 201, up.text
    yield api, project
    api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def url(project: str, name: str) -> str:
    return f"{V1}/projects/{project}/documents/{name}"


@pytest.mark.parametrize("fmt", ["STEP", "IGES", "STL"])
def test_flagship_plate_exports_and_the_app_confirms_the_round_trip(world, fmt):
    api, project = world
    response = api.client.post(f"{url(project, 'plate')}/export", json={"format": fmt})
    assert response.status_code == 200, response.text
    body = response.json()
    rt = body["round_trip"]
    assert rt["status"] == "pass" and rt["mesh"] is (fmt == "STL")
    assert rt["after"]["solid_count"] == 1 and rt["after"]["size_mm"] == pytest.approx(
        [120, 80, 10], abs=0.01
    )
    content = api.client.get(body["download_url"]).content
    assert hashlib.sha256(content).hexdigest() == body["sha256"] and len(content) > 100


def test_exported_step_comes_back_as_geometry_only_with_recognized_holes(world):
    api, project = world
    exported = api.client.post(
        f"{url(project, 'plate')}/export", json={"format": "STEP"}
    ).json()
    step = api.client.get(exported["download_url"]).content
    response = api.client.post(
        f"{url(project, 'copy')}/import?format=step&adapter_id=freecad",
        content=step,
        headers=OCTET,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (
        body["provenance"]["feature_history"] == "none"
        and body["provenance"]["source_format"] == "STEP"
    )
    kinds = [f["type"] for f in body["recognized"]["features"]]
    assert kinds.count("hole") == 4 and kinds.count("extrusion") == 1
    assert all(
        f["origin"] == "recognized_not_original" for f in body["recognized"]["features"]
    )
    stored = api.client.get(f"{url(project, 'copy')}/inspect").json()
    assert stored["provenance"]["feature_history"] == "none"
    # and it can be exported again, still honestly
    again = api.client.post(f"{url(project, 'copy')}/export", json={"format": "IGES"})
    assert again.status_code == 200 and again.json()["round_trip"]["status"] == "pass"


@pytest.mark.parametrize(
    "content", [b"ISO-10303-21;\nHEADER;\ntruncated", b"not a step file at all"]
)
def test_a_corrupt_step_is_import_failed_with_no_revision_and_no_document(
    world, content
):
    api, project = world
    response = api.client.post(
        f"{url(project, 'bad')}/import?format=step&adapter_id=freecad",
        content=content,
        headers=OCTET,
    )
    assert (
        response.status_code == 422
        and response.json()["error"]["code"] == "IMPORT_FAILED"
    )
    assert api.client.get(url(project, "bad")).status_code == 404
    assert [
        d["name"]
        for d in api.client.get(f"{V1}/projects/{project}/documents").json()["items"]
    ] == ["plate"]


def test_resolve_on_an_imported_step_reports_no_history_instead_of_guessing(world):
    from backend.app.services.changes import ChangeService

    api, project = world
    exported = api.client.post(
        f"{url(project, 'plate')}/export", json={"format": "STEP"}
    ).json()
    step = api.client.get(exported["download_url"]).content
    assert (
        api.client.post(
            f"{url(project, 'copy')}/import?format=step&adapter_id=freecad",
            content=step,
            headers=OCTET,
        ).status_code
        == 201
    )
    found = ChangeService(api.runtime, api.user_id).resolve(project, "copy", "diameter")
    assert (
        found["feature_history"] == "none"
        and found["matches"] == []
        and found["available"] == []
    )
    assert (
        ChangeService(api.runtime, api.user_id).resolve(project, "plate", "diameter")[
            "feature_history"
        ]
        == "full"
    )
