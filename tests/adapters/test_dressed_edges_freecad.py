"""A size of a part is changed after its edges were rounded or chamfered. Marked ``freecad``.

FreeCAD renames the edges along a pad when the pad changes. So a fillet or chamfer keeps the rule that chose its
edges, and the edges are chosen again after every change (D-093). Another number of edges, or other edges, refuses the
change. Lengths in mm, volumes in mm^3.
"""

from __future__ import annotations

import math
import subprocess

import pytest

from common.errors import ErrorCode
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
    """The bug that was fixed with D-093: the change is refused because the fillet or chamfer lost its edges."""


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
    """These worked before D-093 too: the result has the volume of the same part made at the new size."""
    source, _ = part.build(*steps(kind, TOP_EDGES, **before))
    name, _ = part.build(step, source=source)
    fresh, _ = part.build(*steps(kind, TOP_EDGES, **after))
    assert part.volume(name) == near(part.volume(fresh))


# ------------------------------------------------------------- what is refused
WAY_OUT = "Nothing was saved. Go back to the revision before the rounding, change the size there, and round again."  # fmt: skip
BLOCK = steps("fillet", UPRIGHT)[:2]
HIGHER = change("block", "length", 25)


def dress(kind, selector):
    return steps(kind, selector)[-1]


def by_hand(part, source, *lines):  # noqa: F811
    """A copy of a document that a person changed in FreeCAD; ``o`` is the fillet or chamfer."""
    folder = part.folder / "documents"
    script, target = part.folder / "hand.py", folder / "hand.FCStd"
    script.write_text(
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        "o = doc.getObject('edges')\n"
        + "".join(line + "\n" for line in lines)
        + f"doc.recompute()\ndoc.saveAs({str(target)!r})\n",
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
    return "hand"


def refused(part, step, source, reason):  # noqa: F811
    """The change is refused with ``reason`` and the way out; nothing is saved and the source is as it was."""
    before = part.volume(source)
    files = {f.name for f in (part.folder / "documents").iterdir()}
    error = part.refused(step, source, ErrorCode.INVALID_OPERATION)
    assert {f.name for f in (part.folder / "documents").iterdir()} == files
    assert part.volume(source) == near(before)
    assert error.details["reason"] == reason and error.details["feature_id"] == "edges"
    assert error.message.endswith(" " + WAY_OUT)  # the complete sentence, not cut off
    return error


def test_another_number_of_edges_refuses_the_change(part) -> None:  # noqa: F811
    """A pad in the corner: 7 upright edges, one of them shared. As wide as the block it shares two: 6 edges."""
    source, data = part.build(
        *BLOCK,
        rect("s", 0, 0, 8, 8, on=TOP),
        pad("lug", "s", 5),
        dress("fillet", UPRIGHT),
    )
    assert data["matched_edge_count"] == 7
    error = refused(part, change("s", "s_w", 40), source, "edge_count_changed")
    assert (error.details["matched"], error.details["expected"]) == (6, 7)


def test_a_rule_that_finds_no_edges_refuses_the_change(part) -> None:  # noqa: F811
    """The arm grows past x = 40, so no point of the part is in the corner of its bounding box any more."""
    corner = {"kind": "bbox_corner", "x": "max", "y": "max", "z": "max"}
    source, data = part.build(
        *BLOCK, rect("s", 10, -10, 8, 12), pad("arm", "s", 10), dress("chamfer", corner)
    )
    assert data["matched_edge_count"] == 3
    error = refused(part, change("s", "s_w", 40), source, "edges_not_found")
    assert (error.details["matched"], error.details["expected"]) == (0, 3)


def test_a_rule_that_finds_other_edges_refuses_the_change(part) -> None:  # noqa: F811
    """A tower of 25 beside a block of 20. With a block of 30 the top edges are 4 again, but those of the block."""
    source, _ = part.build(
        *BLOCK,
        rect("s", 40, 0, 20, 40),
        pad("tower", "s", 25),
        dress("chamfer", TOP_EDGES),
    )
    refused(part, change("block", "length", 30), source, "edges_moved")
    name, _ = part.build(change("block", "length", 22), source=source)  # still lower
    # by hand: the chamfer stays on the tower, so only the block grows
    assert part.volume(name) == near(part.volume(source) + 40 * 40 * 2)


def test_a_part_without_a_stored_rule_stays_refused_with_the_way_out(part) -> None:  # noqa: F811
    """As a file from before D-093."""
    source, _ = part.build(*steps("fillet", UPRIGHT))
    old = by_hand(part, source, "o.removeProperty('CADStudioRule')")
    error = refused(part, HIGHER, old, "edge_rule_missing")
    assert error.message == (
        "The edges of 'edges' must be chosen again, but this part was rounded before the studio saved how. "
        + WAY_OUT
    )
    name, _ = part.build(change("edges", "radius", 3), source=old)  # needs no new edges
    assert part.volume(name) == near((1600 - 9 * CORNER["fillet"]) * 20)


def test_a_part_without_a_stored_rule_can_change_where_it_could_before(part) -> None:  # noqa: F811
    source, _ = part.build(*steps("fillet", TOP_EDGES))
    old = by_hand(part, source, "o.removeProperty('CADStudioRule')")
    name, _ = part.build(HIGHER, source=old)
    assert part.volume(name) == near(part.volume(source) + 40 * 40 * 5)


def test_edges_that_a_person_changed_in_freecad_are_not_put_back(part) -> None:  # noqa: F811
    source, _ = part.build(*steps("fillet", UPRIGHT))
    mine = by_hand(part, source, "o.Base = (o.Base[0], list(o.Base[1])[:2])")
    assert part.volume(mine) == near((1600 - 2 * CORNER["fillet"]) * 20)
    refused(part, HIGHER, mine, "edges_not_by_rule")


def test_what_was_made_after_the_rounding_survives_two_changes(part) -> None:  # noqa: F811
    hole = ("add_hole", {
        "feature_id": "h", "placement": {"face": "top"}, "diameter": mm(6), "through_all": True,
        "positions": [{"x": mm(20), "y": mm(20)}],
    })  # fmt: skip
    bevel = ("create_chamfer", {"feature_id": "bevel", "size": mm(1), "selector": TOP_EDGES})  # fmt: skip
    source, _ = part.build(*steps("fillet", UPRIGHT), hole, bevel)
    name, data = part.build(HIGHER, change("b", "b_w", 50), source=source)
    fresh, _ = part.build(*steps("fillet", UPRIGHT, width=50, length=25), hole, bevel)
    assert part.volume(name) == near(part.volume(fresh))
    checks = {c["id"]: c["measured"] for c in data["validation"]["checks"]}
    assert checks["edges_by_rule_edges"] == 4
    assert checks["edges_by_rule_bevel"] == 9  # 4 straight, 4 arcs, the rim of the hole
