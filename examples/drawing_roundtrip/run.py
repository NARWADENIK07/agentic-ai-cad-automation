# ruff: noqa: E402  (the repository root is put on sys.path first so the script runs from any folder)
"""Example 4: part -> drawing (PDF) -> read the PDF back -> same dimensions.

    python examples/drawing_roundtrip/run.py [--workspace FOLDER]

1. Build a plate with four holes (create_sketch, add_pad, add_hole).
2. Make an ISO drawing of it (create_drawing, add_view, add_dimension from the engine's plan) and export a PDF.
3. Read the PDF with the drawing-intake reader, as if someone had sent it. The sheet unit is stated once by a person
   (here: ``sheet_unit`` in input.json); nothing is confirmed on anyone's behalf.
4. Score the reading against the dimensions the plan put on the sheet. Pass = every dimension read back correctly and
   no value read wrongly without a flag (silent wrong = 0).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from engineering.drawing_engine import layout_views, plan_dimensions
from engineering.drawing_intake.accuracy import score
from engineering.drawing_intake.confirm import set_sheet_unit
from engineering.drawing_intake.service import read_drawing
from examples.bench import Bench, mm, rectangle
from examples.common import ExampleError, fresh_workspace, load_json


def build_part(bench: Bench, spec: dict[str, Any]) -> str:
    p, h = spec["plate"], spec["holes"]
    bench.op(
        "create_sketch",
        rectangle("base_sketch", 0, 0, p["length"], p["width"]),
        None,
        "plate_0",
    )
    doc = bench.step(
        "add_pad",
        {
            "feature_id": "base_pad",
            "sketch_id": "base_sketch",
            "length": mm(p["thickness"]),
        },
        "plate_0",
        "plate",
    )
    o = h["offset_from_edges"]
    corners = [
        (o, o),
        (p["length"] - o, o),
        (o, p["width"] - o),
        (p["length"] - o, p["width"] - o),
    ]
    holes = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": mm(h["diameter"]),
        "positions": [{"x": mm(x), "y": mm(y)} for x, y in corners],
        "through_all": True,
    }
    return bench.step("add_hole", holes, doc, "plate")


PROJECTION = "first_angle"  # stated here; usual for ISO drawings


def draw(bench: Bench, part: str, spec: dict[str, Any]) -> tuple[str, Any]:
    """Create the drawing with the planned views and dimensions. Returns (drawing document, dimension plan)."""
    views, scale, p = list(spec["views"]), spec["scale"], spec["plate"]
    centers = layout_views(
        spec["sheet"],
        (p["length"], p["width"], p["thickness"]),
        views,
        scale,
        5,
        projection=PROJECTION,
    )
    if centers is None:
        raise ExampleError("the views do not fit on the sheet at this scale")
    params = {
        "source_document": part,
        "sheet": spec["sheet"],
        "standard": "ISO",
        "projection": PROJECTION,
        "scale": scale,
        "title": "Mounting plate",
    }
    doc = "drawing_0"
    bench.op("create_drawing", params, None, doc)
    for view in views:
        position = {"x": mm(centers[view][0]), "y": mm(centers[view][1])}
        doc = bench.step(
            "add_view",
            {
                "view_id": view,
                "direction": view,
                "show_hidden": False,
                "position": position,
            },
            doc,
            "drawing",
        )
    plan = plan_dimensions(bench.inspect(part), views)
    for d in plan.dimensions:
        params = {
            "dimension_id": d.id,
            "view_id": d.view,
            "kind": d.kind,
            "expected_mm": d.expected_mm,
        }
        if d.axis:
            params["axis"] = d.axis
        if d.hole_index is not None:
            params["hole_index"] = d.hole_index
        doc = bench.step("add_dimension", params, doc, "drawing")
    return doc, plan


def truth_from(plan: Any) -> dict[str, Any]:
    """Dimension values the sheet carries, by kind (position dimensions read as lengths)."""
    return {
        "diameters_mm": [
            d.expected_mm for d in plan.dimensions if d.kind == "diameter"
        ],
        "lengths_mm": [d.expected_mm for d in plan.dimensions if d.kind != "diameter"],
    }


def run_example(workspace: Path) -> tuple[dict[str, Any], list[str]]:
    spec = load_json(HERE / "input.json")
    bench = Bench(workspace)
    part = build_part(bench, spec)
    doc, plan = draw(bench, part, spec)
    exported = bench.op(
        "export_drawing", {"format": "PDF", "name": "plate_drawing"}, doc
    )
    pdf = bench.workspace / "exports" / "plate_drawing.pdf"
    if not pdf.is_file():
        raise ExampleError(f"export_drawing reported {exported.ok} but wrote no PDF")
    interpretation = read_drawing(pdf.read_bytes(), name=pdf.name)
    if interpretation.unit is None:
        interpretation = set_sheet_unit(interpretation, spec["sheet_unit"])
    truth = truth_from(plan)
    result = score(interpretation, truth)
    total = len(truth["diameters_mm"]) + len(truth["lengths_mm"])
    problems = []
    if result["silent_wrong"]:
        problems.append(
            f"{result['silent_wrong']} value(s) read wrongly without a flag: {result['silent_wrong_items']}"
        )
    if result["clean_correct"] != total:
        problems.append(
            f"{result['clean_correct']} of {total} dimensions read back cleanly"
        )
    summary = {
        "dimensions_on_sheet": total,
        "clean_correct": result["clean_correct"],
        "silent_wrong": result["silent_wrong"],
        "missing": result["missing"],
    }
    want = load_json(HERE / "expected.json")
    for key in ("dimensions_on_sheet", "clean_correct", "silent_wrong"):
        if summary[key] != want[key]:
            problems.append(f"{key}: {summary[key]} != {want[key]}")
    return summary, problems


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
        summary, problems = run_example(
            args.workspace or fresh_workspace("drawing_roundtrip")
        )
    except ExampleError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(summary)
    for line in problems:
        print(f"MISMATCH: {line}", file=sys.stderr)
    print("drawing_roundtrip: " + ("FAILED" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
