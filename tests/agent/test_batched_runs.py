"""F37, D-088, point 7: plans and drawings leave the same records with and without batching.

``Batched`` is the real FreeCAD adapter on a scripted FreeCAD (real processes, ``tests/unit/scripted_freecad.py``);
``StepByStep`` is the same adapter without the feature. ``BatchMock`` runs whole drawings, which the script cannot.
"""

from __future__ import annotations

import json
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, Env

from agent_core.audit import InMemoryAuditSink
from agent_core.execution.runner import PlanRunner
from agent_core.graph import resume_request, start_request
from agent_core.planning import ExecutionPlan
from backend.app.bridge.remote_adapter import RemoteBridgeAdapter
from cad_adapters.base import (
    AdapterConfig,
    DocumentRef,
    OperationRequest,
    batch_executor,
)
from cad_adapters.freecad import FreeCADAdapter, build_capabilities
from cad_adapters.freecad_live.adapter import build_live_capabilities
from cad_adapters.mock import MockAdapter
from cad_adapters.onshape.adapter import build_capabilities as onshape_capabilities
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.protocol import BATCH_OPERATIONS
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope
from engineering.drawing_engine.build import STAGES, build_drawing
from tests.unit.scripted_freecad import events, scripted
from tests.unit.test_drawing_build import _plate, flagship_spec

PROBE = {
    "freecad_version": "1.1.4",
    "modules": dict.fromkeys(("part", "sketcher", "partdesign", "techdraw", "assembly"), True),
}  # fmt: skip


class Batched(FreeCADAdapter):
    """``script`` counts the operations that write a document, over all processes."""

    def __init__(self, folder: Path, script: dict[int, str] | None = None) -> None:
        self.folder, self.script, self.written = folder, script or {}, 0
        executor = PrimitiveExecutor(folder / "ws", scripted(folder / "cad", script))
        super().__init__(executor, lambda: ResultEnvelope.ok_result(PROBE))
        assert self.connect(AdapterConfig(workspace_root=str(folder / "ws"))).ok

    def execute_operation(self, operation: OperationRequest):
        if operation.operation == "inspect_shape":  # the script measures no part
            return ResultEnvelope.ok_result(_plate())
        return super().execute_operation(operation)

    def documents(self) -> list[str]:
        folder = self.folder / "ws" / "documents"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def processes(self) -> int:
        return events(self.folder / "cad").count("start")


class StepByStep(Batched):
    def get_capabilities(self):
        report = super().get_capabilities()
        features = {**report.data.features, "batched_runtime": False}
        return ResultEnvelope.ok_result(report.data.model_copy(update={"features": features}))  # fmt: skip

    def execute_operation(self, operation: OperationRequest):
        if operation.operation in BATCH_OPERATIONS:  # every process counts from 0
            do = self.script.get(self.written)
            scripted(self.folder / "cad", {0: do} if do else {})
            self.written += 1
        return super().execute_operation(operation)


# ---- plans
@pytest.fixture(scope="module")
def plan(tmp_path_factory) -> ExecutionPlan:
    env = Env(tmp_path_factory.mktemp("plan"))
    first = start_request(env.graph, user_request=FLAGSHIP, **IDS)
    second = resume_request(env.graph, first.request_id, FLAGSHIP_ANSWERS)
    return ExecutionPlan.model_validate(second.plan)


def _comparable(value: Any, folder: Path) -> Any:
    """Without the folder, and without ``details.step``, which only a batch gives (D-088, point 3)."""

    def clean(item: Any) -> Any:
        if isinstance(item, dict):
            crash = item.get("code") == ErrorCode.CAD_PROCESS_FAILED.value
            if crash:
                item = item | {"details": {k: v for k, v in item["details"].items() if k != "step"}}  # fmt: skip
            return {k: clean(v) for k, v in item.items()}
        return [clean(v) for v in item] if isinstance(item, list) else item

    return clean(json.loads(json.dumps(value).replace(str(folder), "FOLDER")))


def _run(adapter, plan, results=(), attempts=None):
    audit = InMemoryAuditSink()
    attempts = {} if attempts is None else attempts
    done, error = PlanRunner(adapter, audit, "agent").run_pending(plan, list(results), attempts)  # fmt: skip
    rows = [(e.kind, e.actor, e.data) for e in audit.events(plan.request_id)]
    return done, error, attempts, rows


FAILURES = ("fail", "error", "bad_report", "crash", "wait_fails", "late_wait_fails", "exit_3")  # fmt: skip


@pytest.mark.parametrize(
    "script", [{}, *({at: do} for at in range(3) for do in FAILURES)]
)
def test_a_plan_leaves_the_same_records(tmp_path, plan, script) -> None:
    if script == {0: "exit_3"} or script == {1: "exit_3"}:
        # An abnormal end belongs to the step that was last in its process: in a batch, the last one of the plan.
        out = _run(Batched(tmp_path / "a", script), plan)
        assert [r["ok"] for r in out[0]] == [True, True, False]
        assert out[1]["code"] == "CAD_PROCESS_FAILED"
        return
    seen = []
    for name, kind in (("a", Batched), ("b", StepByStep)):
        adapter = kind(tmp_path / name, script)
        seen.append(_comparable(_run(adapter, plan), tmp_path / name))
    assert seen[0] == seen[1]
    records, error, attempts, rows = seen[0]
    assert len(records) == len(rows) == len(attempts) == (min(script) + 1 if script else 3)  # fmt: skip
    assert (error is None) == (not script)


def test_a_plan_takes_one_process_and_step_by_step_three(tmp_path, plan) -> None:
    for name, kind, processes in (("a", Batched, 1), ("b", StepByStep, 3)):
        adapter = kind(tmp_path / name)
        assert _run(adapter, plan)[1] is None
        assert adapter.processes() == processes and len(adapter.documents()) == 3


def test_a_second_try_goes_on_with_the_failed_step(tmp_path, plan) -> None:
    seen = []
    for name, kind in (("a", Batched), ("b", StepByStep)):
        adapter = kind(tmp_path / name, {1: "crash"})
        results, error, attempts, _ = _run(adapter, plan)
        assert error["code"] == "CAD_PROCESS_FAILED"
        scripted(tmp_path / name / "cad", {})
        adapter.script = {}
        again = _run(adapter, plan, results, attempts)
        assert [(r["step"], r["attempt"], r["ok"]) for r in again[0]] == [(0, 1, True), (1, 1, False), (1, 2, True), (2, 1, True)]  # fmt: skip
        seen.append(_comparable(again, tmp_path / name))
    assert seen[0] == seen[1]


def test_a_crash_names_the_step_of_the_plan_also_in_a_second_try(
    tmp_path, plan
) -> None:
    adapter = Batched(tmp_path, {1: "crash"})
    results, error, attempts, _ = _run(adapter, plan)
    assert error["details"]["step"] == 1
    # Now steps 1 and 2 are left, and the second of them crashes.
    _, error, _, rows = _run(adapter, plan, results, attempts)
    assert error["details"]["step"] == 2
    assert rows[-1][2]["error"]["details"]["step"] == 2


# ---- the adapter
def _operations(plan: ExecutionPlan) -> list[OperationRequest]:
    names = [f"d{s.step}" for s in plan.steps]
    return [
        OperationRequest(operation=s.operation, params=s.params, target_name=names[k], source=DocumentRef(name=names[k - 1]) if k else None)
        for k, s in enumerate(plan.steps)
    ]  # fmt: skip


def test_an_operation_that_cannot_join_runs_alone_and_the_index_still_counts(
    tmp_path, plan
) -> None:
    look = OperationRequest(operation="inspect_document", source=DocumentRef(name="d2"))
    more = [o.model_copy(update={"target_name": f"e{k}", "source": DocumentRef(name=f"e{k - 1}") if k else None}) for k, o in enumerate(_operations(plan))]  # fmt: skip
    adapter, seen = Batched(tmp_path, {2: "crash"}), []
    out = adapter.execute_batch([*_operations(plan)[:2], look.model_copy(update={"source": DocumentRef(name="d1")}), *more], lambda k, e: seen.append((k, e.ok)))  # fmt: skip
    assert seen == [(k, True) for k in range(5)] + [(5, False)]
    assert len(out) == 6 and out[5].error.details["step"] == 5
    assert adapter.processes() == 3


def test_an_unsupported_operation_is_refused_after_the_steps_before_it(tmp_path, plan):
    adapter = Batched(tmp_path)
    adapter._capabilities.operations["add_hole"] = "unsupported"
    out = adapter.execute_batch(_operations(plan))
    assert [e.ok for e in out] == [True, True, False]
    assert out[2].error.code == ErrorCode.CAPABILITY_UNSUPPORTED


def test_only_the_freecad_adapter_batches(tmp_path) -> None:
    freecad = build_capabilities(PROBE)
    assert freecad.features["batched_runtime"] is True

    class Hub:
        def call(self, device, user, project, command, body, timeout):
            return ResultEnvelope.ok_result(freecad.model_dump(mode="json")).model_dump(mode="json")  # fmt: skip

    bridge = RemoteBridgeAdapter(Hub(), user_id="u", project_id="p", device_id="d")
    mock = MockAdapter()
    mock.connect(AdapterConfig(workspace_root="memory"))
    reports = [bridge.get_capabilities().data, mock.get_capabilities().data]
    reports += [build_live_capabilities(freecad), onshape_capabilities()]
    assert [r.features["batched_runtime"] for r in reports] == [False] * 4
    assert batch_executor(bridge) is None and batch_executor(mock) is None
    batched = Batched(tmp_path / "a")
    assert batch_executor(batched) is batched
    assert batch_executor(StepByStep(tmp_path / "b")) is None  # protocol, no feature
    batched.disconnect()
    assert batch_executor(batched) is None


# ---- drawings
class BatchMock(MockAdapter):
    """The mock with ``execute_batch``: whole drawings, with an export."""

    batches = 0

    def get_capabilities(self):
        report = super().get_capabilities()
        report.data.features["batched_runtime"] = True
        return report

    def execute_batch(self, operations, on_result=None):
        self.batches += 1
        out = []
        for index, operation in enumerate(operations):
            out.append(self.execute_operation(operation))
            if on_result is not None:
                on_result(index, out[-1])
            if not out[-1].ok:
                break
        return out


def _drawing(kind: type, source: Path, prepare: Callable[[Any], None], **kwargs):
    adapter = kind(simulated=True, export_formats=["FCStd"])
    assert adapter.connect(AdapterConfig(workspace_root="memory")).ok
    adapter.inspections["plate"] = _plate()
    prepare(adapter)
    stages: list[str] = []
    try:
        result = build_drawing(flagship_spec(source), adapter, source, on_stage=stages.append, **kwargs)  # fmt: skip
        out: Any = {k: v for k, v in vars(result).items() if k != "operation_ids"}
        out["operations"] = len(result.operation_ids)
    except CADError as exc:
        out = (exc.code, exc.message, exc.retryable, exc.details)
    return out, stages, [o.model_dump() for o in adapter.recorded], adapter


@pytest.fixture
def source(tmp_path) -> Path:
    path = tmp_path / "plate.FCStd"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("model.json", "[]")
    return path


def test_a_drawing_is_the_same_with_and_without_batching(source) -> None:
    (one, stages, calls, adapter), alone = (_drawing(k, source, lambda m: None) for k in (BatchMock, MockAdapter))  # fmt: skip
    assert (one, stages, calls) == alone[:3]
    assert tuple(stages) == STAGES and adapter.batches == 1
    assert one["operations"] == 22  # 20 steps, the measurement and the export


@pytest.mark.parametrize(
    "operation",
    ["create_drawing", "add_view", "add_section_view", "add_detail_view"]
    + ["add_dimension", "add_annotation", "set_title_block", "export_drawing"],
)
def test_a_failed_step_of_a_drawing_gives_the_same_error(source, operation) -> None:
    def prepare(mock: MockAdapter) -> None:
        mock.inject_failure(operation, ErrorCode.EXECUTION_TIMEOUT)

    batched, alone = (_drawing(k, source, prepare)[:3] for k in (BatchMock, MockAdapter))  # fmt: skip
    assert batched == alone
    assert batched[0][3]["operation"] == operation


def _until(ready: Callable[[], bool]) -> None:
    end = time.monotonic() + 20
    while not ready():
        assert time.monotonic() < end
        time.sleep(0.01)


# stage -> the number of steps before it, on the flagship sheet
STAGE_AFTER = {"views": 1, "sections": 5, "details": 6, "dimensions": 7, "annotations": 16, "title_block": 19}  # fmt: skip


@pytest.mark.parametrize(("stage", "steps"), STAGE_AFTER.items())
def test_a_stage_callback_that_raises_leaves_only_the_accepted_steps(
    tmp_path, source, stage, steps
) -> None:
    """Condition of the owner. The first step of the stage is in the middle of its save when the callback raises."""
    stop, left = CADError(ErrorCode.CONFLICT, "Stop."), []
    for name, kind in (("a", Batched), ("b", StepByStep)):
        adapter = kind(tmp_path / name, {steps: "hang_in_save"})
        half = tmp_path / name / "ws" / "documents" / f"sheet_{steps + 1:03d}.FCStd"
        seen: list[str] = []

        def on_stage(entered: str) -> None:
            seen.append(entered)
            if entered == stage:
                if kind is Batched:
                    _until(lambda: half.exists() and Path(f"{half}.a1b2").exists())
                raise stop

        start = time.monotonic()
        with pytest.raises(CADError) as caught:
            build_drawing(flagship_spec(source), adapter, source, on_stage=on_stage)
        assert caught.value is stop and time.monotonic() - start < 30
        assert seen == list(STAGES[: STAGES.index(stage) + 1])
        assert list((tmp_path / name / "ws" / "runs").iterdir()) == []
        records = list((tmp_path / name / "ws" / "idempotency").iterdir())
        assert len(records) == steps
        left.append(adapter.documents())
    kept = [f"sheet_{k:03d}.FCStd" for k in range(1, steps + 1)]
    assert left[0] == left[1] == ["plate.FCStd", *kept]


def test_a_callback_that_raises_before_the_first_step_starts_nothing(tmp_path, source):
    adapter = Batched(tmp_path / "a")

    def on_stage(entered: str) -> None:
        if entered == "sheet":
            raise CADError(ErrorCode.CONFLICT, "Stop.")

    with pytest.raises(CADError):
        build_drawing(flagship_spec(source), adapter, source, on_stage=on_stage)
    assert adapter.processes() == 0 and adapter.documents() == ["plate.FCStd"]


@pytest.mark.parametrize("do", ["fail", "crash", "wait_fails", "bad_report"])
@pytest.mark.parametrize("at", [0, 6, 19])
def test_a_failed_step_in_a_real_process_gives_the_same_error(
    tmp_path, source, do, at
) -> None:
    seen = []
    for name, kind in (("a", Batched), ("b", StepByStep)):
        stages: list[str] = []
        with pytest.raises(CADError) as caught:
            build_drawing(flagship_spec(source), kind(tmp_path / name, {at: do}), source, on_stage=stages.append)  # fmt: skip
        error = {"code": caught.value.code.value, "message": caught.value.message, "details": caught.value.details}  # fmt: skip
        seen.append(_comparable([error, stages], tmp_path / name))
    assert seen[0] == seen[1]
