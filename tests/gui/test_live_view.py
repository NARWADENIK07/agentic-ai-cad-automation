"""F57 against a real FreeCAD window. Opens a window; runs only with ``-m freecad_gui``.

    python -m pytest -m freecad_gui tests/gui

Uses a virtual display when ``xvfb-run`` is installed, otherwise this desktop. ``FREECAD_GUI`` names the program when
it is not next to the command-line one. The add-on is loaded from the test's own folder with settings of its own, so
the person's FreeCAD is not changed.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import signal
import subprocess
import time
import uuid
from pathlib import Path

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, flagship_script
from install_freecad_addon import install
from langgraph.checkpoint.memory import InMemorySaver

from agent_core.audit import FileAuditSink
from agent_core.execution import ExecutionDeps
from agent_core.graph import (
    AgentDeps,
    build_graph,
    resume_approval,
    resume_request,
    start_request,
)
from backend.app.core.environment_check import OUTPUT_DIR, find_freecad_cmd
from cad_adapters.base.models import (
    AdapterConfig,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from cad_adapters.freecad import FreeCADAdapter
from cad_adapters.freecad_live import FreeCADLiveAdapter, LiveWindow
from cad_engine.executor.process import cad_process_environment
from common.errors import ErrorCode
from llm_gateway import FakeProvider, LLMGateway
from storage.revisions import FilesystemRevisionStore

pytestmark = pytest.mark.freecad_gui

BOX = "Create a box with length 100 mm, width 60 mm and height 30 mm."
PLATE_VOLUME = 120 * 80 * 10 - 4 * math.pi * 16 * 10


def mm(value: float) -> dict:
    return {"value": value, "unit": "mm"}


def gui_command() -> list[str]:
    configured = os.environ.get("FREECAD_GUI")
    if configured:
        program = Path(configured)
    else:
        cmd = find_freecad_cmd()
        assert cmd is not None, "FreeCAD was not found"
        names = {"freecad.cmd": "freecad", "freecadcmd": "freecad"}
        program = cmd.with_name(names.get(cmd.name.lower(), "freecad"))
    virtual = shutil.which("xvfb-run")
    return ([virtual, "-a"] if virtual else []) + [str(program)]


class Window:
    """A running FreeCAD with the add-on, and the hand of a person."""

    def __init__(self, folder: Path) -> None:
        self.home = folder / "home"
        self.home.mkdir()
        mods = folder / "mods"
        install(mods)
        shutil.copytree(Path(__file__).parent / "hand_addon", mods, dirs_exist_ok=True)
        self.log = (folder / "freecad.log").open("w")
        self.process = subprocess.Popen(
            [
                *gui_command(),
                "--user-cfg", str(folder / "user.cfg"),
                "--system-cfg", str(folder / "system.cfg"),
                *(a for m in ("CADStudioLive", "CADStudioTestHand") for a in ("-M", str(mods / m))),
            ],
            env={**cad_process_environment(), "CADSTUDIO_LIVE_HOME": str(self.home)},
            stdout=self.log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )  # fmt: skip
        self.wait(lambda: LiveWindow(self.home).status()[0], 45)

    def wait(self, ready, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not ready():
            assert self.process.poll() is None, "FreeCAD ended"
            assert time.monotonic() < deadline, "FreeCAD did not answer"
            time.sleep(0.05)

    def hand(self, word: str) -> dict:
        answer = self.home / "hand.json"
        answer.unlink(missing_ok=True)
        (self.home / "hand.new.txt").write_text(word)
        (self.home / "hand.new.txt").replace(self.home / "hand.txt")
        self.wait(answer.is_file, 20)
        state = json.loads(answer.read_text())
        assert "failed" not in state, state
        return state

    def stop(self) -> None:
        try:
            if self.process.poll() is None:
                self.hand("quit")
            self.process.wait(10)
        except (AssertionError, subprocess.TimeoutExpired):
            os.killpg(self.process.pid, signal.SIGKILL)  # only the group started here
            self.process.wait()
        self.log.close()


@pytest.fixture(scope="module")
def window():
    folder = OUTPUT_DIR / "test_workspaces" / f"gui_{uuid.uuid4().hex}"
    folder.mkdir(parents=True)
    opened = None
    try:
        opened = Window(folder)
        yield opened
    finally:
        if opened is not None:
            opened.stop()
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def adapter(window, workspace) -> FreeCADLiveAdapter:
    made = FreeCADLiveAdapter(window=LiveWindow(window.home))
    opened = made.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=60)
    )
    assert opened.ok, opened.error
    return made


def agent(workspace: Path, adapter: FreeCADLiveAdapter, script: list):
    execution = ExecutionDeps(
        adapter=adapter,
        store=FilesystemRevisionStore(workspace / "store"),
        audit=FileAuditSink(workspace / "audit.jsonl"),
        artifacts_dir=workspace / "artifacts",
    )
    deps = AgentDeps(gateway=LLMGateway(FakeProvider(script)), execution=execution)
    return build_graph(deps, InMemorySaver()), execution.store


def box_script() -> list:
    spans = {"length": 100, "width": 60, "height": 30}
    fields = [
        {"field": f, "value": v, "unit": "mm", "source_span": f"{f} {v} mm"}
        for f, v in spans.items()
    ]
    return [{"intent": "create_box", "confidence": 0.9, "reason": "t"}, {"fields": fields}]  # fmt: skip


def check_done(done) -> None:
    assert done.status == "completed", done.error
    assert {v["source"]: v["status"] for v in done.report["validated"]} == {
        "adapter_inspection": "pass",
        "plan_expectations": "pass",
    }
    assert done.revision["number"] == 1 and done.revision["adapter_id"] == "freecad"


def step(operation: str, params: dict, source: str | None, target: str):
    return OperationRequest(
        operation=operation,
        params=params,
        source=DocumentRef(name=source) if source else None,
        target_name=target,
    )


def sketch(target: str):
    rectangle = {"type": "rectangle", "origin": {"x": mm(0), "y": mm(0)}, "width": mm(40), "height": mm(30)}  # fmt: skip
    params = {"sketch_id": "base_sketch", "plane": "XY", "geometry": [rectangle]}
    return step("create_sketch", params, None, target)


def pad(source: str, target: str, sketch_id: str = "base_sketch"):
    params = {"feature_id": "base_pad", "sketch_id": sketch_id, "length": mm(10)}
    return step("add_pad", params, source, target)


def test_the_plate_is_drawn_after_approval_and_undone_and_redone(
    window, workspace, adapter
):
    before = window.hand("state")["documents"]
    graph, store = agent(workspace, adapter, flagship_script())
    first = start_request(graph, user_request=FLAGSHIP, **IDS)
    second = resume_request(graph, first.request_id, FLAGSHIP_ANSWERS)
    assert second.status == "awaiting_approval"
    assert window.hand("state")["documents"] == before  # nothing before approval
    done = resume_approval(graph, second.request_id, "approve")
    check_done(done)

    drawn = window.hand("state")
    assert drawn["documents"] == before + 1 and not drawn["in_edit"]
    assert [n.split()[1] for n in drawn["undo"]] == ["add_hole", "add_pad", "create_sketch"]  # fmt: skip
    assert drawn["volume"] == pytest.approx(PLATE_VOLUME, rel=1e-4)
    assert window.hand("undo")["objects"] == 0
    redone = window.hand("redo")
    assert redone["volume"] == pytest.approx(drawn["volume"], rel=1e-9)

    # The saved part is an ordinary document: change it, export it and draw it without the window.
    headless = FreeCADAdapter()
    assert headless.connect(
        AdapterConfig(workspace_root=str(workspace / "later"), timeout_seconds=60)
    ).ok
    assert headless.import_document(
        "plate", store.revision_path("proj_test", "mounting_plate")
    ).ok
    found = headless.inspect_document(DocumentRef(name="plate")).data
    parameter = next(
        n
        for f in found["features"]
        if f["id"] == "base_sketch"
        for n, v in f["parameters"]["dimensions"].items()
        if v == pytest.approx(120)
    )
    changed = headless.execute_operation(
        step(
            "modify_parameter",
            {"feature_id": "base_sketch", "parameter": parameter, "value": mm(150)},
            "plate",
            "longer",
        )
    )
    assert changed.ok, changed.error
    size = headless.inspect_document(DocumentRef(name="longer")).data["body"][
        "bounding_box_mm"
    ]["size"]
    assert size == pytest.approx([150, 80, 10], abs=0.01)
    assert headless.export_document(
        ExportRequest(document=DocumentRef(name="plate"), target_format="STEP")
    ).ok
    sheet = headless.execute_operation(
        step(
            "create_drawing",
            {
                "source_document": "plate",
                "sheet": "A3",
                "standard": "ISO",
                "projection": "first_angle",
                "scale": 1.0,
                "title": "Plate",
            },
            None,
            "sheet",
        )
    )
    assert sheet.ok, sheet.error
    view = {"view_id": "top", "direction": "top", "show_hidden": False, "position": {"x": mm(200), "y": mm(180)}}  # fmt: skip
    drawn_view = headless.execute_operation(step("add_view", view, "sheet", "sheet2"))
    assert drawn_view.ok, drawn_view.error


def test_the_box_is_drawn_as_sketch_and_pad(window, workspace, adapter):
    graph, _ = agent(workspace, adapter, box_script())
    first = start_request(graph, user_request=BOX, **IDS)
    assert first.status == "awaiting_approval"
    check_done(resume_approval(graph, first.request_id, "approve"))
    drawn = window.hand("state")
    assert drawn["volume"] == pytest.approx(100 * 60 * 30, rel=1e-6)
    assert len(drawn["undo"]) == 2


def test_a_failing_step_leaves_the_earlier_ones(window, workspace, adapter):
    assert adapter.execute_operation(sketch("f_s0")).ok
    before = window.hand("state")
    failed = adapter.execute_operation(pad("f_s0", "f_s1", sketch_id="nothing"))
    assert failed.error.code == ErrorCode.NOT_FOUND
    assert window.hand("state") == before
    assert not (workspace / "cad/documents/f_s1.FCStd").exists()
    assert not (window.home / "documents/f_s1.FCStd").exists()


def test_an_edit_between_two_steps_is_a_conflict(window, adapter):
    assert adapter.execute_operation(sketch("e_s0")).ok
    edited = window.hand("edit")
    refused = adapter.execute_operation(pad("e_s0", "e_s1"))
    assert refused.error.code == ErrorCode.CONFLICT
    assert refused.error.message == "The document was changed during the run."
    assert window.hand("state") == edited  # the edit is still there


def test_a_closed_document_is_session_unavailable(window, adapter):
    assert adapter.execute_operation(sketch("c_s0")).ok
    window.hand("close")
    refused = adapter.execute_operation(pad("c_s0", "c_s1"))
    assert refused.error.code == ErrorCode.SESSION_UNAVAILABLE
    assert adapter.execute_operation(sketch("d_s0")).ok  # the next plan can start
