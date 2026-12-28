"""Real FreeCAD: a sheet with a detail view can be worked on and closed (F33-DETAIL-CRASH, D-048 addendum 7).

Without the wait FreeCAD crashes when the document closes while TechDraw still cuts the detail view. Whether it
crashes depends on the number of objects in the document, so the sheets here have exact counts. Before the fix:
detail added first, 13 to 28 objects crash; detail added last, 13 and 29 crash (each every time).

30-run stress test, not part of the test set: ``python scripts/stress_techdraw_wait.py``.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor import primitives
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT, runtime_files
from common.errors import ErrorCode
from tests.adapters.test_drawing_freecad import pos
from tests.adapters.test_features_freecad import run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

PART = "box(120, 80, 10).cut(cyl(4, 10, V(10, 10, 0))).cut(cyl(4, 10, V(110, 70, 0)))"
COUNTS = (12, 13, 14, 20, 28, 29)
DETAIL = {
    "view_id": "det_b",
    "base_view": "top",
    "anchor": {"hole_index": 1},
    "radius_mm": 8.0,
    "ratio": 2,
    "label": "B",
    "position": pos(320, 180),
}


def dimension(name: str) -> dict:
    return {"dimension_id": name, "view_id": "top", "kind": "length", "axis": "x"}


def build_sheets(ex) -> dict[tuple[str, int], str]:
    """Sheets by (when the detail was added, number of objects in the document)."""
    _solid(ex, "part", PART)
    sheet = {"sheet": "A3", "standard": "ISO", "projection": "first_angle"}
    params = {"source_document": "part", "scale": 1.0, **sheet}
    run(ex, "create_drawing", params, None, "sheet")
    view = {"view_id": "top", "direction": "top", "show_hidden": False}
    count = run(
        ex, "add_view", {**view, "position": pos(110, 140)}, "sheet", "plain"
    ).data["object_count"]
    sheets = {}

    def add(operation, params, source, target):
        return run(ex, operation, params, source, target).data["object_count"]

    doc = "plain"  # detail last: dimensions first, then one detail on a copy for each count
    for n in range(count, max(COUNTS)):
        if n + 1 in COUNTS:
            last = f"last{n + 1}"
            assert add("add_detail_view", DETAIL, doc, last) == n + 1
            sheets["last", n + 1] = last
        assert add("add_dimension", dimension(f"n{n}"), doc, f"p{n + 1}") == n + 1
        doc = f"p{n + 1}"
    doc, n = "first", add("add_detail_view", DETAIL, "plain", "first")
    while n < max(COUNTS):
        assert add("add_dimension", dimension(f"n{n}"), doc, f"f{n + 1}") == n + 1
        n += 1
        doc = f"f{n}"
        if n in COUNTS:
            sheets["first", n] = doc
    return sheets


@pytest.fixture(scope="module")
def bench():
    folder = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    ex = PrimitiveExecutor(folder, timeout_seconds=60)
    try:
        yield ex, build_sheets(ex)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize("count", [*COUNTS, 13])
@pytest.mark.parametrize("order", ["first", "last"])
def test_a_step_on_a_sheet_with_a_detail_succeeds(bench, order, count) -> None:
    ex, sheets = bench
    target = f"step_{uuid.uuid4().hex}"
    out = run(ex, "add_dimension", dimension("new"), sheets[order, count], target)
    assert out.data["object_count"] == count + 1


@pytest.mark.parametrize("order", ["first", "last"])
def test_a_refused_step_keeps_its_real_reason(bench, order) -> None:
    ex, sheets = bench
    out = ex.execute(
        "add_detail_view",
        {**DETAIL, "view_id": "det_c", "label": "C"},
        source_document=sheets[order, 14],
        document_name=f"no_{order}",
    )
    assert not out.ok and out.error.details["reason"] == "base_view_has_detail"


def _patched_runtime(ex, monkeypatch, *changes: tuple[str, str]) -> None:
    """Run a changed copy of the runtime, so that the product has no switch for tests."""
    folder = Path(ex.workspace_root) / f"runtime_{uuid.uuid4().hex}"
    sources = {p: p.read_text(encoding="utf-8") for p in runtime_files()}
    for old, new in changes:
        assert sum(text.count(old) for text in sources.values()) == 1, old
        sources = {p: text.replace(old, new) for p, text in sources.items()}
    for path, text in sources.items():
        copy = folder / path.relative_to(RUNTIME_SCRIPT.parent)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(text, encoding="utf-8")
    monkeypatch.setattr(primitives, "RUNTIME_SCRIPT", folder / RUNTIME_SCRIPT.name)


def _files(ex) -> set[Path]:
    """Every file in the workspace, except Python's cache of the changed runtime."""
    files = (p for p in ex.workspace_root.rglob("*") if p.is_file())
    return {p for p in files if p.suffix != ".pyc"}


WAIT = "        wait = QThreadPool.globalInstance().waitForDone\n"
BUSY = (  # a worker that is really still running when the limit is reached
    WAIT + "        import time\n"
    "        QThreadPool.globalInstance().start(lambda: time.sleep(5))\n"
)
TIMEOUT = [("TECHDRAW_WAIT_MS = 10000", "TECHDRAW_WAIT_MS = 200"), (WAIT, BUSY)]
NO_METHOD = [(WAIT, WAIT.replace("waitForDone", "noSuchMethod"))]
NO_PYSIDE = [("from PySide6.QtCore import", "from PySide6_missing.QtCore import")]


@pytest.mark.parametrize(
    ("changes", "code", "reason"),
    [
        (TIMEOUT, ErrorCode.EXECUTION_TIMEOUT, "techdraw_wait_timeout"),
        (NO_METHOD, ErrorCode.CAPABILITY_UNSUPPORTED, "techdraw_wait_unavailable"),
        (NO_PYSIDE, ErrorCode.CAPABILITY_UNSUPPORTED, "techdraw_wait_unavailable"),
    ],
    ids=["timeout", "no_waitForDone", "no_PySide6"],
)
def test_a_failed_wait_refuses_and_saves_nothing(
    bench, monkeypatch, changes, code, reason
) -> None:
    ex, sheets = bench
    _patched_runtime(ex, monkeypatch, *changes)
    before = _files(ex)
    steps = [
        ("add_dimension", dimension("new"), sheets["first", 14]),  # refused at open
        ("add_detail_view", DETAIL, "plain"),  # the detail is new: refused before save
        ("export_drawing", {"format": "DXF", "name": "x"}, sheets["last", 13]),
    ]
    for operation, params, source in steps:
        name = {} if operation == "export_drawing" else {"document_name": "refused"}
        out = ex.execute(operation, params, source_document=source, **name)
        assert not out.ok and out.error.code == code, (operation, out.error)
        assert out.error.details["reason"] == reason
    assert not ex.export_step(sheets["first", 14], "x").ok
    assert _files(ex) == before


def test_a_wait_that_fails_at_close_removes_the_written_files(
    bench, monkeypatch
) -> None:
    """The result is already written and reported when the document is closed: both are taken back."""
    ex, sheets = bench
    close = "        _wait_for_techdraw(App.getDocument(name))\n"
    busy = (
        "        import time\n"
        "        from PySide6.QtCore import QThreadPool\n"
        "        globals()['TECHDRAW_WAIT_MS'] = 200\n"
        "        QThreadPool.globalInstance().start(lambda: time.sleep(5))\n"
    )
    _patched_runtime(ex, monkeypatch, (close, busy + close))
    before = _files(ex)
    source = sheets["first", 14]
    dxf = {"format": "DXF", "name": "late"}
    for out in (
        ex.execute(
            "add_dimension",
            dimension("new"),
            source_document=source,
            document_name="late",
        ),
        ex.execute("export_drawing", dxf, source_document=source),
        ex.export_step(source, "late"),
        ex.export_preview(source, "late"),
    ):
        assert not out.ok and out.error.code == ErrorCode.EXECUTION_TIMEOUT, out.error
        assert out.error.details["reason"] == "techdraw_wait_timeout"
    assert _files(ex) == before


def test_a_sheet_without_a_detail_does_not_need_the_wait(bench, monkeypatch) -> None:
    ex, _ = bench
    _patched_runtime(ex, monkeypatch, *NO_PYSIDE)
    run(ex, "add_dimension", dimension("new"), "plain", f"ok_{uuid.uuid4().hex}")
