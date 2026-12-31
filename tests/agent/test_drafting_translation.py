"""F39 step 1: from a checked draft to CAD-IR 0.3 (section B4). Compared by what is built; nothing runs in FreeCAD."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from drafting_support import (
    BRACKET,
    GOOD,
    KEYWAY_CONVENTION,
    PLAIN_FLANGE,
    SHAFT,
    SPACER,
    Part,
    bracket_by_hand,
    built,
    c,
    changed,
    check,
    draft,
    drafting,
    from_the_edges,
    holes_of,
    plus,
    spacer_by_hand,
    swap,
    v,
    without,
)

from cad_ir import PartIR, loads
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import CADError, ErrorCode

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"
FIXTURE_OF = {"flange": "flange", "shaft": "shaft_with_keyway", "enclosure": "enclosure"}  # fmt: skip


def part_ir(part: Part, answers: dict[str, str] | None = None) -> PartIR:
    return drafting().to_part_ir(check(*part), answers or {}, name="part")


@pytest.mark.parametrize("name", FIXTURE_OF)
def test_the_draft_builds_the_same_part_as_the_fixture(name):
    text = (FIXTURES / f"{FIXTURE_OF[name]}.json").read_text(encoding="utf-8")
    assert built(part_ir(GOOD[name])) == built(loads(text))


def test_the_draft_builds_the_spacer():
    assert built(part_ir(SPACER)) == built(spacer_by_hand())


def _bracket_facts(ir: PartIR) -> dict:
    """Sizes and hole places from the free ends, so that a mirrored bracket is the same."""
    pad, *holes = built(ir)
    ((_, points),) = pad[1][1]
    xs, zs = {p[0] for p in points}, {p[1] for p in points}
    low = {z: {p[0] for p in points if p[1] == z} for z in zs}
    corner = next(iter(low[max(zs)] & {min(xs), max(xs)}))  # where the upright leg is
    free = max(xs) if corner == min(xs) else min(xs)
    by_axis = {h[1]: h for h in holes}
    flat, upright = by_axis["Z"], by_axis["X"]
    return {
        "legs": (max(xs) - min(xs), max(zs) - min(zs)),
        "thickness": sorted(zs)[1] - min(zs),
        "upright_thickness": abs(sorted(xs, key=lambda x: abs(x - corner))[1] - corner),
        "corners": len(points),
        "width": pad[2],
        "flat": (flat[2], abs(free - flat[-1][0][0]), abs(flat[-1][0][1])),
        "upright": (upright[2], max(zs) - upright[-1][0][1], abs(upright[-1][0][0])),
        "through": flat[6] and upright[6],
    }


def test_the_draft_builds_the_bracket():
    found = _bracket_facts(part_ir(BRACKET))
    wanted = _bracket_facts(bracket_by_hand())
    assert wanted == {
        "legs": (60, 40), "thickness": 5, "upright_thickness": 5, "corners": 6, "width": 30, "flat": (9, 20, 15),
        "upright": (7, 12, 14), "through": True,
    }  # fmt: skip
    side = found.pop("upright")
    assert side[:2] == (7, 12) and side[2] in (14, 16)  # from the one side or the other
    del wanted["upright"]
    assert found == wanted


@pytest.mark.parametrize("name", GOOD)
def test_every_value_says_where_it_came_from(name):
    ir = part_ir(GOOD[name])
    sources = {p.source for p in ir.parameters}
    assert "user" in sources and sources <= {"user", "derived"}
    assert all(p.confirmed for p in ir.parameters)
    lengths = {p.value for p in ir.parameters if p.source == "user" and p.unit == "mm"}
    stated = {i["number"] for i in GOOD[name].draft["values"] if i["unit"]}
    assert lengths <= stated


def test_a_radius_calculated_from_a_diameter_is_derived():
    params = [p for p in part_ir(SPACER).parameters if p.value == pytest.approx(10)]
    assert "derived" in {p.source for p in params}  # 20 mm across
    assert "user" in {p.source for p in params}  # the 10 mm hole


def test_only_the_full_circle_can_be_a_default_value():
    """The other two assumed facts have no number in the part: the center is the origin, "through" is a word."""
    defaults = [p for p in part_ir(PLAIN_FLANGE).parameters if p.source == "default"]
    assert [(p.value, p.unit, p.critical) for p in defaults] == [(360, "deg", False)]


def test_the_turn_of_a_shaft_is_no_assumption():
    assert "default" not in {p.source for p in part_ir(SHAFT).parameters}


def test_the_first_hole_is_on_the_x_axis_by_convention():
    assert (45, 0) in [pytest.approx(h) for h in holes_of(part_ir(PLAIN_FLANGE))]


def test_a_stated_start_angle_turns_the_circle():
    request = PLAIN_FLANGE.request + " The first hole is at 15 degrees."
    angle = v("bolts.start_angle", 15, "The first hole is at 15 degrees", "degrees")
    ir = part_ir(Part(request, plus(PLAIN_FLANGE.draft, angle)))
    assert (45, 15) in [pytest.approx(h, abs=1e-3) for h in holes_of(ir)]


NO_LENGTH = Part(swap(SPACER.request, " and 15 mm long", ""), without(SPACER.draft, "base.height"))  # fmt: skip


def test_a_question_without_an_answer_never_becomes_a_part():
    ir = part_ir(NO_LENGTH)
    assert any(p.value is None for p in ir.parameters)
    with pytest.raises(CADError) as refused:
        translate_to_operations(ir)
    assert refused.value.code == ErrorCode.CLARIFICATION_REQUIRED


def test_an_answer_fills_the_gap_and_counts_as_given_by_the_person():
    ir = part_ir(NO_LENGTH, {"base.height": "15 mm"})
    assert built(ir) == built(spacer_by_hand())
    assert {p.source for p in ir.parameters} <= {"user", "derived"}


def test_an_answer_without_a_unit_fills_nothing():
    with pytest.raises(CADError):
        translate_to_operations(part_ir(NO_LENGTH, {"base.height": "15"}))


def test_the_order_of_the_steps_of_a_shaft_is_the_order_in_the_draft():
    turned = json.loads(json.dumps(SHAFT.draft))
    turned["features"][:2] = reversed(turned["features"][:2])
    turned = changed(turned, "key.from_end", choice="last")
    ((_, points),) = built(part_ir(Part(SHAFT.request, turned)))[0][1][1]
    assert (15, 0) in points and (10, 70) in points


def test_the_part_says_its_conventions_and_assumptions():
    assert part_ir(SHAFT).metadata["conventions"] == [KEYWAY_CONVENTION]
    assert len(part_ir(PLAIN_FLANGE).metadata["assumed"]) == 4  # the bore, the circle, and two holes go through  # fmt: skip


def test_an_assumed_value_is_not_confirmed_before_the_tick():
    ir = part_ir(PLAIN_FLANGE)
    assert ir.approval_blockers() == [p.id for p in ir.parameters if p.source == "default"]  # fmt: skip


def test_an_answered_angle_turns_the_keyway_plane_about_the_axis():
    """First turned, then moved out: 90 degrees is half a turn from the negative Y axis."""
    request = SHAFT.request + " The keyway is at 90 degrees."
    ir = part_ir(Part(request, SHAFT.draft), {"key.angle": "90 degrees"})
    planes = [o.params for o in translate_to_operations(ir).operations if o.operation == "create_datum_plane"]  # fmt: skip
    assert [p["offset"]["value"] for p in planes] == [0, 15]
    assert planes[0]["tilt"] == {"axis": "y", "angle": {"value": 180, "unit": "deg"}}
    assert planes[1]["plane"] == planes[0]["feature_id"]


BOX = Part(
    "Box, inside 100 mm long, 60 mm wide and 30 mm high, open at the top, walls 2 mm thick. "
    "A 8 mm hole goes through the front wall, in the center.",
    draft(
        "base:block case:shell h:hole",
        [
            v("base.length", 100, "100 mm long"),
            v("base.width", 60, "60 mm wide"),
            v("base.height", 30, "30 mm high"),
            v("case.thickness", 2, "walls 2 mm thick"),
            v("h.diameter", 8, "8 mm hole"),
        ],
        [
            c("case.open_side", "top", "open at the top"),
            c("case.sizes", "inside", "inside 100 mm long"),
            c("h.on", "front", "through the front wall"),
            c("h.extent", "one_wall", "through the front wall"),
            c("h.position", "center", "in the center"),
        ],
    ),
)


def test_a_hollow_part_with_inside_sizes_grows_outward():
    facts = {f[0]: f for f in built(part_ir(BOX))}
    assert ("direction", "outward") in facts["add_shell"][1]
    hole = facts["hole"]
    assert hole[1] == (("at", "max"), ("normal", "-Y")) and hole[5] == 2 and not hole[6]
    assert hole[7] == ((50, 14),)  # the wall goes from Z = -2 to Z = 30


def test_a_hole_through_a_hollow_part_asks_which_walls():
    answer = without(BOX.draft, "h.extent")
    result = check(swap(BOX.request, "through the front wall", "through the front"), changed(answer, "h.on", quote="through the front"))  # fmt: skip
    assert [q.reason for q in result.questions] == ["two_walls"]
    both = drafting().apply_answers(result, {"h.extent": "through"})
    assert not both.questions
    assert built(drafting().to_part_ir(both, {}, name="part"))[-1][6] is True


def test_the_floor_of_a_blind_hole_is_not_taken_for_a_face_of_the_part():
    """The hub, the disc and the floor of the hole look up. The bolt holes start on the disc."""
    request = (
        "Round part 100 mm in diameter and 20 mm thick. On top in the center is a hub, 40 mm in diameter and 30 mm "
        "high. From the top a 10 mm hole in the center, 45 mm deep. Four 6 mm holes, 8 mm deep, on a 70 mm bolt circle "
        "all the way round, from the top."
    )
    part = Part(
        request,
        draft(
            "base:disc hub:boss bore:hole bolts:hole_circle",
            [
                v("base.diameter", 100, "100 mm in diameter"),
                v("base.height", 20, "20 mm thick"),
                v("hub.diameter", 40, "40 mm in diameter"),
                v("hub.height", 30, "30 mm high"),
                v("bore.diameter", 10, "10 mm hole"),
                v("bore.depth", 45, "45 mm deep"),
                v("bolts.count", 4, "Four 6 mm holes", None),
                v("bolts.diameter", 6, "6 mm holes"),
                v("bolts.depth", 8, "8 mm deep"),
                v("bolts.circle_diameter", 70, "70 mm bolt circle"),
            ],
            [
                c("hub.on", "top", "On top"),
                c("hub.position", "center", "in the center is a hub"),
                c("bore.on", "top", "From the top"),
                c("bore.position", "center", "hole in the center"),
                c("bolts.on", "top", "from the top"),
                c("bolts.spread", "all_round", "all the way round"),
            ],
        ),
    )
    holes = [f for f in built(part_ir(part)) if f[0] == "hole"]
    assert dict(holes[0][1])["at"] == "max"
    assert dict(holes[1][1])["at"] == (("offset", 20),)


@pytest.mark.parametrize("name", GOOD)
def test_no_part_is_made_while_any_question_is_open(name):
    """Each value and choice goes missing once, or is given a wrong quote. Found by damaging drafts at random."""
    request, answer = GOOD[name]
    items = [f"{i['feature']}.{i['key']}" for i in [*answer["values"], *answer["choices"]]]  # fmt: skip
    broken = [without(answer, i) for i in items] + [changed(answer, i, quote="not there") for i in items]  # fmt: skip
    asked_ = 0
    for one in broken:
        result = check(request, one)
        if result.questions:
            asked_ += 1
            with pytest.raises(CADError) as refused:
                translate_to_operations(drafting().to_part_ir(result, {}, name="part"))
            assert refused.value.code == ErrorCode.CLARIFICATION_REQUIRED
    assert asked_ >= len(items)


def test_an_optional_value_that_was_dropped_keeps_the_part_from_being_made():
    answer = plus(SPACER.draft, v("bore.countersink_angle", 10, "10 mm hole"))
    result = check(SPACER.request, answer)
    assert result.questions
    with pytest.raises(CADError):
        translate_to_operations(drafting().to_part_ir(result, {}, name="part"))


@pytest.mark.parametrize(("corner", "first"), [("outside", (12, 12)), ("the inside corner", (14.5, 14.5))])  # fmt: skip
def test_the_corner_of_a_hollow_part_moves_the_bosses_by_the_wall(corner, first):
    request = swap(GOOD["enclosure"].request, "from the outside corner", "from the corner")  # fmt: skip
    fields = [f"b{i}.corner" for i in (1, 2, 3, 4)]
    answer = without(GOOD["enclosure"].draft, *fields)
    # One boss is enough: measured from the inside the far ones leave the floor, and the screw holes cut the edge.
    for f in ("b2", "b3", "b4", "screws"):
        answer["features"] = [x for x in answer["features"] if x["id"] != f]
        for part in ("values", "choices"):
            answer[part] = [x for x in answer[part] if x["feature"] != f]
    request = swap(request, "stand four bosses, each", "stands a boss,")
    request = request[: request.index(" Four 3.4 mm")]
    request = swap(request, "(12, 12), (88, 12), (12, 58) and (88, 58) mm", "(12, 12) mm")  # fmt: skip
    answer = changed(answer, "b1.diameter", quote="8 mm in diameter")
    answer = changed(answer, "b1.position", quote="from the corner")
    result = check(request, answer)
    assert {q.field for q in result.questions} == {"b1.corner"}
    ir = drafting().to_part_ir(result, {"b1.corner": corner}, name="part")
    (boss,) = [f for f in built(ir) if f[0] == "boss"]
    assert boss[4] == (first,)


def test_an_inside_corner_at_an_open_side_has_no_wall():
    """Open at the bottom: the front wall starts at Z = 0, so only X moves by the wall."""
    request = swap(BOX.request, "inside 100 mm", "outside 100 mm")
    request = swap(request, "open at the top", "open at the bottom")
    request = swap(request, "in the center", "at (30, 12) mm from the inside corner")
    answer = changed(BOX.draft, "case.sizes", choice="outside", quote="outside 100 mm long")  # fmt: skip
    answer = changed(answer, "case.open_side", choice="bottom", quote="open at the bottom")  # fmt: skip
    answer = plus(
        without(answer, "h.position"),
        v("h.x", 30, "(30, 12)"),
        v("h.y", 12, "(30, 12)"),
        c("h.position", "from_corner", "from the inside corner"),
        c("h.corner", "inside", "from the inside corner"),
    )
    assert built(part_ir(Part(request, answer)))[-1][7] == ((32, 12),)


# ---- F39 step 2: "N mm from the edges" of a hollow part ------------------------------------------------------
@pytest.mark.parametrize(
    ("face", "outside", "inside"),
    [
        ("in the inside floor", ((10, 10), (90, 50)), ((12, 12), (88, 48))),
        # Open at the top: a wall has a wall beside it at both ends and below it, and none above it.
        ("through the front wall", ((10, 10), (90, 30)), ((12, 12), (88, 30))),
        ("through the left wall", ((10, 10), (50, 30)), ((12, 12), (48, 30))),
    ],
)  # fmt: skip
def test_the_inside_edges_move_the_corner_holes_by_the_wall(face, outside, inside):
    result = check(*from_the_edges(face))
    for answer, ((x0, y0), (x1, y1)) in {"outside": outside, "inside": inside, "the inside edges": inside}.items():  # fmt: skip
        ir = drafting().to_part_ir(result, {"h.corner": answer}, name="part")
        assert set(built(ir)[-1][7]) == {(x0, y0), (x1, y0), (x0, y1), (x1, y1)}


def test_the_underside_and_a_solid_block_keep_the_outside_edges():
    for part in (from_the_edges("from the underside"), from_the_edges("from the top", hollow=False)):  # fmt: skip
        result = check(*part)
        ir = drafting().to_part_ir(result, {q.field: "through" for q in result.questions}, name="part")  # fmt: skip
        assert set(built(ir)[-1][7]) == {(10, 10), (90, 10), (10, 50), (90, 50)}
