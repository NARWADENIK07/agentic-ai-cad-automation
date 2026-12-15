"""F05 with real FreeCAD: build, import, stage, operate on the copy, promote. Marked ``freecad``."""

import math
import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from storage.revisions import FilesystemRevisionStore
from storage.revisions.store import sha256_of

pytestmark = pytest.mark.freecad


def mm(v):
    return {"value": v, "unit": "mm"}


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def ref(g, part="edge"):
    return {"geometry": g, "part": part}


def build_plate(ex):
    sketch = {
        "sketch_id": "base_sketch",
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(0), "y": mm(0)},
                "width": mm(120),
                "height": mm(80),
            }
        ],
        "constraints": [
            {"type": "fix", "a": ref(0, "sw")},
            {
                "type": "distance",
                "name": "plate_length",
                "value": mm(120),
                "a": ref(0, "bottom"),
            },
            {
                "type": "distance",
                "name": "plate_width",
                "value": mm(80),
                "a": ref(0, "left"),
            },
        ],
    }
    assert ex.execute("create_sketch", sketch, document_name="p1").ok
    pad = {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)}
    r = ex.execute("add_pad", pad, document_name="plate", source_document="p1")
    assert r.ok, r.error


def test_stage_operate_promote_never_touches_the_source_revision(workspace):
    build_plate(PrimitiveExecutor(workspace / "build", timeout_seconds=120))
    store = FilesystemRevisionStore(workspace / "store")
    first = store.init_document(
        "p1", "plate", workspace / "build/documents/plate.FCStd", actor="usr_t"
    )
    rev1 = store.revision_path("p1", "plate")
    before = sha256_of(rev1)

    st = store.stage("p1", "plate")
    ex = PrimitiveExecutor(
        Path(st.directory), timeout_seconds=120
    )  # staging dir is the executor workspace
    hole = {
        "feature_id": "mount_hole",
        "placement": {"face": "top"},
        "diameter": mm(8),
        "positions": [{"x": mm(60), "y": mm(40)}],
        "through_all": True,
    }
    r = ex.execute("add_hole", hole, document_name="next", source_document="working")
    assert r.ok, r.error
    assert (
        sha256_of(rev1) == before and sha256_of(Path(st.working_path)) == st.base_sha256
    )  # source + staged base intact

    store.advance_staging(st, Path(st.directory) / "documents" / "next.FCStd")
    rec = store.promote(
        st,
        actor="usr_t",
        validation_report=r.data["validation"],
        adapter_id="freecad",
        operation_ids=[r.diagnostics.operation_id],
    )
    assert rec.number == 2 and rec.parent_revision_id == first.revision_id
    assert sha256_of(store.revision_path("p1", "plate", first.revision_id)) == before

    # independent check: reopen revision 2 and measure the hole
    check = PrimitiveExecutor(workspace / "check", timeout_seconds=120)
    (workspace / "check/documents").mkdir(parents=True)
    shutil.copy(
        store.revision_path("p1", "plate"), workspace / "check/documents/r2.FCStd"
    )
    data = check.execute("inspect_document", {}, source_document="r2").data
    (h,) = data["body"]["holes"]
    assert abs(h["diameter_mm"] - 8.0) <= 0.01
    expected = 120 * 80 * 10 - math.pi * 16 * 10
    assert abs(data["body"]["volume_mm3"] - expected) <= expected * 1e-4
