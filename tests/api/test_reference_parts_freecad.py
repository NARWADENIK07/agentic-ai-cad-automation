"""The three reference parts of F38 as workflows through the API, with real FreeCAD (marker ``freecad``, D-096).

Create the workflow, start a run, approve the plan by its hash, and measure the file of the saved revision in a FreeCAD
process of its own against the hand calculation. Only the ordinary routes are used. Lengths in mm, volumes in mm^3.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api
from reference_parts import PARTS, reference_workflow
from sqlalchemy import select
from test_workflows_freecad import wait_job

from backend.app.core.environment_check import OUTPUT_DIR
from backend.app.database.models import CadRevision
from cad_adapters.freecad import FreeCADAdapter
from tests.adapters.test_edge_rules_freecad import exactly
from tests.adapters.test_enclosure_freecad import enclosure_volume
from tests.adapters.test_patterns_freecad import flange_volume
from tests.adapters.test_vocabulary_freecad import keyway_volume

pytestmark = pytest.mark.freecad

ROOT = Path(__file__).resolve().parents[2]


def shaft_volume(r=10, short=30, big=15, long=40, depth=4) -> float:
    return math.pi * (r**2 * short + big**2 * long) - keyway_volume(big, 6, 20, big - depth)  # fmt: skip


def shaft_limit(value: float) -> Any:
    """One millionth, 0.04 mm^3, for the shaft at its original values only (accepted by the owner, D-096).

    FreeCAD's volume of this solid is 0.016 mm^3 below the hand calculation, the same on every run, so 0.01 mm^3
    cannot be asked. A keyway 0.01 mm too deep changes the volume by 1.5 mm^3 and is still found.
    """
    return pytest.approx(value, rel=1e-6)


# part: the changed values, the hand calculation before and after, the outer size after
RUNS: dict[str, tuple[dict[str, float], float, float, list[float]]] = {
    "flange": (
        {"thickness": 20, "hub_height": 25, "bore": 28, "bolts": 8},
        flange_volume(),
        flange_volume(thick=20, hub=25, bore=28, count=8),
        [120, 120, 45],
    ),
    "shaft": (
        {"small_length": 50, "large_radius": 18, "key_start": 60, "key_depth": 5},
        shaft_volume(),
        shaft_volume(short=50, big=18, depth=5),
        [36, 36, 90],
    ),
    "enclosure": (
        {"length": 140, "width": 90, "wall": 3, "boss_height": 30},
        enclosure_volume(),
        enclosure_volume(length=140, width=90, wall=3, tall=30),
        [140, 90, 40],
    ),
}


@pytest.fixture
def api() -> Iterator[Api]:
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap cannot read /tmp
    root.mkdir(parents=True)
    made = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        yield made
    finally:
        made.runtime.close()
        shutil.rmtree(root, ignore_errors=True)


def revisions(api: Api) -> list[CadRevision]:
    with api.runtime.session_factory() as session:
        return list(
            session.scalars(select(CadRevision).order_by(CadRevision.created_at))
        )


def saved_workflow(api: Api, project: str, name: str) -> str:
    body = {"definition": reference_workflow(name).model_dump(mode="json")}
    made = api.client.post(f"{V1}/projects/{project}/workflows", json=body)
    assert made.status_code == 201, made.text
    return made.json()["id"]


def started(
    api: Api, project: str, wid: str, values: dict[str, float], name: str
) -> dict[str, Any]:
    """Start a run and wait for the plan; nothing is built yet."""
    body = {"values": values, "document_name": name, "adapter_id": "freecad"}
    made = api.client.post(f"{V1}/projects/{project}/workflows/{wid}/runs", json=body)
    assert made.status_code == 202, made.text
    return wait_job(api, project, made.json()["job_id"], {"approval_required"})


def decided(api: Api, project: str, view: dict[str, Any], want: str) -> dict[str, Any]:
    job = view["id"]
    ok = api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    assert ok.status_code == 202, ok.text
    return wait_job(api, project, job, {want})


def measured(api: Api, revision: CadRevision, folder: Path) -> dict[str, Any]:
    """The saved file, checked against its stored checksum and measured in a FreeCAD process of its own."""
    file = api.runtime.workspace / "store" / revision.storage_key
    assert hashlib.sha256(file.read_bytes()).hexdigest() == revision.sha256
    done = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tests/e2e/measure_revision.py"),
            str(file),
            str(folder),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=ROOT,
    )
    assert done.returncode == 0, done.stderr[-800:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("name", RUNS)
def test_a_reference_part_runs_as_a_workflow_and_is_saved(api, name) -> None:
    changed, before, after, size = RUNS[name]
    original = PARTS[name].original
    project = api.project()
    wid = saved_workflow(api, project, name)
    for number, (values, volume, outer) in enumerate(
        (
            (original, before, list(PARTS[name].size)),
            ({**original, **changed}, after, size),
        ),
        1,
    ):
        view = started(api, project, wid, values, f"{name}_{number}")
        assert len(revisions(api)) == number - 1  # nothing is built before the approval
        done = decided(api, project, view, "completed")
        checks = [c for v in done["result"]["report"]["validated"] for c in v["checks"]]
        assert checks and {c["status"] for c in checks} == {"pass"}, checks
        saved = revisions(api)
        assert len(saved) == number and saved[-1].validation_status == "pass"
        folder = api.runtime.workspace.parent / f"measure_{number}"
        body = measured(api, saved[-1], folder)
        limit = shaft_limit if (name, number) == ("shaft", 1) else exactly
        assert body["volume_mm3"] == limit(volume)
        assert body["bounding_box_mm"]["size"] == [exactly(v) for v in outer]
        assert body["solid_count"] == 1


def test_an_enclosure_whose_walls_meet_fails_as_a_workflow_and_saves_nothing(
    api,
) -> None:
    """A wall of 6 leaves nothing of the corners of radius 6: the step is refused after the approval."""
    project = api.project()
    wid = saved_workflow(api, project, "enclosure")
    values = {**PARTS["enclosure"].original, "wall": 6}
    view = started(api, project, wid, values, "too_thick")
    done = decided(api, project, view, "failed")
    assert done["error"]["code"] == "GEOMETRY_VALIDATION_FAILED", done["error"]
    assert "would meet or overlap" in done["error"]["message"], done["error"]
    assert revisions(api) == []
