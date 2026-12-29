"""Edges of a fillet or chamfer chosen by one face or by a loop of it (F38 session 3, D-094). Marked ``freecad``.

Each volume is worked out by hand in the comment above it. Lengths in mm, volumes in mm^3.

The block is 60 x 40 x 20 = 48000. What a chamfer of size 1 takes away:

* all four edges of a flat face a x b, with mitred corners: a*b*1 - integral over t = 0..1 of (a - 2t)(b - 2t)
  = (a + b) - 4/3. Top face 60 x 40: 100 - 4/3 = 98.6667. Side face 40 x 20: 60 - 4/3 = 58.6667.
* the rim of a round hole of radius r: a cone less its core = pi * integral over t = 0..1 of ((r + t)^2 - r^2)
  = pi * (r + 1/3). r = 4: 13.6136. r = 3: 10.4720.
"""

from __future__ import annotations

import math
import subprocess

import pytest

from common.errors import ErrorCode
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    change,
    mm,
    pad,
    part,  # noqa: F401  (the fixture)
    pocket,
    pt,
    rect,
)

pytestmark = pytest.mark.freecad

TOP = {"normal": "+Z", "at": "max"}
WAY_OUT = "Nothing was saved. Go back to the revision before the rounding, change the size there, and round again."  # fmt: skip


def exactly(value):
    return pytest.approx(value, abs=0.01)


def flat(a, b):
    return (a + b) - 4 / 3


def rim(r):
    return math.pi * (r + 1 / 3)


def face(on=TOP, **over):
    return {"kind": "face", "on": on, **over}


def outer(on=TOP, **over):
    return {"kind": "loop", "on": on, "loop": "outer", **over}


def inner(diameter, on=TOP, **over):
    return {"kind": "loop", "on": on, "loop": "inner", "diameter": mm(diameter), **over}


def bevel(selector):
    return ("create_chamfer", {"feature_id": "edges", "size": mm(1), "selector": selector})  # fmt: skip


def drill(fid, diameter, *points):
    return ("add_hole", {
        "feature_id": fid, "placement": {"face": "top"}, "diameter": mm(diameter), "through_all": True,
        "positions": [{"x": mm(x), "y": mm(y)} for x, y in points],
    })  # fmt: skip


PLATE = (*BLOCK, drill("big", 8, (15, 20), (45, 20)), drill("small", 6, (30, 20)))
# 48000 less two bores of radius 4 and one of radius 3, 20 deep: 48000 - 20 * pi * (16 + 16 + 9) = 45423.89
PLATE_VOLUME = 48000 - 20 * math.pi * 41


@pytest.mark.parametrize(
    "selector, count, removed",
    [
        # 4 straight edges and 3 rims: 98.6667 + 2 * 13.6136 + 10.4720 = 136.3658
        pytest.param(face(), 7, flat(60, 40) + 2 * rim(4) + rim(3), id="face"),
        # the outline alone: 98.6667
        pytest.param(outer(), 4, flat(60, 40), id="outer-loop"),
        # one rim of radius 3: 10.4720
        pytest.param(inner(6), 1, rim(3), id="inner-loop"),
        # the request itself says two: 2 * 13.6136 = 27.2271
        pytest.param(inner(8, expected_count=2), 2, 2 * rim(4), id="two-inner-loops"),
        # the side face at x = 0 is 40 x 20: 58.6667
        pytest.param(outer({"normal": "-X", "at": "max"}), 4, flat(40, 20), id="side"),
        # the bottom face, by its height: 98.6667
        pytest.param(outer({"normal": "-Z", "at": {"offset": mm(0)}}), 4, flat(60, 40), id="bottom-by-height"),
    ],
)  # fmt: skip
def test_edges_by_face_and_by_loop(part, selector, count, removed) -> None:  # noqa: F811
    name, data = part.build(*PLATE, bevel(selector))
    assert data["matched_edge_count"] == count
    assert part.volume(name) == exactly(PLATE_VOLUME - removed)


def test_a_fillet_on_the_loop_of_a_round_boss(part) -> None:  # noqa: F811
    """A boss of radius 10 and height 10, its top edge rounded with 2.

    Between the corner and the arc lies an area of 4 - pi = 0.8584; its centroid is 2 * (10 - 3 pi) / (12 - 3 pi)
    = 0.4467 from each side. Turned about the axis (Pappus): 2 pi * (10 - 0.4467) * 0.8584 = 51.526.
    """
    area, inset = 4 - math.pi, 2 * (10 - 3 * math.pi) / (12 - 3 * math.pi)
    removed = 2 * math.pi * (10 - inset) * area
    round_boss = ("add_boss", {"feature_id": "b", "on": TOP, "diameter": mm(20), "height": mm(10),
                               "positions": [{"x": mm(20), "y": mm(20)}]})  # fmt: skip
    fillet = ("create_fillet", {"feature_id": "edges", "radius": mm(2), "selector": outer()})  # fmt: skip
    name, data = part.build(*BLOCK, round_boss, fillet)
    assert data["matched_edge_count"] == 1
    assert part.volume(name) == exactly(48000 + 1000 * math.pi - removed)


def test_a_round_loop_of_two_arcs_is_one_loop(part) -> None:  # noqa: F811
    """A round pocket of radius 4, 5 deep, drawn as two half circles: 48000 - 80 pi - 13.6136 = 47735.06."""
    arcs = [
        {"type": "arc", "via": pt(20, 24), "end": pt(16, 20)},
        {"type": "arc", "via": pt(20, 16), "end": pt(24, 20)},
    ]
    sketch = ("create_sketch", {"sketch_id": "s", "on": TOP, "geometry": [
        {"type": "polyline", "start": pt(24, 20), "segments": arcs}]})  # fmt: skip
    name, data = part.build(*BLOCK, sketch, pocket("p", "s", 5), bevel(inner(8)))
    assert data["matched_edge_count"] in (1, 2)
    assert part.volume(name) == exactly(48000 - 80 * math.pi - rim(4))


# ------------------------------------------------------------- refused when it is made
LUGS = (
    *BLOCK,
    rect("sa", 5, 5, 10, 10, on=TOP),
    pad("a", "sa", 5),
    rect("sb", 30, 5, 10, 10, on={"normal": "+Z", "at": {"offset": mm(20)}}),
)


def refused(part, step, source, reason, **details):  # noqa: F811
    """Refused with ``reason``; nothing is saved and the source is as it was."""
    before = part.volume(source)
    files = {f.name for f in (part.folder / "documents").iterdir()}
    error = part.refused(step, source, ErrorCode.INVALID_OPERATION)
    assert {f.name for f in (part.folder / "documents").iterdir()} == files
    assert part.volume(source) == exactly(before)
    found = {k: error.details.get(k) for k in ("reason", "feature_id", *details)}
    assert found == {"reason": reason, "feature_id": "edges", **details}
    assert len(error.message) < 300 and error.message.endswith(".")
    return error


@pytest.mark.parametrize(
    "steps, selector, reason, matched, words",
    [
        # two pads of the same height, 20 + 5: two top faces at z = 25
        pytest.param((*LUGS, pad("b", "sb", 5)), face(), "face_not_unique", 2, "none is picked", id="two-faces"),
        pytest.param((*LUGS, pad("b", "sb", 5)), outer(), "face_not_unique", 2, "none is picked", id="loop-two-faces"),
        # no face lies at z = 7
        pytest.param(BLOCK, face({"normal": "+Z", "at": {"offset": mm(7)}}), "face_not_found", 0, "no face", id="no-face"),
        # two rims of diameter 8, and the request does not say two
        pytest.param(PLATE, inner(8), "loop_not_unique", 2, "none is picked", id="two-loops"),
        # the holes have 8 and 6
        pytest.param(PLATE, inner(7), "loop_not_found", 0, "no round inner loop", id="no-loop"),
        # a square opening of 8 x 8 is no round loop of diameter 8
        pytest.param((*BLOCK, rect("s", 10, 10, 8, 8, on=TOP), pocket("p", "s", 5)), inner(8),
                     "loop_not_found", 0, "no round inner loop", id="square-opening"),
    ],
)  # fmt: skip
def test_a_rule_that_does_not_find_one_thing_is_refused(
    part,  # noqa: F811
    steps,
    selector,
    reason,
    matched,
    words,
) -> None:
    source, _ = part.build(*steps)
    error = refused(part, bevel(selector), source, reason, matched=matched)
    assert words in error.message


def test_the_count_in_the_request_must_be_right(part) -> None:  # noqa: F811
    """Two rims of diameter 8; the request says three."""
    source, _ = part.build(*PLATE)
    error = part.refused(bevel(inner(8, expected_count=3)), source)
    assert (error.details["matched"], error.details["expected"]) == (2, 3)


# ------------------------------------------------------------- after a change
@pytest.mark.parametrize(
    "selector, step, volume",
    [
        # 25 high: 60 * 40 * 25 - 25 * 41 pi - 98.6667 = 56681.19
        pytest.param(outer(), change("block", "length", 25), 60000 - 25 * 41 * math.pi - flat(60, 40), id="outer-higher"),
        # 70 wide: 70 * 40 * 20 - 20 * 41 pi - (110 - 4/3) = 53315.23
        pytest.param(outer(), change("base", "base_w", 70), 56000 - 20 * 41 * math.pi - flat(70, 40), id="outer-wider"),
        # 25 high, one rim of radius 3
        pytest.param(inner(6), change("block", "length", 25), 60000 - 25 * 41 * math.pi - rim(3), id="rim-higher"),
        # the holes of 8 become 9; the rim of the 6 mm hole is not touched: 48000 - 20 pi (2 * 4.5^2 + 9) - 10.4720
        pytest.param(inner(6), change("big", "diameter", 9), 48000 - 20 * math.pi * 49.5 - rim(3), id="rim-beside"),
        # all 7 edges, 25 high
        pytest.param(face(), change("block", "length", 25),
                     60000 - 25 * 41 * math.pi - flat(60, 40) - 2 * rim(4) - rim(3), id="face-higher"),
    ],
)  # fmt: skip
def test_the_edges_are_chosen_again_after_a_change(
    part,  # noqa: F811
    selector,
    step,
    volume,
) -> None:
    source, _ = part.build(*PLATE, bevel(selector))
    name, _ = part.build(step, source=source)
    assert part.volume(name) == exactly(volume)


A_AND_B = (*LUGS, pad("b", "sb", 3))  # tops at z = 25 and z = 23


@pytest.mark.parametrize(
    "steps, selector, step, reason, details",
    [
        # b becomes 5 high as well: two top faces at z = 25
        pytest.param(A_AND_B, face(), change("b", "length", 5), "face_not_unique", {"matched": 2}, id="two-faces"),
        # b becomes 7 high: the top face at z = 27 is that of b, with 4 edges again
        pytest.param(A_AND_B, face(), change("b", "length", 7), "edges_moved", {}, id="face-moved"),
        pytest.param(A_AND_B, outer(), change("b", "length", 7), "edges_moved", {}, id="loop-moved"),
        # the face was at z = 20; now it is at z = 25
        pytest.param(BLOCK, face({"normal": "+Z", "at": {"offset": mm(20)}}), change("block", "length", 25),
                     "face_not_found", {"matched": 0}, id="no-face"),
        # the hole of 6 becomes 7: no rim of diameter 6 is left
        pytest.param(PLATE, inner(6), change("small", "diameter", 7), "edges_not_found",
                     {"matched": 0, "expected": 1}, id="no-loop"),
        # the hole of 6 becomes 8: three rims of diameter 8, where the rule was made with two
        pytest.param(PLATE, inner(8, expected_count=2), change("small", "diameter", 8), "edge_count_changed",
                     {"matched": 3, "expected": 2}, id="more-loops"),
    ],
)  # fmt: skip
def test_a_change_after_which_the_rule_finds_something_else_is_refused(
    part,  # noqa: F811
    steps,
    selector,
    step,
    reason,
    details,
) -> None:
    source, _ = part.build(*steps, bevel(selector))
    error = refused(part, step, source, reason, **details)
    assert error.message.endswith(" " + WAY_OUT)


def test_edges_changed_by_hand_are_not_put_back(part) -> None:  # noqa: F811
    """A person takes two of the four top edges away in FreeCAD."""
    source, _ = part.build(*BLOCK, bevel(outer()))
    folder = part.folder / "documents"
    script, target = part.folder / "hand.py", folder / "hand.FCStd"
    script.write_text(
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        "o = doc.getObject('edges')\n"
        "o.Base = (o.Base[0], list(o.Base[1])[:2])\n"
        f"doc.recompute()\ndoc.saveAs({str(target)!r})\n",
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
    error = refused(part, change("block", "length", 25), "hand", "edges_not_by_rule")
    assert error.message.endswith(" " + WAY_OUT)
