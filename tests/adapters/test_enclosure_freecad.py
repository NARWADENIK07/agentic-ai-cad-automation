"""The enclosure with bosses and rounded edges, from CAD-IR 0.3 (F38 session 3, D-096). Marked ``freecad``.

Lengths in mm, volumes in mm^3. ``enclosure_volume`` is the hand calculation; for the values of the fixture:

* outside 100 x 70 less four corners of radius 6: 7000 - (4 - pi) 36 = 6969.10; times 40 = 278763.89
* inside 95 x 65 less four corners of radius 3.5: 6175 - (4 - pi) 12.25 = 6164.48; times 37.5 = 231168.19
* rounding of the bottom edge: section (1 - pi/4) 1.5^2 = 0.48285, pushed along 292 of straight edge and four quarter
  turns at 5.66493 from the middle of the corner = 158.18
* four bosses pi 4^2 25 = 5026.55; four holes pi 1.7^2 through floor and boss (27.5) = 998.70
Together 51465.38.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from cad_ir import loads
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import ErrorCode
from tests.adapters.test_edge_rules_freecad import exactly
from tests.adapters.test_vocabulary_freecad import (
    change,
    part,  # noqa: F401  (the fixture)
)

pytestmark = pytest.mark.freecad

PI = math.pi
ENCLOSURE = Path(__file__).resolve().parents[1] / "fixtures/cad_ir/enclosure.json"
FAILED = ErrorCode.GEOMETRY_VALIDATION_FAILED


def enclosure_volume(
    length=100, width=70, height=40, corner=6, wall=2.5, foot=1.5, boss=8, tall=25, hole=3.4
) -> float:  # fmt: skip
    outside = length * width - (4 - PI) * corner**2
    inside = (length - 2 * wall) * (width - 2 * wall) - (4 - PI) * (corner - wall) ** 2
    # what the rounding takes: its section, and how far the middle of that section is from the sharp edge
    section = (1 - PI / 4) * foot**2
    middle = foot * (10 - 3 * PI) / (12 - 3 * PI)
    straight = 2 * (length + width - 4 * corner)
    rounding = section * (straight + 2 * PI * (corner - middle))
    bosses = 4 * PI / 4 * boss**2 * tall
    holes = 4 * PI / 4 * hole**2 * (wall + tall)
    return outside * height - inside * (height - wall) - rounding + bosses - holes


@pytest.fixture
def enclosure(part):  # noqa: F811
    ir = loads(ENCLOSURE.read_text(encoding="utf-8"))
    steps = [(o.operation, o.params) for o in translate_to_operations(ir).operations]
    name, _ = part.build(*steps)
    return part, name


def test_the_enclosure_from_cad_ir_measures_as_designed(enclosure) -> None:
    part, name = enclosure  # noqa: F811
    body = part.look(name)["body"]
    assert enclosure_volume() == pytest.approx(51465.380, abs=0.001)
    assert body["volume_mm3"] == exactly(enclosure_volume())
    assert body["solid_count"] == 1
    assert body["bounding_box_mm"]["size"] == [exactly(100), exactly(70), exactly(40)]
    centers = sorted(tuple(round(c, 3) for c in h["center_mm"][:2]) for h in body["holes"])  # fmt: skip
    assert centers == [(12, 12), (12, 58), (88, 12), (88, 58)]
    assert [h["diameter_mm"] for h in body["holes"]] == [exactly(3.4)] * 4


CHANGES = {
    "length": ([("outline", "length", 120)], {"length": 120}),
    "width": ([("outline", "width", 90)], {"width": 90}),
    "height": ([("block", "length", 50)], {"height": 50}),
    "corner": ([("corners", "radius", 8)], {"corner": 8}),
    "wall": ([("case", "thickness", 3)], {"wall": 3}),
    "foot": ([("foot", "radius", 2)], {"foot": 2}),
    "boss diameter": ([("bosses", "diameter", 10)], {"boss": 10}),
    "boss height": ([("bosses", "height", 30)], {"tall": 30}),
    "hole": ([("screws", "diameter", 4)], {"hole": 4}),
    "several": (
        [("case", "thickness", 2), ("block", "length", 30), ("bosses", "height", 15)],
        {"wall": 2, "height": 30, "tall": 15},
    ),
}


@pytest.mark.parametrize("case", CHANGES)
def test_the_enclosure_is_built_again_after_a_change(enclosure, case) -> None:
    part, name = enclosure  # noqa: F811
    steps, wanted = CHANGES[case]
    done, _ = part.build(*(change(*s) for s in steps), source=name)
    assert part.volume(done) == exactly(enclosure_volume(**wanted))


REFUSED = {
    # nothing is left of a corner of radius 6 inside a wall of 6
    "wall as thick as the corner": (("case", "thickness", 6), "walls_meet"),
    # a corner of radius 2 has no inside with a wall of 2.5
    "corner smaller than the wall": (("corners", "radius", 2), "walls_meet"),
    # the bosses stand at y = 58; the floor ends at 57.5
    "bosses beside the floor": (("outline", "width", 60), "boss_runs_off"),
    # radius 10 at 12 from the side reaches into the wall
    "bosses in the wall": (("bosses", "diameter", 20), "boss_runs_off"),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_change_that_spoils_the_enclosure_is_refused(enclosure, case) -> None:
    part, name = enclosure  # noqa: F811
    step, reason = REFUSED[case]
    error = part.refused(change(*step), name, FAILED)
    assert error.details["reason"] == reason
    assert len(error.message) < 300
    assert part.volume(name) == exactly(enclosure_volume())  # untouched
