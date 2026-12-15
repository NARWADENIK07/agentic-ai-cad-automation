"""Example 1: the flagship mounting plate as a saved workflow (no language model needed).

    python examples/mounting_plate/run.py --base-url http://127.0.0.1:8000
    python examples/mounting_plate/run.py --base-url http://127.0.0.1:8000 --measure   # print measurements only

Creates a project, saves ``workflow.json``, runs it twice with the dimensions in ``input.json`` (the second run is a
larger plate), approves each plan, and compares the independent measurements with ``expected.json``.
Exit code 0 only when every check passes.
"""

# ruff: noqa: E402  (the repository root is put on sys.path first so the script runs from any folder)
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from examples.common import (
    ExampleError,
    Studio,
    checks_by_id,
    load_json,
    volume_mm3,
    within,
)


def run_example(studio: Studio) -> dict[str, Any]:
    """Run both plates; return ``{run name: {bbox, hole_count, hole_centers, volume_mm3}}`` as measured."""
    spec = load_json(HERE / "input.json")
    studio.sign_in(spec["email"], spec["password"])
    project = studio.project(spec["project"])
    workflow = studio.workflow(project, load_json(HERE / "workflow.json"))
    measured: dict[str, Any] = {}
    for item in spec["runs"]:
        result = studio.run_workflow(
            project, workflow, item["values"], item["document"]
        )
        checks = checks_by_id(result)
        bad = sorted(k for k, c in checks.items() if c["status"] != "pass")
        if bad:
            raise ExampleError(
                f"{item['name']}: independent checks failed: {', '.join(bad)}"
            )
        body = result["result"]["report"]["inspection"]["body"]
        measured[item["name"]] = {
            "bbox_mm": body["bounding_box_mm"]["size"],
            "hole_count": len(body["holes"]),
            "hole_diameters_mm": sorted(h["diameter_mm"] for h in body["holes"]),
            "hole_centers_mm": sorted(
                [round(c, 3) for c in h["center_mm"][:2]] for h in body["holes"]
            ),  # x, y only
            "volume_mm3": volume_mm3(result),
        }
    return measured


def compare(measured: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Differences against ``expected.json`` (empty list = pass)."""
    tol = expected["tolerance"]
    problems: list[str] = []
    for name, want in expected["runs"].items():
        got = measured.get(name)
        if got is None:
            problems.append(f"{name}: no measurement")
            continue
        for axis, (g, w) in zip(
            "xyz", zip(got["bbox_mm"], want["bbox_mm"], strict=True), strict=True
        ):
            if not within(g, w, tol["length_mm"]):
                problems.append(f"{name}: bbox {axis} {g} != {w}")
        if got["hole_count"] != want["hole_count"]:
            problems.append(
                f"{name}: hole count {got['hole_count']} != {want['hole_count']}"
            )
        if got["hole_count"] == want["hole_count"] and not all(
            within(g, w, tol["length_mm"])
            for g, w in zip(
                got["hole_diameters_mm"], want["hole_diameters_mm"], strict=True
            )
        ):
            problems.append(
                f"{name}: hole diameters {got['hole_diameters_mm']} != {want['hole_diameters_mm']}"
            )
        for k, (g, w) in enumerate(
            zip(got["hole_centers_mm"], want["hole_centers_mm"], strict=True), 1
        ):
            if not all(
                within(a, b, tol["length_mm"]) for a, b in zip(g, w, strict=True)
            ):
                problems.append(f"{name}: hole {k} center {g} != {w}")
        if (
            abs(got["volume_mm3"] - want["volume_mm3"])
            > tol["volume_relative"] * want["volume_mm3"]
        ):
            problems.append(
                f"{name}: volume {got['volume_mm3']} != {want['volume_mm3']}"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--measure", action="store_true", help="print the measurements as JSON and stop"
    )
    args = parser.parse_args(argv)
    import json

    try:
        measured = run_example(Studio.open_url(args.base_url))
    except ExampleError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    if args.measure:
        print(json.dumps(measured, indent=2))
        return 0
    problems = compare(measured, load_json(HERE / "expected.json"))
    for line in problems:
        print(f"MISMATCH: {line}", file=sys.stderr)
    print("mounting_plate: " + ("FAILED" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
