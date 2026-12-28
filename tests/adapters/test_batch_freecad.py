"""F37, D-088, real FreeCAD: a chain of steps in one process gives what single calls give, and a failure costs one step.

These tests are about batching itself, so ``--runtime-protocol`` does not change them.
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

import pytest

from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.batch import BatchCall
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.process import SubprocessLauncher
from common.cancellation import CancelToken, use_token
from common.errors import ErrorCode
from engineering.drawing_engine.build import build_drawing
from scripts.flagship_drawing import _workspace, build_part, flagship_spec
from tests.adapters.test_features_freecad import hole_params, mm
from tests.adapters.test_techdraw_wait_freecad import TIMEOUT, _patched_runtime
from tests.runtime_protocol import product

pytestmark = pytest.mark.freecad

HOLE = math.pi * 4**2 * 10


@pytest.fixture(autouse=True, scope="module")
def _product():
    with product():
        yield


class Counting(SubprocessLauncher):
    def __init__(self) -> None:
        self.starts = 0

    def launch(self, *args, **kwargs):
        self.starts += 1
        return super().launch(*args, **kwargs)


@pytest.fixture
def new():
    """Makes executors, each on a workspace of its own."""
    open_folders = []

    def make() -> PrimitiveExecutor:
        folder = _workspace()
        open_folders.append(folder)
        return PrimitiveExecutor(folder.__enter__(), timeout_seconds=60, launcher=Counting())  # fmt: skip

    yield make
    for folder in open_folders:
        folder.__exit__(None, None, None)


def saved(ex: PrimitiveExecutor) -> list[str]:
    folder = Path(ex.workspace_root) / "documents"
    return sorted(p.name for p in folder.iterdir())


def body(ex: PrimitiveExecutor, document: str) -> dict[str, Any]:
    """Measured from the saved file in a process of its own."""
    out = ex.execute("inspect_document", {}, source_document=document)
    assert out.ok, out.error
    return out.data["body"]


def one_by_one(ex: PrimitiveExecutor, calls: list[BatchCall]) -> list:
    out = []
    for c in calls:
        out.append(ex.execute(c.operation, c.params, document_name=c.document_name, source_document=c.source_document))  # fmt: skip
        if not out[-1].ok:
            break
    return out


def same(first: Any, second: Any, where: str = "") -> None:
    """Equal, numbers within 1e-9 relative (absolute below 1)."""
    if isinstance(first, dict) and isinstance(second, dict):
        assert first.keys() == second.keys(), where
        for key in first:
            same(first[key], second[key], f"{where}.{key}")
    elif isinstance(first, list) and isinstance(second, list):
        assert len(first) == len(second), where
        for k, pair in enumerate(zip(first, second, strict=True)):
            same(*pair, f"{where}[{k}]")
    elif isinstance(first, float) and isinstance(second, float):
        assert abs(first - second) <= 1e-9 * max(1.0, abs(first)), (where, first, second)  # fmt: skip
    else:
        assert first == second, where


def answers(ex: PrimitiveExecutor, envelopes: list) -> list[dict[str, Any]]:
    """What a caller gets, without the workspace's own path."""

    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value.replace(str(ex.workspace_root), "WS") if isinstance(value, str) else value  # fmt: skip

    return [
        clean(e.model_dump(mode="json", include={"ok", "data", "error", "warnings"}))
        for e in envelopes
    ]


def plate(tag: str = "p", size=(120, 80, 10), corners=None) -> list[BatchCall]:
    """Sketch, pad and holes, each step on the document of the step before."""
    corners = corners or [(10, 10), (size[0] - 10, 10), (10, size[1] - 10), (size[0] - 10, size[1] - 10)]  # fmt: skip
    origin = {"x": mm(0), "y": mm(0)}
    rectangle = {"type": "rectangle", "origin": origin, "width": mm(size[0]), "height": mm(size[1])}  # fmt: skip
    holes = hole_params(positions=[{"x": mm(x), "y": mm(y)} for x, y in corners])
    return [
        BatchCall("create_sketch", {"sketch_id": "base_sketch", "geometry": [rectangle]}, None, f"{tag}0"),
        BatchCall("add_pad", {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(size[2])}, None, f"{tag}1", f"{tag}0"),
        BatchCall("add_hole", holes, None, f"{tag}2", f"{tag}1"),
    ]  # fmt: skip


# ---- the two tests of the owner (2026-12-28)
def test_a_step_that_fails_in_the_middle_keeps_the_steps_before_it(new) -> None:
    outside = hole_params(feature_id="bad", positions=[{"x": mm(500), "y": mm(500)}])
    more = hole_params(feature_id="center", positions=[{"x": mm(60), "y": mm(40)}])
    calls = [
        *plate(),
        BatchCall("add_hole", outside, None, "p3", "p2"),
        BatchCall("add_hole", more, None, "p4", "p3"),
    ]
    ex, single = new(), new()
    seen: list[tuple[int, bool]] = []
    out = ex.execute_batch(calls, lambda k, e: seen.append((k, e.ok)))
    assert seen == [(0, True), (1, True), (2, True), (3, False)]
    assert ex.launcher.starts == 1
    # As in test_features_freecad: FreeCAD or our own check refuses a hole beside the part.
    refused = (ErrorCode.GEOMETRY_VALIDATION_FAILED, ErrorCode.EXECUTION_FAILED)
    assert out[3].error.code in refused
    same(answers(ex, out), answers(single, one_by_one(single, calls)))
    # Only the accepted documents are there, and FreeCAD reads each of them in a new process.
    assert saved(ex) == ["p0.FCStd", "p1.FCStd", "p2.FCStd"]
    assert body(ex, "p1")["volume_mm3"] == pytest.approx(96000, rel=1e-6)
    last = body(ex, "p2")
    assert last["volume_mm3"] == pytest.approx(96000 - 4 * HOLE, rel=1e-6)
    assert len(last["holes"]) == 4
    # The work goes on from the last accepted step.
    again = ex.execute_batch([BatchCall("add_hole", more, None, "p5", "p2")])
    assert again[0].ok and len(body(ex, "p5")["holes"]) == 5


class Recording(FreeCADAdapter):
    """Notes the calls that a drawing build makes."""

    calls: list[BatchCall]

    def execute_batch(self, operations, on_result=None):
        self.calls = [
            BatchCall(o.operation, o.params, None, o.target_name, o.source.name if o.source else None)
            for o in operations
        ]  # fmt: skip
        return super().execute_batch(operations, on_result)


@pytest.fixture(scope="module")
def flagship():
    """The part, the steps of its drawing as the product makes them, and the product's drawing."""
    with _workspace() as parts, _workspace() as folder:
        ex = PrimitiveExecutor(parts, timeout_seconds=60)
        part = build_part(ex)
        shape = ex.execute("inspect_shape", {}, source_document=part)
        assert shape.ok, shape.error
        source = Path(parts) / "documents" / f"{part}.FCStd"
        adapter = Recording()
        config = AdapterConfig(workspace_root=str(folder), timeout_seconds=60)
        assert adapter.connect(config).ok
        spec = flagship_spec(source, shape.data["body"]["holes"])
        result = build_drawing(spec, adapter, source)
        assert len(adapter.calls) == 20
        yield source, adapter.calls, result


def with_part(ex: PrimitiveExecutor, source: Path) -> PrimitiveExecutor:
    target = Path(ex.workspace_root) / "documents" / "plate.FCStd"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return ex


OPEN = "    doc = App.openDocument(path)\n"
KEEP = "def _same_file(first, second):\n    return (\n"


def test_the_flagship_drawing_is_the_same_kept_open_and_reopened(
    new, flagship, monkeypatch
) -> None:
    source, calls, built = flagship
    seen = {}
    for name in ("kept open", "reopened", "one process each"):
        ex = with_part(new(), source)
        log = Path(ex.workspace_root) / "opened.txt"
        note = f"    with open({str(log)!r}, 'a') as noted:\n        noted.write(path + '\\n')\n"
        changes = [(OPEN, note + OPEN)]
        if name == "reopened":  # a copy of the runtime that never keeps a document
            changes.append((KEEP, KEEP.replace("return (\n", "return False and (\n")))
        with monkeypatch.context() as patch:
            _patched_runtime(ex, patch, *changes)
            run = one_by_one if name == "one process each" else PrimitiveExecutor.execute_batch  # fmt: skip
            out = run(ex, calls)
        assert [e.ok for e in out] == [True] * 20, out[-1].error
        opened = len(log.read_text().splitlines())
        exports = {}
        for fmt in ("SVG", "PDF", "DXF"):
            made = ex.execute("export_drawing", {"format": fmt, "name": "sheet"}, source_document=calls[-1].document_name)  # fmt: skip
            assert made.ok, made.error
            (exports[fmt],) = answers(ex, [made])
        seen[name] = (answers(ex, out), exports, opened, ex.launcher.starts, saved(ex))
    kept, reopened, single = seen.values()
    # The three really are what they are called: the part is opened once, each sheet only when it is not kept.
    assert [s[2] for s in seen.values()] == [1, 20, 20]
    assert kept[3] == reopened[3] == single[3] - 19
    for other in (reopened, single):
        same(kept[0], other[0], "steps")
        for fmt in ("SVG", "PDF"):  # to the byte: the answer holds the checksum
            same(kept[1][fmt], other[1][fmt], fmt)
        ignore = {"sha256", "size_bytes"}  # TechDraw writes the DXF itself
        same(*({k: v for k, v in s[1]["DXF"]["data"].items() if k not in ignore} for s in (kept, other)), "DXF")  # fmt: skip
        assert kept[4] == other[4]
    assert kept[1]["SVG"]["data"]["sha256"] == built.preview_sha256


# ---- the other cases of the spec
def test_the_flagship_part_is_the_same_as_step_by_step(new) -> None:
    ex, single = new(), new()
    same(answers(ex, ex.execute_batch(plate())), answers(single, one_by_one(single, plate())))  # fmt: skip
    assert (ex.launcher.starts, single.launcher.starts) == (1, 3)
    for name in ("p1", "p2"):
        same(body(ex, name), body(single, name), name)


@pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
def test_two_chains_in_one_process_do_not_touch_each_other(new, order) -> None:
    parts = {"a": plate("a"), "b": plate("b", (60, 50, 8), [(20, 20), (40, 30)])}
    ex, single = new(), new()
    calls = [c for tag in order for c in parts[tag]]
    out = ex.execute_batch(calls)
    assert [e.ok for e in out] == [True] * 6 and ex.launcher.starts == 1
    for tag in order:
        one_by_one(single, parts[tag])
        same(body(ex, f"{tag}2"), body(single, f"{tag}2"), tag)
    assert [len(body(ex, f"{t}2")["holes"]) for t in "ab"] == [4, 2]


def test_a_cancel_in_the_middle_keeps_the_accepted_steps(new, flagship) -> None:
    source, calls, _ = flagship
    ex, token = with_part(new(), source), CancelToken()

    def on_result(index: int, envelope) -> None:
        if index == 4:
            token.cancel()

    with use_token(token):
        out = ex.execute_batch(calls, on_result)
    assert 5 < len(out) < 20 and [e.ok for e in out] == [True] * (len(out) - 1) + [False]  # fmt: skip
    assert out[-1].error.details["reason"] == "cancelled"
    kept = [c.document_name for c in calls[: len(out) - 1]]
    assert saved(ex) == sorted(["plate.FCStd", *(f"{n}.FCStd" for n in kept)])
    # The last accepted sheet can be read and worked on: the same steps go on from there.
    rest = ex.execute_batch(calls[len(out) - 1 :])
    assert all(e.ok for e in rest) and len(rest) == 21 - len(out)


APPLY = '    data = MODEL_HANDLERS[operation](App, doc, request["params"], ctx)\n'


def test_a_crash_of_freecad_in_the_middle_keeps_the_steps_before_it(
    new, flagship, monkeypatch
) -> None:
    source, calls, _ = flagship
    ex = with_part(new(), source)
    crash = "    if operation == 'add_detail_view':\n        os.abort()\n"
    with monkeypatch.context() as patch:
        _patched_runtime(ex, patch, (APPLY, crash + APPLY))
        out = ex.execute_batch(calls)
    assert [e.ok for e in out] == [True] * 6 + [False]
    assert out[6].error.code == ErrorCode.CAD_PROCESS_FAILED
    assert out[6].error.details["step"] == 6
    kept = [f"{c.document_name}.FCStd" for c in calls[:6]]
    assert saved(ex) == sorted(["plate.FCStd", *kept])
    assert all(e.ok for e in ex.execute_batch(calls[6:]))


def test_a_failed_techdraw_wait_in_the_middle_removes_only_its_own_document(
    new, flagship, monkeypatch
) -> None:
    source, calls, _ = flagship
    ex = with_part(new(), source)
    with monkeypatch.context() as patch:
        _patched_runtime(ex, patch, *TIMEOUT)
        out = ex.execute_batch(calls)
    assert [e.ok for e in out] == [True] * 6 + [False]  # the detail view is the seventh
    assert out[6].error.code == ErrorCode.EXECUTION_TIMEOUT
    assert out[6].error.details["reason"] == "techdraw_wait_timeout"
    kept = [f"{c.document_name}.FCStd" for c in calls[:6]]
    assert saved(ex) == sorted(["plate.FCStd", *kept])
    assert all(e.ok for e in ex.execute_batch(calls[6:]))
