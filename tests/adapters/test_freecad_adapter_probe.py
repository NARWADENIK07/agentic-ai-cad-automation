"""The real runtime probe (F07). Marked ``freecad``."""

import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor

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
    assert set(result.data["modules"]) == {"part", "sketcher", "partdesign", "techdraw", "assembly"}
    assert result.data["modules"]["part"] is True


def test_adapter_capabilities_match_the_installed_runtime(workspace):
    adapter = FreeCADAdapter()
    assert adapter.connect(AdapterConfig(workspace_root=str(workspace), timeout_seconds=120)).ok
    caps = adapter.get_capabilities().data
    assert caps.cad_version.count(".") == 2 and caps.operations["add_pad"] == "native"
    assert adapter.health_check().ok


def test_connect_with_missing_executable_reports_cad_not_installed(workspace):
    result = FreeCADAdapter().connect(
        AdapterConfig(workspace_root=str(workspace), cad_executable=str(workspace / "no_such_cmd"))
    )
    assert not result.ok and result.error.code == "CAD_NOT_INSTALLED"
