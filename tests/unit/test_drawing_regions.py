"""F33 stage (b): areas enclosed by drawn edges, and hatch lines. Hand values, no FreeCAD."""

from __future__ import annotations

import math

import pytest

from cad_engine.runtime import freecad_runtime
from engineering.drawing_engine.regions import (
    cell_points,
    enclosed_area,
    hatch_lines,
    loops_area,
)

GAP = 0.01


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


# Section of a 120 x 10 plate as TechDraw draws it: a blind hole (x 30..38, 6 deep) and a through hole
# (x 80..86). The rim edges behind the plane close both openings, so they are regions too.
PLATE = [
    [(0, 0), (80, 0)], [(80, 0), (86, 0)], [(86, 0), (120, 0)],
    [(0, 10), (30, 10)], [(30, 10), (38, 10)], [(38, 10), (80, 10)], [(80, 10), (86, 10)], [(86, 10), (120, 10)],
    [(0, 0), (0, 10)], [(120, 0), (120, 10)], [(80, 0), (80, 10)], [(86, 0), (86, 10)],
    [(30, 4), (30, 10)], [(38, 4), (38, 10)], [(30, 4), (38, 4)],
]  # fmt: skip


def test_plate_section_has_four_regions_and_two_are_material() -> None:
    area, regions = enclosed_area(PLATE, [(5, 5), (100, 5)], GAP)
    # Left part 80 x 10 less 8 x 6; right part 34 x 10; the two openings.
    assert regions == pytest.approx([752, 340, 60, 48])
    assert area == pytest.approx(752 + 340)


def test_one_point_is_enough_for_a_region_and_two_do_not_count_twice() -> None:
    one, _ = enclosed_area(PLATE, [(34, 2)], GAP)  # below the blind hole
    two, _ = enclosed_area(PLATE, [(34, 2), (5, 5)], GAP)
    assert one == two == pytest.approx(752)


def test_a_missing_wall_changes_the_area() -> None:
    # Without the wall at x = 80 the opening joins the material: 752 + 60.
    edges = [e for e in PLATE if e != [(80, 0), (80, 10)]]
    area, _ = enclosed_area(edges, [(5, 5)], GAP)
    assert area == pytest.approx(812)


def test_an_open_outline_encloses_nothing() -> None:
    edges = [e for e in PLATE if e != [(0, 0), (0, 10)]]
    area, regions = enclosed_area(edges, [(5, 5)], GAP)
    assert area is None and 752 not in [round(r) for r in regions]


def test_a_point_outside_every_edge_and_no_point_at_all_measure_nothing() -> None:
    assert enclosed_area(PLATE, [(-5, 5)], GAP)[0] is None
    assert enclosed_area(PLATE, [], GAP)[0] is None
    assert enclosed_area([], [(0, 0)], GAP)[0] is None


def test_a_rounding_gap_is_closed_and_a_real_gap_is_not() -> None:
    def outline(top_start):
        return [[(top_start, 10), (10, 10), (10, 0), (0, 0), (0, 10)]]

    assert enclosed_area(outline(0.005), [(5, 5)], GAP)[0] == pytest.approx(100)
    assert enclosed_area(outline(0.5), [(5, 5)], GAP)[0] is None


def test_a_ring_is_the_outer_area_less_the_inner() -> None:
    edges = [rect(0, 0, 20, 20), rect(5, 5, 15, 15)]
    assert enclosed_area(edges, [(1, 1)], GAP)[0] == pytest.approx(300)
    assert enclosed_area(edges, [(10, 10)], GAP)[0] == pytest.approx(100)


def test_sloping_and_round_edges() -> None:
    triangle = [[(0, 0), (12, 0), (3, 8), (0, 0)]]
    assert enclosed_area(triangle, [(4, 2)], GAP)[0] == pytest.approx(48)
    ring = [
        (5 * math.cos(t * math.pi / 90), 5 * math.sin(t * math.pi / 90))
        for t in range(181)
    ]
    ring[-1] = ring[0]
    assert enclosed_area([ring], [(0, 0.01)], GAP)[0] == pytest.approx(
        25 * math.pi, rel=1e-3
    )


def test_every_region_gets_a_cell_point() -> None:
    points = cell_points(PLATE)
    total = sum(enclosed_area(PLATE, points, GAP)[1])
    assert enclosed_area(PLATE, points, GAP)[0] == pytest.approx(total)
    assert total == pytest.approx(1200)


def test_the_runtime_copy_gives_the_same_points() -> None:
    """The FreeCAD runtime cannot import this package, so it has its own copy."""
    ring = [(9 * math.cos(t / 3), 7 * math.sin(t / 3)) for t in range(19)]
    ring.append(ring[0])
    for edges in (PLATE, [rect(0, 0, 20, 20), rect(5, 5, 15, 15)], [ring, *PLATE]):
        ours, theirs = (
            sorted(cell_points(edges)),
            sorted(freecad_runtime._cell_points(edges)),
        )
        assert len(ours) == len(theirs) > 0
        for a, b in zip(ours, theirs):
            assert a == pytest.approx(b)


def test_a_wall_counts_only_when_it_is_drawn_without_a_gap() -> None:
    drawn = freecad_runtime._drawn_between
    whole = [[(3, 0), (3, 20)]]
    split = [[(3, 0), (3, 8)], [(3, 20), (3, 8)]]
    gap = [[(3, 0), (3, 5)], [(3, 10), (3, 20)]]
    assert drawn(whole, (3, 0), (3, 10)) and drawn(split, (3, 0), (3, 20))
    assert not drawn(gap, (3, 0), (3, 10))  # both ends are drawn, the middle is not
    assert not drawn([[(0, 0), (6, 0)], [(0, 10), (6, 10)]], (3, 0), (3, 10))
    assert not drawn([], (3, 0), (3, 10))


def test_loops_area_subtracts_holes() -> None:
    outer = rect(0, 0, 10, 10)[:-1]
    hole = rect(2, 2, 4, 5)[:-1][::-1]
    assert loops_area([outer]) == pytest.approx(100)
    assert loops_area([outer, hole]) == pytest.approx(94)
    assert loops_area([]) == 0


def test_hatch_lines_are_at_45_degrees_and_stay_out_of_the_hole() -> None:
    outer, hole = rect(0, 0, 40, 30)[:-1], rect(10, 10, 20, 20)[:-1][::-1]
    lines = hatch_lines([outer, hole], 1.0)
    assert lines
    for (x0, y0), (x1, y1) in lines:
        assert x1 - x0 == pytest.approx(y1 - y0)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        assert 0 < mx < 40 and 0 < my < 30
        assert not (10 < mx < 20 and 10 < my < 20)
    # Lines 1 mm apart: their total length is close to the hatched area, 1200 - 100.
    assert sum(math.dist(a, b) for a, b in lines) == pytest.approx(1100, rel=0.01)
