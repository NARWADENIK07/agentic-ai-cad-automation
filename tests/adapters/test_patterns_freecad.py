"""F38 session 2 on real FreeCAD: patterns, mirror, bosses, holes with an entry or a thread, the flange.

Expected numbers are calculated by hand. Every document is inspected again in a new process. Marked ``freecad``.
"""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import pytest
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    TOP,
    change,
    datum,
    deg,
    mm,
    near,
    pad,
    part,  # noqa: F401  (the fixture)
    pocket,
    pt,
    rect,
    turn,
)

from cad_engine.executor import batch, primitives
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT
from cad_engine.schemas.threads import COARSE_THREADS
from cad_ir import loads
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import ErrorCode

pytestmark = pytest.mark.freecad

FLANGE = Path(__file__).resolve().parents[1] / "fixtures/cad_ir/flange.json"
FAILED = ErrorCode.GEOMETRY_VALIDATION_FAILED
PI = math.pi


def hole(fid, *positions, on=TOP, depth=None, **over):
    size = {"through_all": True} if depth is None else {"depth": mm(depth)}
    return ("add_hole", {"feature_id": fid, "placement": {"on": on}, "positions": [pt(*p) for p in positions], **size, **over})  # fmt: skip


def boss(fid, *positions, diameter=12, height=5, on=TOP):
    return ("add_boss", {"feature_id": fid, "on": on, "diameter": mm(diameter), "height": mm(height), "positions": [pt(*p) for p in positions]})  # fmt: skip


def way(axis, spacing, count, **over):
    return {"axis": axis, "spacing": mm(spacing), "count": count, **over}


def linear(features, *ways, fid="row"):
    return ("add_linear_pattern", {"feature_id": fid, "features": features, "directions": list(ways)})  # fmt: skip


def polar(features, count, angle=360, fid="ring_of", **over):
    axis = over or {"axis": "Z"}
    return ("add_polar_pattern", {"feature_id": fid, "features": features, "count": count, "angle": deg(angle), **axis})  # fmt: skip


def mirror(features, plane):
    return ("add_mirror", {"feature_id": "twin", "features": features, "plane": plane})


def cut(diameter, depth):
    return {"diameter": mm(diameter), "depth": mm(depth)}


def sink(diameter, angle):
    return {"diameter": mm(diameter), "angle": deg(angle)}


# the block is 60 x 40 x 20 mm = 48000 mm3
DRILLED = (*BLOCK, hole("h", (8, 10), diameter=mm(6)))
BORE = 9 * PI * 20
LUG = (*BLOCK, rect("s", 45, 5, 10, 10, on=TOP), pad("lug", "s", 5))


def body(part, name):  # noqa: F811
    return part.look(name)["body"]


# ------------------------------------------------------------- patterns
def test_a_grid_of_holes_and_its_changes(part) -> None:  # noqa: F811
    grid = linear(["h"], way("X", 14, 4), way("Y", 20, 2))
    name, data = part.build(*DRILLED, grid)
    assert data["copies"] == 7
    assert part.volume(name) == near(48000 - 8 * BORE)
    centers = {tuple(round(c, 3) for c in h["center_mm"][:2]) for h in body(part, name)["holes"]}  # fmt: skip
    assert centers == {(8 + 14 * i, 10 + 20 * j) for i in range(4) for j in range(2)}
    feature = part.look(name)["features"][-1]
    assert (feature["type"], feature["upstream"]) == ("linear_pattern", ["h"])
    assert feature["parameters"]["spacing_2_mm"] == 20

    thicker, _ = part.build(change("block", "length", 30), source=name)
    assert part.volume(thicker) == near(72000 - 8 * BORE * 1.5)
    closer, data = part.build(change("row", "spacing", 12), source=name)
    assert (data["old_value_mm"], data["new_value_mm"]) == (14, 12)
    assert max(h["center_mm"][0] for h in body(part, closer)["holes"]) == near(44)

    error = part.refused(change("row", "spacing", 25), name, FAILED)
    assert error.details["reason"] == "copy_misses_part"
    # By hand: the block is 60 long, the first hole is at x = 8 with radius 3, spacing 25, 4 places in a row.
    # copy 1: 8 + 25 = 33, 30 to 36, in the block      copy 2: 8 + 50 = 58, 55 to 61, 1 mm past the edge
    # copy 3: 8 + 75 = 83, 80 to 86, outside           copies 5, 6, 7: the same x in the second row (4 is x = 8)
    assert error.details["copies"] == [2, 3, 6, 7]
    assert error.details["copies_past_edge"] == [2, 6]
    assert error.details["copies_outside"] == [3, 7]
    assert "copies 2, 6 run past the edge" in error.message
    assert "copies 3, 7 are completely outside" in error.message
    # By hand: rows 4 apart, holes 6 wide, so each hole of the second row overlaps the one of the first.
    error = part.refused(change("row", "spacing_2", 4), name, FAILED)
    assert error.details["reason"] == "copy_overlaps"
    # By hand: spacing 14 puts copies 3 and 7 at x = 8 + 42 = 50, 47 to 53, outside a block that is 45 long.
    error = part.refused(change("base", "base_w", 45), name, FAILED)
    assert error.details["reason"] == "copy_misses_part"


@pytest.mark.parametrize(
    "steps, reason, copies, words",
    [
        # By hand: the block is 60 long, the first hole is at x = 8 with radius 3, spacing 25.
        # copy 1: 33, 30 to 36, in the block; copy 2: 58, 55 to 61, 1 mm past the edge; copy 3: 83, 80 to 86, outside
        ((*DRILLED, linear(["h"], way("X", 25, 4))), "copy_misses_part", [2, 3], "copy 2 runs past the edge of the part's material; copy 3 is completely outside"),
        # copy 2: 58, 55 to 61, 1 mm past the edge at 60: only a part of it is in the block
        ((*DRILLED, linear(["h"], way("X", 25, 3))), "copy_misses_part", [2], "copy 2 runs past the edge"),
        # copy 1: 8 - 14 = -6, -9 to -3, outside
        ((*DRILLED, linear(["h"], way("X", 14, 2, reversed=True))), "copy_misses_part", [1], "copy 1 is completely outside"),
        # 4 apart and 6 wide: each copy overlaps the hole before it
        ((*DRILLED, linear(["h"], way("X", 4, 3))), "copy_overlaps", [1, 2], "copies 1, 2 overlap"),
        # the lug is x 45 to 55; its copy is 49 to 59 and shares 6 mm with it
        ((*LUG, linear(["lug"], way("X", 4, 2))), "copy_overlaps", [1], "copy 1 overlaps"),
        # copy 1: x 65 to 75, beyond the block that ends at 60
        ((*LUG, linear(["lug"], way("X", 20, 2))), "copy_loose", [1], "copy 1 hangs loose"),
        # copy 1: x -55 to -45, before the block that begins at 0
        ((*LUG, mirror(["lug"], "YZ")), "copy_loose", [1], "copy 1 hangs loose"),
        # (8, 10) turned by 90, 180, 270: (-10, 8), (-8, -10), (10, -8), radius 3: all beyond x = 0 or y = 0
        ((*DRILLED, polar(["h"], 4)), "copy_misses_part", [1, 2, 3], "copies 1, 2, 3 are completely outside"),
    ],
)  # fmt: skip
def test_a_copy_that_is_wrong_is_refused(part, steps, reason, copies, words) -> None:  # noqa: F811
    """FreeCAD itself reports success in each of these cases."""
    name, _ = part.build(*steps[:-1])
    error = part.refused(steps[-1], name, FAILED)
    assert (error.details["reason"], error.details["copies"]) == (reason, copies)
    assert words in error.message


def test_a_copy_that_would_cut_more_than_its_original_is_refused(part) -> None:  # noqa: F811
    """The original goes through 20 mm, its copy through 25 mm of a raised place."""
    slope = rect("t", 30, 0, 30, 40, on=TOP), pad("step", "t", 5)
    low = hole("h", (8, 10), on={"normal": "+Z", "at": "min"}, diameter=mm(6))
    name, _ = part.build(*BLOCK, *slope, low)
    up = ("add_hole", {**low[1], "feature_id": "up", "reversed": True, "placement": {"plane": "XY"}})  # fmt: skip
    name, _ = part.build((up[0], {**up[1], "positions": [pt(8, 30)]}), source=name)
    error = part.refused(linear(["up"], way("X", 30, 2)), name, FAILED)
    assert error.details["reason"] == "copy_differs"


def test_added_material_is_repeated_and_mirrored(part) -> None:  # noqa: F811
    name, _ = part.build(*LUG, linear(["lug"], way("X", 15, 3, reversed=True)))
    assert part.volume(name) == near(48000 + 3 * 500)
    middle = datum("mid", 30, plane="YZ")
    name, _ = part.build(*LUG, middle, mirror(["lug"], "mid"))
    assert part.volume(name) == near(48000 + 2 * 500)
    feature = part.look(name)["features"][-1]
    assert (feature["type"], feature["upstream"]) == ("mirror", ["lug", "mid"])
    higher, _ = part.build(change("lug", "length", 8), source=name)
    assert part.volume(higher) == near(48000 + 2 * 800)
    error = part.refused(change("mid", "offset", 48), name, FAILED)
    assert error.details["reason"] == "copy_overlaps"


def test_a_boss_and_its_hole_are_repeated_together(part) -> None:  # noqa: F811
    name, _ = part.build(
        *BLOCK,
        boss("post", (10, 20)),
        hole("h", (10, 20), diameter=mm(6)),
        linear(["h", "post"], way("X", 20, 3)),
    )
    assert part.volume(name) == near(48000 + 3 * PI * (36 * 5 - 9 * 25))


@pytest.mark.parametrize(
    "angle, over, places",
    [
        (360, {}, [(20, 0), (0, 20), (-20, 0), (0, -20)]),
        (90, {}, [(20, 0), (17.3205, 10), (10, 17.3205), (0, 20)]),
        (90, {"reversed": True}, [(20, 0), (17.3205, -10), (10, -17.3205), (0, -20)]),
    ],
)
def test_the_places_of_a_polar_pattern(part, angle, over, places) -> None:  # noqa: F811
    """About the axis of a revolve. A partial angle ends on the last copy."""
    disc = rect("ring", 0, 0, 30, 10, plane="XZ")
    pattern = polar(["h"], 4, angle, axis_of="turned", **over)
    name, _ = part.build(disc, turn("add_revolve", "ring"), hole("h", (20, 0), diameter=mm(6)), pattern)  # fmt: skip
    assert part.volume(name) == near(PI * (9000 - 4 * 90))
    found = sorted(tuple(h["center_mm"][:2]) for h in body(part, name)["holes"])
    for got, want in zip(found, sorted(places), strict=True):
        assert got == pytest.approx(want, abs=0.01)
    assert part.look(name)["features"][-1]["upstream"] == ["h", "turned"]


def test_what_cannot_be_repeated_is_refused(part) -> None:  # noqa: F811
    name, _ = part.build(*DRILLED)
    error = part.refused(linear(["base"], way("X", 5, 2)), name)
    assert error.details["reason"] == "feature_not_repeatable"
    part.refused(linear(["nothing"], way("X", 5, 2)), name, ErrorCode.NOT_FOUND)
    part.refused(polar(["h"], 3, axis_of="block"), name, ErrorCode.NOT_FOUND)


def test_a_plain_pocket_that_runs_off_after_a_change_is_refused(part) -> None:  # noqa: F811
    """Original and copy run over the edge alike, so comparing them with each other shows nothing."""
    round_cut = ("create_sketch", {"sketch_id": "c", "on": TOP, "geometry": [{"type": "circle", "center": pt(10, 34), "radius": mm(3)}]})  # fmt: skip
    name, _ = part.build(*BLOCK, round_cut, pocket("cut", "c", 5), linear(["cut"], way("X", 20, 2)))  # fmt: skip
    error = part.refused(change("base", "base_h", 35), name, FAILED)
    assert error.details["reason"] == "hole_runs_off"
    assert "would no longer lie wholly in the part" in error.message


# ---------------------------------------------------------------- bosses
def test_bosses_stand_on_their_face_and_follow_it(part) -> None:  # noqa: F811
    side = {"normal": "-Y", "at": "max"}
    name, _ = part.build(*BLOCK, boss("posts", (10, 10), (40, 30)), boss("peg", (30, 10), on=side))  # fmt: skip
    assert part.volume(name) == near(48000 + 3 * 36 * PI * 5)
    low, high = (body(part, name)["bounding_box_mm"][k] for k in ("min", "max"))
    assert (low[1], high[2]) == (near(-5), near(25))
    assert [f["type"] for f in part.look(name)["features"]][2:] == ["sketch", "boss"] * 2  # fmt: skip
    taller, data = part.build(change("posts", "height", 9), source=name)
    assert data["edited_feature"] == "posts"
    assert part.volume(taller) == near(48000 + 36 * PI * (2 * 9 + 5))
    raised, _ = part.build(change("block", "length", 26), source=name)
    assert part.volume(raised) == near(62400 + 3 * 36 * PI * 5)


def test_a_boss_beside_its_face_is_refused(part) -> None:  # noqa: F811
    name, _ = part.build(*DRILLED)
    for place in ((3, 20), (8, 10), (200, 20)):  # over the edge, over a hole, beside
        error = part.refused(boss("b", place), name, FAILED)
        failed = [c["id"] for c in error.details["validation"]["checks"] if c["status"] == "fail"]  # fmt: skip
        assert failed


# ----------------------------------------------------------------- holes
SEAT = PI * (9 * 20 + (30.25 - 9) * 5)
CONE = PI * (9 * 17 + 3 / 3 * (36 + 9 + 18))


@pytest.mark.parametrize(
    "form, removed",
    [
        ({"diameter": mm(6), "counterbore": cut(11, 5)}, SEAT),
        ({"diameter": mm(6), "countersink": sink(12, 90)}, CONE),
        ({"thread": {"size": "M8"}}, PI * 3.4**2 * 20),
        ({"thread": {"size": "M8"}, "counterbore": cut(15, 5)}, PI * (3.4**2 * 15 + 7.5**2 * 5)),
        ({"diameter": mm(6), "counterbore": cut(11, 5), "depth": mm(12)}, PI * (9 * 7 + 30.25 * 5)),
        ({"diameter": mm(6), "countersink": sink(12, 90), "depth": mm(12)}, CONE - PI * 9 * 8),
    ],
)  # fmt: skip
def test_the_forms_of_a_hole(part, form, removed) -> None:  # noqa: F811
    step = ("add_hole", {"feature_id": "h", "placement": {"on": TOP}, "positions": [pt(15, 20), pt(40, 12)], **({} if "depth" in form else {"through_all": True}), **form})  # fmt: skip
    name, data = part.build(*BLOCK, step)
    assert part.volume(name) == near(48000 - 2 * removed)
    checks = {c["id"] for c in data["validation"]["checks"]}
    assert {"volume_removed", "hole_diameter_1", "hole_position_1", "hole_count"} <= checks  # fmt: skip
    assert ("counterbore_depth_1" in checks) == ("counterbore" in form)
    assert ("countersink_angle_1" in checks) == ("countersink" in form)
    found = part.look(name)["features"][-1]
    assert found["type"] == "hole" and found["parameters"]["form"] != "other"
    assert found["upstream"] == ["h_sketch", "block"]


@pytest.mark.parametrize("normal", ["-Z", "+X", "-X", "+Y", "-Y"])
def test_a_counterbore_opens_on_its_own_side(part, normal) -> None:  # noqa: F811
    step = hole("h", (12, 10), on={"normal": normal, "at": "max"}, depth=12, diameter=mm(6), counterbore=cut(11, 5))  # fmt: skip
    name, _ = part.build(*BLOCK, step)
    assert part.volume(name) == near(48000 - PI * (9 * 7 + 30.25 * 5))


def test_holes_in_the_wrong_place_are_refused(part) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK)
    seat = {"diameter": mm(6), "counterbore": cut(11, 5)}
    for step in (
        hole("h", (4, 20), **seat),  # the bore fits, the counterbore runs over the edge
        hole("h", (200, 20), **seat),
        hole("h", (20, 20), depth=30, **seat),  # deeper than the part
        hole("h", (57, 20), diameter=mm(4), countersink=sink(8, 90)),
    ):
        part.refused(step, name, FAILED)


def test_the_sizes_of_a_hole_change_and_are_checked_again(part) -> None:  # noqa: F811
    face = ("add_hole", {"feature_id": "h", "placement": {"face": "top"}, "positions": [pt(15, 20)], "through_all": True, "diameter": mm(6), "counterbore": cut(11, 5)})  # fmt: skip
    name, _ = part.build(*BLOCK, face)
    for parameter, value, volume in (
        ("diameter", 8, 48000 - PI * (16 * 15 + 30.25 * 5)),
        ("counterbore_diameter", 13, 48000 - PI * (9 * 15 + 42.25 * 5)),
        ("counterbore_depth", 8, 48000 - PI * (9 * 12 + 30.25 * 8)),
        ("x0", 30, 48000 - SEAT),
    ):
        done, _ = part.build(change("h", parameter, value), source=name)
        assert part.volume(done) == near(volume), parameter
    thicker, data = part.build(change("block", "length", 30), source=name)
    assert data["moved_sketches"][0]["sketch_id"] == "h_sketch"  # as D-073
    assert part.volume(thicker) == near(72000 - PI * (9 * 25 + 30.25 * 5))
    part.refused(change("h", "counterbore_diameter", 5), name, FAILED)
    error = part.refused(change("h", "x0", 1), name, FAILED)
    assert error.details["reason"] == "hole_runs_off"
    part.refused(change("h", "depth", 5), name, ErrorCode.NOT_FOUND)


def test_a_countersink_follows_its_changes(part) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, hole("h", (15, 20), diameter=mm(6), countersink=sink(12, 90)))  # fmt: skip
    smaller, _ = part.build(change("h", "countersink_diameter", 10), source=name)
    assert part.volume(smaller) == near(48000 - PI * (9 * 18 + 2 / 3 * (25 + 9 + 15)))


def test_the_bore_of_a_thread_is_not_a_free_size(part) -> None:  # noqa: F811
    thread = {"size": "M8", "depth": mm(10)}
    name, _ = part.build(*BLOCK, hole("h", (15, 20), depth=14, thread=thread))
    assert part.volume(name) == near(48000 - PI * 3.4**2 * 14)
    found = part.look(name)["features"][-1]["parameters"]
    assert found["thread"] == {"size": "M8", "depth_mm": 10} and "diameter_mm" not in found  # fmt: skip
    error = part.refused(change("h", "diameter", 7), name)
    assert error.details["reason"] == "set_by_thread"
    part.refused(change("h", "depth", 9), name, FAILED)  # the thread is deeper


def test_all_drills_of_the_thread_table_equal_freecads_own(part) -> None:  # noqa: F811
    """FreeCAD takes the bore from its own table; ``add_hole`` measures it against ours. All 12 sizes and pitches."""
    slab = rect("base", 0, 0, 240, 80), pad("block", "base", 5)
    steps = [
        hole(f"t{i}", (20 + 40 * (i % 6), 20 + 40 * (i // 6)), thread={"size": size})
        for i, size in enumerate(COARSE_THREADS)
    ]
    name, _ = part.build(*slab, *steps)
    drills = [d for _, d in COARSE_THREADS.values()]
    assert sorted(h["diameter_mm"] for h in body(part, name)["holes"]) == pytest.approx(drills)  # fmt: skip


# ---------------------------------------------------------------- flange
def flange_volume(thick=16, hub=20, bore=30, count=6):
    seat = PI * (18**2 - (bore / 2) ** 2) * 5
    tapped = count * PI * 3.4**2 * thick
    return PI * (60**2 * thick + 25**2 * hub - (bore / 2) ** 2 * (thick + hub)) - seat - tapped  # fmt: skip


@pytest.fixture
def flange(part):  # noqa: F811
    ir = loads(FLANGE.read_text(encoding="utf-8"))
    steps = [(o.operation, o.params) for o in translate_to_operations(ir).operations]
    name, _ = part.build(*steps)
    return part, name


def test_the_flange_from_cad_ir_measures_as_designed(flange) -> None:
    part, name = flange  # noqa: F811
    found = body(part, name)
    assert found["volume_mm3"] == near(flange_volume())
    assert found["bounding_box_mm"]["size"] == pytest.approx([120, 120, 36], abs=0.01)
    tapped = [h for h in found["holes"] if abs(h["diameter_mm"] - 6.8) < 0.01]
    assert len(tapped) == 6
    for h in tapped:
        assert math.hypot(*h["center_mm"][:2]) == pytest.approx(45, abs=0.01)


@pytest.mark.parametrize(
    "step, wanted",
    [
        (("disc", "length", 20), {"thick": 20}),
        (("hub", "height", 30), {"hub": 30}),
        (("bore", "diameter", 28), {"bore": 28}),
        (("bolt_hole", "x0", 50), {}),
    ],
)
def test_the_flange_is_built_again_after_a_change(flange, step, wanted) -> None:
    part, name = flange  # noqa: F811
    done, _ = part.build(change(*step), source=name)
    assert part.volume(done) == near(flange_volume(**wanted))


def test_a_disc_too_small_for_its_bolt_circle_is_refused(flange) -> None:
    part, name = flange  # noqa: F811
    error = part.refused(change("disc_sketch", "disc_radius", 47), name, FAILED)
    assert error.details["reason"] == "hole_runs_off"
    assert part.volume(name) == near(flange_volume())  # untouched


# ------------------------------------- features that would be partly cut off
# The block is x 0 to 60, y 0 to 40, z 0 to 20. "Rim" is the widest circle of a hole at its opening: the counterbore,
# the countersink or, for a thread without either, its outer diameter (M8: radius 4, bore radius 3.4).
SEATED = {"diameter": mm(6), "counterbore": cut(11, 5)}  # rim radius 5.5
SUNK = {"diameter": mm(6), "countersink": sink(12, 90)}  # rim radius 6
M8 = {"thread": {"size": "M8"}}
OFF = "hole_runs_off"


def failed_checks(error):
    return {c["id"] for c in error.details["validation"]["checks"] if c["status"] == "fail"}  # fmt: skip


@pytest.mark.parametrize(
    "form, step",
    [
        # x = 56: bore 53 to 59 is whole, counterbore 50.5 to 61.5 is not
        pytest.param(SEATED, change("h", "x0", 56), id="counterbore-moved"),
        # block 20 long, x = 15: bore 12 to 18, counterbore 9.5 to 20.5
        pytest.param(SEATED, change("base", "base_w", 20), id="counterbore-part-smaller"),
        # x = 15, radius 15.5: from -0.5
        pytest.param(SEATED, change("h", "counterbore_diameter", 31), id="counterbore-wider"),
        # x = 56: bore 53 to 59, countersink 50 to 62
        pytest.param(SUNK, change("h", "x0", 56), id="countersink-moved"),
        # block 20 long, x = 15: bore 12 to 18, countersink 9 to 21
        pytest.param(SUNK, change("base", "base_w", 20), id="countersink-part-smaller"),
        pytest.param(SUNK, change("h", "countersink_diameter", 31), id="countersink-wider"),
        # x = 56.2: bore 52.8 to 59.6, outer diameter of the thread 52.2 to 60.2
        pytest.param(M8, change("h", "x0", 56.2), id="thread-moved"),
        # block 18.7 long, x = 15: bore to 18.4, thread to 19
        pytest.param(M8, change("base", "base_w", 18.7), id="thread-part-smaller"),
        # x = 54: countersink 48 to 60 touches the edge at 60
        pytest.param(SUNK, change("h", "x0", 54), id="countersink-touches"),
        # x = 54.5: counterbore 49 to 60 touches the edge at 60
        pytest.param(SEATED, change("h", "x0", 54.5), id="counterbore-touches"),
    ],
)  # fmt: skip
def test_a_change_that_cuts_off_the_rim_of_a_hole_is_refused(part, form, step) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, hole("h", (15, 20), **form))
    error = part.refused(step, name, FAILED)
    assert error.details["reason"] == OFF


@pytest.mark.parametrize(
    "step",
    [
        pytest.param(hole("h", (54, 20), **SUNK), id="countersink-touches"),  # 48 to 60
        pytest.param(hole("h", (54.5, 20), **SEATED), id="counterbore-touches"),  # 49 to 60
        pytest.param(hole("h", (56.2, 20), **M8), id="thread-over-edge"),  # 52.2 to 60.2
        # a slot from x = 55; the countersink at x = 50 is 44 to 56, its bore 47 to 53
        pytest.param(hole("h", (50, 20), on={"normal": "+Z", "at": {"offset": mm(20)}}, **SUNK), id="countersink-in-slot"),
    ],
)  # fmt: skip
def test_a_hole_whose_rim_is_not_whole_is_not_made(part, step) -> None:  # noqa: F811
    slot = (rect("s", 55, 0, 5, 40, on=TOP), pocket("slot", "s", 3)) if step[1]["positions"][0]["x"]["value"] == 50 else ()  # fmt: skip
    name, _ = part.build(*BLOCK, *slot)
    assert "rim_whole_0" in failed_checks(part.refused(step, name, FAILED))


def test_a_rim_with_a_thin_wall_is_accepted(part) -> None:  # noqa: F811
    """x = 53.98: the countersink ends at 59.98. A wall of 0.02 mm is more than the tolerance of 0.01 mm."""
    name, _ = part.build(*BLOCK, hole("h", (53.98, 20), **SUNK))
    assert part.volume(name) == near(48000 - CONE)


def test_a_thread_deeper_than_the_part_is_refused(part) -> None:  # noqa: F811
    deep = {"thread": {"size": "M8", "depth": mm(30)}}  # the block is 20 thick
    name, _ = part.build(*BLOCK)
    error = part.refused(hole("h", (15, 20), **deep), name, FAILED)
    assert "thread_depth_0" in failed_checks(error)
    name, _ = part.build(*BLOCK, hole("h", (15, 20), thread={"size": "M8", "depth": mm(10)}))  # fmt: skip
    error = part.refused(change("block", "length", 8), name, FAILED)  # 8 thick, 10 deep
    assert "thread_depth_h" in failed_checks(error)


@pytest.mark.parametrize(
    "setup, step",
    [
        # two counterbores of 15 whose centres are 13 apart
        (hole("f", (20, 20), (33, 20), **SEATED), change("f", "counterbore_diameter", 15)),
        # two bosses of 16 whose centres are 13 apart
        (boss("f", (20, 20), (33, 20)), change("f", "diameter", 16)),
    ],
)  # fmt: skip
def test_places_that_grow_into_each_other_are_refused(part, setup, step) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, setup)
    assert "places_apart_f" in failed_checks(part.refused(step, name, FAILED))


@pytest.mark.parametrize(
    "step",
    [
        change("base", "base_w", 54),  # the boss is x 44 to 56
        change("b", "x0", 58),  # 52 to 64
        change("b", "diameter", 22),  # 39 to 61
    ],
)
def test_a_change_that_leaves_a_boss_over_the_edge_is_refused(part, step) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, boss("b", (50, 20)))
    error = part.refused(step, name, FAILED)
    assert error.details["reason"] == "boss_runs_off"


def test_a_boss_that_is_swallowed_by_a_step_is_refused(part) -> None:  # noqa: F811
    """The boss is x 34 to 46 on z = 20. A step on the block, 10 high, grows from x = 20 to x = 40."""
    step = rect("t", 0, 0, 20, 40, plane_offset=mm(20)), pad("step", "t", 10)
    face = {"normal": "+Z", "at": "min"}
    name, _ = part.build(*BLOCK, *step, boss("b", (40, 20), on=face))
    error = part.refused(change("t", "t_w", 40), name, FAILED)
    assert error.details["reason"] == "boss_runs_off"


SMALL_LUG = (rect("s", 5, 5, 8, 8, on=TOP), pad("lug", "s", 5))


@pytest.mark.parametrize(
    "steps",
    [
        # boss at x = 10, copy at 58: 52 to 64
        pytest.param((boss("b", (10, 20)), linear(["b"], way("X", 48, 2))), id="linear-boss"),
        # mirrored at x = 34: centre 58
        pytest.param((boss("b", (10, 20)), datum("mid", 34, plane="YZ"), mirror(["b"], "mid")), id="mirror-boss"),
        # boss at (10, 34) turned by -90 degrees: (34, -10), so one of 30 degrees steps is over y = 0 or x = 0:
        # one step of -72 degrees: x = 10 cos 72 + 34 sin 72 = 35.4, y = 34 cos 72 - 10 sin 72 = 1.0, radius 6
        pytest.param((boss("b", (10, 34)), polar(["b"], 2, 72, axis="Z", reversed=True)), id="polar-boss"),
        # the lug is x 5 to 13, its copy 55 to 63
        pytest.param((*SMALL_LUG, linear(["lug"], way("X", 50, 2))), id="linear-pad"),
    ],
)  # fmt: skip
def test_a_copy_that_overhangs_is_refused(part, steps) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, *steps[:-1])
    error = part.refused(steps[-1], name, FAILED)
    assert (error.details["reason"], error.details["copies"]) == ("copy_overhangs", [1])


def test_a_copy_that_ends_flush_with_the_edge_is_accepted(part) -> None:  # noqa: F811
    name, _ = part.build(
        *BLOCK, *SMALL_LUG, linear(["lug"], way("X", 47, 2))
    )  # 52 to 60
    assert part.volume(name) == near(48000 + 2 * 8 * 8 * 5)
    name, _ = part.build(*BLOCK, boss("b", (54, 20)))  # 48 to 60
    assert part.volume(name) == near(48000 + PI * 36 * 5)


@pytest.mark.parametrize(
    "form, spacing",
    [
        (SUNK, 44),  # x = 10 + 44 = 54: 48 to 60, touches
        (M8, 46.2),  # x = 56.2: bore to 59.6, thread to 60.2
    ],
)
def test_a_copy_whose_rim_is_not_whole_is_refused(part, form, spacing) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, hole("h", (10, 20), **form))
    error = part.refused(linear(["h"], way("X", spacing, 2)), name, FAILED)
    assert (error.details["reason"], error.details["copies"]) == ("copy_rim_not_whole", [1])  # fmt: skip


def test_threads_of_copies_that_overlap_are_refused(part) -> None:  # noqa: F811
    """7.5 apart: the bores of 6.8 do not meet, the threads of 8 do. ``add_hole`` refuses it in one feature too."""
    name, _ = part.build(*BLOCK, hole("h", (10, 20), **M8))
    error = part.refused(linear(["h"], way("X", 7.5, 2)), name, FAILED)
    assert (error.details["reason"], error.details["copies"]) == ("copy_overlaps", [1])


ALIKE = way("X", 20, 2)  # original and copy run off in the same way


@pytest.mark.parametrize(
    "steps, height, reason",
    [
        # y 25 to 33, the block ends at 30
        pytest.param((rect("s", 5, 25, 8, 8, on=TOP), pocket("f", "s", 5)), 30, "cut_runs_off", id="square-pocket"),
        pytest.param((rect("s", 5, 25, 8, 8, on=TOP), pad("f", "s", 5)), 30, "pad_runs_off", id="pad"),
        # y = 28, radius 6: to 34
        pytest.param((boss("f", (10, 28)),), 30, "boss_runs_off", id="boss"),
        # y = 30, bore to 33, countersink to 36
        pytest.param((hole("f", (10, 30), **SUNK),), 34.5, OFF, id="countersink"),
    ],
)  # fmt: skip
def test_original_and_copies_that_run_off_alike_are_refused(
    part,  # noqa: F811
    steps,
    height,
    reason,
) -> None:
    name, _ = part.build(*BLOCK, *steps, linear(["f"], ALIKE))
    error = part.refused(change("base", "base_h", height), name, FAILED)
    assert error.details["reason"] == reason


def test_grooves_that_run_off_alike_are_refused(part) -> None:  # noqa: F811
    """Three pieces of a groove, z 30 to 36, in a shaft of 40 that is cut to 33."""
    shaft = rect("ring", 0, 0, 30, 40, plane="XZ"), turn("add_revolve", "ring")
    piece = rect("g", 27, 30, 3, 6, plane="XZ"), ("add_groove", {"feature_id": "nick", "sketch_id": "g", "axis": "sketch_y", "angle": deg(20)})  # fmt: skip
    name, _ = part.build(*shaft, *piece, polar(["nick"], 3))
    error = part.refused(change("ring", "ring_h", 33), name, FAILED)
    assert error.details["reason"] == "cut_runs_off"


@pytest.mark.parametrize(
    "step",
    [
        # the bolt circle has radius 45: bores 41.6 to 48.4, threads 41 to 49
        change("disc_sketch", "disc_radius", 48.7),
        change("hub", "diameter", 82.6),  # radius 41.3: the hub stands on the threads
        change("hub", "diameter", 90),  # radius 45: it covers half of each hole
    ],
)
def test_a_flange_whose_threads_are_not_free_is_refused(flange, step) -> None:
    part, name = flange  # noqa: F811
    error = part.refused(step, name, FAILED)
    assert error.details["reason"] == OFF


@pytest.mark.parametrize("entry", [{}, {"counterbore": cut(15, 4)}], ids=["plain", "counterbore"])  # fmt: skip
def test_a_thread_that_freecad_would_shorten_is_refused(part, entry) -> None:  # noqa: F811
    """A bore of 14 with a thread of 10 becomes 9 deep. FreeCAD then sets the thread to 9 without a word."""
    thread = {"size": "M8", "depth": mm(10)}
    name, _ = part.build(*BLOCK, hole("h", (15, 20), depth=14, thread=thread, **entry))
    error = part.refused(change("h", "depth", 9), name, FAILED)
    assert error.details["reason"] == "thread_altered"
    assert "from 10 to 9 mm" in error.message
    assert part.look(name)["features"][-1]["parameters"]["thread"]["depth_mm"] == 10
    fits, _ = part.build(change("h", "depth", 11), source=name)  # deep enough
    assert part.look(fits)["features"][-1]["parameters"]["thread"]["depth_mm"] == 10


def test_neighbouring_rims_need_a_gap(part) -> None:  # noqa: F811
    """The rule of the edge also between holes: more than 0.01 mm. The countersinks are 12 wide."""
    name, _ = part.build(*BLOCK)
    error = part.refused(hole("h", (15, 20), (27, 20), **SUNK), name, FAILED)  # touch
    assert "places_apart_h" in failed_checks(error)
    name, _ = part.build(hole("h", (15, 20), (27.02, 20), **SUNK), source=name)
    error = part.refused(change("h", "countersink_diameter", 12.02), name, FAILED)
    assert "places_apart_h" in failed_checks(error)


@pytest.mark.parametrize(
    "form, spacing",
    [
        (SUNK, 12),  # radius 6 and 6
        (M8, 8),  # the threads touch, the bores do not
        ({"diameter": mm(6)}, 6),  # plain holes, copied
    ],
)
def test_copies_whose_rims_touch_each_other_are_refused(part, form, spacing) -> None:  # noqa: F811
    name, _ = part.build(*BLOCK, hole("h", (10, 20), **form))
    error = part.refused(linear(["h"], way("X", spacing, 2)), name, FAILED)
    assert (error.details["reason"], error.details["copies"]) == ("copy_rim_not_whole", [1])  # fmt: skip
    done, _ = part.build(linear(["h"], way("X", spacing + 0.02, 2)), source=name)
    assert part.look(done)["features"][-1]["type"] == "linear_pattern"


def test_the_message_about_200_places_is_complete(part) -> None:  # noqa: F811
    """The longest name and the most places: 60 mm of part, a hole every 11.5 mm, so nearly all copies miss it."""
    name, _ = part.build(*BLOCK, hole("h", (8, 20), **SEATED))
    fid = "n" * 64
    row = ("add_linear_pattern", {"feature_id": fid, "features": ["h"], "directions": [way("X", 11.5, 200)]})  # fmt: skip
    error = part.refused(row, name, FAILED)
    outside = error.details["copies_outside"]
    assert len(outside) > 190 and outside[-1] == 199
    assert len(error.message) < 300
    assert f"and {len(outside) - 5} more are completely outside the part's material." in error.message  # fmt: skip


# ------------------------------------------------- what was asked for is what is there
def link(part, source, owner, path, expression):  # noqa: F811
    """A copy of a document in which FreeCAD itself ties one size to another, as a person can do in its window."""
    folder = part.folder / "documents"
    script, target = part.folder / "link.py", folder / "linked.FCStd"
    script.write_text(
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        f"doc.getObject({owner!r}).setExpression({path!r}, {expression!r})\n"
        "doc.recompute()\n"
        f"doc.saveAs({str(target)!r})\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(part.ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence, not the exit code
    )
    assert target.is_file()
    assert part.volume("linked") == near(part.volume(source))  # nothing moved yet
    return "linked"


ROW = (*BLOCK, hole("h", (8, 20), **SEATED), linear(["h"], way("X", 11.5, 4)))
DISC = (
    rect("ring", 0, 0, 30, 10, plane="XZ"),
    turn("add_revolve", "ring"),
    hole("h", (20, 0), diameter=mm(6)),
    polar(["h"], 3, 90),
)
TWINS = (*BLOCK, rect("s", 20, 5, 8, 8, on=TOP), pad("lug", "s", 5), datum("mid", 30, plane="YZ"), mirror(["lug"], "mid"))  # fmt: skip
THICKER = change("block", "length", 25)  # from 20


@pytest.mark.parametrize(
    "steps, owner, path, expression, step, altered",
    [
        # count 20 / 5 = 4 becomes 5; the fifth hole is at x = 54, its counterbore ends at 59.5, so it fits
        pytest.param(ROW, "row", "Occurrences", "block.Length / 5mm", THICKER, ("row", "count", 4, 5), id="count"),
        # spacing 20 / 2 + 1.5 = 11.5 becomes 14: the last hole is at x = 50
        pytest.param(ROW, "row", "Offset", "block.Length / 2 + 1.5mm", THICKER, ("row", "spacing", 11.5, 14), id="spacing"),
        # angle 10 x 9 = 90 becomes 99
        pytest.param(DISC, "ring_of", "Angle", "ring.Constraints.ring_h / 1mm * 9deg", change("ring", "ring_h", 11),
                     ("ring_of", "angle_deg", 90, 99), id="angle"),
        pytest.param(ROW, "h", "HoleCutDepth", "block.Length / 4", THICKER,
                     ("h", "counterbore_depth", 5, 6.25), id="counterbore-depth"),
        # x = 20 / 2.5 = 8 becomes 10: the last hole is at x = 44.5
        pytest.param(ROW, "h_sketch", "Constraints.x0", "block.Length / 2.5", THICKER,
                     ("h_sketch", "x0", 8, 10), id="hole-position"),
        pytest.param((*BLOCK, boss("b", (20, 20))), "b", "Length", "block.Length / 4", THICKER,
                     ("b", "height", 5, 6.25), id="boss-height"),
        # mirror plane 30 becomes 37.5: the copy of x 20 to 28 is then 47 to 55
        pytest.param(TWINS, "mid", ".AttachmentOffset.Base.z", "block.Length * 1.5", THICKER,
                     ("mid", "offset", 30, 37.5), id="mirror-plane"),
    ],
)  # fmt: skip
def test_a_change_that_lets_freecad_alter_another_size_is_refused(
    part,  # noqa: F811
    steps,
    owner,
    path,
    expression,
    step,
    altered,
) -> None:
    source, _ = part.build(*steps)
    name = link(part, source, owner, path, expression)
    error = part.refused(step, name, FAILED)
    assert error.details["reason"] == "stored_value_altered"
    (found,) = error.details["altered"]
    assert (found["feature_id"], found["parameter"]) == altered[:2]
    assert (found["from"], found["to"]) == (near(altered[2]), near(altered[3]))
    assert altered[1] in error.message and altered[0] in error.message


def test_a_change_that_leaves_the_other_sizes_alone_is_accepted(part) -> None:  # noqa: F811
    """The same linked document, and a size that the link does not use."""
    source, _ = part.build(*ROW)
    name = link(part, source, "row", "Occurrences", "block.Length / 5mm")
    done, _ = part.build(change("h", "counterbore_depth", 6), source=name)
    assert part.look(done)["features"][-1]["parameters"]["count"] == 4


@pytest.mark.parametrize("normal", ["+Z", "-Z", "+X", "-X", "+Y", "-Y"])
def test_the_place_of_a_boss_is_measured_against_the_request(part, normal) -> None:  # noqa: F811
    side = {"normal": normal, "at": "max"}
    _, data = part.build(*BLOCK, boss("b", (15, 10), (28, 8), diameter=6, on=side))
    checks = {c["id"]: c for c in data["validation"]["checks"]}
    for i in (0, 1):
        assert checks[f"boss_position_{i}"]["measured"] == pytest.approx(0, abs=1e-6)


def test_a_boss_in_the_wrong_place_is_refused(part, monkeypatch) -> None:  # noqa: F811
    """A copy of the runtime with a fault: it draws the circles 1 mm beside the place that was asked for."""
    name, _ = part.build(*BLOCK)
    folder = part.folder / "faulty"
    shutil.copytree(RUNTIME_SCRIPT.parent, folder)
    module = folder / "cad_runtime" / "drilled.py"
    code = module.read_text(encoding="utf-8")
    call = "sk = _round_sketch(App, doc, sketch_id, "
    assert code.count(call) == 1
    fault = "positions = [{**p, 'x': p['x'] + 1.0} for p in positions]\n    "
    module.write_text(code.replace(call, fault + call), encoding="utf-8")
    for user in (primitives, batch):
        monkeypatch.setattr(user, "RUNTIME_SCRIPT", folder / RUNTIME_SCRIPT.name)
    error = part.refused(boss("b", (20, 20)), name, FAILED)
    (check,) = [c for c in error.details["validation"]["checks"] if c["id"] == "boss_position_0"]  # fmt: skip
    assert (check["status"], check["measured"]) == ("fail", near(1))
