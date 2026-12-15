"""Real FreeCAD runs through the C13 protocol. Marked ``freecad``."""

import math
import shutil
import subprocess
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode

pytestmark = pytest.mark.freecad


def mm(v):
    return {"value": v, "unit": "mm"}


@pytest.fixture
def workspace():
    # Under the project, not /tmp: a Snap-confined FreeCAD cannot see /tmp.
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def checks_by_id(result):
    return {c["id"]: c for c in result.data["validation"]["checks"]}


def assert_close(a, b, tol):
    assert abs(a - b) <= tol, (a, b)


def test_box(workspace):
    r = PrimitiveExecutor(workspace).execute(
        "create_box",
        {"length": mm(120), "width": {"value": 6, "unit": "cm"}, "height": mm(10)},
    )
    assert r.ok, r.error
    g = r.data["geometry"]
    assert g["solid_count"] == 1
    assert_close(g["bounding_box_mm"]["x"], 120, 0.01)
    assert_close(g["bounding_box_mm"]["y"], 60, 0.01)
    assert_close(g["volume_mm3"], 120 * 60 * 10, 120 * 60 * 10 * 1e-4)
    assert r.data["validation"]["status"] == "pass"
    assert {"recompute_ok", "shape_valid", "solid_count", "bbox_x", "volume"} <= set(
        checks_by_id(r)
    )


def test_cylinder_volume_is_pi_r2_h(workspace):
    r = PrimitiveExecutor(workspace).execute(
        "create_cylinder", {"radius": mm(25), "height": mm(80)}
    )
    assert r.ok, r.error
    expected = math.pi * 25**2 * 80
    assert_close(r.data["geometry"]["volume_mm3"], expected, expected * 1e-4)
    assert r.data["geometry"]["solid_count"] == 1
    box = r.data["geometry"]["bounding_box_mm"]
    assert (round(box["x"], 2), round(box["y"], 2), round(box["z"], 2)) == (
        50.0,
        50.0,
        80.0,
    )


def test_sphere_and_cone(workspace):
    ex = PrimitiveExecutor(workspace)
    s = ex.execute("create_sphere", {"radius": mm(10)})
    c = ex.execute("create_cone", {"base_radius": mm(10), "height": mm(30)})
    assert s.ok and c.ok, (s.error, c.error)
    assert_close(
        s.data["geometry"]["volume_mm3"], 4 / 3 * math.pi * 1000, 4 / 3 * math.pi * 0.1
    )
    assert_close(
        c.data["geometry"]["volume_mm3"],
        math.pi * 100 * 30 / 3,
        math.pi * 100 * 30 / 3 * 1e-4,
    )


def test_timeout_kills_process_and_returns_execution_timeout(workspace):
    r = PrimitiveExecutor(workspace, timeout_seconds=0.05).execute(
        "create_box", {"length": mm(1), "width": mm(1), "height": mm(1)}
    )
    assert (
        not r.ok and r.error.code == ErrorCode.EXECUTION_TIMEOUT and r.error.retryable
    )
    assert not _runtime_processes()


def test_wrong_executable_path(workspace):
    r = PrimitiveExecutor(workspace, freecad_cmd=workspace / "no_such_freecad").execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert not r.ok and r.error.code == ErrorCode.CAD_NOT_INSTALLED


def test_repeated_operation_id_creates_exactly_one_object(workspace):
    ex = PrimitiveExecutor(workspace)
    op_id = "op_" + uuid.uuid4().hex
    first = ex.execute(
        "create_box",
        {"length": mm(5), "width": mm(5), "height": mm(5)},
        operation_id=op_id,
    )
    second = ex.execute(
        "create_box",
        {"length": mm(5), "width": mm(5), "height": mm(5)},
        operation_id=op_id,
    )
    assert first.ok and second.ok
    assert second.warnings[0].code == "IDEMPOTENT_REPLAY"
    assert first.data["object_count"] == 1
    assert len(list((workspace / "documents").glob("*.FCStd"))) == 1


def test_existing_document_is_never_overwritten(workspace):
    ex = PrimitiveExecutor(workspace)
    one = ex.execute("create_sphere", {"radius": mm(5)}, document_name="keep")
    two = ex.execute("create_sphere", {"radius": mm(7)}, document_name="keep")
    assert one.ok and not two.ok and two.error.code == ErrorCode.CONFLICT


def test_no_freecad_processes_left_after_run(workspace):
    PrimitiveExecutor(workspace).execute("create_sphere", {"radius": mm(5)})
    assert not _runtime_processes()


def _runtime_processes():
    out = subprocess.run(
        ["ps", "-eo", "args"], capture_output=True, text=True, check=False
    ).stdout
    return [line for line in out.splitlines() if "freecad_runtime.py" in line]
