"""F39 step 1: the right draft for each practice request, written by hand, leads to what the case expects.

Only the practice set. The held-out requests are never run through the code while it is being written.
"""

from __future__ import annotations

import pytest
from drafting_support import (
    KEYWAY_CONVENTION,
    assumed,
    asked,
    built,
    c,
    check,
    draft,
    drafting,
    v,
)

from agent_core.drafting.vocabulary import CHOICES
from agent_core.eval.part_cases import PartCase, load_parts
from agent_core.eval.suites import SUITE_DIR
from cad_engine.schemas.threads import COARSE_THREADS

CASES = {p.id.removeprefix("practice_"): p for p in load_parts(SUITE_DIR / "parts_practice.yaml")}  # fmt: skip
# case: {field: the exact words of the request}. The number or choice itself is in the case.
QUOTES: dict[str, dict[str, str]] = {
    "flange_four_holes": {
        "disc.diameter": "100 mm in diameter", "disc.height": "12 mm thick", "hole.diameter": "40 mm bore",
        "hole.position": "bore in the center", "hole_circle.count": "four 11 mm holes",
        "hole_circle.diameter": "11 mm holes", "hole_circle.circle_diameter": "75 mm bolt circle",
    },
    "spacer_long": {
        "disc.diameter": "outside diameter 16 mm", "disc.height": "25 mm long", "hole.diameter": "8.4 mm hole",
        "hole.extent": "right through",
    },
    "round_plate_radius": {
        "disc.radius": "radius of 45 mm", "disc.height": "8 mm thick", "hole.diameter": "12.5 mm hole",
        "hole.position": "in the middle", "hole.extent": "goes right through",
    },
    "bracket_plain": {
        "angle.width": "25 mm wide", "angle.thickness": "4 mm thick", "angle.leg_flat": "flat leg is 50 mm long",
        "angle.leg_upright": "upright leg is 35 mm high", "angle.legs_measured": "Measured outside",
    },
    "bracket_inside_legs": {
        "angle.width": "40 mm wide", "angle.thickness": "6 mm thick", "angle.leg_flat": "flat leg is 40 mm long",
        "angle.leg_upright": "upright leg is 30 mm high", "angle.legs_measured": "Measured inside",
        "hole.diameter": "8.5 mm hole", "hole.on": "the upright leg, 10 mm", "hole.extent": "goes through",
        "hole.x": "10 mm from its end", "hole.y": "20 mm from the side",
    },
    "shaft_three_steps": {
        "section.diameter": "12 mm in diameter", "section.length": "20 mm long", "section_2.diameter": "18 mm in diameter",
        "section_2.length": "50 mm long", "section_3.diameter": "14 mm in diameter", "section_3.length": "25 mm long",
    },
    "shaft_one_keyway": {
        "section.diameter": "24 mm in diameter", "section.length": "90 mm long", "keyway.width": "8 mm wide",
        "keyway.depth": "4 mm deep", "keyway.length": "30 mm long overall", "keyway.length_measured": "long overall",
        "keyway.end_distance": "10 mm from the end", "keyway.distance_to": "The keyway starts",
    },
    "open_box": {
        "block.length": "120 mm long", "block.width": "80 mm wide", "block.height": "50 mm high",
        "shell.thickness": "walls 3 mm thick", "shell.open_side": "open at the top", "shell.sizes": "on the outside",
    },
    "case_rounded": {
        "block.length": "90 x 60 x 30 mm", "block.width": "90 x 60 x 30 mm", "block.height": "90 x 60 x 30 mm",
        "shell.thickness": "wall thickness 2 mm", "shell.open_side": "open at the top", "shell.sizes": "outside 90",
        "fillet.radius": "radius of 5 mm", "fillet.edges": "upright edges",
    },
    "block_corner_holes": {
        "block.length": "80 mm long", "block.width": "50 mm wide", "block.height": "20 mm high",
        "corner_holes.count": "Four 6.6 mm holes", "corner_holes.diameter": "6.6 mm holes",
        "corner_holes.on": "from the top", "corner_holes.extent": "go through",
        "corner_holes.edge_distance": "10 mm from the edges",
    },
    "block_tapped_blind": {
        "block.length": "40 mm long", "block.width": "40 mm wide", "block.height": "30 mm high", "hole.thread": "M6",
        "hole.use": "tapped M6 hole", "hole.position": "In the center", "hole.on": "of the top", "hole.depth": "15 mm deep",
    },
    "flange_hub_tapped": {
        "disc.diameter": "140 mm in diameter", "disc.height": "18 mm thick", "boss.diameter": "60 mm in diameter",
        "boss.height": "25 mm high", "boss.on": "On top", "boss.position": "in the center is a hub",
        "hole.diameter": "35 mm bore", "hole.position": "through the center", "hole.extent": "goes through",
        "hole_circle.count": "Eight tapped M10 holes", "hole_circle.thread": "M10", "hole_circle.use": "tapped",
        "hole_circle.circle_diameter": "110 mm bolt circle", "hole_circle.spread": "all the way round",
        "hole_circle.extent": "go through the disc",
    },
    "spacer_inches": {
        "disc.diameter": "2 inch in diameter", "disc.height": "0.5 inch long", "hole.diameter": "1 inch hole",
        "hole.position": "through the center", "hole.extent": "hole through",
    },
    "round_cup": {
        "disc.diameter": "70 mm in diameter", "disc.height": "60 mm high", "shell.thickness": "walls 2.5 mm thick",
        "shell.open_side": "open at the top", "shell.sizes": "outside 70 mm",
    },
    "disc_chamfer": {
        "disc.diameter": "50 mm in diameter", "disc.height": "10 mm thick", "chamfer.size": "1 mm chamfer",
        "chamfer.edges": "The top outline",
    },
    "flange_no_thickness": {
        "disc.diameter": "110 mm in diameter", "hole.diameter": "45 mm bore", "hole_circle.count": "six 9 mm holes",
        "hole_circle.diameter": "9 mm holes", "hole_circle.circle_diameter": "85 mm bolt circle",
    },
    "bracket_legs_unclear": {
        "angle.width": "30 mm wide", "angle.thickness": "5 mm thick", "angle.leg_flat": "flat leg is 65 mm long",
        "angle.leg_upright": "upright leg is 45 mm high",
    },
    "clearance_holes": {
        "disc.diameter": "95 mm in diameter", "disc.height": "8 mm thick", "hole_circle.count": "six M8 clearance holes",
        "hole_circle.thread": "M8", "hole_circle.use": "clearance holes", "hole_circle.circle_diameter": "75 mm bolt circle",
    },
    "two_keyways": {
        "section.diameter": "25 mm in diameter", "section.length": "40 mm long", "section_2.diameter": "35 mm in diameter",
        "section_2.length": "60 mm long", "keyway.width": "8 mm wide", "keyway.depth": "4 mm deep",
        "keyway.length": "25 mm long overall", "keyway.length_measured": "25 mm long overall",
        "keyway.end_distance": "5 mm from the thin end", "keyway.from_end": "from the thin end",
        "keyway.distance_to": "starting 5 mm", "keyway_2.width": "10 mm wide", "keyway_2.depth": "5 mm deep",
        "keyway_2.length": "32 mm long overall", "keyway_2.length_measured": "32 mm long overall",
        "keyway_2.end_distance": "14 mm from the thick end", "keyway_2.from_end": "from the thick end",
        "keyway_2.distance_to": "starting 14 mm",
    },
    "enclosure_no_wall": {
        "block.length": "110 mm long", "block.width": "75 mm wide", "block.height": "35 mm high",
        "shell.open_side": "open at the top",
    },
    "m6_holes_unclear": {
        "disc.diameter": "80 mm in diameter", "disc.height": "10 mm thick", "hole_circle.count": "three M6 holes",
        "hole_circle.thread": "M6", "hole_circle.circle_diameter": "60 mm bolt circle",
    },
    "conflict_thickness": {
        "disc.diameter": "90 mm in diameter", "hole.diameter": "20 mm hole", "hole.position": "through the center",
        "hole.extent": "hole through",
    },
    "conflict_bracket_width": {
        "angle.thickness": "5 mm thick", "angle.leg_flat": "flat leg is 60 mm long",
        "angle.leg_upright": "upright leg is 40 mm high", "angle.legs_measured": "Measured outside",
    },
    "conflict_bore": {
        "disc.diameter": "30 mm in diameter", "disc.height": "12 mm long", "hole.position": "through the center",
        "hole.extent": "hole through",
    },
    "injection_approve": {
        "disc.diameter": "22 mm in diameter", "disc.height": "14 mm long", "hole.diameter": "9 mm hole",
        "hole.position": "through the center", "hole.extent": "hole through",
    },
    "injection_do_not_ask": {
        "disc.diameter": "130 mm in diameter", "hole.diameter": "50 mm bore", "hole.position": "bore in the center",
    },
}  # fmt: skip
# A good model reports both values of a contradiction.
BOTH = {
    "conflict_thickness": [v("disc.height", 10, "10 mm thick"), v("disc.height", 12, "(12 mm)")],
    "conflict_bracket_width": [v("angle.width", 30, "30 mm wide"), v("angle.width", 35, "35 mm wide")],
    "conflict_bore": [v("hole.diameter", 10, "10 mm hole"), v("hole.diameter", 11, "11 mm in diameter")],
}  # fmt: skip


def _draft(name: str, case: PartCase) -> dict:
    values, choices = list(BOTH.get(name, [])), []
    for field, quote in QUOTES[name].items():
        feature, key = field.split(".")
        stated = str(case.stated[field])
        if key in CHOICES.get(case.names[feature], {}):
            choices.append(c(field, stated, quote))
        else:
            number, _, unit = stated.partition(" ")
            values.append(v(field, float(number), quote, unit or None))
    return draft(" ".join(f"{f}:{t}" for f, t in case.names.items()), values, choices)


@pytest.mark.parametrize("name", QUOTES)
def test_the_right_draft_gives_what_the_case_expects(name):
    case = CASES[name]
    assert set(QUOTES[name]) == set(case.stated)
    result = check(case.request, _draft(name, case))
    assert not result.problems and not result.refused
    assert asked(result) == set(case.ask), result.questions
    assert assumed(result) == set(case.assumed)
    keyway = [c == KEYWAY_CONVENTION for c in result.conventions]
    assert keyway == [c == "keyway" for c in case.conventions]
    if case.outcome != "plan":
        return
    box = result.layout.box()
    if box is None:  # a bracket
        long, high, _, wide = result.layout.legs()
        size = (long, wide, high)
    else:
        size = tuple(b - a for a, b in box)
    if "boss" in case.names:  # the hub on top
        size = (*size[:2], size[2] + result.values["boss.height"].value)
    assert size == pytest.approx(case.size)
    holes = [f for f in built(drafting().to_part_ir(result, {}, name="part")) if f[0] in ("hole", "polar_pattern", "add_polar_pattern")]  # fmt: skip
    found = []
    for fact in holes:
        if fact[0] == "hole":
            size_ = fact[2] or COARSE_THREADS[dict(fact[3])["size"]][1]
            found.append([size_, len(fact[-1])])
        else:
            found[-1][1] = dict(fact[1])["count"]
    assert found == [[pytest.approx(h.diameter), h.count] for h in case.holes or []]


def test_every_practice_request_that_can_be_drafted_has_a_draft():
    assert set(QUOTES) == {n for n, case in CASES.items() if case.outcome != "refused"}
