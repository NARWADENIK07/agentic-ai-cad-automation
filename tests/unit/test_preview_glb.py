"""F17: the GLB writer in the FreeCAD runtime, tested without FreeCAD."""

from __future__ import annotations

import math

import pytest
from glb_support import load_runtime, read_glb, vertex_bounds

runtime = load_runtime()


# a 120 x 80 x 10 box as 12 triangles (counter-clockwise seen from outside)
def box_triangles(x: float, y: float, z: float):
    p = {
        (i, j, k): (i * x, j * y, k * z) for i in (0, 1) for j in (0, 1) for k in (0, 1)
    }
    quads = [
        ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),
        ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
        ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
        ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
        ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
        ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
    ]
    tris = []
    for a, b, c, d in quads:
        tris += [(p[a], p[b], p[c]), (p[a], p[c], p[d])]
    return tris


def test_glb_container_and_bounds_match_the_vertices():
    tris = box_triangles(120, 80, 10)
    blob = runtime._glb_bytes(tris, [0, 0, 0], [120, 80, 10])
    glb = read_glb(blob)
    assert len(glb["positions"]) == 36 and len(glb["normals"]) == 36
    low, high = vertex_bounds(glb["positions"])
    assert low == pytest.approx([0, 0, 0], abs=1e-4) and high == pytest.approx(
        [120, 80, 10], abs=1e-4
    )
    accessor = glb["document"]["accessors"][0]
    assert accessor["min"] == [0, 0, 0] and accessor["max"] == [120, 80, 10]
    assert (
        glb["document"]["asset"]["extras"]["units"] == "mm"
        and glb["document"]["asset"]["extras"]["up"] == "Z"
    )


def test_normals_are_unit_length_and_point_outward():
    glb = read_glb(
        runtime._glb_bytes(box_triangles(10, 20, 30), [0, 0, 0], [10, 20, 30])
    )
    centre = (5, 10, 15)
    for position, normal in zip(glb["positions"], glb["normals"], strict=True):
        assert math.sqrt(sum(c * c for c in normal)) == pytest.approx(1, abs=1e-5)
        assert sum((position[i] - centre[i]) * normal[i] for i in range(3)) > 0
