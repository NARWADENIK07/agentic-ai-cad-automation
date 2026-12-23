"""F33 Step 4 part 7 on real FreeCAD: an uploaded part with a blind hole, drawn with the section the app proposes.

Then a new scale with a view placed by hand, a changed part, and exports of the drawing that is now out of date.
"""

from __future__ import annotations

import io
import shutil
import time
import uuid

import pytest
from api_support import Api
from drawing_support import FIELDS
from test_drawing_job_freecad import finished

from backend.app.core.environment_check import OUTPUT_DIR
from backend.app.repositories.revision_store import DbRevisionStore
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.drawing_engine import read_dxf
from tests.adapters.test_drawing_hidden_holes_freecad import SIDES
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad
LIMIT_SECONDS = 30.0


@pytest.fixture
def world():
    """A project with ``block`` (40 mm cube, bore of 6 mm, 10 deep, from the top) and a second version of its file."""
    root = OUTPUT_DIR / "test_workspaces" / f"flow_{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True)  # Snap FreeCAD cannot read /tmp
    maker = PrimitiveExecutor(root / "build", timeout_seconds=120)
    _solid(maker, "one", SIDES["+z"])
    _solid(maker, "two", SIDES["-z"])
    api = Api(root / "api", default_adapter="freecad", job_timeout_seconds=300,
              max_upload_bytes=8 * 1024 * 1024)  # fmt: skip
    try:
        api.runtime.adapters.register("freecad", FreeCADAdapter)
        project = api.project()
        documents = f"/api/v1/projects/{project}/documents"
        up = api.client.post(
            f"{documents}/block/import?adapter_id=freecad",
            content=maker._document_path("one").read_bytes(),
        )
        assert up.status_code == 201, up.text
        yield api, project, documents, maker._document_path("two")
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)


def test_a_proposed_section_a_new_scale_and_a_changed_part(world) -> None:
    api, project, documents, changed = world
    client, drawing = api.client, f"{documents}/block_drw"
    began = time.monotonic()

    def done(response) -> dict:
        assert response.status_code == 202, response.text
        job = finished(api, project, response.json()["job_id"])
        assert job["status"] == "completed", job
        sheet = client.get(f"{drawing}/sheet").json()
        assert not [c for c in sheet["validation"]["checks"] if c["status"] == "fail"]
        return sheet

    proposed = client.get(f"{documents}/block/drawing-options").json()["proposed"]
    (section,) = [p for p in proposed["proposals"] if p["kind"] == "section" and p["status"] == "proposed"]  # fmt: skip
    view = {
        "id": "sec_a", "kind": "section", "base_view": section["base_view"],
        "cut": section["params"]["cut"], "label": "A", "show_hidden": False,
    }  # fmt: skip
    first = done(
        client.post(
            f"{documents}/block/drawing-sheets",
            json={
                "standard": "ISO", "projection": "first_angle", "sheet": "A3", "scale": 1.0,
                "views": [*proposed["views"], view], "title_block": FIELDS, "notes": ["Deburr."],
            },
        )
    )  # fmt: skip
    (depth,) = [d for d in first["dimensions"] if d["kind"] == "depth"]
    assert depth["view"] == "sec_a" and depth["value_mm"] == pytest.approx(10, abs=0.01)
    checks = {c["id"]: c["status"] for c in first["validation"]["checks"]}
    assert checks["section_sec_a_hatch_area"] == "pass"

    # The isometric view is placed by hand and the scale changes in a later edit: it stays.
    x, y = first["layout"]["isometric"]
    spot = [x - 5, y]
    second = done(
        client.put(
            f"{drawing}/layout",
            json={"base_revision_id": first["revision"]["id"], "positions": {"isometric": spot}},
        )
    )  # fmt: skip
    third = done(
        client.put(
            f"{drawing}/layout",
            json={"base_revision_id": second["revision"]["id"], "scale": 0.5},
        )
    )
    assert third["scale"]["drawn"] == "1:2" and third["layout"]["isometric"] == spot
    assert third["layout"]["front"][0] == third["layout"]["top"][0]
    assert [d["value_mm"] for d in third["dimensions"]] == pytest.approx(
        [d["value_mm"] for d in first["dimensions"]], abs=0.01
    )

    # The part changes: the drawing keeps the old shape and every export says so.
    store = DbRevisionStore(api.runtime.session_factory, api.runtime.workspace / "store", "x")  # fmt: skip
    area = store.stage(project, "block")
    shutil.copyfile(changed, area.working_path)
    store.promote(area, actor="x", validation_report={"status": "pass", "checks": []})
    files = {}
    for fmt in ("PDF", "SVG", "DXF", "FCStd"):
        out = client.post(f"{drawing}/export", json={"format": fmt}).json()
        assert (out["stale"], out["stale_reason"]) == (True, "source_changed"), out
        assert "DRAWING_SOURCE_CHANGED" in {w["code"] for w in out["warnings"]}
        files[fmt] = client.get(out["download_url"]).content
        assert len(files[fmt]) == out["size_bytes"] > 0
    assert time.monotonic() - began < LIMIT_SECONDS

    from pypdf import PdfReader

    (page,) = PdfReader(io.BytesIO(files["PDF"]), strict=True).pages
    printed = page.extract_text()
    assert "A-A" in printed and depth["text"] in printed and "Scale: 1:2" in printed
    assert files["SVG"] == client.get(third["preview_url"]).content
    assert read_dxf(files["DXF"]).entities
    assert not list((api.runtime.workspace / "cad" / "sheets").iterdir())
