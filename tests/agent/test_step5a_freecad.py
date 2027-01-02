"""F39 step 5a on real FreeCAD (marker ``freecad``): five reference parts from their request to a measured file.

The drafts were hand-written, not made by a model. Started only by ``scripts/f39_step5a.py``, one part at a time, by the
owner; without its folder and its record the test is skipped. The sizes were worked out by hand before (``parts.json``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from step5a_support import PARTS, run_part

from cad_adapters.freecad import FreeCADAdapter
from scripts import f39_step5a as helper

pytestmark = pytest.mark.freecad
ROOT = Path(__file__).resolve().parents[2]


def measured(file: Path, folder: Path) -> dict[str, Any]:
    """The saved file in a FreeCAD process of its own; it is copied, never opened in place."""
    script = ROOT / "tests" / "e2e" / "measure_revision.py"
    done = subprocess.run(
        [sys.executable, str(script), str(file), str(folder)], capture_output=True, text=True, timeout=180, cwd=ROOT
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-800:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("name", PARTS)
def test_a_reference_part_in_freecad(name: str) -> None:
    given = os.environ.get(helper.FOLDER)
    if not given:
        pytest.skip("started only by scripts/f39_step5a.py, after the record")
    folder = Path(given)
    assert helper.not_as_recorded(ROOT, folder.parents[1]) == []
    found = run_part(name, folder, FreeCADAdapter(), measured)
    assert found["ok"], "\n".join(found["problems"])
