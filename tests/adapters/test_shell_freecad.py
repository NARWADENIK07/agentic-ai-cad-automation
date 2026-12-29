"""Shells: the wall and the cavity are measured on the finished solid (F38 session 3, D-095). Marked ``freecad``.

Each volume is worked out by hand in the comment above it. Lengths in mm, volumes in mm^3.

The block is 60 x 40 x 20 = 48000. With a wall t inward and the top open, the cavity is (60 - 2t)(40 - 2t)(20 - t):
t = 2: 56 * 36 * 18 = 36288, so 11712 stay. t = 3: 54 * 34 * 17 = 31212, so 16788 stay.
Outward the block is the cavity, and the part becomes 64 x 44 x 22 - 48000 = 13952.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import pytest

from common.errors import ErrorCode
from tests.adapters.test_edge_rules_freecad import drill, exactly
from tests.adapters.test_patterns_freecad import linear, way
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    change,
    deg,
    mm,
    pad,
    part,  # noqa: F401  (the fixture)
    pocket,
    pt,
    rect,
    turn,
)

pytestmark = pytest.mark.freecad

TOP = {"normal": "+Z", "at": "max"}
BOTTOM = {"normal": "-Z", "at": "max"}
WAY_OUT = "Nothing was saved. Go back to the revision before the shell, change the size there, and add the shell again."  # fmt: skip
BAD = ErrorCode.GEOMETRY_VALIDATION_FAILED


def shell(thickness=2, direction="inward", *faces):
    return ("add_shell", {
        "feature_id": "case", "open_faces": list(faces or (TOP,)), "thickness": mm(thickness), "direction": direction,
    })  # fmt: skip


def outline(sid, *corners, **over):
    """A closed outline of straight lines through fixed corners."""
    lines = [{"type": "line", "start": pt(*a), "end": pt(*b)}
             for a, b in zip(corners, corners[1:] + corners[:1])]  # fmt: skip
    return ("create_sketch", {"sketch_id": sid, "geometry": lines, **over})


def rounded(radius):
    return ("create_fillet", {"feature_id": "round", "radius": mm(radius),
                              "selector": {"kind": "parallel_to_axis", "axis": "Z"}})  # fmt: skip


def measured(data, suffix=""):
    """``{check id: measured}`` of the checks of a shell."""
    checks = {c["id"]: c for c in data["validation"]["checks"]}
    assert {c["status"] for c in checks.values()} == {"pass"}
    names = ("shell_outer_size", "wall_min", "wall_max", "cavity_volume", "shell_like_request")  # fmt: skip
    return {name: checks[name + suffix]["measured"] for name in names}


def refused(part, step, source, reason, code=BAD):  # noqa: F811
    error = part.refused(step, source, code)
    assert error.details["reason"] == reason, error
    assert len(error.message) < 300 and "Nothing was saved." in error.message
    return error


# ------------------------------------------------------------ direction
def test_inward_keeps_the_outer_size(part) -> None:  # noqa: F811
    name, data = part.build(*BLOCK, shell())
    assert data["geometry"]["bounding_box_mm"] == {"x": exactly(60), "y": exactly(40), "z": exactly(20)}  # fmt: skip
    assert data["geometry"]["volume_mm3"] == exactly(11712)
    assert measured(data) == {
        "shell_outer_size": exactly(0),
        "wall_min": exactly(2),
        "wall_max": exactly(2),
        "cavity_volume": exactly(36288),
        "shell_like_request": exactly(0),
    }
    (feature,) = [f for f in part.look(name)["features"] if f["type"] == "shell"]
    assert feature["upstream"] == ["block"]
    assert feature["parameters"] == {"thickness_mm": exactly(2), "direction": "inward", "open_faces": [TOP]}  # fmt: skip


def test_outward_keeps_the_part_as_the_cavity(part) -> None:  # noqa: F811
    name, data = part.build(*BLOCK, shell(2, "outward"))
    assert data["geometry"]["bounding_box_mm"] == {"x": exactly(64), "y": exactly(44), "z": exactly(22)}  # fmt: skip
    assert data["geometry"]["volume_mm3"] == exactly(13952)
    values = measured(data)
    assert values["cavity_volume"] == exactly(48000)
    assert values["wall_min"] == values["wall_max"] == exactly(2)
    assert part.look(name)["features"][-1]["parameters"]["direction"] == "outward"


# ------------------------------------------------- volumes by hand
PI = math.pi
CORNER = (4 - PI) * 25  # what four corners of radius 5 lack from a square corner
L = ((0, 0), (60, 0), (60, 15), (20, 15), (20, 40), (0, 40))
SLOT = ((0, 0), (60, 0), (60, 40), (33, 40), (33, 10), (29, 10), (29, 40), (0, 40))
CASES = {
    # a tube 60 x 40 less 56 x 36, 20 high: 384 * 20
    "two openings, both ends": ((*BLOCK, shell(2, "inward", TOP, BOTTOM)), 7680),
    # the cavity reaches the open side: 58 * 36 * 18 = 37584
    "two openings side by side": (
        (*BLOCK, shell(2, "inward", TOP, {"normal": "+X", "at": "max"})), 48000 - 37584),
    # a hole of radius 4 gets a wall of radius 6; the bottom is open
    "a hole keeps a wall round it": (
        (*BLOCK, drill("h", 8, (30, 20)), shell(2, "inward", BOTTOM)),
        48000 - 16 * PI * 20 - (56 * 36 - 36 * PI) * 18),
    # corners of radius 5 have radius 3 inside
    "after a rounding, inward": (
        (*BLOCK, rounded(5), shell()), (2400 - CORNER) * 20 - (56 * 36 - (4 - PI) * 9) * 18),
    # and radius 7 outside
    "after a rounding, outward": (
        (*BLOCK, rounded(5), shell(2, "outward")),
        (64 * 44 - (4 - PI) * 49) * 22 - (2400 - CORNER) * 20),
    # 60 x 15 and 20 x 25 = 1400; inside 56 x 11 and 16 x 25 = 1016. The inner corner stays sharp.
    "an inside corner": ((outline("l", *L), pad("ell", "l", 20), shell()), 1400 * 20 - 1016 * 18),
    # a disc of radius 20, 30 high: 400 less 324 inside, 28 deep
    "a cylinder": (
        (rect("r", 0, 0, 20, 30, plane="XZ"), turn("add_revolve", "r"), shell()),
        PI * (400 * 30 - 324 * 28)),
    "a cylinder, outward": (
        (rect("r", 0, 0, 20, 30, plane="XZ"), turn("add_revolve", "r"), shell(2, "outward")),
        PI * (484 * 32 - 400 * 30)),
    # the slot of 4 mm keeps 0.2 mm between the walls: 63.8 x 43.8 less 0.2 x 30, 21.9 high
    "walls that almost meet": (
        (outline("s", *SLOT), pad("fork", "s", 20), shell(1.9, "outward")),
        (63.8 * 43.8 - 0.2 * 30) * 21.9 - (2400 - 120) * 20),
}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_the_volume_is_the_one_worked_out_by_hand(part, case) -> None:  # noqa: F811
    steps, volume = CASES[case]
    _, data = part.build(*steps)
    values = measured(data)
    assert data["geometry"]["volume_mm3"] == pytest.approx(volume, rel=1e-6)
    asked = steps[-1][1]["thickness"]["value"]
    assert values["wall_min"] == exactly(asked)
    assert values["wall_max"] == exactly(asked)


def ring(*points):
    """Half of the section of a round part: points (radius, height), and lines between them."""
    return outline("r", *points, plane="XZ"), turn("add_revolve", "r")


def zone(radius, low, high):
    """A ball cut flat at the heights ``low`` and ``high`` from its middle, as a turned section."""
    ends = [(math.sqrt(radius**2 - z**2), z) for z in (low, high)]
    start, end = (math.degrees(math.asin(z / radius)) for z in (low, high))
    arc = {
        "type": "arc",
        "center": pt(0, 0),
        "radius": mm(radius),
        "start_angle": deg(start),
        "end_angle": deg(end),
    }
    corners = (ends[1], (0, high), (0, low), ends[0])
    lines = [
        {"type": "line", "start": pt(*a), "end": pt(*b)}
        for a, b in zip(corners, corners[1:])
    ]
    return ("create_sketch", {"sketch_id": "r", "plane": "XZ", "geometry": [arc, *lines]}), turn("add_revolve", "r")  # fmt: skip


def frustum(low, top, height):
    return PI * height / 3 * (low**2 + low * top + top**2)


def ball_part(radius, low, high):
    """The part of a ball between two heights: pi times the integral of radius^2 - z^2."""
    return PI * (radius**2 * (high - low) - (high**3 - low**3) / 3)


# A cone goes from radius 20 to 10 over 30 mm: one mm in for 3 mm up. A wall of 2 square to that side is
# 2 * sqrt(1000) / 30 = 2.1082 wide at one height.
SIDE = 2 * math.sqrt(1000) / 30
CONE = frustum(20, 10, 30)
# The foot is straight, radius 20, from 0 to 10; the cone stands on it up to 40 and the foot is open. The moved foot
# has radius 18 or 22, and it meets the moved cone 3 * (SIDE - 2) = 0.3246 below or above the height 10.
BEND = 3 * (SIDE - 2)
FOOT = 400 * PI * 10 + CONE
FOOT_IN = 324 * PI * (10 - BEND) + frustum(
    18, 20 - 28 / 3 - SIDE, 28 + BEND
)  # up to 38
FOOT_OUT = 484 * PI * (10 + BEND) + frustum(
    22, 20 - 32 / 3 + SIDE, 32 - BEND
)  # up to 42
# The balls have radius 20; inside it is 18 and outside 22.
CURVED = {
    # part, opening, direction, volume, outer width and height
    "cone, inward": (ring((0, 0), (20, 0), (10, 30), (0, 30)), TOP, "inward",
                     CONE - frustum(20 - 2 / 3 - SIDE, 10 - SIDE, 28), 40, 30),
    "cone, outward": (ring((0, 0), (20, 0), (10, 30), (0, 30)), TOP, "outward",
                      frustum(20 + 2 / 3 + SIDE, 10 + SIDE, 32) - CONE, 2 * (20 + 2 / 3 + SIDE), 32),
    "cone on a foot, inward": (ring((0, 0), (20, 0), (20, 10), (10, 40), (0, 40)), BOTTOM, "inward",
                               FOOT - FOOT_IN, 40, 40),
    "cone on a foot, outward": (ring((0, 0), (20, 0), (20, 10), (10, 40), (0, 40)), BOTTOM, "outward",
                                FOOT_OUT - FOOT, 44, 42),
    "ball, inward": (zone(20, -12, 12), TOP, "inward", ball_part(20, -12, 12) - ball_part(18, -10, 12), 40, 24),
    "ball, outward": (zone(20, -12, 12), TOP, "outward", ball_part(22, -14, 12) - ball_part(20, -12, 12), 44, 26),
    "ball open at its middle, inward": (zone(20, -12, 0), TOP, "inward",
                                        ball_part(20, -12, 0) - ball_part(18, -10, 0), 40, 12),
    "ball open at its middle, outward": (zone(20, -12, 0), TOP, "outward",
                                         ball_part(22, -14, 0) - ball_part(20, -12, 0), 44, 14),
}  # fmt: skip


@pytest.mark.parametrize("case", CURVED)
def test_a_cone_and_a_ball_have_the_size_worked_out_by_hand(part, case) -> None:  # noqa: F811
    """With FreeCAD's plain box "cone on a foot, outward" and "ball open at its middle, outward" are refused:

    it makes the studio's own solid about 15 mm too wide. Inward nothing is added outside, so both boxes agree.
    """
    turned, opening, direction, volume, wide, high = CURVED[case]
    _, data = part.build(*turned, shell(2, direction, opening))
    values = measured(data)
    assert data["geometry"]["volume_mm3"] == pytest.approx(volume, rel=1e-6)
    assert values["wall_min"] == exactly(2)
    assert values["wall_max"] == exactly(2)
    assert values["shell_outer_size"] == exactly(0)
    box = data["geometry"]["bounding_box_mm"]
    assert box == {"x": exactly(wide), "y": exactly(wide), "z": exactly(high)}


# ----------------------------------------------- walls that meet or overlap
MEET = {
    # FreeCAD says "up to date" for this one and leaves a broken body
    "as thick as the part": (BLOCK, shell(20)),
    # and makes this one 30 mm high
    "thicker than the part": (BLOCK, shell(30)),
    # 40 mm between the sides
    "sides that meet": (BLOCK, shell(20, "inward", TOP, BOTTOM)),
    # 3 mm between the hole and the side; the walls need 4
    "a hole near a side": (
        (*BLOCK, drill("h", 8, (30, 7))),
        shell(2, "inward", BOTTOM),
    ),
    # 3 mm between two holes
    "two holes close together": (
        (*BLOCK, drill("h", 8, (20, 20), (31, 20))),
        shell(2, "inward", BOTTOM),
    ),
    # a corner of radius 2 has nothing left inside
    "a rounding as small as the wall": ((*BLOCK, rounded(2)), shell(2)),
    # the slot of 4 mm is filled from both sides
    "outward into a slot": (
        (outline("s", *SLOT), pad("fork", "s", 20)),
        shell(2, "outward"),
    ),
}


@pytest.mark.parametrize("case", MEET)
def test_walls_that_meet_or_overlap_are_refused(part, case) -> None:  # noqa: F811
    before, step = MEET[case]
    source, _ = part.build(*before)
    error = refused(part, step, source, "walls_meet")
    assert error.message.startswith("The walls of 'case' would meet or overlap: ")


def test_a_face_that_the_studio_cannot_check_is_refused(part) -> None:  # noqa: F811
    """The rounded top edges have ball corners; no second calculation is made for these."""
    fillet = ("create_fillet", {"feature_id": "soft", "radius": mm(5),
                                "selector": {"kind": "face", "on": TOP}})  # fmt: skip
    source, _ = part.build(*BLOCK, fillet)
    code = ErrorCode.CAPABILITY_UNSUPPORTED
    refused(part, shell(2, "inward", BOTTOM), source, "shell_not_checkable", code)


ODD = {
    "a face that is only a piece of a ball": (
        (zone(20, -12, 12)[0], turn("add_revolve", "r", 180)), shell()),
    "a cone with a tip": (ring((0, 0), (20, 0), (0, 30)), shell(2, "inward", BOTTOM)),
    # the rounded rim of a disc is a piece of a ring
    "a face that is not flat, a cylinder, a cone or a ball": (
        (*ring((0, 0), (20, 0), (20, 30), (0, 30)),
         ("create_fillet", {"feature_id": "soft", "radius": mm(5), "selector": {"kind": "face", "on": TOP}})),
        shell(2, "inward", BOTTOM)),
    # the sides lean over the open face at y = 40
    "a flat wall that leans over an opening": (
        (outline("t", (0, 0), (60, 0), (40, 40), (20, 40)), pad("wedge", "t", 20)),
        shell(2, "outward", {"normal": "+Y", "at": "max"})),
}  # fmt: skip


@pytest.mark.parametrize("what", ODD)
def test_shapes_that_the_studio_cannot_check_are_named(part, what) -> None:  # noqa: F811
    before, step = ODD[what]
    source, _ = part.build(*before)
    code = ErrorCode.CAPABILITY_UNSUPPORTED
    assert what in refused(part, step, source, "shell_not_checkable", code).message


# ------------------------------------------------------- opening faces
CUT = (*BLOCK, rect("c", 20, -5, 10, 50, plane_offset=mm(20)), pocket("cut", "c", 5))


def test_an_opening_rule_must_find_exactly_one_face(part) -> None:  # noqa: F811
    block, _ = part.build(*BLOCK)
    nowhere = {"normal": "+Z", "at": {"offset": mm(12)}}
    error = part.refused(shell(2, "inward", nowhere), block)
    assert error.details["reason"] == "face_not_found"
    error = part.refused(shell(2, "inward", TOP, {"normal": "+Z", "at": {"offset": mm(20)}}), block)  # fmt: skip
    assert error.details["reason"] == "face_twice"
    cut, _ = part.build(*CUT)
    error = part.refused(shell(2), cut)
    assert (error.details["reason"], error.details["matched"]) == ("face_not_unique", 2)


def test_a_shell_needs_a_solid(part) -> None:  # noqa: F811
    sketch, _ = part.build(BLOCK[0])
    assert "add a pad first" in part.refused(shell(), sketch).message


def test_a_shell_cannot_be_repeated(part) -> None:  # noqa: F811
    source, _ = part.build(*BLOCK, shell())
    error = part.refused(linear(["case"], way("X", 80, 2)), source)
    assert error.details["reason"] == "feature_not_repeatable"


# ------------------------------------------------------- after a change
@pytest.mark.parametrize(
    "step, volume, cavity",
    [
        (change("case", "thickness", 3), 16788, 31212),
        # 60 x 40 x 30 less 56 x 36 x 28
        (change("block", "length", 30), 15552, 56448),
        # 80 x 40 x 20 less 76 x 36 x 18
        (change("base", "base_w", 80), 14752, 49248),
    ],
)
def test_the_shell_is_measured_again_after_a_change(part, step, volume, cavity) -> None:  # noqa: F811  # fmt: skip
    source, _ = part.build(*BLOCK, shell())
    _, data = part.build(step, source=source)
    values = measured(data, "_case")
    assert data["geometry"]["volume_mm3"] == exactly(volume)
    assert values["cavity_volume"] == exactly(cavity)
    wall = 3 if step[1]["parameter"] == "thickness" else 2
    assert values["wall_min"] == values["wall_max"] == exactly(wall)


def test_a_hole_in_the_floor_stays_with_the_shell(part) -> None:  # noqa: F811
    """The floor is 2 mm thick, so a hole of radius 3 takes 18 pi, before and after the change."""
    floor = {"normal": "+Z", "at": "min"}
    hole = ("add_hole", {"feature_id": "drain", "placement": {"on": floor}, "diameter": mm(6),
                         "through_all": True, "positions": [pt(30, 20)]})  # fmt: skip
    source, data = part.build(*BLOCK, shell(), hole)
    assert data["geometry"]["volume_mm3"] == exactly(11712 - 18 * PI)
    _, data = part.build(change("block", "length", 30), source=source)
    assert data["geometry"]["volume_mm3"] == exactly(15552 - 18 * PI)


@pytest.mark.parametrize(
    "step", [change("case", "thickness", 20), change("base", "base_h", 4)]
)
def test_walls_that_would_meet_after_a_change_are_refused(part, step) -> None:  # noqa: F811
    source, _ = part.build(*BLOCK, shell())
    refused(part, step, source, "walls_meet")


def test_an_opening_that_is_gone_after_a_change_is_refused(part) -> None:  # noqa: F811
    fixed = {"normal": "+Z", "at": {"offset": mm(20)}}
    source, _ = part.build(*BLOCK, shell(2, "inward", fixed))
    code = ErrorCode.INVALID_OPERATION
    error = refused(part, change("block", "length", 25), source, "face_not_found", code)
    assert error.message.endswith(" " + WAY_OUT)


def test_two_faces_for_one_opening_after_a_change_are_refused(part) -> None:  # noqa: F811
    """A tower of 5 mm on the block is the only highest face, until the block's cut leaves two equal ones."""
    tower = (rect("t", 0, 0, 25, 40, plane_offset=mm(20)), pad("tower", "t", 5))
    twin = (rect("u", 35, 0, 25, 40, plane_offset=mm(20)), pad("twin", "u", 4))
    source, _ = part.build(*BLOCK, *tower, *twin, shell(1))
    code = ErrorCode.INVALID_OPERATION
    error = refused(part, change("twin", "length", 5), source, "face_not_unique", code)
    assert error.message.endswith(" " + WAY_OUT)


def test_a_rule_that_finds_another_face_after_a_change_is_refused(part) -> None:  # noqa: F811
    tower = (rect("t", 0, 0, 25, 40, plane_offset=mm(20)), pad("tower", "t", 5))
    twin = (rect("u", 35, 0, 25, 40, plane_offset=mm(20)), pad("twin", "u", 4))
    source, _ = part.build(*BLOCK, *tower, *twin, shell(1))
    code = ErrorCode.INVALID_OPERATION
    refused(part, change("twin", "length", 6), source, "faces_moved", code)


# --------------------------------------------- parts changed outside the studio
def run_script(part, name, text) -> None:  # noqa: F811
    script = part.folder / name
    script.write_text("import FreeCAD as App\n" + text, encoding="utf-8")
    subprocess.run(
        [str(part.ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence, not the exit code
    )


def by_hand(part, source, line):  # noqa: F811
    folder = part.folder / "documents"
    target = folder / "hand.FCStd"
    run_script(
        part,
        "hand.py",
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        f"o = doc.getObject('case')\n{line}\ndoc.recompute()\ndoc.saveAs({str(target)!r})\n",
    )
    assert target.is_file()
    return "hand"


def test_an_opening_changed_by_hand_is_refused(part) -> None:  # noqa: F811
    source, _ = part.build(*BLOCK, shell(2, "inward", TOP, BOTTOM))
    by_hand(part, source, "o.Base = (o.Base[0], list(o.Base[1])[:1])")
    code = ErrorCode.INVALID_OPERATION
    error = refused(part, change("block", "length", 25), "hand", "faces_not_by_rule", code)  # fmt: skip
    assert error.message.endswith(" " + WAY_OUT)


@pytest.mark.parametrize(
    "name, line", [("thickness", "o.Value = 3"), ("direction", "o.Reversed = False")]
)
@pytest.mark.parametrize(
    "step", [change("block", "length", 25), change("case", "thickness", 4)]
)
def test_a_wall_or_direction_changed_by_hand_is_refused(part, name, line, step) -> None:  # noqa: F811
    source, _ = part.build(*BLOCK, shell())
    by_hand(part, source, line)
    code = ErrorCode.INVALID_OPERATION
    error = refused(part, step, "hand", "shell_changed_outside", code)
    assert error.details["parameter"] == name
    assert error.message.endswith(" " + WAY_OUT)


def test_a_thickness_changed_by_the_studio_is_the_recorded_one(part) -> None:  # noqa: F811
    """54 x 34 x 27 inside 60 x 40 x 30, after two changes in a row."""
    source, _ = part.build(*BLOCK, shell())
    steps = change("case", "thickness", 3), change("block", "length", 30)
    _, data = part.build(*steps, source=source)
    assert data["geometry"]["volume_mm3"] == exactly(72000 - 54 * 34 * 27)


def test_a_wall_that_differs_from_the_request_is_refused(part) -> None:  # noqa: F811
    """Someone rounds the inner corner in FreeCAD: 1 - pi/4 of 2 x 2 x 18 mm is 15.5 mm3 that nobody asked for."""
    source, _ = part.build(outline("l", *L), pad("ell", "l", 20), shell())
    by_hand(part, source, "o.Join = 'Arc'")
    error = part.refused(change("ell", "length", 25), "hand", BAD)
    failed = {c["id"] for c in error.details["validation"]["checks"] if c["status"] == "fail"}  # fmt: skip
    assert "shell_like_request_case" in failed


WRONG = {  # the finished solid as it could come out, and the check that must notice it
    "right": ("Part.makeBox(56, 36, 18, V(2, 2, 2))", set()),
    "wall 0.05 too thick": ("Part.makeBox(55.95, 36, 18, V(2, 2, 2))",
                            {"wall_max", "cavity_volume", "shell_like_request"}),
    "wall 0.05 too thin": ("Part.makeBox(56.05, 36, 18, V(2, 2, 2))",
                           {"wall_min", "cavity_volume", "shell_like_request"}),
    "no opening": ("Part.makeBox(56, 36, 17, V(2, 2, 2))",
                   {"cavity_volume", "shell_like_request"}),
    "a hole that nobody asked for": (
        "Part.makeBox(56, 36, 18, V(2, 2, 2)).fuse(Part.makeCylinder(1, 5, V(6, 6, -1)))",
        {"cavity_volume", "shell_like_request"}),
}  # fmt: skip


def test_the_measurement_notices_a_wrong_shell(part) -> None:  # noqa: F811
    """The checks get solids made by hand, so that a mistake of FreeCAD is played, not hoped for."""
    runtime = Path(part.ex.runtime_script if hasattr(part.ex, "runtime_script") else "cad_engine/runtime/freecad_runtime.py").resolve().parent  # fmt: skip
    out = part.folder / "checks.json"
    tools = ", ".join(f"{name!r}: {tool}" for name, (tool, _) in WRONG.items())
    run_script(
        part,
        "wrong.py",
        f"import json, sys\nsys.path.insert(0, {str(runtime)!r})\nimport Part\nV = App.Vector\n"
        "from cad_runtime import shelled as s\n"
        "box = Part.makeBox(60, 40, 20)\nctx = {'linear_tol': 0.01, 'volume_rel': 1e-4}\n"
        "top = [i for i, f in enumerate(box.Faces) if f.CenterOfMass.z > 19.9]\n"
        "hand = s._shell_by_hand(App, box, top, 2.0, True, 0.01, 'case')\n"
        "failed = lambda solid, ins=True: [c['id'] for c in s._shell_checks(box, solid, hand, 2.0, ins, ctx)"
        " if c['status'] == 'fail']\n"
        f"out = {{name: failed(box.cut(tool)) for name, tool in {{{tools}}}.items()}}\n"
        "big = Part.makeBox(64, 44, 22, V(-2, -2, -2)).cut(box)\n"
        "out['the wrong direction'] = failed(big)\n"
        f"open({str(out)!r}, 'w').write(json.dumps(out))\n",
    )
    found = {name: set(ids) for name, ids in json.loads(out.read_text()).items()}
    wrong_way = found.pop("the wrong direction")
    assert found == {name: ids for name, (_, ids) in WRONG.items()}
    assert {"shell_outer_size", "wall_min", "cavity_volume"} <= wrong_way
