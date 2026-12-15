"""F27 batches on real FreeCAD (marker ``freecad``): a failing item is isolated, and cancelling kills the running process."""

from __future__ import annotations

import hashlib
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api
from sqlalchemy import select
from workflows_support import NEW, definition

from backend.app.core.environment_check import OUTPUT_DIR
from backend.app.database.models import CadRevision
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad

# Valid parameters whose holes touch the plate edge (zero wall): FreeCAD builds it and the independent validation refuses it.
TANGENT = {
    "plate_length": 100,
    "plate_width": 100,
    "plate_thickness": 5,
    "hole_diameter": 20,
    "edge_offset": 10,
}
FINISHED = ("completed", "completed_with_errors", "failed", "cancelled")


RUNTIME = "cad_engine/runtime/freecad_runtime.py"  # every FreeCAD process of the app (launcher and children) has this argument


def freecad_processes() -> list[int]:
    """Process ids of the app's FreeCAD runs: an argument of the process is the runtime script itself.

    A shell started with ``-c`` (this test's own runner) only quotes the script name inside one long argument, so it is skipped.
    """
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                argv = (
                    (entry / "cmdline")
                    .read_bytes()
                    .decode(errors="replace")
                    .split("\0")
                )
            except OSError:
                continue
            if any(a.endswith(RUNTIME) for a in argv) and "-c" not in argv[1:2]:
                found.append(int(entry.name))
    return found


def no_freecad_left() -> None:
    assert freecad_processes() == [], "a FreeCAD process of the app is still running"


def start(api: Api, project: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    wid = api.client.post(
        f"{V1}/projects/{project}/workflows", json={"definition": definition()}
    ).json()["id"]
    batch = api.client.post(
        f"{V1}/projects/{project}/batches",
        json={
            "workflow_id": wid,
            "items": items,
            "document_prefix": "fc",
            "adapter_id": "freecad",
        },
    ).json()
    ok = api.client.post(
        f"{V1}/projects/{project}/batches/{batch['id']}/confirm",
        json={"batch_hash": batch["batch_hash"], "confirm_item_count": len(items)},
    )
    assert ok.status_code == 202, ok.text
    return batch


def view(api: Api, project: str, batch_id: str) -> dict[str, Any]:
    return api.client.get(f"{V1}/projects/{project}/batches/{batch_id}").json()


def assert_revisions_intact(api: Api, completed: int) -> None:
    """Exactly one revision per completed item, each file present with the recorded size and hash."""
    with api.runtime.session_factory() as session:
        rows = list(session.scalars(select(CadRevision)))
    assert len(rows) == completed
    for row in rows:
        data = (api.runtime.workspace / "store" / row.storage_key).read_bytes()
        assert (
            len(data) == row.size_bytes > 0
            and hashlib.sha256(data).hexdigest() == row.sha256
        )


def test_a_failing_item_is_isolated_on_freecad() -> None:
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        no_freecad_left()  # the checks below mean something only when nothing else of the app runs
        project = api.project()
        batch = start(
            api,
            project,
            [
                {"values": NEW},
                {"values": TANGENT},
                {"values": {**NEW, "plate_length": 160}},
            ],
        )
        deadline = time.monotonic() + 180
        while (done := view(api, project, batch["id"]))["status"] not in FINISHED:
            assert time.monotonic() < deadline, done
            time.sleep(0.1)
        assert done["status"] == "completed_with_errors"
        assert [i["status"] for i in done["items"]] == [
            "completed",
            "failed",
            "completed",
        ]
        assert (
            done["items"][1]["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
            and done["items"][1]["revision_id"] is None
        )
        assert [
            i["validation_status"] for i in (done["items"][0], done["items"][2])
        ] == ["pass", "pass"]
        assert_revisions_intact(api, 2)  # the bad item saved nothing
        no_freecad_left()
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)


def test_cancel_during_an_item_kills_the_freecad_process_and_keeps_finished_revisions() -> (
    None
):
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        no_freecad_left()
        project = api.project()
        batch = start(
            api,
            project,
            [{"values": {**NEW, "plate_length": 120 + 10 * i}} for i in range(8)],
        )
        deadline = time.monotonic() + 120
        killed_pids: list[int] = []
        while True:  # wait until item 1 or later is running and a FreeCAD process of this workspace is alive
            now = view(api, project, batch["id"])
            running = [i["index"] for i in now["items"] if i["status"] == "running"]
            killed_pids = freecad_processes() if running and running[0] >= 1 else []
            if killed_pids:
                break
            assert now["status"] not in FINISHED and time.monotonic() < deadline, now
            time.sleep(0.01)
        assert (
            api.client.post(
                f"{V1}/projects/{project}/batches/{batch['id']}/cancel"
            ).status_code
            == 200
        )
        deadline = time.monotonic() + 60
        while (done := view(api, project, batch["id"]))["status"] not in FINISHED:
            assert time.monotonic() < deadline, done
            time.sleep(0.05)
        statuses = [i["status"] for i in done["items"]]
        finished = statuses.count("completed")
        assert done["status"] == "cancelled" and finished >= 1
        assert statuses == ["completed"] * finished + ["cancelled"] * (8 - finished), (
            statuses
        )
        no_freecad_left()  # no orphan: the killed process tree is gone
        assert not any(Path("/proc", str(pid)).exists() for pid in killed_pids)
        assert_revisions_intact(
            api, finished
        )  # finished items keep valid revisions; the killed item saved none
        job = api.client.get(f"{V1}/projects/{project}/jobs/{done['job_id']}").json()
        assert job["status"] == "cancelled"
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
