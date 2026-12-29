"""The exact box in drawings, conversion, preview and assemblies (F38-PLAIN-BOX, D-097). Marked ``freecad``.

FreeCAD's plain box is too large where a rounding runs around a curve: 0.494 mm on each side of the block, 2.472 mm
on each side of the disc. Lengths in mm. The parts are made once and only read.
"""

from __future__ import annotations

import hashlib
import shutil
import uuid
from pathlib import Path
from typing import Any

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig, DocumentRef, OperationRequest
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.batch import BatchCall
from common.errors import CADError
from engineering.drawing_engine.spec import DrawingSpec
from scripts import flagship_drawing
from tests.adapters.test_drawing_freecad import pos
from tests.adapters.test_edge_rules_freecad import exactly
from tests.adapters.test_exact_box_freecad import (
    IN,
    OUTLINE,
    ROUNDED,
    TOP,
    hole,
    one_round_corner,
    rounding,
)
from tests.adapters.test_vocabulary_freecad import BLOCK, Part, change, mm, pad, pt

pytestmark = pytest.mark.freecad

# a disc of 60 x 10 around the origin; the rounded one has a rim of 2 mm at the top
DISC = (
    ("create_sketch", {"sketch_id": "base", "geometry": [{"type": "circle", "center": pt(0, 0), "radius": mm(30)}]}),
    pad("disc", "base", 10),
)  # fmt: skip
CORNER = [(6, 0), (60, 0), (60, 40), (0, 40), (0, 6), ((IN, IN), (6, 0))]
STEPS = {
    "sharp_block": (*BLOCK, hole("h", 15, 10)),
    "block": (*ROUNDED, hole("h", 15, 10)),
    "one_corner": (
        one_round_corner("base", CORNER, "XY"),
        pad("block", "base", 20),
        rounding("foot", OUTLINE, 1.5),
        hole("h", 15, 10),
    ),
    "sharp_disc": (*DISC, hole("h", 12, 0)),
    "disc": (*DISC, rounding("rim", {"kind": "loop", "on": TOP, "loop": "outer"}, 2), hole("h", 12, 0)),
}  # fmt: skip
LOW = {"block": [0, 0, 0], "disc": [-30, -30, 0]}
SIZE = {"block": [60, 40, 20], "disc": [60, 60, 10]}
ROUND = ("block", "disc")


class Bench:
    def __init__(self, folder: Path) -> None:
        self.part, self.names = Part(folder), {}
        for name, steps in STEPS.items():
            self.names[name], _ = self.part.build(*steps)
        self.adapter = FreeCADAdapter()
        found = self.adapter.connect(
            AdapterConfig(workspace_root=str(folder), timeout_seconds=60)
        )
        assert found.ok, found.error

    def file(self, name: str) -> Path:
        return self.part.folder / "documents" / f"{self.names[name]}.FCStd"

    def run(self, operation, params, source=None, target=None) -> dict[str, Any]:
        done = self.adapter.execute_operation(
            OperationRequest(
                operation=operation,
                params=params,
                target_name=target,
                source=DocumentRef(name=source) if source else None,
            )
        )
        assert done.ok, (operation, done.error)
        return done.data

    def pair(self, name: str, x: float) -> str:
        """An assembly of the part twice, the second one moved by ``x`` along X."""
        doc = f"asm_{uuid.uuid4().hex[:8]}"
        self.run("create_assembly", {}, None, f"{doc}_0")
        for k, component in enumerate(("a", "b")):
            params = {"component_id": component, "source_document": self.names[name], "grounded": k == 0}  # fmt: skip
            self.run("insert_component", params, f"{doc}_{k}", f"{doc}_{k + 1}")
        zero = {axis: {"value": 0, "unit": "deg"} for axis in "xyz"}
        place = {"component_id": "b", "position": {"x": mm(x), "y": mm(0), "z": mm(0)}, "rotation": zero}  # fmt: skip
        self.run("place_component", place, f"{doc}_2", doc)
        return doc


@pytest.fixture(scope="module")
def bench():
    folder = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    yield Bench(folder)
    shutil.rmtree(folder, ignore_errors=True)


def near(values) -> list:
    return [exactly(v) for v in values]


# ---- conversion and preview (places 3 and 4)
@pytest.mark.parametrize("fmt", ["STEP", "IGES"])
@pytest.mark.parametrize("name", ROUND)
def test_export_and_import_report_the_real_size(bench, name, fmt) -> None:
    done = bench.part.ex.export_geometry(bench.names[name], f"{name}_{fmt}", fmt)
    trip = (done.data if done.ok else done.error.details)["round_trip"]
    sizes = {side: trip[side]["bbox_mm"]["size"] for side in ("before", "after")}
    assert done.ok and sizes["before"] == near(SIZE[name]), (done.error and done.error.code.value, sizes)  # fmt: skip
    assert sizes["after"] == near(SIZE[name])
    back = bench.part.ex.import_geometry(done.data["file"], f"back_{name}_{fmt}", fmt)
    assert back.ok, back.error
    box = back.data["geometry"]["bbox_mm"]
    assert (box["min"], box["size"]) == (near(LOW[name]), near(SIZE[name]))


@pytest.mark.parametrize("name", ["sharp_disc", "disc"])
def test_a_round_part_is_still_exported_as_stl(bench, name) -> None:
    """Its mesh is 59.981 mm deep, more than the limit of 0.01 mm away from the exact 60 (D-097, point 2)."""
    done = bench.part.ex.export_geometry(bench.names[name], f"{name}_STL", "STL")
    trip = (done.data if done.ok else done.error.details)["round_trip"]
    sizes = {side: trip[side]["bbox_mm"]["size"] for side in ("before", "after")}
    assert done.ok, (done.error.code.value, sizes)
    assert sizes["after"][1] == pytest.approx(59.981, abs=0.001)


@pytest.mark.parametrize("name", ROUND)
def test_the_preview_comes_with_the_real_size(bench, name) -> None:
    done = bench.part.ex.export_preview(bench.names[name], f"preview_{name}")
    assert done.ok, done.error
    box, mesh = done.data["bounding_box_mm"], done.data["bounds_mm"]
    high = [a + b for a, b in zip(LOW[name], SIZE[name], strict=True)]
    assert (box["min"], box["max"]) == (near(LOW[name]), near(high))
    for side in ("min", "max"):  # the mesh of a round part is a little smaller
        assert box[side] == pytest.approx(mesh[side], abs=0.05)


# ---- assemblies (places 5 and 6)
@pytest.mark.parametrize("name", ROUND)
def test_an_assembly_shows_the_real_size_and_place(bench, name) -> None:
    found = bench.run("inspect_assembly", {}, bench.pair(name, 60.2))["components"]
    x, y, z = LOW[name]
    boxes = {c["id"]: (c["bounding_box_mm"]["min"], c["bounding_box_mm"]["size"]) for c in found}  # fmt: skip
    assert boxes == {
        "a": (near([x, y, z]), near(SIZE[name])),
        "b": (near([x + 60.2, y, z]), near(SIZE[name])),
    }


@pytest.mark.parametrize("name", ROUND)
def test_parts_that_are_apart_are_skipped(bench, name) -> None:
    found = bench.run("check_interference", {}, bench.pair(name, 60.2))
    assert (found["checked_pairs"], len(found["skipped_pairs"])) == (0, 1)


def test_the_overlap_of_two_rounded_blocks_is_the_real_one(bench) -> None:
    found = bench.run("check_interference", {}, bench.pair("block", 59.95))
    assert found["pairs"][0]["common_volume_mm3"] == pytest.approx(26.836, abs=0.001)
    assert found["pairs"][0]["bbox_overlap_mm"] == [
        pytest.approx(v, abs=0.001) for v in (0.05, 40, 20)
    ]


@pytest.mark.parametrize("name", ["sharp_block", "block", "sharp_disc", "disc"])
@pytest.mark.parametrize("inside", [0, 0.01])
def test_parts_that_touch_or_overlap_a_little_are_calculated(
    bench, name, inside
) -> None:
    """Never skipped by their boxes. Blocks 0.01 mm inside each other share more than the reporting limit."""
    found = bench.run("check_interference", {}, bench.pair(name, 60 - inside))
    assert (found["checked_pairs"], found["skipped_pairs"]) == (1, [])
    assert found["interference_found"] is (inside > 0 and "block" in name)


# ---- drawings (places 1 and 2)
def spec(source: Path, views: list[dict[str, Any]]) -> DrawingSpec:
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
            "views": views,
            "title_block": flagship_drawing.FIELDS,
        }
    )


def plain(*directions: str) -> list[dict[str, Any]]:
    return [
        {"id": d, "kind": "orthographic", "direction": d, "show_hidden": d != "top"}
        for d in directions
    ]


SECTION = {"id": "sec_a", "kind": "section", "base_view": "top", "show_hidden": False, "cut": {"axis": "y", "feature": "hole_0"}, "label": "A"}  # fmt: skip
DETAIL = {"id": "det_b", "kind": "detail", "base_view": "top", "show_hidden": False, "anchor": "hole_0", "radius_mm": 6.0, "scale": 5.0, "label": "B"}  # fmt: skip


def draw(source: Path, views: list[dict[str, Any]]) -> dict[str, float]:
    """Draw in all three formats, every check passed; the dimensions by name. A refusal names its failed checks."""
    with flagship_drawing._workspace() as folder:
        try:
            made = flagship_drawing.drawing(Path(folder), spec(source, views), source)
        except CADError as exc:
            checks = exc.details.get("validation", {}).get("checks", [])
            failed = [(c["id"], c["expected"], c["measured"]) for c in checks if c["status"] == "fail"]  # fmt: skip
            pytest.fail(f"refused, {exc.code.value}: {failed or exc.details}")
        assert {f: m["validation"]["status"] for f, m in made.items()} == dict.fromkeys(("SVG", "PDF", "DXF"), "pass")  # fmt: skip
        read = flagship_drawing.read_back(Path(folder) / "exports")
        assert {f"view_{v['id']}" for v in views} <= set(read["SVG"]["groups"])
        return {d["id"]: d["value_mm"] for d in made["SVG"]["report"]["dimensions"]}


@pytest.mark.parametrize("name", ["block", "one_corner"])
def test_a_rounded_block_is_drawn_with_section_and_detail(bench, name) -> None:
    """``one_corner`` is round at one corner only, so a wrong box would also move the middle of the view."""
    found = draw(bench.file(name), [*plain("front", "top", "left"), SECTION, DETAIL])
    assert [found[f"overall_{a}"] for a in "xyz"] == near([60, 40, 20])
    assert [found["hole_0_x"], found["hole_0_y"]] == near([15, 10])


def test_the_front_of_a_rounded_disc_is_drawn(bench) -> None:
    found = draw(bench.file("disc"), plain("front"))
    assert [found["overall_x"], found["overall_z"]] == near([60, 10])


@pytest.mark.parametrize("name", ["sharp_disc", "disc"])
def test_a_disc_seen_from_above_is_still_refused(bench, name) -> None:
    """Open issue F24-ROUND-OUTLINE, a cause of its own: nobody should take it for mended by the exact box."""
    with pytest.raises(pytest.fail.Exception, match="refused, GEOMETRY_VALIDATION"):
        draw(bench.file(name), plain("top"))


@pytest.mark.parametrize("name", ["sharp_block", "block"])
def test_a_changed_part_is_not_drawn_with_its_old_box(bench, name) -> None:
    """Drawn, made wider and drawn again in one FreeCAD process."""
    tag, first = f"again_{name}", bench.names[name]
    wider = f"{tag}_80"

    def sheet(source: str, width: float) -> list[BatchCall]:
        doc = f"{tag}_sheet_{width:g}"
        page = {"source_document": source, "scale": 1.0, "sheet": "A3", "standard": "ISO", "projection": "first_angle"}  # fmt: skip
        view = {"view_id": "top", "direction": "top", "position": pos(150, 150), "show_hidden": False}  # fmt: skip
        size = {"dimension_id": "wide", "view_id": "top", "kind": "length", "axis": "x", "expected_mm": width}  # fmt: skip
        return [
            BatchCall("create_drawing", page, None, f"{doc}_0"),
            BatchCall("add_view", view, None, f"{doc}_1", f"{doc}_0"),
            BatchCall("add_dimension", size, None, f"{doc}_2", f"{doc}_1"),
        ]

    operation, params = change("base", "base_w", 80)
    calls = [*sheet(first, 60), BatchCall(operation, params, None, wider, first), *sheet(wider, 80)]  # fmt: skip
    done = bench.part.ex.execute_batch(calls)
    failed = [(c.operation, r.error.details) for c, r in zip(calls, done, strict=False) if not r.ok]  # fmt: skip
    assert not failed and len(done) == len(calls)
    assert [done[k].data["dimension"]["value_mm"] for k in (2, 6)] == near([60, 80])
