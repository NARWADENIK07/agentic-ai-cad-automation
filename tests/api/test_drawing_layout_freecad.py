"""F33 Step 4 part 6 on real FreeCAD: drawing -> layout edit -> four exports, read back -> rollback."""

from __future__ import annotations

import hashlib
import io
import time
import xml.etree.ElementTree as ET
import zipfile

import pytest
from api_support import V1
from test_drawing_job_freecad import finished, plate, request_from  # noqa: F401

from engineering.drawing_engine import read_dxf

pytestmark = pytest.mark.freecad
LIMIT_SECONDS = 30.0
NOTES = ["Remove burrs and sharp edges.", "All holes Ø8 through.", "Do not scale."]


def full_run(world) -> dict:
    """The whole flow through the API, checked at every step. Returns the previews, the files and the seconds."""
    api, project, documents, part = world
    client, name = api.client, part["name"]
    drawing = f"{documents}/{name}_drw"
    began = time.monotonic()

    def done(response) -> dict:
        assert response.status_code == 202, response.text
        job = finished(api, project, response.json()["job_id"])
        assert job["status"] == "completed", job
        return client.get(f"{drawing}/sheet").json()

    options = client.get(f"{documents}/{name}/drawing-options").json()
    first = done(client.post(f"{documents}/{name}/drawing-sheets", json=request_from(options)))  # fmt: skip
    x, y = first["layout"]["det_a"]
    patch = {
        "base_revision_id": first["revision"]["id"],
        "positions": {"det_a": [x + 10, y + 3]},
        "visible": {"left": False},
        "title_block": {"revision": "B", "general_tolerance": "ISO 2768-m"},
        "notes": NOTES,
    }
    second = done(client.put(f"{drawing}/layout", json=patch))
    assert second["revision"]["number"] == 2
    assert second["layout"]["det_a"] == [x + 10, y + 3]
    kept = {k: v for k, v in first["layout"].items() if k in ("front", "top")}
    assert {k: second["layout"][k] for k in kept} == kept
    assert "left" not in {v["id"] for v in second["views"]}
    assert second["validation"]["status"] in ("pass", "warn")
    assert second["source"] == first["source"] and second["stale"] is False
    assert client.put(f"{drawing}/layout", json=patch).status_code == 409

    files = {}
    for fmt in ("PDF", "SVG", "DXF", "FCStd"):
        out = client.post(f"{drawing}/export", json={"format": fmt})
        assert out.status_code == 200, out.text
        view = out.json()
        data = client.get(view["download_url"]).content
        assert hashlib.sha256(data).hexdigest() == view["sha256"]
        assert view["revision_id"] == second["revision"]["id"]
        assert not [c for c in view["validation"]["checks"] if c["status"] == "fail"]
        files[fmt] = (view, data)

    back = client.post(
        f"{drawing}/revisions/{first['revision']['id']}/rollback",
        json={"confirm_name": f"{name}_drw"},
    )
    assert back.status_code == 201, back.text
    third = client.get(f"{drawing}/sheet").json()
    assert third["layout"] == first["layout"] and third["notes"] == first["notes"]
    seconds = time.monotonic() - began
    return {
        "first": first,
        "second": second,
        "previews": [client.get(s["preview_url"]).content for s in (first, second, third)],
        "files": files,
        "seconds": seconds,
    }  # fmt: skip


def test_edit_export_and_rollback_of_a_real_drawing(plate) -> None:  # noqa: F811
    run = full_run(plate)
    assert run["seconds"] < LIMIT_SECONDS
    before, after, back = run["previews"]
    assert before == back != after
    sheet, files = run["second"], run["files"]
    texts = [d["text"] for d in sheet["dimensions"]]

    view, data = files["PDF"]
    from pypdf import PdfReader

    (page,) = PdfReader(io.BytesIO(data), strict=True).pages
    assert not page.images
    printed = page.extract_text()
    for words in [*texts, *NOTES, "ISO 2768-m", "SAMPLE-001"]:
        assert words in printed, words
    assert view["warnings"] == []

    _, data = files["SVG"]
    shown = [t.text for t in ET.fromstring(data).iter("{http://www.w3.org/2000/svg}text")]  # fmt: skip
    assert set(texts) <= set(shown)
    assert data == after  # the export is the preview of that revision

    view, data = files["DXF"]
    facts = read_dxf(data)
    assert facts.entities
    assert {w["code"] for w in view["warnings"]} == {
        "DXF_OMITS_DIMENSIONS",
        "DXF_OMITS_TITLE_BLOCK",
        "DXF_OMITS_CENTER_MARKS",
        "DXF_OMITS_VIEW_GRAPHICS",
    }
    assert any("Do not scale." in t for t in facts.texts)

    _, data = files["FCStd"]
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "Document.xml" in names

    # Nothing is left of the builds and exports, and the part is untouched.
    api, project, documents, part = plate
    assert not list((api.runtime.workspace / "cad" / "sheets").iterdir())
    now = api.client.get(f"{documents}/{part['name']}").json()
    assert now["head_revision_id"] == part["head_revision_id"]
    jobs = api.client.get(f"{V1}/projects/{project}/jobs").json()["items"]
    assert [j["status"] for j in jobs if j["kind"] == "drawing_build"] == ["completed"] * 2  # fmt: skip
