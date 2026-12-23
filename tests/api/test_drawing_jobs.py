"""F33 Step 4 part 5: the ``drawing_build`` job: progress, cancel, timeout, failed checks, and what is left behind."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest
from drawing_support import Shop
from tests.unit.test_drawing_build import ungrouped
from jobs_support import SLEEPER, pid_alive

from cad_adapters.mock import MockAdapter
from cad_adapters.mock import drawing as mock_drawing
from cad_engine.executor.process import SubprocessLauncher
from common.errors import ErrorCode
from common.results import ResultEnvelope
from engineering.drawing_engine.build import STAGES


class Hanging(MockAdapter):
    """``add_section_view`` runs a long-sleeping child process, started like FreeCAD is."""

    in_cad = threading.Event()
    folder = None

    def execute_operation(self, operation):
        if operation.operation != "add_section_view":
            return super().execute_operation(operation)
        pid_file = self.folder / "child.pid"
        self.in_cad.set()
        out = SubprocessLauncher().launch(
            [sys.executable, "-c", SLEEPER, str(pid_file)],
            env=dict(os.environ),
            cwd=self.folder,
            timeout_seconds=120,
        )
        assert out.cancelled or out.timed_out
        return ResultEnvelope.fail(ErrorCode.EXECUTION_FAILED, "The CAD process was stopped.")  # fmt: skip


def _hanging(tmp_path) -> Shop:
    Hanging.in_cad, Hanging.folder = threading.Event(), tmp_path
    return Shop(tmp_path, lambda: Hanging(export_formats=["FCStd"], writes_files=True))


def _child(tmp_path) -> int:
    deadline = time.monotonic() + 10
    path = tmp_path / "child.pid"
    while not path.exists() or not path.read_text():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return int(path.read_text())


@pytest.fixture
def shop(tmp_path):
    made = Shop(tmp_path)
    yield made
    made.api.runtime.close()


def test_progress_events_name_each_stage_in_order(shop) -> None:
    job = shop.drawing()
    events = shop.events(job["id"])
    assert [e["type"] for e in events] == [
        "queued", "started", *["progress"] * (len(STAGES) + 1), "completed",
    ]  # fmt: skip
    assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
    steps = [e["payload"] for e in events if e["type"] == "progress"]
    total = len(STAGES) + 1
    assert steps == [
        {"node": name, "status": "running", "step": k, "steps": total}
        for k, name in enumerate([*STAGES, "save"], start=1)
    ]
    assert events[-1]["payload"]["document"] == "plate_drw"


def test_cancel_kills_the_cad_process_and_saves_nothing(tmp_path) -> None:
    shop = _hanging(tmp_path)
    try:
        job_id = shop.create().json()["job_id"]
        pid = _child(tmp_path)
        assert pid_alive(pid)
        url = f"/api/v1/projects/{shop.project}/jobs/{job_id}/cancel"
        assert shop.client.post(url).status_code == 200
        job = shop.finished(job_id)
        assert (job["status"], job["error"]) == ("cancelled", None)
        assert not pid_alive(pid)
        events = shop.events(job_id)
        assert events[-1]["type"] == "cancelled"
        assert events[-2]["payload"]["node"] == "sections"
        shop.nothing_saved()
    finally:
        shop.api.runtime.close()


def test_a_cancel_while_the_adapter_connects_is_a_cancel(tmp_path) -> None:
    """The adapter reports its killed probe as an error; the job must still say ``cancelled``."""
    from common.cancellation import current_token

    class Stopped(MockAdapter):
        def connect(self, config):
            token = current_token()
            if token is None:  # options and the capability check are not a job
                return super().connect(config)
            token.cancel()
            return ResultEnvelope.fail(ErrorCode.SESSION_UNAVAILABLE, "Probe killed.")

    shop = Shop(tmp_path, lambda: Stopped(export_formats=["FCStd"], writes_files=True))
    try:
        job = shop.finished(shop.create().json()["job_id"])
        assert (job["status"], job["error"]) == ("cancelled", None)
        shop.nothing_saved()
    finally:
        shop.api.runtime.close()


def test_a_job_submitted_twice_can_still_be_cancelled(tmp_path) -> None:
    """The first job after a start is submitted by the queue's recovery and by its caller."""
    shop = _hanging(tmp_path)
    try:
        shop.api.runtime.job_queue()  # exists already, so the first submit is the only one
        job_id = shop.create().json()["job_id"]
        pid = _child(tmp_path)
        queue = shop.api.runtime.job_queue()
        queue._run(job_id)  # the second submission: it cannot claim the job
        queue.cancel(job_id)
        deadline = time.monotonic() + 5
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        alive = pid_alive(pid)
        if alive:
            os.kill(pid, 9)  # do not wait for the sleeper
        assert not alive
        shop.finished(job_id)
        shop.nothing_saved()
    finally:
        shop.api.runtime.close()


def test_a_timeout_kills_the_cad_process_and_saves_nothing(tmp_path) -> None:
    shop = _hanging(tmp_path)
    try:
        out = shop.create(timeout_seconds=2)
        job = shop.finished(out.json()["job_id"])
        assert job["status"] == "failed"
        assert job["error"]["code"] == "EXECUTION_TIMEOUT"
        assert Hanging.in_cad.is_set() and not pid_alive(_child(tmp_path))
        assert shop.events(job["id"])[-1]["type"] == "failed"
        shop.nothing_saved()
    finally:
        shop.api.runtime.close()


def test_a_cancel_between_two_steps_is_seen(shop, monkeypatch) -> None:
    """No process runs at that moment, so the flag itself must stop the build."""
    real = mock_drawing.run

    def run(name, *args):
        if name == "set_title_block":
            for job in shop.api.runtime.job_queue().store.active_ids_started():
                shop.api.runtime.job_queue().store.flag_cancel(job)
        return real(name, *args)

    from backend.app.jobs.states import JobStatus
    from backend.app.jobs.store import JobStore

    monkeypatch.setattr(
        JobStore,
        "active_ids_started",
        lambda self: self.active_ids(JobStatus.STARTED),
        raising=False,
    )
    monkeypatch.setattr(mock_drawing, "run", run)
    job = shop.finished(shop.create().json()["job_id"])
    assert job["status"] == "cancelled"
    shop.nothing_saved()


def test_a_failed_check_discards_the_staged_drawing_and_saves_nothing(
    shop, monkeypatch
) -> None:
    broken = [{"id": "broken", "status": "fail"}]
    monkeypatch.setattr(mock_drawing, "sheet_checks", lambda *_: broken)
    job = shop.finished(shop.create().json()["job_id"])
    assert job["status"] == "failed"
    assert job["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert "broken" in job["error"]["message"]
    assert shop.events(job["id"])[-2]["payload"]["node"] == "export"
    shop.nothing_saved()
    monkeypatch.undo()
    shop.drawing()  # the name is free again


def test_a_warning_is_saved_and_shown(shop, monkeypatch) -> None:
    ungrouped(monkeypatch)  # an older drawing: labels of equal positions overlap
    holes = shop.part["body"]["holes"]
    shop.part["body"]["holes"] = [holes[k] for k in (0, 2, 1, 3)]  # along X
    job = shop.drawing()
    assert job["result"]["validation_status"] == "warn"
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    assert sheet["validation"]["status"] == "warn"


@pytest.mark.parametrize("fails", ["save", "native", "preview"])
def test_a_failure_while_saving_leaves_nothing(shop, monkeypatch, fails) -> None:
    from backend.app.repositories.runs import RevisionLinkRepository

    if fails == "save":

        def boom(*_a, **_k):
            raise RuntimeError("injected")

        monkeypatch.setattr(RevisionLinkRepository, "add", boom)
        code = "INTERNAL_ERROR"
    else:
        # An adapter that names files which are not there: nothing may be saved on its word.
        shop.make = lambda: MockAdapter(export_formats=["FCStd"], writes_files=False)
        code = "EXPORT_FAILED"
        if fails == "preview":

            class NoPreview(MockAdapter):
                def execute_operation(self, operation):
                    out = super().execute_operation(operation)
                    if operation.operation == "export_drawing":
                        out.data["file"] = "/nowhere/x.svg"
                    return out

            shop.make = lambda: NoPreview(export_formats=["FCStd"], writes_files=True)
    job = shop.finished(shop.create().json()["job_id"])
    assert (job["status"], job["error"]["code"]) == ("failed", code)
    shop.nothing_saved()


def test_two_builds_of_the_same_name_save_one_drawing(shop, monkeypatch) -> None:
    gate = threading.Barrier(2, timeout=20)
    real = mock_drawing.run

    def run(name, *args):
        if name == "export_drawing":
            gate.wait()  # both passed the name check of the request and are about to save
        return real(name, *args)

    monkeypatch.setattr(mock_drawing, "run", run)
    ids = [shop.create().json()["job_id"] for _ in range(2)]
    jobs = [shop.finished(i) for i in ids]
    assert sorted(j["status"] for j in jobs) == ["completed", "failed"]
    (lost,) = [j for j in jobs if j["status"] == "failed"]
    # Which one depends on the moment: the name is taken, or the other save still holds the lock.
    assert lost["error"]["code"] in ("CONFLICT", "DOCUMENT_LOCKED")
    assert shop.names() == ["plate", "plate_drw"]
    svgs = list((shop.api.runtime.workspace / "artifacts").rglob("*.svg"))
    assert len(svgs) == 1  # the loser's preview is gone


def test_the_part_must_still_be_the_requested_file_when_the_job_runs(shop) -> None:
    (stored,) = (shop.api.runtime.workspace / "store").rglob("r0001.FCStd")
    good = stored.read_bytes()
    stored.write_bytes(good + b"x")
    job = shop.finished(shop.create().json()["job_id"])
    assert job["status"] == "failed" and job["error"]["code"] == "INTERNAL_ERROR"
    shop.nothing_saved()
