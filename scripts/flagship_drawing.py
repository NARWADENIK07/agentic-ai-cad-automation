"""Build the flagship drawing on real FreeCAD, read the three files back, and measure S9 (F33 Step 3 stage e).

The part is the plate 120 x 80 x 10 mm with four 8 mm holes, 10 mm from the edges. The sheet is ISO A3, first-angle;
the app chooses the scale (1:1) and places every view. Every operation is its own FreeCAD process, as in the product.

    python scripts/flagship_drawing.py                 # writes output/flagship_f33/flagship.svg, .pdf and .dxf
    python scripts/flagship_drawing.py --runs 3        # also S9: process launch (median of 10) and 3 drawings

The title block values are samples typed here, not data of a real organization.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import statistics
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402
from engineering.drawing_engine import (  # noqa: E402
    plan_dimensions,
    read_dxf,
    read_pdf,
)
from engineering.drawing_engine.sheet_layout import (  # noqa: E402
    SheetView,
    layout_sheet,
)

OUT = ROOT / "output" / "flagship_f33"
LIMIT_S = 30.0  # F33 spec, NFR "Performance": the flagship drawing on Linux
SIZE = (120.0, 80.0, 10.0)
CORNERS = ((10, 10), (110, 10), (10, 70), (110, 70))
VIEWS = ("front", "top", "left", "isometric")
FORMATS = ("SVG", "PDF", "DXF")
NOTES = ("Remove burrs and sharp edges.", "All holes Ø8 through.")
FIELDS = {
    "title": "Mounting plate",
    "drawing_number": "SAMPLE-001",
    "revision": "A",
    "legal_owner": "Sample organization",
    "creator": "Sample user",
    "document_type": "Part drawing",
    "date_of_issue": "2026-12-23",
    "source_revision": "sample",
}


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _at(x: float, y: float) -> dict[str, Any]:
    return {"x": _mm(x), "y": _mm(y)}


class Runner:
    """Runs operations one after another, each on the document the previous one saved."""

    def __init__(self, ex: PrimitiveExecutor, prefix: str) -> None:
        self.ex, self.prefix, self.count = ex, prefix, 0
        self.doc: str | None = None

    def __call__(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        self.count += 1
        target = f"{self.prefix}{self.count:02d}"
        out = self.ex.execute(
            operation, params, document_name=target, source_document=self.doc
        )
        if not out.ok or out.data is None:
            raise RuntimeError(f"{operation} failed: {out.error}")
        self.doc = target
        return out.data


def build_part(ex: PrimitiveExecutor) -> str:
    """The plate as a sketch, a pad and four through holes."""
    run = Runner(ex, "part")
    rectangle = {
        "type": "rectangle",
        "origin": _at(0, 0),
        "width": _mm(SIZE[0]),
        "height": _mm(SIZE[1]),
    }
    run("create_sketch", {"sketch_id": "base_sketch", "geometry": [rectangle]})
    run(
        "add_pad",
        {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": _mm(SIZE[2])},
    )
    holes = {
        "feature_id": "mount_holes",
        "placement": {"face": "top"},
        "diameter": _mm(8),
        "positions": [_at(x, y) for x, y in CORNERS],
        "through_all": True,
    }
    run("add_hole", holes)
    assert run.doc is not None
    return run.doc


def build_drawing(ex: PrimitiveExecutor, part: str) -> tuple[str, int]:
    """The full drawing of ``part``. Returns the document and the number of operations."""
    shape = ex.execute("inspect_shape", {}, source_document=part)
    if not shape.ok or shape.data is None:
        raise RuntimeError(f"inspect_shape failed: {shape.error}")
    holes = shape.data["body"]["holes"]
    index = {
        tuple(round(c) for c in h["center_mm"][:2]): k for k, h in enumerate(holes)
    }
    planned = plan_dimensions(shape.data, list(VIEWS)).dimensions
    layout = layout_sheet(
        "A3",
        SIZE,
        [
            *(
                SheetView(v, "isometric" if v == "isometric" else "orthographic", v)
                for v in VIEWS
            ),
            SheetView("sec_a", "section", "front", "top", toward=(0.0, 1.0)),
            SheetView(
                "det_b", "detail", "top", "top", anchor_mm=(50.0, 30.0), detail_mm=32.0
            ),
        ],
        "auto",
        projection="first_angle",
        dimensions=[
            *((d.view, d.kind, d.axis) for d in planned),
            ("sec_a", "depth", "y"),
        ],
        note_count=len(NOTES),
    )
    centers = layout.centers
    run = Runner(ex, "dwg")
    sheet = {
        "source_document": part,
        "sheet": "A3",
        "standard": "ISO",
        "projection": "first_angle",
        "scale": layout.scale,
        "title": FIELDS["title"],
    }
    run("create_drawing", sheet)
    for view in VIEWS:
        run(
            "add_view",
            {
                "view_id": view,
                "direction": view,
                "show_hidden": view in ("front", "left"),
                "position": _at(*centers[view]),
            },
        )
    run(
        "add_section_view",
        {
            "view_id": "sec_a",
            "base_view": "top",
            "cut": {"hole_index": index[10, 10], "axis": "y"},
            "label": "A",
            "position": _at(*centers["sec_a"]),
        },
    )
    run(
        "add_detail_view",
        {
            "view_id": "det_b",
            "base_view": "top",
            "anchor": {"hole_index": index[110, 70]},
            "radius_mm": 8.0,
            "ratio": 2,
            "label": "B",
            "position": _at(*centers["det_b"]),
        },
    )
    for d in planned:
        params = {
            "dimension_id": d.id,
            "view_id": d.view,
            "kind": d.kind,
            "axis": d.axis,
            "hole_index": d.hole_index,
            "expected_mm": d.expected_mm,
        }
        run("add_dimension", {k: v for k, v in params.items() if v is not None})
    run(
        "add_dimension",
        {
            "dimension_id": "hole_depth",
            "view_id": "sec_a",
            "kind": "depth",
            "hole_index": index[10, 10],
        },
    )
    run("add_annotation", {"kind": "center_marks", "view_id": "top"})
    for text in NOTES:
        run("add_annotation", {"kind": "note", "text": text})
    run("set_title_block", {"fields": FIELDS})
    assert run.doc is not None
    return run.doc, run.count + 1


def export(ex: PrimitiveExecutor, doc: str) -> dict[str, dict[str, Any]]:
    """Export the three formats. Each export opens the saved drawing in a new process and checks the file."""
    out = {}
    for fmt in FORMATS:
        result = ex.execute(
            "export_drawing", {"format": fmt, "name": "flagship"}, source_document=doc
        )
        if not result.ok or result.data is None:
            raise RuntimeError(f"{fmt} export failed: {result.error}")
        out[fmt] = {
            **result.data,
            "warning_codes": [w.code for w in result.warnings],
        }
    return out


def read_back(folder: Path) -> dict[str, dict[str, Any]]:
    """What the three files contain, read from disk without the drawing model."""
    root = ET.parse(folder / "flagship.svg").getroot()
    ns = "{http://www.w3.org/2000/svg}"
    pdf = read_pdf((folder / "flagship.pdf").read_bytes())
    dxf = read_dxf((folder / "flagship.dxf").read_bytes())
    return {
        "SVG": {
            "groups": sorted({g.get("id") or "" for g in root.iter(f"{ns}g")} - {""}),
            "dashed_lines": sum(
                1 for e in root.iter(f"{ns}polyline") if e.get("stroke-dasharray")
            ),
            "texts": [t.text or "" for t in root.iter(f"{ns}text")],
        },
        "PDF": {
            "pages": pdf["pages"],
            "xref_ok": pdf["xref_ok"],
            "texts": [t.replace("\\330", "Ø") for t in pdf["text"]],
        },
        "DXF": {"entities": dxf.entities, "texts": list(dxf.texts)},
    }


def timed_drawing(ex: PrimitiveExecutor, part: str) -> tuple[float, int, dict]:
    """Seconds for the whole drawing with its three exports, the number of FreeCAD processes, the exports."""
    start = time.perf_counter()
    doc, operations = build_drawing(ex, part)
    exports = export(ex, doc)
    return time.perf_counter() - start, operations + len(FORMATS), exports


def _workspace() -> tempfile.TemporaryDirectory:
    # Under output/, because the Snap build of FreeCAD cannot read /tmp.
    base = ROOT / "output" / "test_workspaces"
    base.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=base, prefix="flagship_")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1, help="drawings to time")
    args = parser.parse_args()
    launches: list[float] = []
    walls: list[float] = []
    for n in range(max(1, args.runs)):
        with _workspace() as folder:
            ex = PrimitiveExecutor(folder, timeout_seconds=60)
            if n == 0 and args.runs > 1:
                for _ in range(10):
                    start = time.perf_counter()
                    if not ex.probe_runtime().ok:
                        raise RuntimeError("FreeCAD does not start")
                    launches.append(time.perf_counter() - start)
            seconds, processes, exports = timed_drawing(ex, build_part(ex))
            walls.append(seconds)
            print(f"drawing {n + 1}: {seconds:.2f} s, {processes} FreeCAD processes")
            if n == 0:
                OUT.mkdir(parents=True, exist_ok=True)
                for fmt in FORMATS:  # this script's own files, replaced on each run
                    name = f"flagship.{fmt.lower()}"
                    shutil.copyfile(Path(folder) / "exports" / name, OUT / name)
                (OUT / "report.json").write_text(
                    json.dumps(exports, indent=1, default=str), encoding="utf-8"
                )
    if launches:
        print(
            f"process launch: median {statistics.median(launches):.3f} s "
            f"(min {min(launches):.3f}, max {max(launches):.3f}, n = {len(launches)})"
        )
    print(
        f"flagship drawing: median {statistics.median(walls):.2f} s, max {max(walls):.2f} s, "
        f"limit {LIMIT_S:g} s: {'PASS' if max(walls) <= LIMIT_S else 'FAIL'}"
    )
    print(f"machine: {platform.platform()}, Python {platform.python_version()}")
    for fmt, facts in read_back(OUT).items():
        print(fmt, json.dumps({k: v for k, v in facts.items()}, ensure_ascii=False))
    print(f"files: {OUT}")
    return 0 if max(walls) <= LIMIT_S else 1


if __name__ == "__main__":
    raise SystemExit(main())
