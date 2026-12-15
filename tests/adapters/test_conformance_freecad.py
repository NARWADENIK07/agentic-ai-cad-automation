"""Conformance suite for FreeCADAdapter (real FreeCAD)."""

import shutil
import uuid

import pytest
from conformance import BOX, AdapterConformance, Harness

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base.models import AdapterConfig, OperationRequest
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from common.results import ResultEnvelope

pytestmark = pytest.mark.freecad


class TestFreeCADConformance(AdapterConformance):
    @pytest.fixture
    def workspace(self):
        path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
        path.mkdir(parents=True)
        yield path
        shutil.rmtree(path, ignore_errors=True)

    @pytest.fixture
    def harness(self, workspace) -> Harness:
        def timeout_case():
            # A 50 ms limit cannot start FreeCAD; the probe is stubbed so connect() passes.
            executor = PrimitiveExecutor(workspace, timeout_seconds=0.05)
            stub = ResultEnvelope.ok_result(
                {
                    "freecad_version": "stub",
                    "modules": dict.fromkeys(("part", "sketcher", "partdesign"), True),
                }
            )
            slow = FreeCADAdapter(executor=executor, probe=lambda: stub)
            return slow, OperationRequest(operation="create_box", params=BOX)

        return Harness(
            make_adapter=FreeCADAdapter,
            config=AdapterConfig(workspace_root=str(workspace), timeout_seconds=120),
            make_timeout_case=timeout_case,
        )
