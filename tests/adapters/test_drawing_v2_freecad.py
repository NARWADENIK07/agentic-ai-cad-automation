"""F33 spec, section 6, real FreeCAD: an ASME third-angle sheet (2) and a drawing of a STEP-imported plate (6).

Every expected value is worked out by hand from the part, never taken from the app. The saved drawing is reopened by
plain FreeCAD in a new process (``read_native``, no app code), and the exported SVG and PDF are read as files.
Units: mm. The sheet has its origin at the lower left; SVG has Y down.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader

from backend.app.core.environment_check import OUTPUT_DIR, find_freecad_cmd
from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.spec import DrawingSpec
from scripts.flagship_drawing import FIELDS, build_part
from tests.api.api_support import V1, Api

pytestmark = pytest.mark.freecad

TOL = 0.01  # mm on the part (C3)
A3_HEIGHT = 297.0
FRAME = (10.0, 30.0, 410.0, 287.0)  # A3: 10 mm frame, title block 20 mm high
SVG = "{http://www.w3.org/2000/svg}"
Point = tuple[float, float]

READER = """
import json, FreeCAD as App
doc = App.openDocument(IN)
out = {"views": {}, "dimensions": {}, "solids": [], "types": sorted({o.TypeId for o in doc.Objects})}
for o in doc.Objects:
    if o.TypeId == "TechDraw::DrawViewPart":
        out["views"][o.Name] = {
            "at": [o.X.Value, o.Y.Value], "scale": o.Scale,
            "direction": list(o.Direction), "right": list(o.XDirection),
        }
    elif o.TypeId == "TechDraw::DrawViewDimension":
        out["dimensions"][o.Name] = {"type": o.Type, "value": o.getRawValue(), "format": o.FormatSpec}
    elif o.TypeId == "Part::Feature":
        b = o.Shape.BoundBox
        out["solids"].append({"count": len(o.Shape.Solids), "volume": o.Shape.Volume, "size": [b.XLength, b.YLength, b.ZLength]})
open(OUT, "w").write(json.dumps(out))
"""


@pytest.fixture
def folder():
    """A folder in the project: the Snap FreeCAD cannot read /tmp."""
    path = OUTPUT_DIR / "test_workspaces" / f"v2_{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def plain_freecad(folder: Path, code: str, wanted: Path) -> None:
    """Run ``code`` in FreeCAD without the app. The file it writes is the evidence, not the exit code."""
    script = folder / f"plain_{uuid.uuid4().hex[:8]}.py"
    script.write_text(code, encoding="utf-8")
    ran = subprocess.run(
        [str(find_freecad_cmd()), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert wanted.is_file(), (ran.stdout + ran.stderr)[-2000:]


def read_native(folder: Path, native: Path) -> dict[str, Any]:
    out = folder / f"read_{uuid.uuid4().hex[:8]}.json"
    plain_freecad(folder, f"IN, OUT = {str(native)!r}, {str(out)!r}\n{READER}", out)
    return json.loads(out.read_text(encoding="utf-8"))


class SheetFile:
    """The lines and texts of an exported SVG, by group, in sheet coordinates (Y up)."""

    def __init__(self, data: bytes) -> None:
        self.lines: dict[str, list[list[Point]]] = {}
        self.texts: dict[str, list[str]] = {}
        for group in ET.fromstring(data).iter(f"{SVG}g"):
            name = group.get("id") or ""
            self.texts[name] = [t.text or "" for t in group.iter(f"{SVG}text")]
            self.lines[name] = [
                [(float(x), A3_HEIGHT - float(y)) for x, y in (p.split(",") for p in line.get("points", "").split())]
                for line in group.iter(f"{SVG}polyline")
            ]  # fmt: skip

    def box(self, group: str) -> tuple[float, float, float, float]:
        points = [p for line in self.lines[group] for p in line]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return min(xs), min(ys), max(xs), max(ys)

    def circles(self, group: str, scale: float) -> list[tuple[float, float, float]]:
        """x, y and diameter of each closed ring, in mm on the part, from the lower left corner of the view."""
        left, low, _, _ = self.box(group)
        found = []
        for line in self.lines[group]:
            if len(line) > 8 and math.dist(line[0], line[-1]) < 1e-3:
                ring = line[:-1]
                x, y = (sum(p[i] for p in ring) / len(ring) for i in (0, 1))
                radius = sum(math.dist((x, y), p) for p in ring) / len(ring)
                found.append(((x - left) / scale, (y - low) / scale, 2 * radius / scale))  # fmt: skip
        return sorted(found)

    def lengths(self, scale: float) -> list[float]:
        """Every printed length and position. Each must equal the distance between its own two extension lines."""
        values = []
        for name, texts in self.texts.items():
            if not name.startswith("dim_") or "Ø" in "".join(texts):
                continue
            (text,) = texts
            straight = [line for line in self.lines[name] if len(line) == 2]
            upright = {round(a[0], 3) for a, b in straight if abs(a[0] - b[0]) < 1e-6}
            level = {round(a[1], 3) for a, b in straight if abs(a[1] - b[1]) < 1e-6}
            # Two extension lines one way, one dimension line the other way.
            (ends,) = [side for side in (upright, level) if len(side) == 2]
            assert (max(ends) - min(ends)) / scale == pytest.approx(float(text), abs=TOL), name  # fmt: skip
            values.append(float(text))
        return sorted(values)

    def callouts(self) -> list[str]:
        return sorted(t for n, texts in self.texts.items() if n.startswith("dim_") for t in texts if "Ø" in t)  # fmt: skip


def assert_views_are_apart(sheet: SheetFile, views: list[str]) -> None:
    boxes = {v: sheet.box(f"view_{v}") for v in views}
    for v, (x0, y0, x1, y1) in boxes.items():
        assert FRAME[0] < x0 < x1 < FRAME[2] and FRAME[1] < y0 < y1 < FRAME[3], v
    for i, a in enumerate(views):
        for b in views[i + 1 :]:
            p, q = boxes[a], boxes[b]
            assert p[2] < q[0] or q[2] < p[0] or p[3] < q[1] or q[3] < p[1], (a, b)


def assert_drawn_size(sheet: SheetFile, view: str, size: Point, scale: float) -> None:
    x0, y0, x1, y1 = sheet.box(f"view_{view}")
    assert ((x1 - x0) / scale, (y1 - y0) / scale) == pytest.approx(size, abs=TOL), view


def by_type(native: dict[str, Any], *kinds: str) -> list[float]:
    """What FreeCAD measures again in the reopened file. Positions are drawn by the app and are not in it."""
    return sorted(abs(d["value"]) for d in native["dimensions"].values() if d["type"] in kinds)  # fmt: skip


def test_an_asme_sheet_is_third_angle_in_the_reopened_file(folder) -> None:
    """The flagship plate, 120 x 80 x 10, four 8 mm holes 10 mm from the edges. No ANSI B sheet exists, so A3."""
    maker = PrimitiveExecutor(folder / "part", timeout_seconds=120)
    source = maker._document_path(build_part(maker))
    names = ["front", "top", "right", "isometric"]
    spec = DrawingSpec.model_validate(
        {
            "drawing_spec_version": "1",
            "source_document": "plate",
            "source_revision_id": "rev_sample",
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "standard": "ASME",
            "projection": "third_angle",
            "sheet": "A3",
            "scale": "auto",
            "views": [
                {
                    "id": v,
                    "kind": "isometric" if v == "isometric" else "orthographic",
                    "direction": v,
                    "show_hidden": False,
                }
                for v in names
            ],
            "title_block": FIELDS,
        }
    )
    ex = PrimitiveExecutor(folder / "sheet", timeout_seconds=120)
    cad = FreeCADAdapter(executor=ex)
    assert cad.connect(AdapterConfig(workspace_root=str(folder / "sheet"))).ok
    result = build_drawing(spec, cad, source)
    assert result.validation["status"] == "pass", [
        c for c in result.validation["checks"] if c["status"] != "pass"
    ]

    native = read_native(folder, Path(result.native_file))
    views = {n.removeprefix("view_"): v for n, v in native["views"].items()}
    assert sorted(views) == sorted(names)
    # Which side each view looks from: front from -Y, top from +Z, right from +X. Right on the sheet = up x viewer.
    assert views["front"]["direction"] == pytest.approx([0, -1, 0], abs=1e-9)
    assert views["top"]["direction"] == pytest.approx([0, 0, 1], abs=1e-9)
    assert views["right"]["direction"] == pytest.approx([1, 0, 0], abs=1e-9)
    assert views["front"]["right"] == pytest.approx([1, 0, 0], abs=1e-9)
    assert views["top"]["right"] == pytest.approx([1, 0, 0], abs=1e-9)
    assert views["right"]["right"] == pytest.approx([0, 1, 0], abs=1e-9)
    # Third angle: top above the front view and in line with it, right side view to its right and level with it.
    front, top, right = (views[v]["at"] for v in ("front", "top", "right"))
    assert top[1] > front[1] and top[0] == pytest.approx(front[0], abs=1e-6)
    assert right[0] > front[0] and right[1] == pytest.approx(front[1], abs=1e-6)
    (solid,) = native["solids"]
    assert solid["count"] == 1 and solid["size"] == pytest.approx([120, 80, 10])
    assert by_type(native, "DistanceX", "DistanceY") == pytest.approx([10, 80, 120], abs=TOL)  # fmt: skip
    assert by_type(native, "Diameter") == pytest.approx([8], abs=TOL)

    scale = views["front"]["scale"]
    drawn = Path(str(result.preview_file)).read_bytes()
    sheet = SheetFile(drawn)
    # The drawn views stand where the saved file has them, not only in the right order.
    for v in ("front", "top", "right"):
        x0, y0, x1, y1 = sheet.box(f"view_{v}")
        assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx(views[v]["at"], abs=TOL)
    assert_views_are_apart(sheet, names)
    assert_drawn_size(sheet, "front", (120, 10), scale)
    assert_drawn_size(sheet, "top", (120, 80), scale)
    assert_drawn_size(sheet, "right", (80, 10), scale)
    holes = [(10, 10, 8), (10, 70, 8), (110, 10, 8), (110, 70, 8)]
    for got, want in zip(sheet.circles("view_top", scale), holes, strict=True):
        assert got == pytest.approx(want, abs=TOL)
    assert sheet.lengths(scale) == pytest.approx([10, 10, 10, 70, 80, 110, 120], abs=TOL)  # fmt: skip
    assert sheet.callouts() == ["4X Ø8"]  # ASME writes X, ISO ×

    pdf = ex.execute("export_drawing", {"format": "PDF", "name": "asme"}, source_document=result.document)  # fmt: skip
    assert pdf.ok, pdf.error
    (page,) = PdfReader(io.BytesIO(Path(pdf.data["file"]).read_bytes()), strict=True).pages  # fmt: skip
    assert not page.images
    for printed in (" ".join(sheet.texts["titleblock"]), page.extract_text()):
        assert "THIRD ANGLE PROJECTION" in printed and "FIRST ANGLE" not in printed
        assert re.search(r"Standard: ASME\b", printed)


# The STEP part: 100 x 60 x 12 with its lower corner at (20, -15, 5), so a position measured from the origin
# instead of from the corner is wrong. The holes are not symmetric, so a mirrored view is wrong too.
STEP_CORNER = (20, -15, 5)
STEP_SIZE = (100, 60, 12)
STEP_HOLES = [(15, 12, 8), (30, 45, 10), (85, 12, 8)]  # x, y from the corner, diameter
STEP_VOLUME = 100 * 60 * 12 - math.pi * (4**2 + 5**2 + 4**2) * 12


def step_file(folder: Path) -> bytes:
    """A STEP file written by plain FreeCAD, as it would come from another program."""
    target = folder / "supplier.step"
    x, y, z = STEP_CORNER
    lines = ["import FreeCAD as App, Part", f"s = Part.makeBox(100, 60, 12, App.Vector({x}, {y}, {z}))"]  # fmt: skip
    for hx, hy, d in STEP_HOLES:
        lines.append(f"s = s.cut(Part.makeCylinder({d / 2}, 32, App.Vector({x + hx}, {y + hy}, {z - 10})))")  # fmt: skip
    lines.append(f"s.exportStep({str(target)!r})")
    plain_freecad(folder, "\n".join(lines) + "\n", target)
    return target.read_bytes()


def test_a_step_imported_plate_is_drawn_and_its_holes_are_dimensioned(folder) -> None:
    """The way a person goes: upload the STEP file, take the proposed views, make the drawing, download it."""
    step = step_file(folder)
    api = Api(folder / "api", default_adapter="freecad",
              job_timeout_seconds=300, max_upload_bytes=8 * 1024 * 1024)  # fmt: skip
    try:
        # As in the app: the class, so that every job gets an adapter and an empty workspace of its own.
        api.runtime.adapters.register("freecad", FreeCADAdapter)
        client, project = api.client, api.project()
        documents = f"{V1}/projects/{project}/documents"
        up = client.post(
            f"{documents}/supplier/import?format=step&adapter_id=freecad",
            content=step,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert up.status_code == 201, up.text
        assert up.json()["provenance"]["feature_history"] == "none"
        before = client.get(f"{documents}/supplier/inspect").json()["revision"]

        options = client.get(f"{documents}/supplier/drawing-options")
        assert options.status_code == 200, options.text
        proposed = options.json()["proposed"]
        assert options.json()["part"]["hole_count"] == 3
        made = client.post(
            f"{documents}/supplier/drawing-sheets",
            json={
                "standard": "ISO",
                "projection": "first_angle",
                "sheet": "A3",
                "views": proposed["views"],
                "title_block": FIELDS,
                "notes": [],
            },
        )
        assert made.status_code == 202, made.text
        job_url = f"{V1}/projects/{project}/jobs/{made.json()['job_id']}"
        deadline = time.monotonic() + 120
        while (job := client.get(job_url).json())["status"] in ("queued", "started"):
            assert time.monotonic() < deadline, job
            time.sleep(0.1)
        assert job["status"] == "completed", json.dumps(job, indent=1)

        drawing = f"{documents}/{made.json()['drawing_name']}"
        saved = client.get(f"{drawing}/sheet").json()
        assert saved["validation"]["status"] == "pass", saved["validation"]
        files = {}
        for fmt in ("SVG", "PDF", "FCStd"):
            out = client.post(f"{drawing}/export", json={"format": fmt})
            assert out.status_code == 200, out.text
            files[fmt] = client.get(out.json()["download_url"]).content
            assert hashlib.sha256(files[fmt]).hexdigest() == out.json()["sha256"]
        after = client.get(f"{documents}/supplier/inspect").json()["revision"]
        assert after == before  # the part is the same file as before
    finally:
        api.runtime.close()

    copy = folder / "downloaded.FCStd"
    copy.write_bytes(files["FCStd"])
    native = read_native(folder, copy)
    # Geometry only: the solid of the STEP file, no Body and no feature.
    assert not [t for t in native["types"] if t.startswith("PartDesign")]
    (solid,) = native["solids"]
    assert solid["count"] == 1 and solid["size"] == pytest.approx(STEP_SIZE, abs=1e-6)
    assert solid["volume"] == pytest.approx(STEP_VOLUME, rel=1e-6)
    views = {n.removeprefix("view_"): v for n, v in native["views"].items()}
    assert sorted(views) == ["front", "isometric", "left", "top"]
    # First angle: top below the front view, the view from the left (-X) to its right.
    front, top, left = (views[v]["at"] for v in ("front", "top", "left"))
    assert top[1] < front[1] and top[0] == pytest.approx(front[0], abs=1e-6)
    assert left[0] > front[0] and left[1] == pytest.approx(front[1], abs=1e-6)
    assert views["left"]["direction"] == pytest.approx([-1, 0, 0], abs=1e-9)
    assert by_type(native, "DistanceX", "DistanceY") == pytest.approx([12, 60, 100], abs=TOL)  # fmt: skip
    assert by_type(native, "Diameter") == pytest.approx([8, 10], abs=TOL)

    scale = views["front"]["scale"]
    sheet = SheetFile(files["SVG"])
    assert_views_are_apart(sheet, ["front", "top", "left", "isometric"])
    assert_drawn_size(sheet, "front", (100, 12), scale)
    assert_drawn_size(sheet, "top", (100, 60), scale)
    assert_drawn_size(sheet, "left", (60, 12), scale)
    for got, want in zip(sheet.circles("view_top", scale), STEP_HOLES, strict=True):
        assert got == pytest.approx(want, abs=TOL)
    # Sizes 100, 60, 12; holes at x 15, 30, 85 and y 12 (shared by the two equal holes), 45.
    assert sheet.lengths(scale) == pytest.approx([12, 12, 15, 30, 45, 60, 85, 100], abs=TOL)  # fmt: skip
    assert sheet.callouts() == ["2× Ø8", "Ø10"]
    (page,) = PdfReader(io.BytesIO(files["PDF"]), strict=True).pages
    assert not page.images
    printed = page.extract_text()
    for words in ("2× Ø8", "Ø10", "100.00", "FIRST ANGLE PROJECTION", "supplier"):
        assert words in printed, words


NATIVE_READER = """
import json, FreeCAD as App
doc = App.openDocument(IN)
(page,) = [o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage"]
t = page.Template
out = {"fields": dict(t.EditableTexts), "projection": page.ProjectionType,
       "size": [t.Width.Value, t.Height.Value], "file": open(t.PageResult, encoding="utf-8").read()}
open(OUT, "w").write(json.dumps(out))
"""
# What a person typed, and what the sheet must say for it. ``material`` and the rest are left out in the first case.
TYPED = {
    "title": "Bracket <b> & 'Ø8'",
    "drawing_number": "DRW-77",
    "revision": "C",
    "legal_owner": "Sample organization",
    "creator": "Sample user",
    "document_type": "Part drawing",
    "date_of_issue": "2026-12-24",
}
MORE = {"material": "EN AW-6082", "general_tolerance": "ISO 2768-f", "approved_by": "Sample checker"}  # fmt: skip


@pytest.mark.parametrize(
    ("standard", "projection", "sheet", "size", "extra"),
    [
        ("ISO", "first_angle", "A3", (420, 297), {}),
        ("ISO", "third_angle", "A3", (420, 297), MORE),
        ("ASME", "third_angle", "A4", (297, 210), {}),
        ("ISO", "first_angle", "A2", (594, 420), {**MORE, "source_revision": "rev B"}),
    ],
)
def test_the_fcstd_has_the_title_block_of_the_spec(
    folder, standard, projection, sheet, size, extra
) -> None:
    """F33-NATIVE-TITLE: every field of the saved file, read by plain FreeCAD, equals what was asked for."""
    maker = PrimitiveExecutor(folder / "part", timeout_seconds=120)
    source = maker._document_path(build_part(maker))
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    spec = DrawingSpec.model_validate(
        {
            "drawing_spec_version": "1",
            "source_document": "plate",
            "source_revision_id": "rev_sample",
            "source_sha256": sha,
            "standard": standard,
            "projection": projection,
            "sheet": sheet,
            "scale": 0.5,
            "views": [
                {"id": v, "kind": "orthographic", "direction": v, "show_hidden": False}
                for v in ("front", "top")
            ],
            "title_block": {**TYPED, **extra},
        }
    )
    ex = PrimitiveExecutor(folder / "sheet", timeout_seconds=120)
    cad = FreeCADAdapter(executor=ex)
    assert cad.connect(AdapterConfig(workspace_root=str(folder / "sheet"))).ok
    result = build_drawing(spec, cad, source)

    read = folder / "native.json"
    code = f"IN, OUT = {result.native_file!r}, {str(read)!r}\n{NATIVE_READER}"
    plain_freecad(folder, code, read)
    native = json.loads(read.read_text(encoding="utf-8"))
    angle = {"first_angle": "First angle", "third_angle": "Third angle"}[projection]
    assert native["fields"] == {
        **TYPED,
        "approved_by": extra.get("approved_by", ""),
        "general_tolerance": extra.get("general_tolerance", "Not specified"),
        "material": extra.get("material", "Not specified"),
        "source_revision": extra.get("source_revision", "rev_sample"),
        "source_part": "plate",
        "source_sha256_short": sha[:12],
        "scale": "1:2",
        "sheet": "1/1",
        "projection": f"{angle.upper()} PROJECTION",
        "standard": standard,
        "units": "mm",
    }
    assert native["projection"] == angle
    assert native["size"] == pytest.approx(size)
    # The template file inside the document has labels only: no sample value and no drawn projection symbol.
    texts = {t.text for t in ET.fromstring(native["file"]).iter(f"{SVG}tspan") if t.text}  # fmt: skip
    assert not [t for t in texts if not t.endswith(":") and not t.startswith("Generated by")]  # fmt: skip
    assert "angle" not in native["file"].lower()
    # Nowhere in the saved document, not even in a property that no one reads.
    with zipfile.ZipFile(result.native_file) as archive:
        saved = archive.read("Document.xml").decode("utf-8")
        assert [n for n in archive.namelist() if n.endswith(".svg")] == ["cadstudio_sheet.svg"]  # fmt: skip
    for sample in ("Stainless", "1.4301", "Nemesis", "Hecate", "ISO 2768-m", "Component Drawing", str(folder)):  # fmt: skip
        assert sample not in saved, sample
