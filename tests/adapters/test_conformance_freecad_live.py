"""Conformance suite for ``FreeCADLiveAdapter`` against a fake window on a real loopback socket (F57)."""

from __future__ import annotations

from pathlib import Path

import pytest
from conformance import SKETCH, AdapterConformance, Harness
from live_addon_fake import FakeLauncher, start_fake_addon

from cad_adapters.base.models import AdapterConfig, OperationRequest
from cad_adapters.freecad_live import FreeCADLiveAdapter, LiveWindow
from cad_adapters.freecad_live.client import runtime_sha256
from cad_engine.executor.primitives import PrimitiveExecutor


class TestFreeCADLiveConformance(AdapterConformance):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> Harness:
        started = []

        def make(seconds: float = 0.0, timeout: float = 20.0) -> FreeCADLiveAdapter:
            home = tmp_path / f"home{len(started)}"
            home.mkdir()
            started.append(start_fake_addon(home, runtime_sha256(), seconds))
            cmd = tmp_path / "freecadcmd"
            cmd.touch()
            executor = PrimitiveExecutor(
                tmp_path / "ws",
                freecad_cmd=cmd,
                launcher=FakeLauncher(),
                timeout_seconds=timeout,
            )
            return FreeCADLiveAdapter(executor=executor, window=LiveWindow(home))

        def timeout_case():
            return make(seconds=1.0, timeout=0.2), OperationRequest(
                operation="create_sketch", params=SKETCH, target_name="slow"
            )

        yield Harness(
            make_adapter=make,
            config=AdapterConfig(workspace_root=str(tmp_path / "ws")),
            make_timeout_case=timeout_case,
        )
        for process in started:
            process.kill()
            process.wait()
