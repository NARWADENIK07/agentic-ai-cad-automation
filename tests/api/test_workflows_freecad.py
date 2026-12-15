"""F27 against real FreeCAD (marker ``freecad``): a workflow saved from the flagship run reproduces it with changed
dimensions, measured by the independent inspection, and its macro builds the same volume when FreeCAD runs it."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest
from api_support import V1, Api
from sqlalchemy import select
from workflows_support import body_from_request

from backend.app.core.environment_check import OUTPUT_DIR, find_freecad_cmd
from backend.app.database.models import CadRevision
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad

SAME = {
    "plate_length": 120,
    "plate_width": 80,
    "plate_thickness": 10,
    "hole_diameter": 8,
    "edge_offset": 10,
}
CHANGED = {
    "plate_length": 150,
    "plate_width": 90,
    "plate_thickness": 12,
    "hole_diameter": 8,
    "edge_offset": 12,
}


def wait_job(
    api: Api, project: str, job_id: str, want: set[str], timeout: float = 180.0
) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        view = api.client.get(f"{V1}/projects/{project}/workflow-runs/{job_id}").json()
        if view["status"] in want:
            return view
        assert (
            view["status"] not in ("failed", "cancelled") or view["status"] in want
        ), view
        assert time.monotonic() < deadline, view
        time.sleep(0.1)


def run(api: Api, project: str, wid: str, values: dict, name: str) -> dict:
    accepted = api.client.post(
        f"{V1}/projects/{project}/workflows/{wid}/runs",
        json={"values": values, "document_name": name, "adapter_id": "freecad"},
    )
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["job_id"]
    view = wait_job(api, project, job_id, {"approval_required"})
    ok = api.client.post(
        f"{V1}/projects/{project}/workflow-runs/{job_id}/approve",
        json={"plan_hash": view["approval"]["plan_hash"]},
    )
    assert ok.status_code == 202
    return wait_job(api, project, job_id, {"completed"})


def test_a_saved_flagship_reproduces_the_plate_with_new_dimensions_and_its_macro_agrees() -> (
    None
):
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    macro_file: Path | None = None
    saved: Path | None = None
    try:
        project = api.project()
        flagship = api.to_approval(project)
        assert (
            api.post_settled(project, flagship["id"], "approve")["status"]
            == "completed"
        )
        created = api.client.post(
            f"{V1}/projects/{project}/workflows",
            json=body_from_request(api, project, flagship["id"]),
        )
        assert created.status_code == 201, created.text
        wid = created.json()["id"]

        same = run(
            api, project, wid, SAME, "plate_same"
        )  # original values: the same plate again
        changed = run(api, project, wid, CHANGED, "plate_150")
        assert same["result"]["validation_status"] in ("pass", "warn") and changed[
            "result"
        ]["validation_status"] in ("pass", "warn")
        checks = {
            c["id"]: c
            for v in changed["result"]["report"]["validated"]
            if v["source"] == "plan_expectations"
            for c in v["checks"]
        }
        assert checks["exp_bbox_x"]["measured"] == pytest.approx(
            150, abs=0.01
        ) and checks["exp_bbox_y"]["measured"] == pytest.approx(90, abs=0.01)
        assert (
            checks["exp_bbox_z"]["measured"] == pytest.approx(12, abs=0.01)
            and checks["exp_hole_count"]["measured"] == 4
        )
        assert all(c["status"] == "pass" for c in checks.values()), (
            checks
        )  # independent measurement, not the run's own report
        centers = [checks[f"hole_{k}_center"]["expected"] for k in (1, 2, 3, 4)]
        assert centers == [[12, 12], [138, 12], [12, 78], [138, 78]]

        with api.runtime.session_factory() as session:
            assert (
                len(list(session.scalars(select(CadRevision)))) == 3
            )  # the flagship and the two workflow runs

        def volume(
            report: dict,
        ) -> float:  # the independent inspection's body volume, kept in every report
            return float(report["inspection"]["body"]["volume_mm3"])

        flagship_report = api.client.get(
            f"{V1}/projects/{project}/requests/{flagship['id']}"
        ).json()["report"]
        flagship_volume = volume(flagship_report)
        assert volume(same["result"]["report"]) == pytest.approx(
            flagship_volume, rel=1e-4
        )  # same values, same plate
        assert volume(changed["result"]["report"]) != pytest.approx(
            flagship_volume, rel=1e-2
        )

        # The macro: FreeCAD (not the app) runs it, and it builds the same volume as the workflow run.
        name = f"wfmacro_{uuid.uuid4().hex[:8]}"
        text = api.client.post(
            f"{V1}/projects/{project}/workflows/{wid}/macro",
            json={"values": CHANGED, "document_name": name},
        ).text
        macro_file = (
            Path.home() / f"{name}.py"
        )  # not named build.py: FreeCAD silently skips that
        macro_file.write_text(text)
        out = subprocess.run(
            [str(find_freecad_cmd()), str(macro_file)],
            capture_output=True,
            text=True,
            timeout=180,
            stdin=subprocess.DEVNULL,
            env={**os.environ},
        )
        line = next(
            (ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None
        )
        assert line is not None, (out.stdout[-800:], out.stderr[-800:])
        assert json.loads(line.removeprefix("RESULT "))["volume_mm3"] == pytest.approx(
            volume(changed["result"]["report"]), rel=1e-4
        )
        printed = next(ln for ln in out.stdout.splitlines() if ln.startswith("Saved "))
        saved = Path(
            printed.removeprefix("Saved ")
        )  # a Snap FreeCAD has its own home folder, so ask the macro where it wrote
        assert saved.is_file() and saved.suffix == ".FCStd"
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
        for path in (
            macro_file,
            saved,
            *(Path.home() / "__pycache__").glob("wfmacro_*.pyc"),
        ):  # FreeCAD leaves a .pyc behind
            if path is not None:
                path.unlink(missing_ok=True)
