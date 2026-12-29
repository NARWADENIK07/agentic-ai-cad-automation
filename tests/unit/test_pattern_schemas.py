"""F38 session 2 schemas (D-092): patterns, mirror, boss, holes with an entry or a thread. No FreeCAD."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_core.planning.plan import describe
from cad_engine.executor.primitives import validate_params
from cad_engine.schemas.features import Thread, normalize_params
from cad_engine.schemas.threads import COARSE_THREADS, DRILL_NOTE, nominal_diameter
from common.errors import CADError, ErrorCode

DOCS = Path(__file__).resolve().parents[2] / "docs/user"
TOP = {"normal": "+Z", "at": "max"}


def mm(v):
    return {"value": v, "unit": "mm"}


def deg(v):
    return {"value": v, "unit": "deg"}


def pt(x, y):
    return {"x": mm(x), "y": mm(y)}


def way(axis="X", spacing=20, count=3, **over):
    return {"axis": axis, "spacing": mm(spacing), "count": count, **over}


LINEAR = {"feature_id": "p", "features": ["h"], "directions": [way()]}
POLAR = {
    "feature_id": "p",
    "features": ["h"],
    "axis": "Z",
    "angle": deg(360),
    "count": 6,
}
MIRROR = {"feature_id": "m", "features": ["h"], "plane": "YZ"}
BOSS = {
    "feature_id": "b",
    "on": TOP,
    "diameter": mm(12),
    "height": mm(5),
    "positions": [pt(0, 0)],
}
HOLE = {
    "feature_id": "h",
    "placement": {"on": TOP},
    "positions": [pt(0, 0)],
    "through_all": True,
}
CUT = {"diameter": mm(11), "depth": mm(5)}
SINK = {"diameter": mm(12), "angle": deg(90)}
CALLS = {
    "add_linear_pattern": LINEAR,
    "add_polar_pattern": POLAR,
    "add_mirror": MIRROR,
    "add_boss": BOSS,
}


def refused(operation, params):
    with pytest.raises((ValidationError, CADError)):
        normalize_params(operation, params)


def missing(operation, params):
    with pytest.raises(CADError) as info:
        validate_params(operation, params)
    assert info.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER
    return info.value


@pytest.mark.parametrize("operation", CALLS)
def test_nothing_has_a_default(operation) -> None:
    good = CALLS[operation]
    normalize_params(operation, good)
    for key in set(good) - {"axis"}:  # an axis may also come from a revolve
        missing(operation, {k: v for k, v in good.items() if k != key})
        refused(operation, {**good, key: None})
    refused(operation, {**good, "extra": 1})


def test_patterns_refuse_what_makes_no_sense() -> None:
    for key in ("axis", "spacing", "count"):
        part = {k: v for k, v in way().items() if k != key}
        missing("add_linear_pattern", {**LINEAR, "directions": [part]})
    for ways in (
        [],
        [way(), way()],  # one axis twice
        [way(), way("Y"), way("Z")],
        [way(count=20), way("Y", count=11)],  # 220 places
        [way(count=1)],
        [way(count=201)],
        [way(count=2.5)],
        [way(spacing=0)],
        [way(spacing=-5)],
        [{**way(), "spacing": 20}],
    ):
        refused("add_linear_pattern", {**LINEAR, "directions": ways})
    for over in (
        {"axis_of": "body"},
        {"axis": None},
        {"axis": "x"},
        {"count": 1},
        {"angle": deg(0)},
        {"angle": deg(400)},
        {"angle": mm(90)},
        {"features": []},
        {"features": ["h", "h"]},
        {"features": ["Pocket001"]},
    ):
        refused("add_polar_pattern", {**POLAR, **over})
    refused("add_mirror", {**MIRROR, "plane": "Face1"})


def test_bosses() -> None:
    refused("add_boss", {**BOSS, "positions": [pt(0, 0), pt(11, 0)]})
    refused("add_boss", {**BOSS, "on": "top"})
    normalize_params("add_boss", {**BOSS, "positions": [pt(0, 0), pt(12, 0)]})


def test_a_plain_hole_sends_what_it_sent_before() -> None:
    assert normalize_params("add_hole", {**HOLE, "diameter": mm(6)}) == {
        "feature_id": "h",
        "placement": {"plane_offset": 0.0, "on": TOP},
        "diameter": 6.0,
        "positions": [{"x": 0.0, "y": 0.0}],
        "through_all": True,
        "reversed": False,
    }


def test_a_hole_without_a_size_asks_for_the_diameter() -> None:
    error = missing("add_hole", HOLE)
    assert error.details["problems"][0]["parameter"] == "diameter"


@pytest.mark.parametrize(
    "over",
    [
        {"diameter": mm(6.8), "thread": {"size": "M8"}},
        {"diameter": mm(6), "counterbore": CUT, "countersink": SINK},
        {"diameter": mm(11), "counterbore": CUT},
        {"diameter": mm(6), "counterbore": {"diameter": mm(11)}},
        {"diameter": mm(6), "countersink": {"diameter": mm(12)}},
        {"diameter": mm(6), "countersink": {"diameter": mm(12), "angle": deg(180)}},
        {"diameter": mm(6), "counterbore": CUT, "through_all": False, "depth": mm(5)},
        {"diameter": mm(6), "countersink": SINK, "through_all": False, "depth": mm(3)},
        {"diameter": mm(6), "counterbore": CUT, "positions": [pt(0, 0), pt(10, 0)]},
        {"thread": {"size": "M7"}},
        {"thread": {"size": "M8x1"}},
        {"thread": {"size": "M8", "pitch": mm(1)}},
        {"thread": {"size": "M8", "depth": None, "class": "6H"}},
        {
            "thread": {"size": "M8", "depth": mm(12)},
            "through_all": False,
            "depth": mm(10),
        },
        {
            "thread": {"size": "M8"},
            "counterbore": {"diameter": mm(7.5), "depth": mm(2)},
        },
        {"thread": {"size": "M8"}, "positions": [pt(0, 0), pt(7.5, 0)]},
    ],
)
def test_wrong_holes_are_refused(over) -> None:
    refused("add_hole", {**HOLE, **over})


def test_the_thread_table_is_complete_and_gives_the_bore() -> None:
    sizes = "M2 M2.5 M3 M4 M5 M6 M8 M10 M12 M16 M20 M24".split()
    assert list(COARSE_THREADS) == sizes
    for size, (pitch, drill) in COARSE_THREADS.items():
        sent = normalize_params("add_hole", {**HOLE, "thread": {"size": size}})
        assert sent["thread"] == {"size": size, "pitch": pitch, "tapping_drill": drill}
        assert "diameter" not in sent
        # the usual rule: outer diameter less one pitch, rounded to a drill that is made
        assert abs(nominal_diameter(size) - pitch - drill) <= 0.06


def test_the_plan_says_what_is_built() -> None:
    assert describe(
        "add_linear_pattern", {**LINEAR, "directions": [way(), way("Y", reversed=True)]}
    ) == (
        "Repeat 'h' 3 times along X, 20 mm apart and 3 times along -Y, 20 mm apart (the counts include the original)."
    )
    assert describe("add_polar_pattern", POLAR) == (
        "Repeat 'h' 6 times over 360° about the Z axis (the count includes the original)."
    )
    of = {k: v for k, v in POLAR.items() if k != "axis"}
    assert "about the axis of 'disc'" in describe(
        "add_polar_pattern", {**of, "axis_of": "disc"}
    )
    assert describe("add_mirror", MIRROR) == "Mirror 'h' at the YZ plane."
    assert describe("add_boss", BOSS) == (
        "Add 1 round boss of diameter 12 mm and height 5 mm on the outermost +Z face, at (0, 0) mm."
    )
    sunk = describe("add_hole", {**HOLE, "diameter": mm(6), "countersink": SINK})
    assert (
        "with a countersink of diameter 12 mm and 90°" in sunk and "thread" not in sunk
    )


def test_a_threaded_hole_is_never_called_a_modeled_or_checked_thread() -> None:
    text = describe("add_hole", {**HOLE, "thread": {"size": "M8"}, "counterbore": CUT})
    assert "tapping-drill hole for M8, bore 6.8 mm" in text
    assert "not modeled" in text and DRILL_NOTE in text
    size = Thread.model_json_schema()["properties"]["size"]["description"]
    assert "no thread is modeled" in size and DRILL_NOTE in size
    for note in (
        "FreeCAD's table",
        "DIN 336",
        "AMESweb",
        "not been checked against the ISO or DIN text",
    ):
        assert note in DRILL_NOTE
        for doc in ("KNOWN_LIMITATIONS.md", "USER_GUIDE.md"):
            assert note in " ".join((DOCS / doc).read_text(encoding="utf-8").split())
