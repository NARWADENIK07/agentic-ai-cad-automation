"""Impact analysis on real FreeCAD documents (F21). Marked ``freecad``."""

import hashlib
import math
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.change_intelligence import ChangeSpec, run_dry_run
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad


@pytest.fixture
def plate_env():
    ws = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    ws.mkdir(parents=True)
    ex = PrimitiveExecutor(ws, timeout_seconds=120)
    run(ex, "add_hole", hole_params(), build_plate(ex), "holed")
    adapter = FreeCADAdapter(executor=ex)
    assert adapter.connect(AdapterConfig(workspace_root=ws.as_posix())).ok
    yield adapter, ex._document_path("holed")
    shutil.rmtree(ws, ignore_errors=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spec(feature, parameter, value):
    return ChangeSpec(
        document="plate", feature_id=feature, parameter=parameter, new_value_mm=value
    )


def test_hole_diameter_8_to_10_lists_hole_and_new_volume_source_untouched(plate_env):
    adapter, base = plate_env
    before = digest(base)
    dry = run_dry_run(adapter, base, spec("mount_holes", "diameter", 10.0), "c1")
    report = dry.report
    assert report.outcome == "ok" and report.approvable and dry.document == "c1_chg"
    assert report.change.old_mm == 8.0 and report.change.new_mm == 10.0
    assert [(f.id, f.relation) for f in report.affected_features] == [
        ("mount_holes_sketch", "edited"),
        ("mount_holes", "downstream"),
    ]
    expected = -4 * math.pi * (5**2 - 4**2) * 10  # four holes through the 10 mm plate
    assert report.geometry.volume_mm3.delta == pytest.approx(expected, rel=1e-3)
    assert [h.after.diameter_mm for h in report.geometry.holes] == pytest.approx(
        [10.0] * 4, abs=0.01
    )
    assert all(h.flags == ["resized"] for h in report.geometry.holes)
    assert not report.geometry.bounding_box_mm.changed
    assert report.validation["status"] in ("pass", "warn")
    assert digest(base) == before  # the base revision file is untouched


def test_change_that_breaks_the_model_is_failed_in_the_dry_run(plate_env):
    adapter, base = plate_env
    dry = run_dry_run(adapter, base, spec("mount_holes", "diameter", 200.0), "c2")
    assert (
        dry.report.outcome == "failed"
        and not dry.report.approvable
        and dry.document is None
    )
    assert dry.report.error["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert [f.flags for f in dry.report.affected_features] == [
        ["not_evaluated"],
        ["not_evaluated"],
    ]


def test_hole_moved_off_the_plate_is_reported_with_a_warning(plate_env):
    adapter, base = plate_env
    dry = run_dry_run(adapter, base, spec("mount_holes", "x0", -50.0), "c3")
    assert dry.report.outcome == "ok"
    assert any("lost" in h.flags for h in dry.report.geometry.holes)
    assert "HOLE_LOST" in [w["code"] for w in dry.report.warnings]


def test_unknown_parameter_is_not_guessed(plate_env):
    adapter, base = plate_env
    dry = run_dry_run(adapter, base, spec("mount_holes", "radius", 5.0), "c4")
    assert dry.report.outcome == "failed" and dry.report.error["code"] == "NOT_FOUND"
