# ruff: noqa: E402  (the repository root is put on sys.path first so the script runs from any folder)
"""Example 3: a two-part assembly, built twice (a fixed joint, then a slider joint), with an interference check.

    python examples/two_part_assembly/run.py [--workspace FOLDER]

Block B sits on the top face of grounded block A, centred. Fixed joint: 0 degrees of freedom. Slider joint: 1.
Positions follow by hand: B's minimum corner is (A.length/2 - B.length/2, A.width/2 - B.width/2, A.height).
Fixed: B ends face to face on A (touching, no common volume). Slider: B keeps one free axis, which here is the face
normal, so the joint does not hold B on A's top face; the solver leaves B where it was inserted (inside A) and the
interference check reports that overlap. The example asserts only what a slider guarantees (x and y aligned, 1 degree of
freedom) and that the interference answer agrees with the measured poses. To seat B on A, place it explicitly.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from examples.bench import Bench, deg, mm
from examples.common import ExampleError, fresh_workspace, load_json, within

TOP = {"kind": "planar_face", "normal": "+Z", "extreme": "max"}
BOTTOM = {"kind": "planar_face", "normal": "-Z", "extreme": "min"}


def expected(spec: dict[str, Any]) -> dict[str, Any]:
    a, b = spec["block_a"], spec["block_b"]
    x, y = (a["length"] - b["length"]) / 2, (a["width"] - b["width"]) / 2
    return {
        "block_b_min_mm": [x, y, a["height"]],
        "block_b_max_mm": [x + b["length"], y + b["width"], a["height"] + b["height"]],
        "degrees_of_freedom": {"fixed": 0, "slider": 1},
    }


def assemble(bench: Bench, spec: dict[str, Any], joint: str) -> str:
    """Two parts, one assembly, one joint. Returns the assembly document name."""
    a, b = spec["block_a"], spec["block_b"]
    tag = joint
    bench.op(
        "create_box",
        {"length": mm(a["length"]), "width": mm(a["width"]), "height": mm(a["height"])},
        None,
        f"part_a_{tag}",
    )
    bench.op(
        "create_box",
        {"length": mm(b["length"]), "width": mm(b["width"]), "height": mm(b["height"])},
        None,
        f"part_b_{tag}",
    )
    bench.op("create_assembly", {}, None, f"asm_{tag}")
    doc = f"asm_{tag}"
    doc = bench.step(
        "insert_component",
        {
            "component_id": "block_a",
            "source_document": f"part_a_{tag}",
            "grounded": True,
        },
        doc,
        f"asm_{tag}",
    )
    doc = bench.step(
        "insert_component",
        {"component_id": "block_b", "source_document": f"part_b_{tag}"},
        doc,
        f"asm_{tag}",
    )
    pose = {
        "component_id": "block_a",
        "position": {"x": mm(0), "y": mm(0), "z": mm(0)},
        "rotation": {"x": deg(0), "y": deg(0), "z": deg(0)},
    }
    doc = bench.step("place_component", pose, doc, f"asm_{tag}")
    joint_params = {
        "joint_id": "j1",
        "type": joint,
        "component_a": "block_a",
        "component_b": "block_b",
        "reference_a": TOP,
        "reference_b": BOTTOM,
    }
    return bench.step("add_joint", joint_params, doc, f"asm_{tag}")


def measure(bench: Bench, doc: str) -> dict[str, Any]:
    model = bench.op("inspect_assembly", {}, doc).data
    block_b = next(c for c in model["components"] if c["id"] == "block_b")
    report = bench.op("check_interference", {}, doc).data
    return {
        "block_b_min_mm": block_b["bounding_box_mm"]["min"],
        "block_b_max_mm": block_b["bounding_box_mm"]["max"],
        "degrees_of_freedom": model["degrees_of_freedom"]["total"],
        "dof_method": model["degrees_of_freedom"]["method"],
        "validation": model["validation"]["status"],
        "interference_found": report["interference_found"],
    }


def run_example(
    workspace: Path, tolerance_mm: float = 0.01
) -> tuple[dict[str, Any], list[str]]:
    spec = load_json(HERE / "input.json")
    want = expected(spec)
    bench = Bench(workspace)
    results: dict[str, Any] = {}
    problems: list[str] = []
    a_height = spec["block_a"]["height"]
    for joint in ("fixed", "slider"):
        got = measure(bench, assemble(bench, spec, joint))
        results[joint] = got
        low, high = got["block_b_min_mm"], got["block_b_max_mm"]
        # Both joints align B with A's centre in x and y. Only the fixed joint also fixes the height.
        axes = (0, 1, 2) if joint == "fixed" else (0, 1)
        for k in axes:
            if not (
                within(low[k], want["block_b_min_mm"][k], tolerance_mm)
                and within(high[k], want["block_b_max_mm"][k], tolerance_mm)
            ):
                problems.append(
                    f"{joint}: axis {'xyz'[k]} range {low[k]}..{high[k]} != {want['block_b_min_mm'][k]}..{want['block_b_max_mm'][k]}"
                )
        if got["degrees_of_freedom"] != want["degrees_of_freedom"][joint]:
            problems.append(
                f"{joint}: degrees of freedom {got['degrees_of_freedom']} != {want['degrees_of_freedom'][joint]}"
            )
        if got["validation"] != "pass":
            problems.append(f"{joint}: validation {got['validation']}")
        # The interference answer must agree with the measured poses (two independent measurements): B overlaps A in
        # height exactly when B's lowest point is below A's top. The fixed joint must come out clear.
        overlaps = low[2] < a_height - tolerance_mm
        if got["interference_found"] != overlaps:
            problems.append(
                f"{joint}: interference {got['interference_found']} disagrees with the poses (B z {low[2]}..{high[2]})"
            )
        if joint == "fixed" and got["interference_found"]:
            problems.append("fixed: unexpected interference")
    return results, problems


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
        results, problems = run_example(args.workspace or fresh_workspace("assembly"))
    except ExampleError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(results)
    for line in problems:
        print(f"MISMATCH: {line}", file=sys.stderr)
    print("two_part_assembly: " + ("FAILED" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
