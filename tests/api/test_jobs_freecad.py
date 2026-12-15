"""F13 against real FreeCAD (marker ``freecad``): the flagship runs in a worker and saves a revision."""

from __future__ import annotations

import shutil
import uuid

import pytest
from api_support import ANSWERS, FLAGSHIP, V1, Api, flagship_script
from sqlalchemy import select

from backend.app.core.environment_check import OUTPUT_DIR
from backend.app.database.models import CadRevision
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad


def test_flagship_job_runs_in_a_worker_on_freecad_and_saves_a_revision():
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        project = api.project()
        api.provider.queue(*flagship_script())
        accepted = api.client.post(
            f"{V1}/projects/{project}/requests",
            json={"text": FLAGSHIP, "adapter_id": "freecad"},
        )
        assert accepted.status_code == 202
        rid, job_id = accepted.json()["id"], accepted.json()["job_id"]
        assert api.settle(project, rid)["awaiting"] == "clarification"
        assert (
            api.post_settled(
                project,
                rid,
                "clarifications",
                {"answers": ANSWERS},
            )["awaiting"]
            == "approval"
        )
        done = api.post_settled(project, rid, "approve")
        assert done["job_status"] == "completed", done
        events = api.client.get(f"{V1}/projects/{project}/jobs/{job_id}/events").json()[
            "items"
        ]
        kinds = [e["type"] for e in events if e["type"] != "progress"]
        assert kinds == [
            "queued",
            "started",
            "approval_required",
            "validation_started",
            "completed",
        ]
        assert events[-1]["payload"]["revision_id"] and events[-1]["payload"][
            "validation_status"
        ] in ("pass", "warn")
        preview = next(a for a in done["artifacts"] if a["kind"] == "preview_mesh")
        served = api.client.get(
            preview["preview_url"]
        )  # F17: the real mesh over the API
        assert served.status_code == 200 and served.content[:4] == b"glTF"
        step = next(a for a in done["artifacts"] if a["kind"] == "step")
        assert (
            api.client.get(step["download_url"])
            .content.lstrip()
            .startswith(b"ISO-10303-21")
        )
        with api.runtime.session_factory() as session:
            assert len(list(session.scalars(select(CadRevision)))) == 1
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
