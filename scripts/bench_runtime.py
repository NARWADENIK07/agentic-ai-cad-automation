"""How much faster chains of steps are in one FreeCAD process (F37, D-088). Needs a real FreeCAD and a quiet computer.

    python scripts/bench_runtime.py                       # 7 rounds of the flagship drawing, 15 of the plate
    python scripts/bench_runtime.py --json <file>         # also every single time

Three cases, in an order that changes from round to round:

- ``single``: every step has a process of its own, as before F37;
- ``kept open``: the product, one process, the document stays open between chained steps;
- ``reopened``: one process, but a changed copy of the runtime opens the document again for each step.

Timed: ``build_drawing`` of the flagship with its SVG (not the connection to FreeCAD), and the three steps of the plate
(sketch, pad, holes) through the adapter. Seconds are wall time. Every run is checked; a wrong result ends the benchmark.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cad_adapters.base import AdapterConfig, DocumentRef, OperationRequest  # noqa: E402
from cad_adapters.freecad import FreeCADAdapter  # noqa: E402
from cad_engine.executor import primitives  # noqa: E402
from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402
from cad_engine.executor.process import SubprocessLauncher  # noqa: E402
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT  # noqa: E402
from common.results import ResultEnvelope  # noqa: E402
from engineering.drawing_engine.build import build_drawing  # noqa: E402
from engineering.drawing_engine.spec import DrawingSpec  # noqa: E402
from scripts.flagship_drawing import (  # noqa: E402
    CORNERS,
    SIZE,
    _at,
    _mm,
    _workspace,
    build_part,
    flagship_spec,
)

CASES = ("single", "kept open", "reopened")
MARKS = {"flagship drawing": 3.0, "plate plan": 2.5}  # accepted by the owner, D-088
KEEP = "def _same_file(first, second):\n    return (\n"
OPEN = "    doc = App.openDocument(path)\n"
PLATE_VOLUME = SIZE[0] * SIZE[1] * SIZE[2] - 4 * 3.141592653589793 * 4**2 * SIZE[2]


class Launcher(SubprocessLauncher):
    starts = 0

    def launch(self, *args: Any, **kwargs: Any) -> Any:
        self.starts += 1
        return super().launch(*args, **kwargs)


class StepByStep(FreeCADAdapter):
    """The product without the feature, so its callers go step by step."""

    def get_capabilities(self) -> Any:
        report = super().get_capabilities().data
        features = {**report.features, "batched_runtime": False}
        return ResultEnvelope.ok_result(report.model_copy(update={"features": features}))  # fmt: skip


def runtime_copy(folder: Path, *changes: tuple[str, str]) -> Path:
    """A copy of the FreeCAD runtime with some lines changed. Returns its entry script."""
    shutil.copytree(
        RUNTIME_SCRIPT.parent, folder, ignore=shutil.ignore_patterns("__pycache__")
    )
    for old, new in changes:
        found = [p for p in folder.rglob("*.py") if old in p.read_text("utf-8")]
        if len(found) != 1:
            raise RuntimeError(f"the runtime has changed: {old!r}")
        found[0].write_text(found[0].read_text("utf-8").replace(old, new), "utf-8")
    return folder / RUNTIME_SCRIPT.name


@contextmanager
def connected(case: str, script: Path) -> Iterator[tuple[FreeCADAdapter, Launcher]]:
    """A connected adapter on an empty workspace, with the runtime ``script``."""
    before, primitives.RUNTIME_SCRIPT = primitives.RUNTIME_SCRIPT, script
    try:
        with _workspace() as folder:
            launcher = Launcher()
            executor = PrimitiveExecutor(folder, timeout_seconds=60, launcher=launcher)
            adapter = (StepByStep if case == "single" else FreeCADAdapter)(executor=executor)  # fmt: skip
            opened = adapter.connect(AdapterConfig(workspace_root=str(folder)))
            if not opened.ok:
                raise RuntimeError(f"FreeCAD is not available: {opened.error}")
            launcher.starts = 0
            yield adapter, launcher
    finally:
        primitives.RUNTIME_SCRIPT = before


def plate_steps() -> list[OperationRequest]:
    rectangle = {"type": "rectangle", "origin": _at(0, 0), "width": _mm(SIZE[0]), "height": _mm(SIZE[1])}  # fmt: skip
    holes = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": _mm(8),
        "positions": [_at(x, y) for x, y in CORNERS],
        "through_all": True,
    }
    steps = [
        ("create_sketch", {"sketch_id": "base_sketch", "geometry": [rectangle]}),
        ("add_pad", {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": _mm(SIZE[2])}),
        ("add_hole", holes),
    ]  # fmt: skip
    return [
        OperationRequest(operation=name, params=params, source=DocumentRef(name=f"p{k - 1}") if k else None, target_name=f"p{k}")
        for k, (name, params) in enumerate(steps)
    ]  # fmt: skip


def run_plate(case: str, script: Path) -> tuple[float, int, Any]:
    with connected(case, script) as (adapter, launcher):
        steps = plate_steps()
        start = time.perf_counter()
        if case == "single":
            out = [adapter.execute_operation(s) for s in steps]
        else:
            out = adapter.execute_batch(steps)
        seconds = time.perf_counter() - start
        starts = launcher.starts
        if [e.ok for e in out] != [True] * 3:
            raise RuntimeError(f"plate, {case}: {out[-1].error}")
        body = adapter.execute_operation(OperationRequest(operation="inspect_shape", source=DocumentRef(name="p2"))).data["body"]  # fmt: skip
        if abs(body["volume_mm3"] - PLATE_VOLUME) > 1e-3 or len(body["holes"]) != 4:
            raise RuntimeError(f"plate, {case}: wrong part {body}")
        return seconds, starts, round(body["volume_mm3"], 6)


def run_drawing(
    case: str, script: Path, spec: DrawingSpec, source: Path
) -> tuple[float, int, Any]:
    with connected(case, script) as (adapter, launcher):
        start = time.perf_counter()
        result = build_drawing(spec, adapter, source, prefix="flagship")
        seconds = time.perf_counter() - start
        if result.validation["status"] != "pass":
            raise RuntimeError(f"drawing, {case}: {result.validation}")
        return seconds, launcher.starts, result.preview_sha256


def spread(times: list[float]) -> dict[str, float]:
    low, _, high = statistics.quantiles(times, n=4, method="inclusive")
    return {
        "median": statistics.median(times),
        "min": min(times),
        "max": max(times),
        "q1": low,
        "q3": high,
    }


def measure(
    name: str, rounds: int, run: Callable[[str], tuple[float, int, Any]]
) -> dict[str, Any]:
    times: dict[str, list[float]] = {c: [] for c in CASES}
    starts: dict[str, set[int]] = {c: set() for c in CASES}
    results: set[Any] = set()
    for number in range(rounds):
        for case in CASES[number % 3 :] + CASES[: number % 3]:
            seconds, processes, result = run(case)
            times[case].append(seconds)
            starts[case].add(processes)
            results.add(result)
    if len(results) != 1:
        raise RuntimeError(f"{name}: the cases gave different results: {results}")
    base = statistics.median(times["single"])
    print(f"\n{name}, {rounds} runs each; all {3 * rounds} results are the same")
    for case in CASES:
        s = spread(times[case])
        factor = base / s["median"]
        print(
            f"  {case:10} median {s['median']:.3f} s, min {s['min']:.3f}, max {s['max']:.3f}, "
            f"middle half {s['q1']:.3f} to {s['q3']:.3f}, processes {sorted(starts[case])}"
            + ("" if case == "single" else f", {factor:.2f} times faster")
        )
    factors = {c: base / statistics.median(times[c]) for c in CASES[1:]}
    slowest = min(times["single"]) / max(times["kept open"])
    met = factors["kept open"] >= MARKS[name]
    print(
        f"  mark {MARKS[name]:g} times (the product, kept open): {'met' if met else 'MISSED'}; "
        f"fastest single against slowest kept open: {slowest:.2f} times"
    )
    return {"times": times, "processes": {c: sorted(v) for c, v in starts.items()}, "factors": factors, "mark": MARKS[name], "met": met}  # fmt: skip


def quiet() -> str:
    """More than 3 GB free and a load under 4 for 45 s."""
    good, free = 0, 0
    for _ in range(60):
        text = Path("/proc/meminfo").read_text()
        free = int(text.split("MemAvailable:")[1].split()[0]) // 1024
        good = good + 1 if free > 3000 and os.getloadavg()[0] < 4 else 0
        if good >= 10:
            return f"{free} MB free, load {os.getloadavg()[0]:.2f}"
        time.sleep(5)
    raise RuntimeError(f"the computer is busy: {free} MB free, load {os.getloadavg()[0]:.2f}")  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # type: ignore[union-attr]
    parser.add_argument("--rounds", type=int, default=7, help="of the drawing, 5 or more")  # fmt: skip
    parser.add_argument("--plate-rounds", type=int, default=15, help="5 or more")
    parser.add_argument("--json", type=Path, help="write every time to this file")
    args = parser.parse_args()
    if min(args.rounds, args.plate_rounds) < 5:
        parser.error("at least 5 rounds")
    print(f"quiet: {quiet()}", flush=True)
    base = ROOT / "output" / "test_workspaces"  # the Snap FreeCAD cannot read /tmp
    base.mkdir(parents=True, exist_ok=True)
    with (
        _workspace() as parts,
        tempfile.TemporaryDirectory(dir=base, prefix="bench_") as copies,
    ):
        ex = PrimitiveExecutor(parts, timeout_seconds=60)
        part = build_part(ex)
        shape = ex.execute("inspect_shape", {}, source_document=part)
        if not shape.ok or shape.data is None:
            raise RuntimeError(f"inspect_shape failed: {shape.error}")
        source = ex.workspace_root / "documents" / f"{part}.FCStd"
        spec = flagship_spec(source, shape.data["body"]["holes"])
        reopen = (KEEP, KEEP.replace("return (\n", "return False and (\n"))
        scripts = dict.fromkeys(CASES, RUNTIME_SCRIPT)
        scripts["reopened"] = runtime_copy(Path(copies) / "reopened", reopen)

        # Not timed: a first run of each case, and how often each opens a document.
        for case in CASES:
            log = Path(copies) / f"{case.replace(' ', '_')}.txt"
            note = f"    with open({str(log)!r}, 'a') as noted:\n        noted.write('x')\n"
            changes = [(OPEN, note + OPEN)] + ([reopen] if case == "reopened" else [])
            noted = runtime_copy(Path(copies) / f"noted_{log.stem}", *changes)
            counts = []
            for work in (lambda s: run_drawing(case, s, spec, source), lambda s: run_plate(case, s)):  # fmt: skip
                log.write_text("")
                work(noted)
                counts.append(len(log.read_text()))
                work(scripts[case])
            print(f"documents opened, {case}: drawing {counts[0]}, plate with its check {counts[1]}", flush=True)  # fmt: skip

        found = {
            "flagship drawing": measure("flagship drawing", args.rounds, lambda c: run_drawing(c, scripts[c], spec, source)),
            "plate plan": measure("plate plan", args.plate_rounds, lambda c: run_plate(c, scripts[c])),
        }  # fmt: skip
    print(f"\nload after: {os.getloadavg()[0]:.2f}; {platform.platform()}, Python {platform.python_version()}")  # fmt: skip
    if args.json:
        args.json.write_text(json.dumps(found, indent=1), encoding="utf-8")
    return 0 if all(f["met"] for f in found.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
