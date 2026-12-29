"""Sizes the studio reports, compares and places by, on parts with rounded corners (F38, D-096). Marked ``freecad``.

FreeCAD's plain box is 0.494 mm too large on each side where a rounding runs along rounded corners. Lengths in mm.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR, find_freecad_cmd
from cad_engine.executor import primitives
from common.errors import ErrorCode
from tests.adapters.test_edge_rules_freecad import exactly
from tests.adapters.test_shell_freecad import run_script
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    change,
    mm,
    pad,
    part,  # noqa: F401  (the fixture)
    pocket,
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


# ------------------------------------------------ shapes without a single point
# FreeCAD's exact box raises "Bnd_Box is void" for each of these; its plain box is only marked as not valid.
EMPTY = {
    "null shape": "Part.Shape()",
    "compound of nothing": "Part.makeCompound([])",
    "compound of an empty compound": "Part.makeCompound([Part.makeCompound([])])",
    "nothing left after a cut": "Part.makeBox(1, 1, 1).cut(Part.makeBox(9, 9, 9, App.Vector(-4, -4, -4)))",
    "nothing in common": "Part.makeBox(1, 1, 1).common(Part.makeBox(1, 1, 1, App.Vector(9, 0, 0)))",
    "solid of nothing": "Part.Solid()",
    "compound solid of nothing": "Part.CompSolid()",
    "shell of nothing": "Part.Shell()",
    "wire of nothing": "Part.Wire()",
}
# these have points and so an exact box: expression, size
POINTS = {
    "one vertex": ("Part.Vertex(1, 2, 3)", [0, 0, 0]),
    "only vertices": ("Part.makeCompound([Part.Vertex(0, 0, 0), Part.Vertex(3, 4, 5)])", [3, 4, 5]),
    "only an edge": ("Part.makeLine(App.Vector(0, 0, 0), App.Vector(3, 4, 0))", [3, 4, 0]),
    "only a wire": ("Part.Wire(Part.makeCircle(5))", [10, 10, 0]),
    # the plain box of a ring is 49.79 mm wide
    "a ring": ("Part.makeTorus(20, 3)", [46, 46, 6]),
}  # fmt: skip


@pytest.fixture(scope="module")
def boxes():
    """``_exact_box`` of every shape above, asked once inside FreeCAD: size, or the error it raised."""
    folder = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    script, answer = folder / "boxes.py", folder / "boxes.json"
    shapes = {**EMPTY, **{name: text for name, (text, _) in POINTS.items()}}
    table = "".join(f"    {name!r}: lambda: {text},\n" for name, text in shapes.items())
    script.write_text(
        "import json, sys\nimport FreeCAD as App, Part\n"
        f"sys.path.insert(0, {str(primitives.RUNTIME_SCRIPT.parent)!r})\n"
        "from cad_runtime.validation import _exact_box\nout = {}\n"
        f"shapes = {{\n{table}}}\n"
        "for name, make in shapes.items():\n"
        "    try:\n"
        "        b = _exact_box(make())\n"
        "        out[name] = [b.XLength, b.YLength, b.ZLength] if b.isValid() else 'empty'\n"
        "    except Exception as error:\n"
        "        out[name] = 'raised: %s' % error\n"
        f"json.dump(out, open({str(answer)!r}, 'w'))\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(find_freecad_cmd()), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the answer file is the evidence
    )
    yield json.loads(answer.read_text(encoding="utf-8"))
    shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize("name", EMPTY)
def test_a_shape_without_points_has_an_empty_box(boxes, name) -> None:
    assert boxes[name] == "empty"


@pytest.mark.parametrize("name", POINTS)
def test_a_shape_with_points_has_its_exact_box(boxes, name) -> None:
    assert boxes[name] == [exactly(v) for v in POINTS[name][1]]


OVER_ALL = rect("wide", -10, -10, 100, 100, on=TOP)
HALF = rect("strip", 0, 0, 30, 40, on=TOP)
# what is cut from the block, and the change after which nothing of it is left
NOTHING_LEFT = {
    "hole diameter": ((hole("h", 30, 20),), change("h", "diameter", 200)),
    "pocket depth": ((OVER_ALL, pocket("p", "wide", 5)), change("p", "length", 25)),
    "pocket width": (
        (HALF, pocket("p", "strip", through_all=True)),
        change("strip", "strip_w", 60),
    ),
}


@pytest.mark.parametrize("case", NOTHING_LEFT)
def test_a_change_that_leaves_nothing_is_refused_by_the_geometry_check(
    part,  # noqa: F811
    case,
) -> None:
    steps, last = NOTHING_LEFT[case]
    source, _ = part.build(*BLOCK, *steps)
    before = part.volume(source)
    error = part.refused(last, source, ErrorCode.GEOMETRY_VALIDATION_FAILED)
    checks = error.details["validation"]["checks"]
    assert [c["id"] for c in checks if c["status"] == "fail"] == ["shape_present"]
    assert part.volume(source) == exactly(before)  # untouched


def test_a_part_emptied_outside_the_studio_can_be_changed_back(part) -> None:  # noqa: F811
    """The pocket was made deeper than the block by hand; a smaller depth brings the block back."""
    source, _ = part.build(*BLOCK, OVER_ALL, pocket("p", "wide", 5))
    folder = part.folder / "documents"
    run_script(
        part,
        "hand.py",
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        "doc.getObject('p').Length = 25\ndoc.recompute()\n"
        f"doc.saveAs({str(folder / 'hand.FCStd')!r})\n",
    )
    assert part.look("hand")["body"]["solid_count"] == 0
    done, _ = part.build(change("p", "length", 6), source="hand")
    assert part.volume(done) == exactly(60 * 40 * 14)
