"""Real FreeCAD export and import of STEP, IGES and STL (F22). Marked ``freecad``."""

import math
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad

PLATE_VOLUME = 120 * 80 * 10 - 4 * math.pi * 4**2 * 10


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def ex(workspace):
    return PrimitiveExecutor(workspace, timeout_seconds=120)


@pytest.fixture
def holed(ex):
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    return "holed"


@pytest.mark.parametrize("fmt", ["STEP", "IGES", "STL"])
def test_flagship_plate_round_trips_within_tolerance(ex, holed, fmt):
    result = ex.export_geometry(holed, "plate_out", fmt)
    assert result.ok, result.error
    rt = result.data["round_trip"]
    assert rt["status"] == "pass" and rt["format"] == fmt
    assert rt["mesh"] is (fmt == "STL") and rt["exact"] is (fmt != "STL")
    for side in ("before", "after"):
        assert rt[side]["solid_count"] == 1
        for got, want in zip(rt[side]["bbox_mm"]["size"], (120, 80, 10)):
            assert abs(got - want) <= 0.01
    assert abs(rt["before"]["volume_mm3"] - PLATE_VOLUME) <= PLATE_VOLUME * 1e-4
    tol = 0.005 if fmt == "STL" else 1e-4
    assert (
        abs(rt["after"]["volume_mm3"] - rt["before"]["volume_mm3"])
        <= rt["before"]["volume_mm3"] * tol
    )
    assert result.data["size_bytes"] > 0


def test_export_never_overwrites_and_rejects_unknown_format(ex, holed):
    assert ex.export_geometry(holed, "o", "STEP").ok
    again = ex.export_geometry(holed, "o", "STEP")
    assert not again.ok and again.error.code == ErrorCode.CONFLICT
    bad = ex.export_geometry(holed, "o2", "OBJ")
    assert not bad.ok and bad.error.code == ErrorCode.EXPORT_UNSUPPORTED


def test_step_export_still_works_through_the_old_method(ex, holed):
    result = ex.export_step(holed, "legacy")
    assert (
        result.ok and result.data["volume_mm3"] > 0 and result.data["solid_count"] == 1
    )


@pytest.mark.parametrize("fmt", ["STEP", "IGES"])
def test_imported_file_is_a_history_free_document(ex, holed, fmt):
    exported = ex.export_geometry(holed, "src", fmt)
    assert exported.ok
    result = ex.import_geometry(exported.data["file"], "imp", fmt)
    assert result.ok, result.error
    assert (
        result.data["feature_history"] == "none" and result.data["source_format"] == fmt
    )
    assert result.data["object_name"] == "ImportedShape"
    geo = result.data["geometry"]
    assert (
        geo["solid_count"] == 1
        and abs(geo["volume_mm3"] - PLATE_VOLUME) <= PLATE_VOLUME * 1e-4
    )
    assert len(result.data["source_sha256"]) == 64
    if fmt == "IGES":
        assert any(w.code == "IGES_SOLID_RECOVERED" for w in result.warnings)
    # no Body: it is not a PartDesign document
    assert (ex.workspace_root / "documents" / "imp.FCStd").is_file()


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"", "empty"),
        (b"this is not a step file", "unreadable"),
        (b"ISO-10303-21;\nHEADER;\nthis is truncated", "unreadable"),
    ],
)
def test_corrupt_step_is_import_failed_and_leaves_no_document(
    ex, workspace, content, reason
):
    bad = workspace / "bad.step"
    bad.write_bytes(content)
    result = ex.import_geometry(bad, "broken", "STEP")
    assert not result.ok and result.error.code == ErrorCode.IMPORT_FAILED
    assert result.error.details["reason"] in (reason, "no_solid")
    assert not (ex.workspace_root / "documents" / "broken.FCStd").exists()
    assert (
        not list((ex.workspace_root / "imports").glob("*"))
        if (ex.workspace_root / "imports").exists()
        else True
    )


def test_import_never_overwrites_an_existing_document(ex, holed):
    exported = ex.export_geometry(holed, "src2", "STEP")
    clash = ex.import_geometry(exported.data["file"], holed, "STEP")
    assert not clash.ok and clash.error.code == ErrorCode.CONFLICT


def test_unsupported_import_format(ex, workspace):
    f = workspace / "m.stl"
    f.write_bytes(b"solid x\nfacet\n")
    result = ex.import_geometry(f, "m", "STL")
    assert not result.ok and result.error.code == ErrorCode.IMPORT_FAILED
    assert result.error.details["reason"] == "unsupported_format"
