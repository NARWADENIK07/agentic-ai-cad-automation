"""F39 step 3: what a finished whole part has to measure, worked out from the checked draft. No model, no CAD.

The expected numbers come from elsewhere: the hand-worked practice cases, the volumes that earlier features proved in
FreeCAD (``test_patterns_freecad.py``, ``test_enclosure_freecad.py``), or a calculation written next to the test. mm, mm^3.
"""

from __future__ import annotations

import importlib
import math
from typing import Any

import pytest
from drafting_support import GOOD, c, check, draft, v
from test_practice_drafts import CASES, _draft

PI = math.pi
PLANNED = [n for n, case in CASES.items() if case.outcome == "plan"]


def measures(part: Any) -> Any:
    return importlib.import_module("agent_core.drafting.measures").measures(part)


def of(request: str, answer: dict[str, Any]) -> Any:
    found = check(request, answer)
    assert not found.problems and not found.refused and not found.questions, found
    return measures(found.layout)


def holes(found: Any) -> list[tuple]:
    return sorted((h.diameter, h.axis, h.at, h.depth) for h in found.holes)


def same(found: Any, *wanted: tuple) -> None:
    got = holes(found)
    assert len(got) == len(wanted), got
    for (d, axis, at, depth), (d2, axis2, at2, depth2) in zip(got, sorted(wanted), strict=True):  # fmt: skip
        assert (axis, d, depth) == (axis2, pytest.approx(d2), pytest.approx(depth2))
        assert at == pytest.approx(at2, abs=1e-6)


# ---- the practice cases, worked out by hand before any prompt existed --------------------------------
@pytest.mark.parametrize("name", PLANNED)
def test_a_practice_part_measures_what_was_worked_out_by_hand(name):
    case = CASES[name]
    found = measures(check(case.request, _draft(name, case)).layout)
    assert found.size == pytest.approx(case.size)
    assert found.volume == pytest.approx(case.volume_mm3, rel=1e-6)
    drilled = [h for h in found.holes if not h.hollow]
    sizes: dict[float, int] = {}
    for h in drilled:
        sizes[round(h.diameter, 6)] = sizes.get(round(h.diameter, 6), 0) + 1
    wanted: dict[float, int] = {}
    for h in case.holes or []:
        wanted[h.diameter] = wanted.get(h.diameter, 0) + h.count
    assert sizes == wanted


# ---- the reference parts, with the volumes that FreeCAD has measured ---------------------------------
def test_the_enclosure_has_the_volume_that_freecad_measured():
    found = of(*GOOD["enclosure"])
    assert found.size == pytest.approx((100, 70, 40))
    assert found.volume == pytest.approx(51465.380, abs=0.001)
    at = [(12, 12), (88, 12), (12, 58), (88, 58)]
    same(found, *[(3.4, "Z", (x, y, 0), 27.5) for x, y in at])


def test_the_flange_has_three_hole_sizes():
    found = of(*GOOD["flange"])
    drill = 6.8  # M8
    solid = PI * (60**2 * 16 + 25**2 * 20)
    removed = PI * (15**2 * 36 + (18**2 - 15**2) * 5 + 6 * (drill / 2) ** 2 * 16)
    assert found.size == pytest.approx((120, 120, 36))
    assert found.volume == pytest.approx(solid - removed)
    ring = [(45 * math.cos(i * PI / 3), 45 * math.sin(i * PI / 3), 0) for i in range(6)]  # fmt: skip
    same(
        found,
        (30, "Z", (0, 0, 0), 31),
        (36, "Z", (0, 0, 31), 5),
        *[(drill, "Z", at, 16) for at in ring],
    )


def test_the_shaft_has_no_hole_and_loses_its_keyway():
    found = of(*GOOD["shaft"])
    steps = PI * (100 * 30 + 225 * 40)
    assert found.holes == [] and found.size == pytest.approx((30, 30, 70))
    strips, n = 0.0, 20_000  # as strips along the shaft
    for i in range(n):
        x = -3 + (i + 0.5) * 6 / n
        long = 20 + 2 * math.sqrt(9 - x * x)
        strips += long * (math.sqrt(225 - x * x) - 11) * 6 / n
    assert found.volume == pytest.approx(steps - strips, rel=1e-7)


def test_the_bracket_has_one_hole_in_each_leg():
    found = of(*GOOD["bracket"])
    assert found.size == pytest.approx((60, 30, 40))
    assert found.volume == pytest.approx((60 * 5 + 35 * 5) * 30 - PI * 5 * (4.5**2 + 3.5**2))  # fmt: skip
    same(found, (9, "Z", (40, 15, 0), 5), (7, "X", (0, 14, 28), 5))


# ---- holes in upright walls ----------------------------------------------------------------------------
BOX = "Box, outside 100 mm long, 60 mm wide and 40 mm high, open at the top, walls 2 mm thick."


def box_with(words: str, features: str, values: list, choices: list) -> Any:
    return of(
        f"{BOX} {words}",
        draft(
            f"base:block case:shell {features}",
            [
                v("base.length", 100, "100 mm long"), v("base.width", 60, "60 mm wide"),
                v("base.height", 40, "40 mm high"), v("case.thickness", 2, "walls 2 mm thick"), *values,
            ],
            [c("case.open_side", "top", "open at the top"), c("case.sizes", "outside", "outside 100 mm long"), *choices],
        ),
    )  # fmt: skip


SHELL = 100 * 60 * 40 - 96 * 56 * 38


def test_a_hole_through_one_wall_and_one_through_both():
    one = box_with(
        "A 10 mm hole in the center of the front, through that wall only.",
        "h:hole",
        [v("h.diameter", 10, "10 mm hole")],
        [
            c("h.on", "front", "of the front"), c("h.position", "center", "in the center of the front"),
            c("h.extent", "one_wall", "through that wall only"),
        ],
    )  # fmt: skip
    same(one, (10, "Y", (50, 0, 20), 2))
    assert one.volume == pytest.approx(SHELL - PI * 25 * 2)
    both = box_with(
        "A 10 mm hole in the center of the left goes all the way through both walls.",
        "h:hole",
        [v("h.diameter", 10, "10 mm hole")],
        [
            c("h.on", "left", "of the left"), c("h.position", "center", "in the center of the left"),
            c("h.extent", "through", "all the way through"),
        ],
    )  # fmt: skip
    same(both, (10, "X", (0, 30, 20), 2), (10, "X", (98, 30, 20), 2))
    assert both.volume == pytest.approx(SHELL - 2 * PI * 25 * 2)


def test_the_hollow_of_a_round_cup_counts_as_a_bore():
    """An inspection reports each full round wall that looks inward, so the cavity has to be expected."""
    name = next(n for n in PLANNED if CASES[n].features == ["disc", "shell"])
    found = measures(check(CASES[name].request, _draft(name, CASES[name])).layout)
    assert [(h.diameter, h.axis, h.depth, h.hollow) for h in found.holes] == [
        (pytest.approx(65), "Z", pytest.approx(57.5), True)
    ]


def solid_block(words: str, features: str, values: list, choices: list) -> Any:
    return of(
        f"Block 80 mm long, 50 mm wide and 20 mm high. {words}",
        draft(
            f"base:block {features}",
            [
                v("base.length", 80, "80 mm long"), v("base.width", 50, "50 mm wide"),
                v("base.height", 20, "20 mm high"), *values,
            ],
            choices,
        ),
    )  # fmt: skip


FRONT = [
    c("f.on", "front", "of the front"), c("f.position", "center", "in the center of the front"),
    c("f.extent", "through", "goes through"),
]  # fmt: skip


def test_two_holes_that_cross_are_not_worked_out():
    """The crossing splits the walls of the holes. Nobody stated how, so nothing is expected."""
    found = solid_block(
        "A 6 mm hole in the center of the front goes through. In the center of the top is an 8 mm hole, all the way through.",
        "f:hole t:hole",
        [v("f.diameter", 6, "6 mm hole"), v("t.diameter", 8, "8 mm hole")],
        [
            *FRONT, c("t.on", "top", "of the top"), c("t.position", "center", "In the center of the top"),
            c("t.extent", "through", "all the way through"),
        ],
    )  # fmt: skip
    assert found.holes is None and found.volume is None
    assert found.size == pytest.approx((80, 50, 20))


def test_a_blind_hole_that_stops_before_the_other_one_is_worked_out():
    found = solid_block(
        "A 6 mm hole in the center of the front goes through. In the center of the top is an 8 mm hole, 5 mm deep.",
        "f:hole t:hole",
        [v("f.diameter", 6, "6 mm hole"), v("t.diameter", 8, "8 mm hole"), v("t.depth", 5, "5 mm deep")],
        [*FRONT, c("t.on", "top", "of the top"), c("t.position", "center", "In the center of the top")],
    )  # fmt: skip
    same(found, (6, "Y", (40, 0, 10), 50), (8, "Z", (40, 25, 15), 5))
    assert found.volume == pytest.approx(80000 - PI * (9 * 50 + 16 * 5))


def test_a_countersink_takes_a_cone():
    found = solid_block(
        "In the center of the top is a 6 mm hole through, with a countersink of 12 mm and 90 degrees.",
        "t:hole",
        [
            v("t.diameter", 6, "6 mm hole"), v("t.countersink_diameter", 12, "countersink of 12 mm"),
            v("t.countersink_angle", 90, "90 degrees", "degrees"),
        ],
        [
            c("t.on", "top", "of the top"), c("t.position", "center", "In the center of the top"),
            c("t.extent", "through", "through"),
        ],
    )  # fmt: skip
    same(found, (6, "Z", (40, 25, 0), 17))
    assert found.volume == pytest.approx(80000 - PI * 9 * 17 - PI * 3 / 3 * (36 + 18 + 9))  # fmt: skip


# ---- rounded and cut edges ----------------------------------------------------------------------------
def test_a_rounded_top_outline_with_sharp_corners():
    """Layer by layer: at each height the outline is smaller by the same distance on all four sides."""
    found = solid_block(
        "The outline of the top is rounded with a radius of 3 mm.",
        "e:fillet",
        [v("e.radius", 3, "radius of 3 mm")],
        [c("e.edges", "top_outline", "outline of the top")],
    )
    n, lost = 200_000, 0.0
    for i in range(n):
        d = 3 - math.sqrt(9 - (3 - (i + 0.5) * 3 / n) ** 2)
        lost += (80 * 50 - (80 - 2 * d) * (50 - 2 * d)) * 3 / n
    assert found.volume == pytest.approx(80000 - lost, rel=1e-7)
    assert found.size == pytest.approx((80, 50, 20)) and found.holes == []


def test_a_hole_in_a_rounded_edge_is_not_worked_out():
    found = solid_block(
        "The outline of the top is rounded with a radius of 3 mm. An 8 mm hole goes through the top, at (6, 25) mm "
        "from the left front corner.",
        "e:fillet t:hole",
        [
            v("e.radius", 3, "radius of 3 mm"), v("t.diameter", 8, "8 mm hole"),
            v("t.x", 6, "(6, 25)"), v("t.y", 25, "(6, 25)"),
        ],
        [
            c("e.edges", "top_outline", "outline of the top"), c("t.on", "top", "through the top"),
            c("t.extent", "through", "goes through"), c("t.position", "from_corner", "from the left front corner"),
        ],
    )  # fmt: skip
    assert found.holes is None and found.volume is None


def test_a_missing_size_gives_no_number():
    request, answer = GOOD["spacer"]
    answer = {**answer, "values": [i for i in answer["values"] if i["key"] != "height"]}
    found = measures(check(request.replace(" and 15 mm long", ""), answer).layout)
    assert (found.size, found.holes, found.volume) == (None, None, None)


def test_rounded_upright_edges_beside_an_open_side_are_not_worked_out():
    """How the hollow ends at that opening is not settled by the request."""
    found = of(
        "Box, outside 100 mm long, 60 mm wide and 40 mm high, open at the left, walls 2 mm thick. The upright edges are "
        "rounded with a radius of 6 mm.",
        draft(
            "base:block case:shell e:fillet",
            [
                v("base.length", 100, "100 mm long"), v("base.width", 60, "60 mm wide"),
                v("base.height", 40, "40 mm high"), v("case.thickness", 2, "walls 2 mm thick"),
                v("e.radius", 6, "radius of 6 mm"),
            ],
            [
                c("case.open_side", "left", "open at the left"), c("case.sizes", "outside", "outside 100 mm long"),
                c("e.edges", "upright", "upright edges"),
            ],
        ),
    )  # fmt: skip
    assert found.holes is None and found.volume is None
    assert found.size == pytest.approx((100, 60, 40))
