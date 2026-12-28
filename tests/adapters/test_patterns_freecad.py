"""F38 session 2 on real FreeCAD: patterns, mirror, bosses, holes with an entry or a thread, the flange.

Expected numbers are calculated by hand. Every document is inspected again in a new process. Marked ``freecad``.
"""

from __future__ import annotations

import math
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
