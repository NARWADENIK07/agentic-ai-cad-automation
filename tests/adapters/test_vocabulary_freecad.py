"""F38 session 1 on real FreeCAD: sketch v2, face rules, datum planes, revolve and groove. Marked ``freecad``.

Expected numbers are calculated by hand. Every document is inspected again in a new process.
"""

from __future__ import annotations

import math
import shutil
import uuid
import zipfile
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_ir import loads
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import ErrorCode

pytestmark = pytest.mark.freecad

TOP = {"normal": "+Z", "at": "max"}
BOTTOM = {"normal": "-Z", "at": "max"}
SHAFT = Path(__file__).resolve().parents[1] / "fixtures/cad_ir/shaft_with_keyway.json"


def mm(v):
    return {"value": v, "unit": "mm"}


def deg(v):
    return {"value": v, "unit": "deg"}


def pt(x, y):
    return {"x": mm(x), "y": mm(y)}


def ref(geometry, part="edge", **over):
    return {"geometry": geometry, "part": part, **over}


class Part:
    """A chain of steps; every step writes a new document."""

    def __init__(self, folder: Path) -> None:
        self.ex = PrimitiveExecutor(folder, timeout_seconds=60)
        self.folder, self.count = folder, 0

    def step(self, operation, params, source):
        self.count += 1
        name = f"d{self.count}"
        result = self.ex.execute(
            operation, params, document_name=name, source_document=source
        )
        if not result.ok:
            assert not (self.folder / "documents" / f"{name}.FCStd").exists()
        return name, result

    def build(self, *steps, source=None):
        for operation, params in steps:
            source, result = self.step(operation, params, source)
            assert result.ok, (operation, result.error)
        return source, result.data

    def refused(self, step, source=None, code=ErrorCode.INVALID_OPERATION):
        _, result = self.step(*step, source)
        assert not result.ok and result.error.code == code, result
        return result.error

    def look(self, name):
        result = self.ex.execute("inspect_document", {}, source_document=name)
        assert result.ok, result.error
        assert result.data["validation"]["status"] == "pass"
        return result.data

    def volume(self, name):
        return self.look(name)["body"]["volume_mm3"]


@pytest.fixture
def part():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield Part(path)
    shutil.rmtree(path, ignore_errors=True)


def rect(sid, x, y, w, h, **over):
    return ("create_sketch", {
        "sketch_id": sid,
        "geometry": [{"type": "rectangle", "origin": pt(x, y), "width": mm(w), "height": mm(h)}],
        "constraints": [
            {"type": "fix", "a": ref(0, "sw")},
            {"type": "distance", "name": f"{sid}_w", "value": mm(w), "a": ref(0, "bottom")},
            {"type": "distance", "name": f"{sid}_h", "value": mm(h), "a": ref(0, "left")},
        ],
        **over,
    })  # fmt: skip


def _extrusion(operation, fid, sid, length, over):
    size = {} if length is None else {"length": mm(length)}
    return (operation, {"feature_id": fid, "sketch_id": sid, **size, **over})


def pad(fid, sid, length=None, **over):
    return _extrusion("add_pad", fid, sid, length, over)


def pocket(fid, sid, length=None, **over):
    return _extrusion("add_pocket", fid, sid, length, over)


def datum(fid, offset, **over):
    return ("create_datum_plane", {"feature_id": fid, "offset": mm(offset), **over})


def turn(operation, sid, angle=360, axis="sketch_y", **over):
    return (operation, {"feature_id": "turned", "sketch_id": sid, "axis": axis, "angle": deg(angle), **over})  # fmt: skip


def change(fid, parameter, value):
    return ("modify_parameter", {"feature_id": fid, "parameter": parameter, "value": mm(value)})  # fmt: skip


BLOCK = (rect("base", 0, 0, 60, 40), pad("block", "base", 20))  # 48000 mm3
RING = rect("ring", 10, 0, 5, 20, plane="XZ")
RING_VOLUME = math.pi * (15**2 - 10**2) * 20


def near(value):
    return pytest.approx(value, rel=1e-4)


def ids(data):
    return {c["id"]: c for c in data["validation"]["checks"]}


# --------------------------------------------------------------- sketch v2
SHAPES = {
    "slot": (
        {"type": "slot", "start": pt(10, 10), "end": pt(30, 20), "width": mm(8)},
        5,
        math.hypot(20, 10) * 8 + 16 * math.pi,
    ),
    "rounded_rectangle": (
        {"type": "rounded_rectangle", "origin": pt(2, 3), "width": mm(40), "height": mm(30), "corner_radius": mm(5)},
        5,
        1200 - (4 - math.pi) * 25,
    ),
    # an arc that bulges out, and the same one drawn inwards (clockwise)
    "bulge": (
        {"type": "polyline", "start": pt(0, 0), "segments": [{"type": "line", "end": pt(20, 0)}, {"type": "arc", "via": pt(25, 5), "end": pt(20, 10)}, {"type": "line", "end": pt(0, 10)}, {"type": "line", "end": pt(0, 0)}]},
        9,
        200 + 12.5 * math.pi,
    ),
    "notch": (
        {"type": "polyline", "start": pt(0, 0), "segments": [{"type": "line", "end": pt(20, 0)}, {"type": "arc", "via": pt(15, 5), "end": pt(20, 10)}, {"type": "line", "end": pt(0, 10)}, {"type": "line", "end": pt(0, 0)}]},
        9,
        200 - 12.5 * math.pi,
    ),
}  # fmt: skip


@pytest.mark.parametrize("name", SHAPES)
def test_an_outline_is_closed_and_has_its_area(part, name) -> None:
    geometry, freedom, area = SHAPES[name]
    sketch, data = part.build(
        ("create_sketch", {"sketch_id": "s", "geometry": [geometry]})
    )
    assert data["sketch"]["solver"]["degrees_of_freedom"] == freedom
    solid, data = part.build(pad("p", "s", 2), source=sketch)
    assert data["profile_area_mm2"] == near(area)
    assert part.volume(solid) == near(area * 2)


def test_named_parts_of_a_rounded_rectangle_and_a_slot_drive_the_size(part) -> None:
    step = ("create_sketch", {
        "sketch_id": "s",
        "geometry": [SHAPES["rounded_rectangle"][0], {"type": "slot", "start": pt(12, 18), "end": pt(30, 18), "width": mm(6)}],
        "constraints": [
            {"type": "distance", "name": "left", "value": mm(2), "a": ref(0, "west"), "axis": "x"},
            {"type": "distance", "name": "low", "value": mm(3), "a": ref(0, "south"), "axis": "y"},
            {"type": "distance", "name": "width", "value": mm(40), "a": ref(0, "west"), "b": ref(0, "east"), "axis": "x"},
            {"type": "distance", "name": "height", "value": mm(30), "a": ref(0, "south"), "b": ref(0, "north"), "axis": "y"},
            {"type": "radius", "name": "corner", "value": mm(5), "a": ref(0, "corner")},
            {"type": "fix", "a": ref(1, "start")},
            {"type": "parallel", "a": ref(1, "side"), "b": ref(0, "bottom")},
            {"type": "distance", "name": "slot_length", "value": mm(18), "a": ref(1, "start"), "b": ref(1, "end")},
            {"type": "diameter", "name": "slot_width", "value": mm(6), "a": ref(1, "arc")},
        ],
    })  # fmt: skip
    sketch, data = part.build(step)
    assert data["sketch"]["solver"]["fully_constrained"]
    solid, _ = part.build(pad("p", "s", 2), source=sketch)
    slot = 18 * 6 + 9 * math.pi
    assert part.volume(solid) == near(2 * (1200 - (4 - math.pi) * 25 - slot))
    wider, _ = part.build(change("s", "width", 50), source=solid)
    body = part.look(wider)["body"]
    assert body["bounding_box_mm"]["size"] == pytest.approx([50, 30, 2], abs=0.01)
    assert body["volume_mm3"] == near(2 * (1500 - (4 - math.pi) * 25 - slot))


LINES = [
    {"type": "line", "start": pt(0, 0), "end": pt(20, 1)},
    {"type": "line", "start": pt(3, 3), "end": pt(9, 12)},
    {"type": "circle", "center": pt(30, 9), "radius": mm(5)},
]
LEVEL = {"type": "horizontal", "a": ref(0)}


@pytest.mark.parametrize(
    "constraints, freedom",
    [
        ([], 11),
        ([LEVEL, {"type": "perpendicular", "a": ref(0), "b": ref(1)}], 9),
        ([LEVEL, {"type": "parallel", "a": ref(0), "b": ref(1)}], 9),
        ([LEVEL, {"type": "tangent", "a": ref(0), "b": ref(2)}], 9),
        ([{"type": "point_on_object", "a": ref(1, "start"), "b": ref(2)}], 10),
    ],
)
def test_each_constraint_takes_one_degree_of_freedom(
    part, constraints, freedom
) -> None:
    _, data = part.build(
        ("create_sketch", {"sketch_id": "s", "geometry": LINES, "constraints": constraints})
    )  # fmt: skip
    assert data["sketch"]["solver"]["degrees_of_freedom"] == freedom


def test_an_angle_is_kept_and_reported(part) -> None:
    angle = {"type": "angle", "name": "slope", "value": deg(50), "a": ref(0), "b": ref(1)}  # fmt: skip
    name, _ = part.build(
        ("create_sketch", {"sketch_id": "s", "geometry": LINES, "constraints": [LEVEL, angle]})
    )  # fmt: skip
    sketch = part.ex.execute("inspect_document", {}, source_document=name)
    found = sketch.data["features"][0]["parameters"]
    assert found["angles_deg"] == {"slope": pytest.approx(50)}


def test_constraints_that_contradict_are_refused(part) -> None:
    both = [LEVEL, {"type": "perpendicular", "a": ref(0), "b": ref(1)}, {"type": "parallel", "a": ref(0), "b": ref(1)}]  # fmt: skip
    step = ("create_sketch", {"sketch_id": "s", "geometry": LINES, "constraints": both})
    part.refused(step, code=ErrorCode.VALIDATION_FAILED)


# ------------------------------------------------------- faces by rule
@pytest.mark.parametrize("normal", ["+X", "-X", "+Y", "-Y", "+Z", "-Z"])
def test_on_every_side_a_pad_goes_out_and_a_pocket_goes_in(part, normal) -> None:
    block, _ = part.build(*BLOCK)
    sketch, data = part.build(
        rect("s", 5, 6, 8, 6, on={"normal": normal, "at": "max"}), source=block
    )
    assert data["sketch"]["on"] == {"normal": normal, "at": "max"}
    out, _ = part.build(pad("boss", "s", 3), source=sketch)
    body = part.look(out)["body"]
    size = [60, 40, 20]
    size["XYZ".index(normal[1])] += 3
    assert body["volume_mm3"] == near(48000 + 144)
    assert body["bounding_box_mm"]["size"] == pytest.approx(size, abs=0.01)
    into, _ = part.build(pocket("cut", "s", 3), source=sketch)
    assert part.volume(into) == near(48000 - 144)


def test_sketches_and_holes_on_a_face_follow_it(part) -> None:
    hole = ("add_hole", {"feature_id": "hole", "placement": {"on": {"normal": "+Z", "at": "min"}}, "diameter": mm(4), "positions": [pt(40, 20)], "depth": mm(7)})  # fmt: skip
    name, _ = part.build(*BLOCK, rect("s", 5, 5, 8, 6, on=TOP), pad("boss", "s", 3), hole)  # fmt: skip
    for height in (30, 12):
        done, data = part.build(change("block", "length", height), source=name)
        assert [(m["feature_id"], m["from_mm"], m["to_mm"]) for m in data["moved_planes"]] == [
            ("s", 20, height), ("hole_sketch", 20, height)]  # fmt: skip
        assert ids(data)["follows_face_s"]["measured"] == pytest.approx(height)
        body = part.look(done)["body"]
        assert body["volume_mm3"] == near(2400 * height + 144 - 28 * math.pi)
        assert body["bounding_box_mm"]["max"][2] == pytest.approx(height + 3)
        (found,) = body["holes"]
        assert found["center_mm"] == pytest.approx([40, 20, height - 7], abs=0.01)


def two_towers():
    """Two towers on the block, 10 and 15 mm high, and a small boss on the higher one."""
    return (
        *BLOCK,
        rect("low", 0, 0, 10, 40, plane_offset=mm(20)),
        pad("low_tower", "low", 10),
        rect("high", 50, 0, 10, 40, plane_offset=mm(20)),
        pad("high_tower", "high", 15),
        rect("s", 52, 5, 5, 5, on=TOP),
        pad("boss", "s", 3),
    )


def test_a_rule_that_matches_two_faces_after_a_change_is_refused(part) -> None:
    name, _ = part.build(*two_towers())
    error = part.refused(change("low_tower", "length", 15), name)
    assert error.details == {
        "reason": "face_not_unique",
        "feature_id": "s",
        "matched": 2,
    }
    assert "matches 2 faces of the part, so none is picked" in error.message
    assert part.volume(name) == near(48000 + 4000 + 6000 + 75)  # untouched


def test_a_rule_that_matches_no_face_after_a_change_is_refused(part) -> None:
    fixed = {"normal": "+Z", "at": {"offset": mm(20)}}
    name, _ = part.build(*BLOCK, rect("s", 5, 5, 5, 5, on=fixed), pad("boss", "s", 3))
    error = part.refused(change("block", "length", 25), name)
    assert error.details == {
        "reason": "face_not_found",
        "feature_id": "s",
        "matched": 0,
    }
    assert "matches no face of the part" in error.message


def test_the_rule_must_match_one_face_when_the_feature_is_made_too(part) -> None:
    name, _ = part.build(
        *BLOCK, rect("c", 20, -5, 10, 50, plane_offset=mm(20)), pocket("cut", "c", 5)
    )
    error = part.refused(rect("s", 5, 5, 5, 5, on=TOP), name)
    assert error.details["reason"] == "face_not_unique"
    nowhere = {"normal": "+Z", "at": {"offset": mm(3)}}
    error = part.refused(datum("plane", 1, on=nowhere), name)
    assert error.details["reason"] == "face_not_found"


def test_a_changed_rule_in_a_document_is_refused_and_not_followed(part) -> None:
    name, _ = part.build(*BLOCK, rect("s", 5, 5, 8, 6, on=TOP))
    folder = part.folder / "documents"
    with (
        zipfile.ZipFile(folder / f"{name}.FCStd") as good,
        zipfile.ZipFile(folder / "strange.FCStd", "w") as bad,
    ):
        for item in good.namelist():
            text = good.read(item)
            if item == "Document.xml":
                assert b"&quot;max&quot;" in text
                text = text.replace(b"&quot;max&quot;", b"&quot;Face6&quot;")
            bad.writestr(item, text)
    error = part.refused(change("block", "length", 25), "strange")
    assert error.details["reason"] == "rule_unreadable"


# --------------------------------------------------------- up to a face
def test_a_pad_up_to_a_face_ends_there_also_after_a_change(part) -> None:
    name, data = part.build(
        *BLOCK, rect("s", 50, 5, 20, 10, plane_offset=mm(12)), pad("rib", "s", up_to=TOP)
    )  # fmt: skip
    assert ids(data)["end_on_face"]["measured"] == pytest.approx(20)
    assert part.volume(name) == near(48000 + 10 * 10 * 8)
    feature = part.look(name)["features"][-1]
    assert feature["parameters"]["up_to"] == TOP
    assert "length_mm" not in feature["parameters"]
    higher, data = part.build(change("block", "length", 26), source=name)
    assert ids(data)["end_on_face_rib"]["measured"] == pytest.approx(26)
    assert part.volume(higher) == near(2400 * 26 + 10 * 10 * 14)
    error = part.refused(change("block", "length", 10), name)
    assert error.details["reason"] == "face_behind_sketch"


def test_a_pocket_up_to_the_bottom_cuts_through(part) -> None:
    name, _ = part.build(
        *BLOCK, rect("s", 5, 5, 10, 10, on=TOP), pocket("cut", "s", up_to=BOTTOM)
    )
    assert part.volume(name) == near(46000)
    higher, _ = part.build(change("block", "length", 26), source=name)
    assert part.volume(higher) == near(2300 * 26)


def test_a_face_that_cannot_be_reached_is_refused(part) -> None:
    block, _ = part.build(*BLOCK)
    aside, _ = part.build(rect("s", 5, 5, 10, 10, plane="XZ"), source=block)
    error = part.refused(pocket("cut", "s", up_to=BOTTOM), aside)
    assert error.details["reason"] == "face_not_parallel"
    above, _ = part.build(rect("s", 5, 5, 10, 10, on=TOP), source=block)
    error = part.refused(pad("p", "s", up_to=TOP), above)
    assert error.details["reason"] == "face_on_sketch"
    alone, _ = part.build(rect("s", 5, 5, 10, 10))
    error = part.refused(pad("p", "s", up_to=TOP), alone)
    assert error.details["reason"] == "face_not_found"


# ---------------------------------------------------------- datum planes
@pytest.mark.parametrize(
    "axis, normal",
    [
        ("x", (0, -math.sin(math.radians(-10)), math.cos(math.radians(10)))),
        ("y", (math.sin(math.radians(-10)), 0, math.cos(math.radians(10)))),
    ],
)
def test_a_tilted_datum_plane(part, axis, normal) -> None:
    tilt = {"axis": axis, "angle": deg(-10)}
    name, data = part.build(*BLOCK, datum("plane", 20, plane="XY", tilt=tilt))
    assert data["plane"]["normal"] == pytest.approx(normal, abs=1e-6)
    assert data["plane"]["origin_mm"] == pytest.approx([0, 0, 20], abs=1e-6)
    feature = part.look(name)["features"][-1]
    assert (feature["type"], feature["parameters"]["offset_mm"]) == ("datum_plane", 20)
    assert "tilt" in feature["parameters"]


def test_a_pocket_from_a_tilted_plane(part) -> None:
    tilt = {"axis": "x", "angle": deg(-10)}
    name, _ = part.build(*BLOCK, datum("plane", 20, plane="XY", tilt=tilt),
                         rect("s", 10, 5, 10, 10, plane="plane"), pocket("cut", "s", 3))  # fmt: skip
    assert part.look(name)["features"][3]["upstream"] == ["plane"]
    assert part.volume(name) == near(48000 - 300)  # wholly inside the block


def test_a_datum_plane_on_a_face_follows_and_its_offset_changes(part) -> None:
    name, _ = part.build(*BLOCK, datum("plane", -5, on=TOP),
                         rect("s", 10, -5, 10, 10, plane="plane"), pad("lug", "s", 3))  # fmt: skip
    # the lug stands out of the block by 5 mm along -Y, from z 15 to 18
    assert part.volume(name) == near(48000 + 10 * 5 * 3)
    higher, data = part.build(change("block", "length", 26), source=name)
    assert data["moved_planes"] == [{"feature_id": "plane", "normal": "+Z", "from_mm": 15, "to_mm": 21}]  # fmt: skip
    assert not [w for w in part_warnings(part, change("block", "length", 26), name)]
    assert part.volume(higher) == near(2400 * 26 + 150)
    deeper, data = part.build(change("plane", "offset", -2), source=name)
    assert (data["old_value_mm"], data["new_value_mm"]) == (-5, -2)
    assert part.volume(deeper) == near(48000 + 10 * 5 * 2 + 10 * 10 * 1)


def part_warnings(part, step, source):
    _, result = part.step(*step, source)
    assert result.ok, result.error
    return [w.code for w in result.warnings]


# ------------------------------------------------------- revolve, groove
def test_a_ring_and_its_quarters(part) -> None:
    sketch, _ = part.build(RING)
    whole, data = part.build(turn("add_revolve", "ring"), source=sketch)
    assert ids(data)["turned_volume"]["expected"] == near(RING_VOLUME)
    assert part.volume(whole) == near(RING_VOLUME)
    for reverse, low_y in ((False, 0), (True, -15)):
        quarter, _ = part.build(
            turn("add_revolve", "ring", 90, reversed=reverse), source=sketch
        )
        body = part.look(quarter)["body"]
        assert body["volume_mm3"] == near(RING_VOLUME / 4)
        assert body["bounding_box_mm"]["min"][1] == pytest.approx(low_y, abs=0.01)


def test_the_axis_can_be_the_only_construction_line(part) -> None:
    def sketch(*lines):
        geometry = [{"type": "rectangle", "origin": pt(0, 10), "width": mm(20), "height": mm(5)}]  # fmt: skip
        geometry += [{"type": "line", "start": pt(0, y), "end": pt(8, y), "construction": True} for y in lines]  # fmt: skip
        return ("create_sketch", {"sketch_id": "s", "geometry": geometry})

    step = turn("add_revolve", "s", axis="construction_line")
    name, _ = part.build(sketch(2), step)
    assert part.volume(name) == near(100 * 2 * math.pi * 10.5)
    for lines in ((), (2, 3)):
        source, _ = part.build(sketch(*lines))
        error = part.refused(step, source)
        assert error.details["reason"] == "axis_not_unique"
        assert error.details["matched"] == len(lines)


def test_a_profile_across_its_axis_is_refused(part) -> None:
    source, _ = part.build(rect("s", -3, 0, 8, 5))
    error = part.refused(turn("add_revolve", "s"), source)
    assert error.details["reason"] == "profile_crosses_axis"


def test_a_groove_cuts_its_ring_and_follows_a_change(part) -> None:
    groove = turn("add_groove", "cut")
    alone, _ = part.build(rect("cut", 13, 8, 2, 4, plane="XZ"))
    part.refused(groove, alone)  # nothing to cut
    revolve = ("add_revolve", {**turn("add_revolve", "ring")[1], "feature_id": "body"})
    name, _ = part.build(RING, revolve, rect("cut", 13, 8, 2, 4, plane="XZ"), groove)
    removed = math.pi * (15**2 - 13**2) * 4
    assert part.volume(name) == near(RING_VOLUME - removed)
    types = [(f["id"], f["type"], f["upstream"]) for f in part.look(name)["features"]]
    assert types[1] == ("body", "revolve", ["ring"])
    assert types[3] == ("turned", "groove", ["cut", "body"])
    taller, data = part.build(change("body", "ring_h", 30), source=name)
    assert data["edited_feature"] == "ring" and "turned" in data["affected_features"]
    assert part.volume(taller) == near(RING_VOLUME * 1.5 - removed)


def test_a_groove_that_misses_the_part_is_refused(part) -> None:
    source, _ = part.build(*BLOCK, rect("cut", 200, 0, 5, 5))
    step = turn("add_groove", "cut", axis="sketch_x")
    part.refused(step, source, ErrorCode.GEOMETRY_VALIDATION_FAILED)


def test_a_revolve_adds_only_what_was_not_there(part) -> None:
    """Half a cylinder of radius 5 below the edge y = 0 of the block, 10 mm of it beyond the end."""
    profile = rect("s", 50, 0, 20, 5, plane="XZ")
    name, _ = part.build(*BLOCK, profile, turn("add_revolve", "s", axis="sketch_x"))
    whole = math.pi * 25 * 20
    inside = (
        math.pi * 25 * 10 / 4
    )  # the quarter of the first 10 mm that lies in the block
    assert part.volume(name) == near(48000 + whole - inside)


# -------------------------------------------------- the shaft with a keyway
def keyway_volume(radius, width, centers, floor, steps=4000):
    """Slot profile times the height of the round surface above the floor, summed over the width."""
    half, h = width / 2, width / steps
    xs = (-half + (i + 0.5) * h for i in range(steps))
    return sum((math.sqrt(radius**2 - x * x) - floor) * (centers + 2 * math.sqrt(half**2 - x * x)) * h for x in xs)  # fmt: skip


def shaft_volume(small=30, radius=15, width=6, depth=4):
    body = math.pi * (10**2 * small + radius**2 * 40)
    return body - keyway_volume(radius, width, 20, radius - depth)


@pytest.fixture
def shaft(part):
    ir = loads(SHAFT.read_text(encoding="utf-8"))
    steps = [(o.operation, o.params) for o in translate_to_operations(ir).operations]
    name, _ = part.build(*steps)
    return part, name


def test_the_shaft_from_cad_ir_measures_as_designed(shaft) -> None:
    part, name = shaft
    data = part.look(name)
    # one millionth, 0.04 mm^3 (D-096); a keyway 0.01 mm too deep changes the volume by 1.5 mm^3
    assert data["body"]["volume_mm3"] == pytest.approx(shaft_volume(), rel=1e-6)
    assert data["body"]["bounding_box_mm"]["size"] == pytest.approx([30, 30, 70], abs=0.01)  # fmt: skip
    sketches = [f["parameters"]["solver"] for f in data["features"] if f["type"] == "sketch"]  # fmt: skip
    assert [s["fully_constrained"] for s in sketches] == [True, True]


@pytest.mark.parametrize(
    "steps, wanted",
    [
        ([("shaft_body", "small_length", 35)], {"small": 35}),
        ([("keyway", "length", 5)], {"depth": 5}),
        ([("key_sketch", "key_width", 8)], {"width": 8}),
        ([("shaft_body", "large_radius", 18), ("key_plane", "offset", 18)], {"radius": 18}),
    ],
)  # fmt: skip
def test_the_shaft_is_built_again_after_a_change(shaft, steps, wanted) -> None:
    part, name = shaft
    done, _ = part.build(*(change(*s) for s in steps), source=name)
    assert part.volume(done) == near(shaft_volume(**wanted))


def test_a_sketch_on_a_fixed_datum_plane_that_stays_behind_is_named(shaft) -> None:
    """The radius grows, the plane of the keyway does not: the slot would end up inside the shaft."""
    part, name = shaft
    codes = part_warnings(part, change("shaft_body", "large_radius", 18), name)
    assert codes == ["SKETCH_PLANE_NOT_FOLLOWING"]
