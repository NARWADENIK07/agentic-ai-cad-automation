"""F33 spec, section 6, real FreeCAD: a drawing of a plain box without a Body (6) and hidden lines of a pocket (5).

Expected values are worked out by hand from the part. The saved drawing is reopened by plain FreeCAD in a new process,
and the exported SVG is read as a file. Units: mm.
"""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.spec import DrawingSpec
from scripts.flagship_drawing import FIELDS, Runner
from tests.adapters.test_drawing_v2_freecad import (
    SVG,
    TOL,
    SheetFile,
    assert_drawn_size,
    assert_views_are_apart,
    by_type,
    folder,  # noqa: F401
    read_native,
)

pytestmark = pytest.mark.freecad
VIEWS = ("front", "top", "left")


def mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def draw(folder: Path, source: Path, *, hidden: bool) -> Any:  # noqa: F811
    spec = DrawingSpec.model_validate(
        {
            "drawing_spec_version": "1",
            "source_document": "part",
            "source_revision_id": "rev_sample",
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "standard": "ISO",
            "projection": "first_angle",
            "sheet": "A3",
            "scale": "auto",
            "views": [
                {"id": v, "kind": "orthographic", "direction": v, "show_hidden": hidden}
                for v in VIEWS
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
    return result


def test_a_plain_box_without_a_body_is_drawn(folder) -> None:  # noqa: F811
    maker = PrimitiveExecutor(folder / "part", timeout_seconds=120)
    box = {"length": mm(40), "width": mm(30), "height": mm(10)}
    made = maker.execute("create_box", box, document_name="box")
    assert made.ok, made.error
    result = draw(folder, maker._document_path("box"), hidden=False)

    native = read_native(folder, Path(result.native_file))
    assert not [t for t in native["types"] if t.startswith("PartDesign")]
    assert by_type(native, "DistanceX", "DistanceY") == pytest.approx([10, 30, 40], abs=TOL)  # fmt: skip
    assert by_type(native, "Diameter") == []
    scale = native["views"]["view_front"]["scale"]
    sheet = SheetFile(Path(str(result.preview_file)).read_bytes())
    assert_views_are_apart(sheet, list(VIEWS))
    assert_drawn_size(sheet, "front", (40, 10), scale)
    assert_drawn_size(sheet, "top", (40, 30), scale)
    assert_drawn_size(sheet, "left", (30, 10), scale)
    assert sheet.lengths(scale) == pytest.approx([10, 30, 40], abs=TOL)


def test_a_pocket_inside_the_part_is_drawn_with_dashed_hidden_lines(folder) -> None:  # noqa: F811
    """Plate 120 x 80 x 10; pocket 20 x 10, 5 deep from the top, its corner at (10, 10). No section."""
    maker = PrimitiveExecutor(folder / "part", timeout_seconds=120)
    run = Runner(maker, "part")

    def rectangle(x: float, y: float, width: float, height: float) -> dict[str, Any]:
        origin = {"x": mm(x), "y": mm(y)}
        return {"type": "rectangle", "origin": origin, "width": mm(width), "height": mm(height)}  # fmt: skip

    run("create_sketch", {"sketch_id": "base_sketch", "geometry": [rectangle(0, 0, 120, 80)]})  # fmt: skip
    run("add_pad", {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(10)})  # fmt: skip
    cut = {"sketch_id": "cut_sketch", "plane_offset": mm(10), "geometry": [rectangle(10, 10, 20, 10)]}  # fmt: skip
    run("create_sketch", cut)
    run("add_pocket", {"feature_id": "cut_pocket", "sketch_id": "cut_sketch", "length": mm(5)})  # fmt: skip
    assert run.doc is not None
    result = draw(folder, maker._document_path(run.doc), hidden=True)

    data = Path(str(result.preview_file)).read_bytes()
    sheet = SheetFile(data)
    scale = read_native(folder, Path(result.native_file))["views"]["view_front"]["scale"]  # fmt: skip
    left, low, right, high = sheet.box("view_front")
    assert_drawn_size(sheet, "front", (120, 10), scale)
    # FreeCAD also lists the back edges of the plate as hidden. They lie exactly on the outline, so they are left out.
    inner = []
    for line in sheet.lines["view_front_hidden"]:
        on_outline = any(
            all(abs(point[axis] - side) < TOL for point in line)
            for axis, side in ((0, left), (0, right), (1, low), (1, high))
        )
        if not on_outline:
            ends = sorted(((x - left) / scale, (y - low) / scale) for x, y in line)
            inner.append([value for point in ends for value in point])
    # Seen from the front the pocket spans x 10 to 30 and z 5 to 10: its two walls and its floor.
    want = [[10, 5, 10, 10], [10, 5, 30, 5], [30, 5, 30, 10]]
    assert len(inner) == len(want), inner
    for got, expected in zip(
        sorted(inner, key=lambda e: [round(v, 2) for v in e]), want, strict=True
    ):
        assert got == pytest.approx(expected, abs=TOL)
    (group,) = [g for g in ET.fromstring(data).iter(f"{SVG}g") if g.get("id") == "view_front_hidden"]  # fmt: skip
    drawn = list(group.iter(f"{SVG}polyline"))
    assert drawn and all(line.get("stroke-dasharray") for line in drawn)
