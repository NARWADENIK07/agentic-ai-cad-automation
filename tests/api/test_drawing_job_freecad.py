"""F33 Step 4 part 5 on real FreeCAD: agent-made plate -> options -> drawing job -> sheet and preview; and a cancel."""

from __future__ import annotations

import hashlib
import shutil
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from api_support import V1, Api
from drawing_support import FIELDS, NOTES
from jobs_support import pid_alive

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad


@pytest.fixture
def plate():
    """A project with the flagship plate, built by the agent on FreeCAD (Snap FreeCAD cannot read /tmp)."""
    folder = OUTPUT_DIR / "test_workspaces" / f"sheet_{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    api = Api(folder, default_adapter="freecad", job_timeout_seconds=300)
    try:
        api.runtime.adapters.register("freecad", FreeCADAdapter)
        project = api.project()
        pending = api.to_approval(project)
        api.client.post(f"{V1}/projects/{project}/requests/{pending['id']}/approve", json={})  # fmt: skip
        finished(api, project, pending["job_id"])
        documents = f"{V1}/projects/{project}/documents"
        (part,) = api.client.get(documents).json()["items"]
        yield api, project, documents, part
    finally:
        api.runtime.close()
        shutil.rmtree(folder, ignore_errors=True)


def finished(api: Api, project: str, job_id: str, timeout: float = 120) -> dict:
    deadline = time.monotonic() + timeout
    url = f"{V1}/projects/{project}/jobs/{job_id}"
    while (job := api.client.get(url).json())["status"] in ("queued", "started"):
        assert time.monotonic() < deadline, job
        time.sleep(0.05)
    return job


def request_from(options: dict) -> dict:
    """What a person sends who takes the proposal and adds a detail and the texts."""
    proposed = options["proposed"]
    detail = {
        "id": "det_a", "kind": "detail", "base_view": "top", "show_hidden": False,
        "anchor": "hole_0", "radius_mm": 8.0, "scale": 2.0, "label": "A",
    }  # fmt: skip
    return {
        "standard": proposed["standard"],
        "projection": options["standards"][0]["suggested_projection"],
        "sheet": proposed["sheet"],
        "views": [*proposed["views"], detail],
        "title_block": FIELDS,
        "notes": NOTES,
    }


def test_a_drawing_of_an_agent_made_part(plate) -> None:
    api, project, documents, part = plate
    # Owner's rule (b): FreeCAD measured one solid, so the new document is a part.
    assert part["document_type"] == "part"
    name = part["name"]
    before = api.client.get(f"{documents}/{name}/inspect").json()["revision"]

    options = api.client.get(f"{documents}/{name}/drawing-options")
    assert options.status_code == 200, options.text
    options = options.json()
    assert options["part"]["solid_count"] == 1 and options["part"]["hole_count"] == 4
    assert sorted(options["part"]["size_mm"]) == pytest.approx([10, 80, 120], abs=1e-3)

    out = api.client.post(f"{documents}/{name}/drawing-sheets", json=request_from(options))  # fmt: skip
    assert out.status_code == 202, out.text
    job = finished(api, project, out.json()["job_id"])
    assert job["status"] == "completed", job
    drawing = out.json()["drawing_name"]
    assert api.client.get(f"{documents}/{drawing}").json()["document_type"] == "drawing"

    sheet = api.client.get(f"{documents}/{drawing}/sheet").json()
    assert sheet["validation"]["status"] in ("pass", "warn")
    assert not [c for c in sheet["validation"]["checks"] if c["status"] == "fail"]
    assert {v["id"] for v in sheet["views"]} == {"front", "top", "left", "isometric", "det_a"}  # fmt: skip
    assert sheet["source"]["sha256"] == before["sha256"] and sheet["stale"] is False
    preview = api.client.get(sheet["preview_url"])
    assert preview.status_code == 200
    assert hashlib.sha256(preview.content).hexdigest() == preview.headers["x-preview-sha256"]  # fmt: skip
    root = ET.fromstring(preview.content)
    assert root.tag.endswith("svg")
    # D-058: the frame of each view, planned from the part's box, is where FreeCAD's lines are (SVG has Y down).
    assert set(sheet["layout_frames"]) == {v["id"] for v in sheet["views"]}
    for view in ("front", "top", "left", "isometric"):
        (group,) = [g for g in root.iter() if g.get("id") == f"view_{view}"]
        points = [
            tuple(map(float, p.split(",")))
            for line in group
            for p in (line.get("points") or "").split()
        ]
        xs, ys = [p[0] for p in points], [297 - p[1] for p in points]
        (x, y), (w, h) = sheet["layout"][view], sheet["layout_frames"][view]["size_mm"]
        drawn = (min(xs), min(ys), max(xs), max(ys))
        assert drawn == pytest.approx((x - w / 2, y - h / 2, x + w / 2, y + h / 2), abs=0.05), view  # fmt: skip
    listed = {d["name"]: d["source_document"] for d in api.client.get(documents).json()["items"]}  # fmt: skip
    assert listed == {name: None, drawing: name}
    # The part is the same file as before, and the build left nothing behind.
    after = api.client.get(f"{documents}/{name}/inspect").json()["revision"]
    assert after == before
    assert not list((api.runtime.workspace / "cad" / "sheets").iterdir())


def _own_children(folder: Path) -> list[int]:
    """FreeCAD processes working in this test's folder."""
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                line = (entry / "cmdline").read_bytes().decode(errors="replace")
                cwd = (
                    entry / "cwd"
                ).resolve()  # each run works in <workspace>/runs/<id>
            except OSError:
                continue
            if "freecad_runtime.py" in line and cwd.is_relative_to(folder):
                found.append(int(entry.name))
    return found


@pytest.mark.parametrize("stage", ["connect", "views"])
def test_cancel_stops_freecad_and_saves_nothing(plate, stage) -> None:
    """During the first process (the adapter's connect probe, before any stage) and during a drawing step."""
    api, project, documents, part = plate
    options = api.client.get(f"{documents}/{part['name']}/drawing-options").json()
    out = api.client.post(f"{documents}/{part['name']}/drawing-sheets", json=request_from(options))  # fmt: skip
    job_id = out.json()["job_id"]
    root = api.runtime.workspace
    deadline = time.monotonic() + 30
    events = f"{V1}/projects/{project}/jobs/{job_id}/events"
    while stage != "connect" and not any(
        e["payload"].get("node") == stage
        for e in api.client.get(events).json()["items"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    while not (running := _own_children(root / "cad" / "sheets")):
        assert time.monotonic() < deadline, "no FreeCAD process of the build was seen"
        time.sleep(0.02)
    assert api.client.post(f"{V1}/projects/{project}/jobs/{job_id}/cancel").status_code == 200  # fmt: skip
    ended = finished(api, project, job_id, 20)
    assert ended["status"] == "cancelled", ended
    assert not [pid for pid in running if pid_alive(pid)] and not _own_children(
        root / "cad"
    )
    assert [d["name"] for d in api.client.get(documents).json()["items"]] == [part["name"]]  # fmt: skip
    assert not list((root / "cad" / "sheets").iterdir())
    assert not list((root / "artifacts").rglob("*.svg"))
