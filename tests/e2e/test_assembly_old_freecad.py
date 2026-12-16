"""Assemblies on FreeCAD 1.0.0, the Debian package in the container image (F32, marker ``integration``).

Before F32 ``add_joint`` stored identity connector frames there, the solver had nothing to do and the joint check read those
same frames, so block B stayed inside block A and the assembly passed. See ``docs/plan/features/F32_assembly-validation.md``.
The test builds the image and requires, for each joint type, that the block really moved where the joint puts it.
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
from pathlib import Path
from examples.bench import Bench
from examples.common import load_json
from examples.two_part_assembly.run import assemble
spec = load_json(Path("/app/examples/two_part_assembly/input.json"))
found = {}
for kind in ("fixed", "revolute", "slider"):
    bench = Bench(Path("/tmp/repro_" + kind))
    doc = assemble(bench, spec, kind)
    model = bench.op("inspect_assembly", {}, doc).data  # reopens the saved file and re-solves
    b = next(c for c in model["components"] if c["id"] == "block_b")
    found[kind] = [model["validation"]["status"], [round(v, 3) for v in b["bounding_box_mm"]["min"]]]
print("REPRO " + json.dumps(found))
"""

pytestmark = pytest.mark.integration


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")
def test_joints_are_solved_on_freecad_1_0() -> None:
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
    # A slider keeps one free axis, here the face normal, so only x and y are fixed by the joint.
    assert result["fixed"] == ["pass", [5, 5, 10]]
    assert result["revolute"] == ["pass", [5, 5, 10]]
    assert result["slider"][0] == "pass" and result["slider"][1][:2] == [5, 5]
