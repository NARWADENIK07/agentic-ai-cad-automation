"""F12: documents (import, inspect, revisions, export, download) and the upload and path rules."""

from __future__ import annotations

import hashlib

import pytest
from api_support import V1, Api, fcstd_bytes


def upload(api: Api, project: str, name: str, data: bytes, **kwargs):  # noqa: ANN201
    return api.client.post(
        f"{V1}/projects/{project}/documents/{name}/import",
        content=data,
        headers={"Content-Type": "application/octet-stream"},
        **kwargs,
    )


def test_import_list_inspect_revisions_download_export(api: Api):
    project = api.project()
    data = fcstd_bytes()
    created = upload(api, project, "plate", data)
    assert created.status_code == 201, created.text
    revision = created.json()["revision"]
    assert (
        revision["number"] == 1
        and revision["sha256"] == hashlib.sha256(data).hexdigest()
        and "file" not in revision
    )

    listing = api.client.get(f"{V1}/projects/{project}/documents").json()
    assert [d["name"] for d in listing["items"]] == ["plate"] and listing["items"][0][
        "revision_count"
    ] == 1
    assert (
        api.client.get(f"{V1}/projects/{project}/documents/plate").json()[
            "head_revision_id"
        ]
        == revision["revision_id"]
    )

    inspected = api.client.get(
        f"{V1}/projects/{project}/documents/plate/inspect"
    ).json()
    assert (
        inspected["integrity"] == "verified"
        and inspected["revision"]["id"] == revision["revision_id"]
    )

    revisions = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions"
    ).json()
    assert [r["number"] for r in revisions["items"]] == [1]

    download = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/{revision['revision_id']}/download"
    )
    assert download.status_code == 200 and download.content == data

    exported = api.client.post(
        f"{V1}/projects/{project}/documents/plate/export", json={"format": "FCStd"}
    ).json()
    assert exported["sha256"] == revision["sha256"] and exported[
        "download_url"
    ].endswith("/download")
    step = api.client.post(
        f"{V1}/projects/{project}/documents/plate/export", json={"format": "STEP"}
    )
    assert (
        step.status_code == 422 and step.json()["error"]["code"] == "EXPORT_UNSUPPORTED"
    )


def test_importing_the_same_name_twice_is_a_conflict(api: Api):
    project = api.project()
    assert upload(api, project, "plate", fcstd_bytes()).status_code == 201
    again = upload(api, project, "plate", fcstd_bytes(b"x"))
    assert again.status_code == 409 and again.json()["error"]["code"] == "CONFLICT"


def test_documents_are_project_scoped(api: Api):
    a, b = api.project("A"), api.project("B")
    rid = upload(api, a, "plate", fcstd_bytes()).json()["revision"]["revision_id"]
    assert api.client.get(f"{V1}/projects/{b}/documents").json()["items"] == []
    assert api.client.get(f"{V1}/projects/{b}/documents/plate").status_code == 404
    assert (
        api.client.get(
            f"{V1}/projects/{b}/documents/plate/revisions/{rid}/download"
        ).status_code
        == 404
    )
    assert (
        api.client.get(
            f"{V1}/projects/{a}/documents/plate/revisions/{rid}/download"
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "name",
    [
        "..",
        "%2e%2e",
        "a%2f..%2fb",
        "a.b",
        "-lead",
        "x" * 81,
        "%2e%2e%5c%2e%2e",
        "con%00",
    ],
)
def test_path_traversal_and_bad_names_are_rejected(api: Api, name, tmp_path):
    project = api.project()
    response = upload(api, project, name, fcstd_bytes())
    assert response.status_code in (404, 422), (name, response.status_code)
    if (
        name != ".."
    ):  # an HTTP client folds a bare ".." into the parent URL before sending
        assert api.client.get(
            f"{V1}/projects/{project}/documents/{name}"
        ).status_code in (404, 422)
    assert not list((tmp_path / "ws" / "store").rglob("*.FCStd")), (
        "nothing may be written"
    )
    assert not list((tmp_path / "ws" / "uploads").iterdir()), "temp upload removed"


def test_a_revision_id_cannot_be_used_to_reach_a_path(api: Api):
    project = api.project()
    upload(api, project, "plate", fcstd_bytes())
    for rid in ("..%2f..%2fetc%2fpasswd", "rev_" + "0" * 32, "%2e%2e"):
        assert api.client.get(
            f"{V1}/projects/{project}/documents/plate/revisions/{rid}/download"
        ).status_code in (404, 422)


def test_oversized_upload_is_rejected_by_header_and_while_streaming(api: Api, tmp_path):
    project = api.project()
    big = fcstd_bytes(b"A" * 100_000)
    api.runtime.max_upload_bytes = 1024
    declared = upload(api, project, "big", big)
    assert (
        declared.status_code == 422
        and declared.json()["error"]["code"] == "INVALID_PARAMETERS"
    )
    assert declared.json()["error"]["message"].startswith("The upload is larger")

    def chunks():
        for _ in range(100):
            yield (
                b"B" * 512
            )  # no Content-Length: the limit must be enforced while reading

    streamed = api.client.post(
        f"{V1}/projects/{project}/documents/big/import", content=chunks()
    )
    assert (
        streamed.status_code == 422 and "larger" in streamed.json()["error"]["message"]
    )
    assert not list((tmp_path / "ws" / "uploads").iterdir())
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []


@pytest.mark.parametrize("data", [b"", b"just text, not a zip", b"PK\x03\x04broken"])
def test_content_checks_reject_non_documents(api: Api, data, tmp_path):
    project = api.project()
    response = upload(api, project, "plate", data)
    assert response.status_code == 422
    assert response.json()["error"]["code"] in ("IMPORT_FAILED", "INVALID_PARAMETERS")
    assert not list((tmp_path / "ws" / "uploads").iterdir())


def test_a_zip_without_document_xml_is_not_a_document(api: Api):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("other.txt", "x")
    response = upload(api, api.project(), "plate", buffer.getvalue())
    assert (
        response.status_code == 422
        and response.json()["error"]["code"] == "IMPORT_FAILED"
    )


def test_a_tampered_revision_file_is_not_served(api: Api, tmp_path):
    project = api.project()
    rid = upload(api, project, "plate", fcstd_bytes()).json()["revision"]["revision_id"]
    next((tmp_path / "ws" / "store").rglob("r0001.FCStd")).write_bytes(b"tampered")
    response = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/{rid}/download"
    )
    assert (
        response.status_code == 500
        and response.json()["error"]["code"] == "INTERNAL_ERROR"
    )
    assert "tampered" not in response.text
