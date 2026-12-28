"""F37, D-088, point 9a: what a job and a measurement say when FreeCAD was stopped but could not be closed."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest
from api_support import ANSWERS, FLAGSHIP, V1, Api, flagship_script
from drawing_support import Shop
from jobs_support import SLEEPER, SlowAdapter

from cad_adapters.mock import MockAdapter
from cad_engine.executor.process import SubprocessLauncher
from common.cancellation import PROCESS_LEFT_AFTER_CANCEL, PROCESS_LEFT_AFTER_TIMEOUT
from common.errors import ErrorCode
from common.results import ResultEnvelope
from tests.unit.process_left_support import refused_kills
from tests.unit.test_execute_batch import chain, executor


@pytest.fixture
def refused():
    with refused_kills() as groups:
        yield groups


class SlowBatch(MockAdapter):
    """Plans run as one real batch on the scripted FreeCAD, whose second step hangs."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder, self.in_cad = folder, threading.Event()

    def get_capabilities(self):
        report = super().get_capabilities()
        report.data.features["batched_runtime"] = True
        return report

    def execute_batch(self, operations, on_result=None):
        first = self.execute_operation(operations[0])
        on_result(0, first)
        out = executor(self.folder, {1: "hang"}).execute_batch(
            chain(2),
            lambda k, _: self.in_cad.set(),  # step 0 is accepted, step 1 hangs
        )
        on_result(1, out[1])
        return [first, out[1]]


def run(tmp_path: Path, kind: str, why: str):
    """The last event, the job and the number of the process, for a chat request."""
    adapter = SlowAdapter(tmp_path) if kind == "single" else SlowBatch(tmp_path)
    api = Api(tmp_path, adapter=adapter)
    try:
        project = api.project()
        api.provider.queue(*flagship_script())
        body = {"text": FLAGSHIP} | ({"timeout_seconds": 2} if why == "timeout" else {})
        first = api.client.post(f"{V1}/projects/{project}/requests", json=body).json()
        url = f"{V1}/projects/{project}/jobs/{first['job_id']}"
        api.settle(project, first["id"])
        api.post_settled(project, first["id"], "clarifications", {"answers": ANSWERS})
        approve = f"{V1}/projects/{project}/requests/{first['id']}/approve"
        api.client.post(approve, json={})
        if why == "cancel":
            assert adapter.in_cad.wait(10)
            time.sleep(0.2)
            assert api.client.post(f"{url}/cancel").status_code == 200
        view = api.settle(project, first["id"])
        job = api.client.get(url).json()
        listed = api.client.get(f"{url}/events").json()
        rows = listed["items"] if isinstance(listed, dict) else listed
        assert view["revision"] is None
        return rows[-1], job
    finally:
        api.runtime.close()


@pytest.mark.parametrize("kind", ["single", "batch"])
def test_a_cancelled_job_says_that_freecad_may_still_run(tmp_path, refused, kind):
    last, job = run(tmp_path, kind, "cancel")
    (group,) = refused
    assert (last["type"], job["status"], job["error"]) == ("cancelled", "cancelled", None)  # fmt: skip
    assert last["payload"] == {
        "reason": "cancelled_by_user",
        "message": PROCESS_LEFT_AFTER_CANCEL,
        "process_left": True,
        "process_id": group,
    }


@pytest.mark.parametrize("kind", ["single", "batch"])
def test_a_job_that_ran_out_of_time_says_that_freecad_may_still_run(tmp_path, refused, kind):  # fmt: skip
    last, job = run(tmp_path, kind, "timeout")
    (group,) = refused
    assert (last["type"], job["status"]) == ("failed", "failed")
    assert job["error"]["code"] == "EXECUTION_TIMEOUT"
    assert job["error"]["message"] == PROCESS_LEFT_AFTER_TIMEOUT
    assert last["payload"]["error"]["message"] == PROCESS_LEFT_AFTER_TIMEOUT
    assert last["payload"]["process_id"] == group


def test_a_cancel_whose_kill_works_says_what_it_said_before(tmp_path) -> None:
    last, _ = run(tmp_path, "single", "cancel")
    assert last["payload"] == {"reason": "cancelled_by_user"}


class HangsAt(MockAdapter):
    """One operation runs a long process, started like FreeCAD is."""

    folder: Path
    operation = ""

    def execute_operation(self, operation):
        if operation.operation != self.operation:
            return super().execute_operation(operation)
        SubprocessLauncher().launch(
            [sys.executable, "-c", SLEEPER, str(self.folder / "child.pid")],
            env=dict(os.environ),
            cwd=self.folder,
            timeout_seconds=60,
        )
        return ResultEnvelope.fail(ErrorCode.EXECUTION_FAILED, "Stopped.")


def shop_that_hangs_at(tmp_path: Path, operation: str, **runtime) -> Shop:
    def make() -> HangsAt:
        adapter = HangsAt(export_formats=["FCStd"], writes_files=True)
        adapter.folder, adapter.operation = tmp_path, operation
        return adapter

    return Shop(tmp_path, make, **runtime)


@pytest.mark.parametrize("why", ["cancel", "timeout"])
def test_a_drawing_job_says_it_too(tmp_path, refused, why) -> None:
    shop = shop_that_hangs_at(tmp_path, "add_section_view")
    try:
        out = shop.create(**({"timeout_seconds": 2} if why == "timeout" else {}))
        job_id = out.json()["job_id"]
        if why == "cancel":
            end = time.monotonic() + 10
            while not (tmp_path / "child.pid").exists():
                assert time.monotonic() < end
                time.sleep(0.01)
            url = f"{V1}/projects/{shop.project}/jobs/{job_id}/cancel"
            assert shop.client.post(url).status_code == 200
        job = shop.finished(job_id)
        payload = shop.events(job_id)[-1]["payload"]
        if why == "cancel":
            assert payload["message"] == PROCESS_LEFT_AFTER_CANCEL
        else:
            assert job["error"]["message"] == PROCESS_LEFT_AFTER_TIMEOUT
        assert {payload["process_id"]} == refused
        shop.nothing_saved()
    finally:
        shop.api.runtime.close()


def test_the_web_app_knows_the_text_of_the_server() -> None:
    web = Path(__file__).parents[2] / "apps/web/src/services/process-left.ts"
    assert f'"{PROCESS_LEFT_AFTER_TIMEOUT}"' in web.read_text(encoding="utf-8")


def test_measuring_a_part_says_it_too(tmp_path, refused) -> None:
    shop = shop_that_hangs_at(tmp_path, "inspect_shape", measure_timeout_seconds=1.0)
    try:
        out = shop.client.get(f"{shop.documents}/plate/drawing-options")
        assert out.status_code == 504 and refused
        error = out.json()["error"]
        assert (error["code"], error["message"]) == ("EXECUTION_TIMEOUT", PROCESS_LEFT_AFTER_TIMEOUT)  # fmt: skip
        assert set(error) == {"code", "message", "correlation_id", "retryable"}  # C11
    finally:
        shop.api.runtime.close()
