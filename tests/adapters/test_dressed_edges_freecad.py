"""A size of a part is changed after its edges were rounded or chamfered. Marked ``freecad``.

Known bug, older than F38 session 2: a fillet or chamfer keeps FreeCAD's internal names of its edges and not the rule
that chose them. FreeCAD renames the edges along a pad when the pad changes, so the change is refused. The fix is to
choose the edges again by their rule after a change (F38 spec, session 3). Lengths in mm, volumes in mm^3.
"""

from __future__ import annotations

import math

import pytest

from tests.adapters.test_vocabulary_freecad import (
    change,
    mm,
    near,
    pad,
    part,  # noqa: F401  (the fixture)
    rect,
)

pytestmark = pytest.mark.freecad

TOP = {"normal": "+Z", "at": "max"}
UPRIGHT = {"kind": "parallel_to_axis", "axis": "Z"}
TOP_EDGES = {"kind": "face_normal", "normal": "+Z"}
# area that a 2 mm fillet or chamfer takes from one square corner
CORNER = {"fillet": 4 - math.pi, "chamfer": 2.0}


class EdgesLost(Exception):
    """The known bug, and nothing else: the change is refused because the fillet or chamfer lost its edges."""


def steps(kind, selector, *, width=40, length=20, lug=None):
    """A block of width x 40 x length, with a raised pad of 8 x 8 x lug on it if asked for; then the edges."""
    out = [rect("b", 0, 0, width, 40), pad("block", "b", length)]
    if lug is not None:
        out += [rect("s", 10, 10, 8, 8, on=TOP), pad("lug", "s", lug)]
    size = "radius" if kind == "fillet" else "size"
    out.append(("create_" + kind, {"feature_id": "edges", size: mm(2), "selector": selector}))  # fmt: skip
    return out


def volume(kind, *, width=40, length=20, lug=None):
    """By hand, for upright edges: each of the four corners of a pad loses ``CORNER`` over its whole length."""
    lost = 4 * CORNER[kind]
    return (width * 40 - lost) * length + (0 if lug is None else (64 - lost) * lug)


CASES = [
    pytest.param({}, change("block", "length", 25), {"length": 25}, id="block-length"),
    pytest.param({}, change("b", "b_w", 50), {"width": 50}, id="block-width"),
    pytest.param({"lug": 5}, change("lug", "length", 6), {"lug": 6}, id="raised-pad-length"),
    pytest.param({"lug": 5}, change("block", "length", 25), {"lug": 5, "length": 25}, id="block-under-raised-pad"),
]  # fmt: skip


@pytest.mark.xfail(
    strict=True,
    raises=EdgesLost,
    reason="known bug: upright edges are not chosen again after a change",
)
@pytest.mark.parametrize("kind", ["fillet", "chamfer"])
@pytest.mark.parametrize("before, step, after", CASES)
def test_a_size_can_be_changed_after_the_upright_edges_are_dressed(
    part,  # noqa: F811
    kind,
    before,
    step,
    after,
) -> None:
    source, _ = part.build(*steps(kind, UPRIGHT, **before))
    assert part.volume(source) == near(volume(kind, **before))
    name, result = part.step(*step, source)
    if not result.ok:
        assert part.volume(source) == near(volume(kind, **before))  # the source is as it was  # fmt: skip
        checks = result.error.details["validation"]["checks"]
        if [c["message"] for c in checks if c["status"] != "pass"] == ["invalid features: edges"]:  # fmt: skip
            raise EdgesLost(result.error.message)
    assert result.ok, result.error
    assert part.volume(name) == near(volume(kind, **after))


@pytest.mark.parametrize("kind", ["fillet", "chamfer"])
@pytest.mark.parametrize("before, step, after", CASES)
def test_a_size_can_be_changed_after_the_top_edges_are_dressed(
    part,  # noqa: F811
    kind,
    before,
    step,
    after,
) -> None:
    """These work today: the result has the volume of the same part made at the new size."""
    source, _ = part.build(*steps(kind, TOP_EDGES, **before))
    name, _ = part.build(step, source=source)
    fresh, _ = part.build(*steps(kind, TOP_EDGES, **after))
    assert part.volume(name) == near(part.volume(fresh))
