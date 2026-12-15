"""F19 against real FreeCAD (marker ``freecad``): the bridge runs the flagship and the exported files arrive intact."""

from __future__ import annotations

import hashlib
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from bridge_support import (
    ANSWERS,
    FAST,
    FLAGSHIP,
    V1,
    Api,
    Live,
    RunningBridge,
    flagship_script,
)
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad


def test_flagship_on_the_bridge_with_real_freecad_delivers_intact_files():
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    server_side, bridge_side = root / "server", root / "bridge"
    server_side.mkdir(parents=True)
    api = Api(server_side, bridge_options=dict(FAST))
    try:
        with Live(api) as live:
            http = live.http()
            paired = live.pair(http)
            project = api.project()
            with RunningBridge(
                live, paired, bridge_side, adapter=lambda _project: FreeCADAdapter()
            ) as bridge:
                bridge.wait_for("connected", timeout=60)
                api.provider.queue(*flagship_script())
                accepted = api.client.post(
                    f"{V1}/projects/{project}/requests",
                    json={"text": FLAGSHIP, "adapter_id": "bridge"},
                )
                assert accepted.status_code == 202, accepted.text
                rid = accepted.json()["id"]
                assert (
                    api.settle(project, rid, timeout=120)["awaiting"] == "clarification"
                )
                assert (
                    api.post_settled(
                        project, rid, "clarifications", {"answers": ANSWERS}
                    )["awaiting"]
                    == "approval"
                )
                response = api.client.post(
                    f"{V1}/projects/{project}/requests/{rid}/approve", json={}
                )
                assert response.status_code == 202
                done = api.settle(project, rid, timeout=240)
                assert done["job_status"] == "completed", done
                step = next(a for a in done["artifacts"] if a["kind"] == "step")
                served = api.client.get(step["download_url"]).content
                assert served.lstrip().startswith(b"ISO-10303-21")
                produced = list(
                    bridge_side.rglob("*.step")
                )  # the file FreeCAD wrote on the "workstation"
                assert (
                    produced
                    and hashlib.sha256(produced[0].read_bytes()).hexdigest()
                    == hashlib.sha256(served).hexdigest()
                )
                native = next(
                    a for a in done["artifacts"] if a["kind"] == "native_revision"
                )
                assert native["sha256"] and next(
                    a for a in done["artifacts"] if a["kind"] == "preview_mesh"
                )
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
