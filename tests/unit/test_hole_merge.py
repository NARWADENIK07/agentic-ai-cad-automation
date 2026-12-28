"""CH-2 (D-089): separate bores on one axis are separate holes, for everything that reads the hole list.

Hand values. The measurement on real solids is tested in ``tests/adapters/test_hole_position_freecad.py`` and
``tests/adapters/test_hole_merge_freecad.py``.
"""

from __future__ import annotations

import math

import pytest

from cad_engine.runtime import freecad_runtime
from common.config import Tolerances
from engineering.change_intelligence.compare import hole_deltas
from engineering.drawing_engine.plan import (
    SAME_CIRCLE,
    plan_dimensions,
    plan_feature_dimensions,
    plan_grouped_dimensions,
)
from tests.unit.test_drawing_engine import plate
from tests.unit.test_rule_packs import by_rule, run

TURN = 2 * math.pi
BOTH = ("+z", "-z")


def bore(x, y, z, depth, d=6.0, seen=BOTH):
    hole = {"diameter_mm": d, "center_mm": [x, y, z], "axis": [0, 0, 1], "depth_mm": depth}  # fmt: skip
    return hole if seen is None else {**hole, "visible_from": list(seen)}


@pytest.mark.parametrize(
    ("walls", "bores"),
    [
        ([(0, 5, TURN), (15, 25, TURN)], [(0, 5), (15, 25)]),
        ([(15, 25, TURN), (0, 5, TURN)], [(0, 5), (15, 25)]),
        ([(0, 4, TURN), (4, 10, TURN)], [(0, 10)]),
        ([(0, 10, TURN / 2), (0, 10, TURN / 2)], [(0, 10)]),
        ([(0, 4, TURN), (4.05, 10, TURN)], [(0, 10)]),  # the limit of 0.05 mm
        ([(0, 4, TURN), (4.06, 10, TURN)], [(0, 4), (4.06, 10)]),
        ([(0, 5, TURN / 2), (15, 25, TURN / 2)], []),  # two half grooves: no hole
        ([(0, 5, TURN / 2), (15, 25, TURN)], [(15, 25)]),
    ],
)
def test_walls_that_touch_are_one_bore(walls, bores) -> None:
    assert freecad_runtime._bores_of(walls) == bores


@pytest.mark.parametrize(
    ("hole", "inside"),
    [
        (bore(10, 10, 0, 25), True),
        (bore(10, 10, 15, 10), True),
        (bore(10, 10, 0, 26), False),
        (bore(10, 10, -1, 5), False),
        (bore(10.1, 10, 0, 5), False),
        (bore(10, 10, 0, 5, d=8), False),
        ({**bore(10, 10, 0, 5), "axis": [1, 0, 0]}, False),
    ],
)
def test_a_piece_of_an_older_bore_is_not_new(hole, inside) -> None:
    assert freecad_runtime._bore_inside(hole, bore(10, 10, 0, 25), 0.01) is inside


@pytest.mark.parametrize(
    "planner", [plan_dimensions, plan_grouped_dimensions, plan_feature_dimensions]
)
def test_one_circle_gets_one_set_of_dimensions(planner) -> None:
    holes = [bore(x, 20, 0, 5) for x in (20, 60)] + [
        bore(x, 20, 15, 10) for x in (20, 60)
    ]
    plan = planner(plate(holes), ["front", "top"])
    used = {d.hole_index for d in plan.dimensions if d.hole_index is not None}
    assert used <= {0, 1}
    groups = [d.hole_indexes for d in plan.dimensions if d.kind == "diameter" and d.hole_indexes]  # fmt: skip
    assert groups in ([], [[0, 1]])
    same = [s.id for s in plan.skipped if s.reason == SAME_CIRCLE]
    assert same == ["hole_2", "hole_3"]


def test_the_visible_bore_is_dimensioned_when_the_first_is_hidden() -> None:
    holes = [bore(30, 20, 0, 3, seen=["-z"]), bore(30, 20, 21, 4, seen=["+z"])]
    plan = plan_grouped_dimensions(plate(holes), ["top"])
    assert {d.hole_index for d in plan.dimensions if d.kind != "length"} == {1}
    (skipped,) = [s for s in plan.skipped if s.id == "hole_0"]
    assert skipped.reason.startswith("hidden: ")


def test_a_counterbore_is_still_two_circles() -> None:
    holes = [bore(30, 20, 0, 5), bore(30, 20, 5, 5, d=12)]
    plan = plan_dimensions(plate(holes), ["top"])
    assert [d.expected_mm for d in plan.dimensions if d.kind == "diameter"] == [6, 12]


def test_second_bores_beyond_the_limit_do_not_spoil_the_count() -> None:
    """20 holes through two flanges of equal thickness are 40 bores; 8 of them lie beyond the limit of 32."""
    at = [(5 + 5 * k, 20) for k in range(20)]
    holes = [bore(x, y, 0, 5) for x, y in at] + [bore(x, y, 15, 5) for x, y in at]
    for h in holes[32:]:
        del h["visible_from"]
    plan = plan_grouped_dimensions(plate(holes), ["top"])
    (callout,) = [d for d in plan.dimensions if d.kind == "diameter"]
    assert callout.count == 20
    assert {s.reason for s in plan.skipped if s.id.startswith("hole_")} == {SAME_CIRCLE}
    # A further hole somewhere else still counts.
    more = plan_grouped_dimensions(plate([*holes, bore(60, 60, 0, 5, seen=None)]), ["top"])  # fmt: skip
    assert not [d for d in more.dimensions if d.kind == "diameter"]


def test_spacing_leaves_out_bores_on_one_axis() -> None:
    (alone,) = by_rule(run([(60, 40, 8), (60, 40, 8)]), "hole_spacing")
    assert alone["status"] == "pass" and alone["applicable"] is False
    (found,) = by_rule(run([(20, 40, 8), (60, 40, 8), (20, 40, 8)]), "hole_spacing")
    assert found["status"] == "pass" and found["measured"] == pytest.approx(32)


def _flags(before, after):
    deltas = hole_deltas(
        {"body": {"holes": before}}, {"body": {"holes": after}}, Tolerances()
    )
    return [(d.before and d.before.center_mm[2], d.flags) for d in deltas]


def test_bores_on_one_axis_are_matched_by_height() -> None:
    low, high = bore(30, 20, 0, 5), bore(30, 20, 15, 10)
    assert _flags([low, high], [high, low]) == [(0, []), (15, [])]
    assert _flags([low, high], [high]) == [(0, ["lost"]), (15, [])]
    assert _flags([low, high], [low]) == [(0, []), (15, ["lost"])]
    assert _flags([low], [high, low]) == [(0, []), (None, ["new"])]
    assert _flags([low, high], [low, bore(30, 20, 18, 7)]) == [(0, []), (15, ["moved"])]
