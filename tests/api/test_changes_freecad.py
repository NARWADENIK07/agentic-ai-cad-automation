"""F21 through the API on real FreeCAD (marker ``freecad``): dry run, approve and apply, and the call timeout."""

from __future__ import annotations

import hashlib
import math
import shutil
import uuid
from pathlib import Path

import pytest
from api_support import V1, Api

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad


@pytest.fixture
def world():
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    maker = PrimitiveExecutor(root / "build", timeout_seconds=120)
    run(maker, "add_hole", hole_params(), build_plate(maker), "holed")
    plate = maker._document_path("holed").read_bytes()
    made: list[Api] = []

    def start(**runtime) -> tuple[Api, str]:  # noqa: ANN003
        api = Api(
            root / f"api{len(made)}",
            adapter=FreeCADAdapter(),
            default_adapter="freecad",
            **runtime,
        )
        made.append(api)
        project = api.project()
        up = api.client.post(
            f"{V1}/projects/{project}/documents/plate/import?adapter_id=freecad",
            content=plate,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up.status_code == 201, up.text
        return api, project

    yield start, plate, root
    for api in made:
        api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def new_change(api: Api, project: str, feature: str, parameter: str, value: float):  # noqa: ANN201
    return api.client.post(
        f"{V1}/projects/{project}/changes",
        json={
            "document": "plate",
            "feature_id": feature,
            "parameter": parameter,
            "new_value": {"value": value, "unit": "mm"},
        },
    )


def revisions(api: Api, project: str) -> list[dict]:
    return api.client.get(f"{V1}/projects/{project}/documents/plate/revisions").json()[
        "items"
    ]


def download(api: Api, project: str, revision: dict) -> bytes:
    return api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/{revision['id']}/download"
    ).content


def reinspect(root: Path, content: bytes) -> dict:
    """Open a revision file in a fresh FreeCAD workspace and measure it: independent of the change code."""
    ex = PrimitiveExecutor(root / f"check_{uuid.uuid4().hex[:8]}", timeout_seconds=120)
    target = ex._document_path("rev")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    result = ex.execute("inspect_document", {}, source_document="rev")
    assert result.ok, result.error
    return result.data


def test_hole_8_to_10_dry_run_then_approve_creates_a_linked_revision(world):
    start, plate, root = world
    api, project = start()
    created = new_change(api, project, "mount_holes", "diameter", 10.0)
    assert created.status_code == 201, created.text
    view = created.json()
    report = view["report"]
    assert view["status"] == "analyzed" and report["outcome"] == "ok"
    assert [f["id"] for f in report["affected_features"]] == [
        "mount_holes_sketch",
        "mount_holes",
    ]
    expected = -4 * math.pi * (5**2 - 4**2) * 10
    assert report["geometry"]["volume_mm3"]["delta"] == pytest.approx(
        expected, rel=1e-3
    )
    # nothing changed yet: still one revision, byte for byte the uploaded file
    revs = revisions(api, project)
    assert len(revs) == 1 and download(api, project, revs[0]) == plate

    applied = api.client.post(
        f"{V1}/projects/{project}/changes/{view['id']}/approve",
        json={"report_hash": view["report_hash"]},
    )
    assert applied.status_code == 200, applied.text
    revs = revisions(api, project)
    assert applied.json()["status"] == "applied" and [r["number"] for r in revs] == [
        1,
        2,
    ]
    assert revs[1]["change_request_id"] == view["id"] and revs[1][
        "validation_status"
    ] in ("pass", "warn")
    assert (
        download(api, project, revs[0]) == plate
        and hashlib.sha256(plate).hexdigest() == revs[0]["sha256"]
    )
    # independent measurement of the saved revision 2
    measured = reinspect(root, download(api, project, revs[1]))
    holes = measured["body"]["holes"]
    assert [round(h["diameter_mm"], 2) for h in holes] == [10.0] * 4
    assert measured["body"]["volume_mm3"] == pytest.approx(
        report["geometry"]["volume_mm3"]["after"], rel=1e-3
    )
    assert measured["validation"]["status"] in ("pass", "warn")


def test_a_change_that_breaks_the_model_is_failed_and_saves_nothing(world):
    start, plate, _ = world
    api, project = start()
    view = new_change(api, project, "mount_holes", "diameter", 200.0).json()
    assert view["status"] == "failed" and not view["approvable"]
    assert view["report"]["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    refused = api.client.post(
        f"{V1}/projects/{project}/changes/{view['id']}/approve",
        json={"report_hash": view["report_hash"]},
    )
    assert refused.status_code == 400
    revs = revisions(api, project)
    assert len(revs) == 1 and download(api, project, revs[0]) == plate


def test_a_hung_cad_call_is_cut_off_by_the_change_timeout(world):
    start, plate, _ = world
    api, project = start(
        change_call_timeout_seconds=0.05
    )  # FreeCAD needs about 0.2 s: every call times out
    response = new_change(api, project, "mount_holes", "diameter", 10.0)
    assert response.status_code == 201
    view = response.json()
    assert (
        view["status"] == "failed"
        and view["report"]["error"]["code"] == "EXECUTION_TIMEOUT"
    )
    assert (
        view["report"]["error"]["retryable"] is True
        and len(revisions(api, project)) == 1
    )


def test_agent_modify_request_on_real_freecad_resolves_the_name_and_applies(world):
    start, plate, root = world
    api, project = start()

    def field(name, value, unit, span):  # noqa: ANN001, ANN202
        return {"field": name, "value": value, "unit": unit, "source_span": span}

    api.provider.queue(
        {"intent": "modify_parameter", "confidence": 0.9, "reason": "test"},
        {
            "fields": [
                field("document_name", "plate", None, "plate"),
                field("parameter_name", "diameter", None, "diameter"),
                field("new_value", 10, "mm", "10 mm"),
            ]
        },
    )
    rid = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={
            "text": "In document plate set the hole diameter to 10 mm.",
            "adapter_id": "freecad",
        },
    ).json()["id"]
    view = api.settle(project, rid)
    assert view["awaiting"] == "approval", view
    change = api.client.get(f"{V1}/projects/{project}/requests/{rid}/plan").json()[
        "plan"
    ]["change"]
    assert (
        change["report"]["change"]["feature_id"] == "mount_holes_sketch"
        and change["report"]["change"]["old_mm"] == 8.0
    )
    assert len(revisions(api, project)) == 1

    done = api.post_settled(project, rid, "approve")
    assert done["job_status"] == "completed", done
    revs = revisions(api, project)
    assert [r["number"] for r in revs] == [1, 2] and revs[1][
        "change_request_id"
    ] == change["change_id"]
    assert [
        round(h["diameter_mm"], 2)
        for h in reinspect(root, download(api, project, revs[1]))["body"]["holes"]
    ] == [10.0] * 4
