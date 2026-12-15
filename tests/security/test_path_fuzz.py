"""F30: hostile names and ids in every path position. Nothing may be served, written or created outside its place.

Names go through ``storage.revisions.paths.check_name`` and ids through ``parse_id``; stored files are re-checked with
``ensure_inside``. The fuzz list covers traversal, absolute and drive paths, UNC, NUL, control characters, Unicode look-alikes,
over-long names and reserved Windows names. A 4xx answer is the only acceptable outcome (never 200, never 5xx), and the
workspace tree must be exactly as it was.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import pytest
from api_support import V1, Api, fcstd_bytes

from common.errors import CADError
from storage.revisions.paths import check_name, ensure_inside

HOSTILE = [
    "..",
    ".",
    "../x",
    "..\\x",
    "../../etc/passwd",
    "a/b",
    "a\\b",
    "/etc/passwd",
    "C:\\Windows\\win.ini",
    "C:x",
    "\\\\server\\share\\x",
    "x\x00y",
    "x\x00.FCStd",
    "x\ny",
    "x\ty",
    " x",
    "x ",
    "x.",
    ".hidden",
    "-lead",
    "_lead",
    "x" * 81,
    "x" * 5000,
    "ｐｌａｔｅ",  # fullwidth look-alike
    "pla\u0301te",  # combining accent
    "plate\u202etxt.exe",  # right-to-left override
    "%2e%2e%2fx",
    "..%2f..%2fx",
    "%00",
    "con",
    "CON",
    "Nul",
    "aux",
    "prn",
    "COM1",
    "lpt9",
    "Com9",
    "x:stream",
    "x*",
    "x?",
    "x|y",
    "x<y",
    "~",
    "$(id)",
    "`id`",
    ";rm -rf",
    "x;y",
    "プレート",
    "",
]
# names the real check allows (so the control below is meaningful)
GOOD = [
    "plate",
    "Plate_1",
    "a-b_c",
    "x" * 80,
    "0plate",
    "console",
    "com10",
    "auxiliary",
    "nullable",
    "lpt",
]


def tree(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")}


@pytest.mark.parametrize("name", HOSTILE)
def test_check_name_refuses_every_hostile_name(name: str):
    with pytest.raises(CADError):
        check_name(name, "document")


@pytest.mark.parametrize("name", GOOD)
def test_check_name_accepts_plain_names(name: str):
    assert check_name(name, "document") == name


def test_ensure_inside_follows_links(tmp_path: Path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    (root / "link").symlink_to(outside, target_is_directory=True)
    (root / "filelink").symlink_to(outside / "secret.txt")
    for candidate in (
        root / "link" / "secret.txt",
        root / "filelink",
        root / ".." / "outside" / "secret.txt",
        outside / "secret.txt",
    ):
        with pytest.raises(CADError):
            ensure_inside(root, candidate)
    inside = root / "ok.txt"
    inside.write_text("x")
    assert ensure_inside(root, inside) == inside.resolve()


@pytest.mark.parametrize("name", [n for n in HOSTILE if n not in ("", ".", "..")])
def test_import_with_a_hostile_document_name_creates_nothing(
    api: Api, tmp_path: Path, name: str
):
    project = api.project()
    before = tree(tmp_path)
    url = f"{V1}/projects/{project}/documents/{quote(name, safe='')}/import"
    response = api.client.post(
        url, content=fcstd_bytes(), headers={"Content-Type": "application/octet-stream"}
    )
    assert response.status_code in (400, 404, 405, 422), (
        name,
        response.status_code,
        response.text[:200],
    )
    assert tree(tmp_path) == before, (
        f"files appeared: {sorted(tree(tmp_path) - before)}"
    )
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []


@pytest.mark.parametrize("name", [n for n in HOSTILE if n not in ("", ".", "..")])
def test_read_routes_with_a_hostile_document_name_are_refused(api: Api, name: str):
    project = api.project()
    api.client.post(
        f"{V1}/projects/{project}/documents/plate/import",
        content=fcstd_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    seg = quote(name, safe="")
    for suffix in (
        "",
        "/inspect",
        "/revisions",
        "/revisions/diff",
        f"/revisions/rev_{'0' * 32}/download",
        f"/exports/art_{'0' * 32}/download",
    ):
        response = api.client.get(f"{V1}/projects/{project}/documents/{seg}{suffix}")
        assert response.status_code in (400, 404, 405, 422), (
            name,
            suffix,
            response.status_code,
        )
    for body in ({"format": "FCStd"},):
        response = api.client.post(
            f"{V1}/projects/{project}/documents/{seg}/export", json=body
        )
        assert response.status_code in (400, 404, 405, 422), (
            name,
            response.status_code,
        )


ID_FUZZ = [
    "../x",
    "..%2fx",
    "art_" + "../" * 4,
    "art_" + "0" * 31,
    "art_" + "g" * 32,
    "art_" + "0" * 33,
    "req_/../x",
    "rev_\x00",
    "x" * 300,
    "art_" + "0" * 32 + "/../../x",
    "ART_" + "0" * 32,
]


@pytest.mark.parametrize("bad", ID_FUZZ)
def test_hostile_ids_never_reach_the_filesystem(api: Api, tmp_path: Path, bad: str):
    project = api.project()
    before = tree(tmp_path)
    seg = quote(bad, safe="")
    probes = [
        ("get", f"/projects/{project}/drawings/{seg}"),
        ("get", f"/projects/{project}/drawings/{seg}/source"),
        ("get", f"/projects/{project}/knowledge/{seg}"),
        ("get", f"/projects/{project}/knowledge/{seg}/chunks"),
        ("delete", f"/projects/{project}/knowledge/{seg}"),
        ("post", f"/projects/{project}/rule-packs/{seg}/deactivate"),
        ("get", f"/projects/{project}/requests/{seg}"),
        ("get", f"/projects/{project}/jobs/{seg}"),
        ("get", f"/projects/{project}/workflows/{seg}"),
        ("get", f"/projects/{project}/documents/plate/revisions/{seg}/download"),
        ("get", f"/projects/{project}/documents/plate/exports/{seg}/download"),
    ]
    for method, path in probes:
        response = api.client.request(
            method.upper(), V1 + path, json={} if method == "post" else None
        )
        assert response.status_code in (400, 404, 405, 422), (
            method,
            path,
            response.status_code,
            response.text[:200],
        )
    assert tree(tmp_path) == before


def test_a_stored_file_swapped_for_a_link_is_not_served(api: Api, tmp_path: Path):
    """A drawing source replaced by a link to a file outside the workspace must not be served."""
    from backend.app.services.drawings import EXT

    project = api.project()
    secret = tmp_path / "outside_secret.png"
    secret.write_bytes(b"\x89PNG\r\n\x1a\nSECRET-OUTSIDE")
    drawing_id = "art_" + "1" * 32
    root = api.runtime.workspace / "drawings" / project
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{drawing_id}.json").write_text("{}")
    (root / f"{drawing_id}.{EXT['png']}").symlink_to(secret)
    response = api.client.get(f"{V1}/projects/{project}/drawings/{drawing_id}/source")
    assert b"SECRET-OUTSIDE" not in response.content
    assert response.status_code != 200, response.status_code
    assert os.path.exists(secret)
