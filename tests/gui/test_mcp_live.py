"""F58 against a real FreeCAD window: an assistant proposes with ``live: true``, a person approves, the window draws.

    python -m pytest -m freecad_gui tests/gui/test_mcp_live.py

Opens a FreeCAD window of its own, like ``test_live_view.py``; the person's FreeCAD is not changed.
"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

import pytest
from test_live_view import window  # noqa: F401 - the window fixture

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad_live import FreeCADLiveAdapter, LiveWindow

sys.path.append(str(Path(__file__).resolve().parents[1] / "e2e"))
from test_mcp_stdio import Server, build_runtime, make_a_plate  # noqa: E402

pytestmark = pytest.mark.freecad_gui


def test_an_assistant_proposes_and_the_window_draws(window):  # noqa: F811
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    root.mkdir(parents=True)
    before = window.hand("state")["documents"]
    try:
        runtime = build_runtime(root)
        runtime.adapters.register_instance(
            FreeCADLiveAdapter(window=LiveWindow(window.home))
        )
        with Server(runtime) as server:
            make_a_plate(server, root, live=True)
        drawn = window.hand("state")
        assert drawn["documents"] == before + 1
        assert drawn["tabs"]["mounting_plate r0001"] == 10
    finally:
        shutil.rmtree(root, ignore_errors=True)
