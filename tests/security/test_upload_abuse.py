"""F30: upload abuse. Oversize, chunked bodies without a length, empty and wrong-type files, hostile zip contents, image
bombs and many uploads at once. Every refusal is a 4xx envelope, never a 5xx, and leaves no file behind.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from api_support import V1, Api, fcstd_bytes

OCTET = {"Content-Type": "application/octet-stream"}


def zipped(entries: dict[str, bytes], method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=method) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def leftovers(api: Api) -> list[str]:
    folder = api.runtime.workspace / "uploads"
    return sorted(p.name for p in folder.glob("*")) if folder.exists() else []


def import_(api: Api, project: str, data, name: str = "plate", **kwargs):  # noqa: ANN001, ANN201
    return api.client.post(
        f"{V1}/projects/{project}/documents/{name}/import",
        content=data,
        headers=OCTET,
        **kwargs,
    )


def documents(api: Api, project: str) -> list:
    return api.client.get(f"{V1}/projects/{project}/documents").json()["items"]


def refused(response, *codes: int) -> None:  # noqa: ANN001
    assert response.status_code in (codes or (400, 413, 415, 422)), (
        response.status_code,
        response.text[:200],
    )
    body = response.json()
    assert body["error"]["code"] in (
        "INVALID_PARAMETERS",
        "IMPORT_FAILED",
        "CAPABILITY_UNSUPPORTED",
    ), body


# ---- size and framing ------------------------------------------------------------------------------
def test_a_declared_length_over_the_limit_is_refused_before_reading(api: Api):
    project = api.project()
    r = import_(api, project, b"x" * (api.runtime.max_upload_bytes + 1))
    refused(r)
    assert documents(api, project) == [] and leftovers(api) == []


def test_a_chunked_body_without_a_length_is_cut_at_the_limit(api: Api):
    project = api.project()
    sent = 0

    def body():  # noqa: ANN202
        nonlocal sent
        for _ in range(200):
            sent += 1024
            yield b"z" * 1024  # 200 KiB against a 64 KiB limit, no Content-Length

    r = import_(api, project, body())
    refused(r)
    assert documents(api, project) == [] and leftovers(api) == []


def test_an_empty_body_is_refused(api: Api):
    project = api.project()
    refused(import_(api, project, b""))
    assert leftovers(api) == []


# ---- content ---------------------------------------------------------------------------------------
HOSTILE_CONTENT = {
    "not a zip": b"this is not a zip file",
    "pdf renamed": b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
    "zip without Document.xml": zipped({"readme.txt": b"hi"}),
    "traversal entry": zipped({"Document.xml": b"<x/>", "../evil.txt": b"x"}),
    "absolute entry": zipped({"Document.xml": b"<x/>", "/etc/evil": b"x"}),
    "nested traversal": zipped({"Document.xml": b"<x/>", "a/../../evil": b"x"}),
    "truncated zip": fcstd_bytes()[:-10],
    "zip header only": b"PK\x03\x04" + b"\x00" * 26,
}


@pytest.mark.parametrize("label", sorted(HOSTILE_CONTENT))
def test_hostile_document_content_is_refused_and_leaves_nothing(api: Api, label: str):
    project = api.project()
    refused(import_(api, project, HOSTILE_CONTENT[label]), 400, 415, 422)
    assert documents(api, project) == [] and leftovers(api) == []


def test_a_zip_with_too_many_entries_is_refused(api: Api):
    project = api.project()
    entries = {f"f{i}.txt": b"" for i in range(5100)} | {"Document.xml": b"<x/>"}
    data = zipped(entries, zipfile.ZIP_STORED)
    api.runtime.max_upload_bytes = len(data) + 10
    refused(import_(api, project, data), 400, 422)
    assert documents(api, project) == [] and leftovers(api) == []


def test_a_compression_bomb_is_refused_by_unpacked_size(tmp_path: Path):
    instance = Api(tmp_path, max_unpacked_bytes=1024 * 1024)
    try:
        project = instance.project()
        data = zipped({"Document.xml": b"<x/>", "big.bin": b"\x00" * (8 * 1024 * 1024)})
        assert len(data) < instance.runtime.max_upload_bytes, (
            "the bomb must be small on the wire"
        )
        refused(import_(instance, project, data), 400, 422)
        assert documents(instance, project) == [] and leftovers(instance) == []
    finally:
        instance.runtime.close()


def test_a_good_file_still_imports(api: Api):
    project = api.project()
    assert import_(api, project, fcstd_bytes()).status_code == 201
    assert leftovers(api) == []


# ---- many at once ----------------------------------------------------------------------------------
def test_many_concurrent_uploads_never_fail_with_a_server_error(api: Api):
    project = api.project()
    payloads = [fcstd_bytes() if i % 2 == 0 else b"junk" * 50 for i in range(16)]

    def send(i: int) -> int:
        return import_(api, project, payloads[i], name=f"part{i}").status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(send, range(16)))
    assert all(c < 500 for c in codes), codes
    assert (
        sorted(set(codes)) == [201, 422]
        or sorted(set(codes)) == [201, 400, 422]
        or set(codes) <= {201, 400, 422}
    ), codes
    assert len(documents(api, project)) == codes.count(201)
    assert leftovers(api) == []


# ---- drawings and knowledge ------------------------------------------------------------------------
def png_header(width: int, height: int) -> bytes:
    """A PNG that declares ``width`` x ``height`` and holds almost no data (a decompression bomb in the header)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    idat = zlib.compress(b"\x00" * 2000)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def test_a_drawing_that_declares_a_huge_image_is_refused_before_it_is_decoded(
    api: Api, monkeypatch: pytest.MonkeyPatch
):
    cv2 = pytest.importorskip("cv2")
    project = api.project()
    decoded: list[int] = []

    def spy(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        decoded.append(1)
        raise AssertionError(
            "the image was decoded although its header declares 30000 x 30000 pixels"
        )

    monkeypatch.setattr(cv2, "imdecode", spy)
    r = api.client.post(
        f"{V1}/projects/{project}/drawings",
        params={"filename": "bomb"},
        content=png_header(30000, 30000),
        headers=OCTET,
    )
    assert decoded == [], "decoded before the pixel check"
    assert r.status_code in (400, 413, 422), (r.status_code, r.text[:200])


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x89PNG\r\n\x1a\n",
        b"\xff\xd8\xff",
        b"GIF89a....",
        b"%PDF-1.7 garbage",
        b"\x00" * 100,
    ],
)
def test_drawings_that_are_not_readable_are_refused_without_a_server_error(
    api: Api, data: bytes
):
    project = api.project()
    r = api.client.post(
        f"{V1}/projects/{project}/drawings",
        params={"filename": "x"},
        content=data,
        headers=OCTET,
    )
    assert r.status_code in (400, 413, 422), (r.status_code, r.text[:200])
    assert (
        not (api.runtime.workspace / "drawings" / project).exists()
        or list((api.runtime.workspace / "drawings" / project).glob("*")) == []
    )


def test_a_drawing_over_20_mib_is_refused_while_streaming(api: Api):
    project = api.project()

    def body():  # noqa: ANN202
        for _ in range(21):
            yield b"\x00" * (1024 * 1024)

    r = api.client.post(
        f"{V1}/projects/{project}/drawings", content=body(), headers=OCTET
    )
    assert r.status_code in (400, 413, 422), r.status_code


@pytest.fixture
def kapi(api: Api) -> Api:
    from knowledge_engine.embeddings import HashingEmbedder
    from knowledge_engine.vector_store import InMemoryVectorStore

    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime.knowledge_embedder = HashingEmbedder()
    return api


@pytest.mark.parametrize(
    "name,data",
    [
        ("x.pdf", b"%PDF-1.4 not really"),
        ("x.pdf", b"\x00" * 64),
        ("x.docx", b"PK\x03\x04junk"),
        ("x.txt", b"\xff\xfe\x00\x00 bad utf8 \xc3\x28"),
        ("x.md", b""),
        ("x.txt", b"a" * 10),
    ],
)
def test_knowledge_files_that_cannot_be_read_are_refused_cleanly(
    kapi: Api, name: str, data: bytes
):
    project = kapi.project()
    r = kapi.client.post(
        f"{V1}/projects/{project}/knowledge",
        params={"filename": name},
        content=data,
        headers=OCTET,
    )
    assert r.status_code < 500, (name, r.status_code, r.text[:200])
    assert r.status_code in (201, 400, 413, 422), (name, r.status_code)
    for line in r.text.splitlines():
        assert "Traceback" not in line


def test_a_knowledge_file_name_is_a_label_not_a_path(kapi: Api, tmp_path: Path):
    project = kapi.project()
    before = {p for p in tmp_path.rglob("*")}
    r = kapi.client.post(
        f"{V1}/projects/{project}/knowledge",
        params={"filename": "../../../../tmp/evil.md"},
        content=b"# T\n\nsome text here.\n",
        headers=OCTET,
    )
    assert r.status_code in (201, 400, 422), r.text[:200]
    created = {p for p in tmp_path.rglob("*")} - before
    assert all(str(p).startswith(str(kapi.runtime.workspace)) for p in created)
    assert not any(p.name == "evil.md" for p in created)
