# ruff: noqa: E402  (the repository root is put on sys.path first so the script runs from any folder)
"""Example 2: a stepped bracket (base plate with rounded corners, a raised riser, two through holes).

    python examples/bracket/run.py [--workspace FOLDER]

Operations (all native on FreeCAD per docs/CAPABILITY_MATRIX.md): create_sketch, add_pad (twice), create_fillet, add_hole.
The result is measured by an independent inspection of the saved document and compared with ``expected.json``.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from examples.bench import Bench, mm, rectangle
from examples.common import ExampleError, fresh_workspace, load_json, within


def expected(spec: dict[str, Any]) -> dict[str, Any]:
    """Expected result by formula from ``input.json``."""
    b, r, h = spec["base"], spec["riser"], spec["holes"]
    rounded = 4 * (1 - math.pi / 4) * b["corner_fillet_radius"] ** 2 * b["thickness"]
    volume = b["length"] * b["width"] * b["thickness"] - rounded
    volume += r["length"] * r["width"] * r["height"]
    volume -= len(h["centers"]) * math.pi * (h["diameter"] / 2) ** 2 * b["thickness"]
    return {
        "bbox_mm": [b["length"], b["width"], b["thickness"] + r["height"]],
        "hole_count": len(h["centers"]),
        "hole_centers_mm": sorted(h["centers"]),
        "volume_mm3": volume,
    }


def build(bench: Bench, spec: dict[str, Any]) -> str:
    """Build the bracket; return the name of the final document."""
    b, r, h = spec["base"], spec["riser"], spec["holes"]
    doc = "bracket_0"
    bench.op(
        "create_sketch",
        rectangle("base_sketch", 0, 0, b["length"], b["width"]),
        None,
        doc,
    )
    doc = bench.step(
        "add_pad",
        {
            "feature_id": "base_pad",
            "sketch_id": "base_sketch",
            "length": mm(b["thickness"]),
        },
        doc,
        "bracket",
    )
    selector = {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4}
    doc = bench.step(
        "create_fillet",
        {
            "feature_id": "corner_fillet",
            "selector": selector,
            "radius": mm(b["corner_fillet_radius"]),
        },
        doc,
        "bracket",
    )
    doc = bench.step(
        "create_sketch",
        rectangle(
            "riser_sketch", r["x"], r["y"], r["length"], r["width"], b["thickness"]
        ),
        doc,
        "bracket",
    )
    doc = bench.step(
        "add_pad",
        {
            "feature_id": "riser_pad",
            "sketch_id": "riser_sketch",
            "length": mm(r["height"]),
        },
        doc,
        "bracket",
    )
    holes = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": mm(h["diameter"]),
        "positions": [{"x": mm(x), "y": mm(y)} for x, y in h["centers"]],
        "through_all": True,
    }
    return bench.step("add_hole", holes, doc, "bracket")


def measure(bench: Bench, doc: str) -> dict[str, Any]:
    body = bench.inspect(doc)["body"]
    return {
        "bbox_mm": body["bounding_box_mm"]["size"],
        "hole_count": len(body["holes"]),
        "hole_centers_mm": sorted(
            [round(c, 3) for c in hole["center_mm"][:2]] for hole in body["holes"]
        ),
        "volume_mm3": body["volume_mm3"],
    }


def compare(
    measured: dict[str, Any], want: dict[str, Any], tol: dict[str, float]
) -> list[str]:
    problems = []
    for axis, g, w in zip("xyz", measured["bbox_mm"], want["bbox_mm"], strict=True):
        if not within(g, w, tol["length_mm"]):
            problems.append(f"bbox {axis} {g} != {w}")
    if measured["hole_count"] != want["hole_count"]:
        problems.append(f"hole count {measured['hole_count']} != {want['hole_count']}")
    else:
        for g, w in zip(
            measured["hole_centers_mm"], want["hole_centers_mm"], strict=True
        ):
            if not all(
                within(a, b, tol["length_mm"]) for a, b in zip(g, w, strict=True)
            ):
                problems.append(f"hole center {g} != {w}")
    if (
        abs(measured["volume_mm3"] - want["volume_mm3"])
        > tol["volume_relative"] * want["volume_mm3"]
    ):
        problems.append(f"volume {measured['volume_mm3']} != {want['volume_mm3']}")
    return problems


def run_example(workspace: Path) -> tuple[dict[str, Any], list[str]]:
    spec = load_json(HERE / "input.json")
    bench = Bench(workspace)
    measured = measure(bench, build(bench, spec))
    want = load_json(HERE / "expected.json")
    return measured, compare(measured, want, want["tolerance"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="folder for the documents (default: a new folder under output/examples)",
    )
    args = parser.parse_args(argv)
    try:
        measured, problems = run_example(args.workspace or fresh_workspace("bracket"))
    except ExampleError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(measured)
    for line in problems:
        print(f"MISMATCH: {line}", file=sys.stderr)
    print("bracket: " + ("FAILED" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
