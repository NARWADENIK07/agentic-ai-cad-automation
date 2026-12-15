"""F22: geometry import and conversion export through the API (ConversionMock, no FreeCAD)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from api_support import V1, Api, fcstd_bytes
from conversion_support import IGES_BYTES, STEP_BYTES, ConversionMock

OCTET = {"Content-Type": "application/octet-stream"}


@pytest.fixture
def world(tmp_path: Path):  # noqa: ANN201
    adapter = ConversionMock(tmp_path / "exports")
    api = Api(tmp_path, adapter=adapter)
    project = api.project()
    yield api, project, adapter
    api.runtime.close()


def doc_url(project: str, name: str = "part") -> str:
    return f"{V1}/projects/{project}/documents/{name}"


def upload(
    api: Api,
    project: str,
    body: bytes,
    fmt: str = "step",
    name: str = "part",
    client=None,
):  # noqa: ANN001, ANN201
    return (client or api.client).post(
        f"{doc_url(project, name)}/import?format={fmt}", content=body, headers=OCTET
    )


def test_step_import_is_a_history_free_first_revision_with_labelled_guesses(world):
    api, project, _ = world
    response = upload(api, project, STEP_BYTES)
    assert response.status_code == 201, response.text
    body = response.json()
    assert (
        body["provenance"]["feature_history"] == "none"
        and body["revision"]["number"] == 1
    )
    assert body["recognized"]["features"][0]["origin"] == "recognized_not_original"
    assert "feature history" in " ".join(body["limits"]["loses"])
    inspected = api.client.get(f"{doc_url(project)}/inspect").json()
    assert inspected["provenance"]["feature_history"] == "none"
    assert inspected["recognized"]["features"][0]["type"] == "extrusion"
    assert api.client.get(doc_url(project)).json()["revision_count"] == 1


def test_native_import_still_works_and_its_provenance_is_unknown_not_assumed(world):
    api, project, _ = world
    assert (
        upload(api, project, fcstd_bytes(), fmt="fcstd", name="native").status_code
        == 201
    )
    assert (
        api.client.post(
            f"{doc_url(project, 'native2')}/import",
            content=fcstd_bytes(),
            headers=OCTET,
        ).status_code
        == 201
    )
    inspected = api.client.get(f"{doc_url(project, 'native')}/inspect").json()
    assert (
        inspected["provenance"] == {"feature_history": "unknown"}
        and "recognized" not in inspected
    )


def test_iges_and_aliases_import(world):
    api, project, _ = world
    assert upload(api, project, IGES_BYTES, fmt="igs", name="a").status_code == 201
    assert upload(api, project, STEP_BYTES, fmt="stp", name="b").status_code == 201


@pytest.mark.parametrize("content", [b"this is not a step file", b"x" * 50])
def test_a_corrupt_file_is_import_failed_and_leaves_nothing(world, content):
    api, project, adapter = world
    response = upload(api, project, content)
    assert (
        response.status_code == 422
        and response.json()["error"]["code"] == "IMPORT_FAILED"
    )
    assert api.client.get(doc_url(project)).status_code == 404
    assert "part" not in adapter.documents or all(
        not n.startswith("part") for n in adapter.documents
    )
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []
    assert list((api.runtime.workspace / "uploads").iterdir()) == []


def test_import_never_overwrites_and_unknown_formats_are_refused(world):
    api, project, _ = world
    assert upload(api, project, STEP_BYTES).status_code == 201
    again = upload(api, project, STEP_BYTES)
    assert again.status_code == 409 and again.json()["error"]["code"] == "CONFLICT"
    assert upload(api, project, STEP_BYTES, fmt="obj", name="other").status_code == 422


def test_an_adapter_that_cannot_import_says_so_and_stores_nothing(tmp_path):
    from cad_adapters.mock import MockAdapter

    api = Api(tmp_path, adapter=MockAdapter())
    project = api.project()
    response = upload(api, project, STEP_BYTES)
    assert (
        response.status_code == 422
        and "not supported by this adapter" in response.json()["error"]["message"]
    )
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []
    api.runtime.close()


def test_a_viewer_cannot_import_but_can_export(world):
    api, project, _ = world
    viewer = api.add_member(project, "viewer@example.test", "viewer")
    assert upload(api, project, STEP_BYTES, client=viewer).status_code == 403
    assert upload(api, project, STEP_BYTES).status_code == 201
    assert (
        viewer.post(f"{doc_url(project)}/export", json={"format": "STEP"}).status_code
        == 200
    )


@pytest.mark.parametrize(
    ("fmt", "mesh"), [("STEP", False), ("IGES", False), ("STL", True)]
)
def test_export_returns_file_round_trip_and_limits(world, fmt, mesh):
    api, project, _ = world
    upload(api, project, STEP_BYTES)
    response = api.client.post(f"{doc_url(project)}/export", json={"format": fmt})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["round_trip"]["status"] == "pass" and body["round_trip"]["mesh"] is mesh
    assert body["round_trip"]["exact"] is (not mesh)
    assert body["limits"]["exact"] is (not mesh) and "file" not in body
    download = api.client.get(body["download_url"])
    assert (
        download.status_code == 200
        and hashlib.sha256(download.content).hexdigest() == body["sha256"]
    )


def test_a_round_trip_that_disagrees_is_export_failed_and_no_file_is_served(world):
    api, project, adapter = world
    upload(api, project, STEP_BYTES)
    adapter.drift = 500.0  # the adapter says "pass" with numbers that do not agree: the app recomputes
    response = api.client.post(f"{doc_url(project)}/export", json={"format": "STEP"})
    assert (
        response.status_code == 500
        and response.json()["error"]["code"] == "EXPORT_FAILED"
    )
    assert "does not reproduce the model" in response.json()["error"]["message"]
    adapter.drift, adapter.omit = 0.0, True
    missing = api.client.post(f"{doc_url(project)}/export", json={"format": "STEP"})
    assert (
        missing.status_code == 500
        and "no round-trip measurements" in missing.json()["error"]["message"]
    )
    folder = api.runtime.workspace / "conversions"
    assert not folder.exists() or list(folder.rglob("*.step")) == []


def test_export_downloads_are_scoped_and_ids_are_validated(world):
    api, project, _ = world
    upload(api, project, STEP_BYTES)
    url = api.client.post(f"{doc_url(project)}/export", json={"format": "STEP"}).json()[
        "download_url"
    ]
    other = api.sign_in("mallory@example.test")
    assert other.get(url).status_code in (403, 404)
    for bad in ("..%2F..%2Fapi.sqlite3", "art_xyz", "art_" + "0" * 32):
        assert (
            api.client.get(f"{doc_url(project)}/exports/{bad}/download").status_code
            == 404
        )


def test_export_of_unknown_document_or_format(world):
    api, project, _ = world
    assert (
        api.client.post(
            f"{doc_url(project, 'nope')}/export", json={"format": "STEP"}
        ).status_code
        == 404
    )
    upload(api, project, STEP_BYTES)
    assert (
        api.client.post(
            f"{doc_url(project)}/export", json={"format": "OBJ"}
        ).status_code
        == 422
    )


def test_a_change_request_on_an_imported_document_is_told_there_are_no_parameters(
    world,
):
    from backend.app.services.changes import ChangeService

    api, project, _ = world
    upload(api, project, STEP_BYTES)
    found = ChangeService(api.runtime, api.user_id).resolve(project, "part", "diameter")
    assert found["feature_history"] == "none" and found["matches"] == []
    upload(api, project, fcstd_bytes(), fmt="fcstd", name="native")
    assert ChangeService(api.runtime, api.user_id).resolve(
        project, "native", "diameter"
    )["feature_history"] in (None, "full")
