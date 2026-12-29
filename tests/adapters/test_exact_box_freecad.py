"""Sizes the studio reports, compares and places by, on parts with rounded corners (F38, D-096). Marked ``freecad``.

FreeCAD's plain box is 0.494 mm too large on each side where a rounding runs along rounded corners. Lengths in mm.
"""

from __future__ import annotations

import math

import pytest

from tests.adapters.test_edge_rules_freecad import exactly
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    change,
    mm,
    pad,
    part,  # noqa: F401  (the fixture)
    pt,
    rect,
    turn,
)

pytestmark = pytest.mark.freecad

TOP, BOTTOM = {"normal": "+Z", "at": "max"}, {"normal": "-Z", "at": "max"}
UPRIGHT = {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4}
OUTLINE = {"kind": "loop", "on": BOTTOM, "loop": "outer"}


def rounding(fid, selector, radius):
    return ("create_fillet", {"feature_id": fid, "selector": selector, "radius": mm(radius)})  # fmt: skip


# a block of 60 x 40 x 20 with upright edges of 6 mm; the bottom edge follows them with 1.5 mm
ROUNDED = (*BLOCK, rounding("corners", UPRIGHT, 6), rounding("foot", OUTLINE, 1.5))


def size(data):
    box = data["geometry"]["bounding_box_mm"]
    return [box["x"], box["y"], box["z"]]


def hole(fid, x, y, **over):
    spec = {"feature_id": fid, "placement": {"on": TOP}, "diameter": mm(5), "positions": [pt(x, y)], "through_all": True}  # fmt: skip
    return ("add_hole", {**spec, **over})


NEXT = {
    "rounding": (rounding("top", {"kind": "loop", "on": TOP, "loop": "outer"}, 1), 20),
    "chamfer": (
        ("create_chamfer", {"feature_id": "top", "selector": {"kind": "loop", "on": TOP, "loop": "outer"}, "size": mm(1)}),
        20,
    ),
    "hole": (hole("h", 30, 20), 20),
    "boss": (("add_boss", {"feature_id": "b", "on": TOP, "diameter": mm(8), "height": mm(5), "positions": [pt(30, 20)]}), 25),
    "change": (change("foot", "radius", 2), 20),
}  # fmt: skip


@pytest.mark.parametrize("name", NEXT)
def test_an_operation_reports_the_real_size_of_a_rounded_part(part, name) -> None:  # noqa: F811
    step, height = NEXT[name]
    _, data = part.build(*ROUNDED, step)
    assert size(data) == [exactly(60), exactly(40), exactly(height)]


def test_a_rounding_reports_the_real_size(part) -> None:  # noqa: F811
    _, data = part.build(*ROUNDED)
    assert size(data) == [exactly(60), exactly(40), exactly(20)]


def test_a_pad_reports_the_real_size_of_a_rounded_part(part) -> None:  # noqa: F811
    _, data = part.build(*ROUNDED, rect("s", 20, 10, 10, 10, on=TOP), pad("p", "s", 5))
    assert size(data) == [exactly(60), exactly(40), exactly(25)]


def test_a_groove_reports_the_real_size_of_a_rounded_part(part) -> None:  # noqa: F811
    """A ring cut from the top: its profile stands 2 to 5 mm from the Z axis, on a block around the axis."""
    block = (rect("base", -30, -20, 60, 40), pad("block", "base", 20))
    profile = rect("s", 2, 15, 3, 5, plane="XZ")
    _, data = part.build(*block, *ROUNDED[2:], profile, turn("add_groove", "s"))
    assert size(data) == [exactly(60), exactly(40), exactly(20)]


def test_a_pattern_reports_the_real_size_of_a_rounded_part(part) -> None:  # noqa: F811
    way = {"axis": "X", "spacing": mm(10), "count": 3}
    row = ("add_linear_pattern", {"feature_id": "row", "features": ["h"], "directions": [way]})  # fmt: skip
    _, data = part.build(*ROUNDED, hole("h", 20, 20), row)
    assert size(data) == [exactly(60), exactly(40), exactly(20)]


def test_the_inspection_reports_the_real_size_and_place(part) -> None:  # noqa: F811
    name, _ = part.build(*ROUNDED)
    box = part.look(name)["body"]["bounding_box_mm"]
    assert box["min"] == [exactly(0)] * 3
    assert box["max"] == box["size"] == [exactly(60), exactly(40), exactly(20)]
    shape = part.ex.execute("inspect_shape", {}, source_document=name)
    assert shape.ok, shape.error
    assert shape.data["body"]["bounding_box_mm"]["size"] == [exactly(60), exactly(40), exactly(20)]  # fmt: skip


def test_an_imported_rounded_part_is_inspected_with_its_real_size(part) -> None:  # noqa: F811
    name, _ = part.build(*ROUNDED)
    file = part.ex.export_geometry(name, "rounded", "STEP").data["file"]
    done = part.ex.import_geometry(file, "back", "STEP")
    assert done.ok, done.error
    body = part.ex.execute("inspect_document", {}, source_document="back").data["body"]
    assert body["bounding_box_mm"]["size"] == [exactly(60), exactly(40), exactly(20)]


def one_round_corner(sid, corner, plane, **over):
    """60 wide, 20 or 40 high, with one round corner of 6 mm: at (0, 0) or, for a sketch that stands up, at (0, 20)."""
    line = [{"type": "line", "end": pt(*p)} for p in corner[1:-1]]
    arc = {"type": "arc", "via": pt(*corner[-1][0]), "end": pt(*corner[-1][1])}
    outline = {"type": "polyline", "start": pt(*corner[0]), "segments": [*line, arc]}
    return ("create_sketch", {"sketch_id": sid, "plane": plane, "geometry": [outline], **over})  # fmt: skip


IN = 6 - 6 / math.sqrt(2)  # the middle of the round corner, from both sides


def test_a_corner_is_found_on_a_part_that_is_rounded_beside_it(part) -> None:  # noqa: F811
    """Only the edge at (0, 0) and the outline below are round, so the plain box starts at x = -0.494."""
    flat = [(6, 0), (60, 0), (60, 40), (0, 40), (0, 6), ((IN, IN), (6, 0))]
    corner = {"kind": "bbox_corner", "x": "min", "y": "max", "z": "max", "expected_count": 3}  # fmt: skip
    chamfer = ("create_chamfer", {"feature_id": "tip", "selector": corner, "size": mm(1)})  # fmt: skip
    _, data = part.build(
        one_round_corner("base", flat, "XY"),
        pad("block", "base", 20),
        rounding("foot", OUTLINE, 1.5),
        chamfer,
    )
    assert data["matched_edge_count"] == 3


def test_a_blind_hole_starts_at_the_top_face_and_not_above_it(part) -> None:  # noqa: F811
    """A block that lies on its side: the round corner at the top and the round front edge put the plain box at z = 20.494."""
    standing = [(0, 0), (60, 0), (60, 20), (6, 20), ((IN, 20 - IN), (0, 14))]
    front = {"kind": "loop", "on": {"normal": "-Y", "at": "max"}, "loop": "outer"}
    base = one_round_corner("base", standing, "XZ")
    base[1]["geometry"][0]["segments"].append({"type": "line", "end": pt(0, 0)})
    blind = hole("h", 30, 20, placement={"face": "top"}, through_all=False, depth=mm(5))
    name, _ = part.build(base, pad("block", "base", 40), rounding("front", front, 1.5))
    before = part.volume(name)
    low = part.look(name)["body"]["bounding_box_mm"]["min"][1]  # which way the pad went
    blind[1]["positions"] = [pt(30, low + 20)]
    done, _ = part.build(blind, source=name)
    assert before - part.volume(done) == exactly(math.pi * 2.5**2 * 5)
