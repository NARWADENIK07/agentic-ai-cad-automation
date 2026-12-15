"""The real runtime probe (F07). Marked ``freecad``."""

import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import (
    AdapterConfig,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode
from storage.revisions.store import sha256_of

pytestmark = pytest.mark.freecad


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_probe_reports_version_and_modules(workspace):
    result = PrimitiveExecutor(workspace, timeout_seconds=120).probe_runtime()
    assert result.ok, result.error
    assert result.data["freecad_version"].count(".") == 2
    assert set(result.data["modules"]) == {
        "part",
        "sketcher",
        "partdesign",
        "techdraw",
        "assembly",
    }
    assert result.data["modules"]["part"] is True


def test_adapter_capabilities_match_the_installed_runtime(workspace):
    adapter = FreeCADAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(workspace), timeout_seconds=120)
    ).ok
    caps = adapter.get_capabilities().data
    assert caps.cad_version.count(".") == 2 and caps.operations["add_pad"] == "native"
    assert adapter.health_check().ok


def test_connect_with_missing_executable_reports_cad_not_installed(workspace):
    result = FreeCADAdapter().connect(
        AdapterConfig(
            workspace_root=str(workspace), cad_executable=str(workspace / "no_such_cmd")
        )
    )
    assert not result.ok and result.error.code == "CAD_NOT_INSTALLED"


def test_step_export_writes_a_readable_file_and_leaves_the_source_alone(workspace):
    """F10: STEP is written by FreeCAD, re-read there, and the source document is untouched."""
    adapter = FreeCADAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(workspace), timeout_seconds=120)
    ).ok
    params = {
        k: {"value": v, "unit": "mm"}
        for k, v in (("length", 20), ("width", 10), ("height", 5))
    }
    made = adapter.execute_operation(
        OperationRequest(operation="create_box", params=params, target_name="blk")
    )
    assert made.ok, made.error
    source = workspace / "documents" / "blk.FCStd"
    before = sha256_of(source)
    res = adapter.export_document(
        ExportRequest(document=DocumentRef(name="blk"), target_format="STEP")
    )
    assert res.ok, res.error
    assert Path(res.data["file"]).read_bytes().lstrip().startswith(b"ISO-10303-21")
    assert (
        abs(res.data["reimported_volume_mm3"] - 1000.0) < 0.1
        and sha256_of(source) == before
    )
    again = adapter.export_document(
        ExportRequest(document=DocumentRef(name="blk"), target_format="STEP")
    )
    assert not again.ok and again.error.code == ErrorCode.CONFLICT  # never overwritten
