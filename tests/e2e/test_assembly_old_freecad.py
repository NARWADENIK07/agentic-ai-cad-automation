"""Reproduction for the open F32 defect: assembly validation passes on an assembly that was never solved (marker ``integration``).

On FreeCAD 1.0.0 (the Debian package in the container image) ``add_joint`` stores identity connector frames, because
``Joint.findPlacement`` returns the origin for the reference form the runtime uses. The solver then has nothing to do
(block B stays at the origin, inside block A) and the independent joint check measures the same identity frames, so it reports
a gap of 0 and ``validation: pass``. See ``docs/plan/features/F32_assembly-validation.md`` for the diagnosis.

The adapter's version gate (ADR D-042) normally hides this; the test runs inside the image with the gate bypassed.

The test states the **required** behaviour: on any FreeCAD the result must either be right (block B seated on A's top face) or
be reported as failed. It is ``xfail(strict=True)``: it fails today, and the day F32 fixes the defect it starts to pass, which
makes strict xfail fail the suite until the marker is removed (the gate in ``cad_adapters/freecad/adapter.py`` is lowered then).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "cadstudio-api:f32repro"
PROBE = r"""
import json, sys
sys.path.insert(0, "/app")
import cad_adapters.freecad.adapter as adapter
adapter.MIN_ASSEMBLY_DRAWING_VERSION = (0, 0)  # bypass the ADR D-042 gate for this diagnosis only
from pathlib import Path
from examples.bench import Bench
from examples.common import load_json
from examples.two_part_assembly.run import assemble
bench = Bench(Path("/tmp/repro"))
doc = assemble(bench, load_json(Path("/app/examples/two_part_assembly/input.json")), "fixed")
model = bench.op("inspect_assembly", {}, doc).data
b = next(c for c in model["components"] if c["id"] == "block_b")
print("REPRO " + json.dumps({"validation": model["validation"]["status"], "b_min": b["bounding_box_mm"]["min"], "b_max": b["bounding_box_mm"]["max"]}))
"""

pytestmark = pytest.mark.integration


class DefectStillPresent(AssertionError):
    """Raised only by the final check, so a failed build or a missing Docker never hides behind the xfail."""


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")
@pytest.mark.xfail(
    raises=DefectStillPresent,
    strict=True,
    reason="F32: assembly validation passes on an unsolved assembly on FreeCAD 1.0.0 (joint connector frames are identity)",
)
def test_an_unsolved_assembly_is_never_reported_as_valid_on_freecad_1_0() -> None:
    build = subprocess.run(
        ["docker", "build", "-q", "-t", IMAGE, "."],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert build.returncode == 0, build.stderr[-300:]
    run = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "python", IMAGE, "-c", PROBE],
        capture_output=True, text=True, timeout=600,
    )  # fmt: skip
    line = next((ln for ln in run.stdout.splitlines() if ln.startswith("REPRO ")), None)
    assert line is not None, (run.stdout[-300:], run.stderr[-300:])
    result = json.loads(line.removeprefix("REPRO "))
    seated = all(
        abs(g - w) <= 0.01 for g, w in zip(result["b_min"], [5, 5, 10], strict=True)
    )
    if not (seated or result["validation"] == "fail"):
        raise DefectStillPresent(result)
