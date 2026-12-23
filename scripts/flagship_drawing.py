"""Build the flagship drawing on real FreeCAD, read the three files back, and measure S9 (F33 Step 3 stage e).

The part is the plate 120 x 80 x 10 mm with four 8 mm holes, 10 mm from the edges. The sheet is ISO A3, first-angle;
the app chooses the scale (1:1) and places every view. Every operation is its own FreeCAD process, as in the product.

    python scripts/flagship_drawing.py                 # writes output/flagship_f33/flagship.svg, .pdf and .dxf
    python scripts/flagship_drawing.py --runs 3        # also S9: process launch (median of 10) and 3 drawings

The title block values are samples typed here, not data of a real organization.
"""

from __future__ import annotations

import argparse
import hashlib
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
from cad_adapters.base import AdapterConfig  # noqa: E402
from cad_adapters.freecad.adapter import FreeCADAdapter  # noqa: E402
from engineering.drawing_engine import read_dxf, read_pdf  # noqa: E402
from engineering.drawing_engine.build import build_drawing  # noqa: E402
from engineering.drawing_engine.spec import DrawingSpec  # noqa: E402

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


def flagship_spec(source: Path, holes: list[dict[str, Any]]) -> DrawingSpec:
    """What a person would ask for: views and texts. Scale and positions are chosen by the build."""
    index = {
        tuple(round(c) for c in h["center_mm"][:2]): k for k, h in enumerate(holes)
    }
    views: list[dict[str, Any]] = [
        {
            "id": view,
            "kind": "isometric" if view == "isometric" else "orthographic",
            "direction": view,
            "show_hidden": view in ("front", "left"),
        }
        for view in VIEWS
    ]
    section = {
        "id": "sec_a",
        "kind": "section",
        "base_view": "top",
        "show_hidden": False,
        "cut": {"axis": "y", "feature": f"hole_{index[10, 10]}"},
        "label": "A",
    }
    detail = {
        "id": "det_b",
        "kind": "detail",
        "base_view": "top",
        "show_hidden": False,
        "anchor": f"hole_{index[110, 70]}",
        "radius_mm": 8.0,
        "scale": 2.0,
        "label": "B",
    }
    return DrawingSpec.model_validate(
        {
            "drawing_spec_version": "1",
            "source_document": "plate",
            "source_revision_id": "rev_sample",
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "standard": "ISO",
            "projection": "first_angle",
            "sheet": "A3",
            "scale": "auto",
            "views": [*views, section, detail],
            "title_block": FIELDS,
            "notes": list(NOTES),
        }
    )


def drawing(folder: Path, spec: DrawingSpec, source: Path) -> dict[str, dict[str, Any]]:
    """The drawing of ``spec`` in the empty workspace ``folder``, in all three formats.

    Each export opens the saved drawing in a new process and checks the file it wrote.
    """
    ex = PrimitiveExecutor(folder, timeout_seconds=60)
    adapter = FreeCADAdapter(executor=ex)
    connected = adapter.connect(AdapterConfig(workspace_root=str(folder)))
    if not connected.ok:
        raise RuntimeError(f"FreeCAD is not available: {connected.error}")
    result = build_drawing(spec, adapter, source, prefix="flagship")
    out = {
        "SVG": {
            "validation": result.validation,
            "report": result.report,
            "warnings": result.warnings,
            "operations": len(result.operation_ids),
        }
    }
    for fmt in FORMATS[1:]:
        exported = ex.execute(
            "export_drawing",
            {"format": fmt, "name": "flagship"},
            source_document=result.document,
        )
        if not exported.ok or exported.data is None:
            raise RuntimeError(f"{fmt} export failed: {exported.error}")
        out[fmt] = {
            **exported.data,
            "warnings": [w.model_dump(mode="json") for w in exported.warnings],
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
        with _workspace() as parts, _workspace() as folder:
            ex = PrimitiveExecutor(parts, timeout_seconds=60)
            if n == 0 and args.runs > 1:
                for _ in range(10):
                    start = time.perf_counter()
                    if not ex.probe_runtime().ok:
                        raise RuntimeError("FreeCAD does not start")
                    launches.append(time.perf_counter() - start)
            part = build_part(ex)
            shape = ex.execute("inspect_shape", {}, source_document=part)
            if not shape.ok or shape.data is None:
                raise RuntimeError(f"inspect_shape failed: {shape.error}")
            source = ex.workspace_root / "documents" / f"{part}.FCStd"
            spec = flagship_spec(source, shape.data["body"]["holes"])
            start = time.perf_counter()
            exports = drawing(Path(folder), spec, source)
            walls.append(time.perf_counter() - start)
            counts = {f: len(e["validation"]["checks"]) for f, e in exports.items()}
            print(
                f"drawing {n + 1}: {walls[-1]:.2f} s for {spec.spec_hash[:12]}, "
                f"{exports['SVG']['operations']} operations up to the SVG, scale "
                f"{exports['SVG']['report']['scale']:g}, checks {counts}, status "
                f"{ {f: e['validation']['status'] for f, e in exports.items()} }"
            )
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
