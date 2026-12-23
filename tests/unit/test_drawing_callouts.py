"""Grouped hole callouts (D-056): operation, data, planner, sheet and checks, on the mock."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cad_engine.schemas.drawing import AddDimensionParams, normalize_drawing_params
from engineering.drawing_engine.models import DimensionModel
from engineering.drawing_engine.plan import (
    plan_dimensions,
    plan_grouped_dimensions,
    plan_like,
)
from engineering.drawing_engine.standards import hole_callout
from engineering.drawing_intake.parse import _DIM
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, make
from tests.unit.test_drawing_build import _plate


# ---- step 2: operation and data ------------------------------------------------------------
def _params(**over):
    return {"dimension_id": "d", "view_id": "top", "kind": "diameter", "hole_indexes": [0, 1]} | over  # fmt: skip


def test_a_group_of_holes_is_accepted_for_a_diameter_and_a_position() -> None:
    assert normalize_drawing_params("add_dimension", _params())["hole_indexes"] == [0, 1]  # fmt: skip
    one = AddDimensionParams.model_validate(_params(kind="position", axis="x"))
    assert one.hole_index is None and one.axis == "x"


@pytest.mark.parametrize(
    "over",
    [
        {"hole_index": 0},  # both forms
        {"hole_indexes": []},
        {"hole_indexes": [0, 0]},
        {"hole_indexes": [-1]},
        {"hole_indexes": list(range(17))},  # above the limit of a sheet
        {"axis": "x"},  # a diameter has no axis
        {"kind": "position"},  # a position needs one
        {"kind": "length", "axis": "x"},
        {"kind": "depth"},
        {"count": 4},  # the count is measured, never given
    ],
)
def test_a_group_that_makes_no_sense_is_refused(over) -> None:
    with pytest.raises(ValidationError):
        AddDimensionParams.model_validate(_params(**over))


def _dim(**over) -> DimensionModel:
    base = {
        "id": "d", "view": "top", "kind": "diameter", "value_mm": 8.0, "source": "measured",
        "p1": (0, 0), "p2": (4, 0),
    }  # fmt: skip
    return DimensionModel.model_validate(base | over)


def test_the_text_of_a_callout_follows_the_standard_and_old_data_keeps_its_text() -> (
    None
):
    four = _dim(hole_indexes=[0, 1, 2, 3], count=4)
    assert (four.text_for("ISO"), four.text_for("ASME")) == ("4× Ø8", "4X Ø8")
    assert _dim(hole_indexes=[2], count=1).text_for("ISO") == "Ø8"
    assert _dim().text_for("ISO") == _dim().text == "Ø8.00"
    place = _dim(kind="position", axis="x", value_mm=10, source="derived", hole_indexes=[0, 2], count=2)  # fmt: skip
    assert place.text_for("ISO") == "10.00"


@pytest.mark.parametrize(
    ("diameter", "text"),
    [(8.0, "Ø8"), (6.5, "Ø6.5"), (10.0, "Ø10"), (3.333333, "Ø3.33"), (8.0004, "Ø8"), (100, "Ø100")],
)  # fmt: skip
def test_a_diameter_has_two_decimals_at_most(diameter, text) -> None:
    assert hole_callout("ISO", 1, diameter) == text


@pytest.mark.parametrize(
    "over",
    [
        {"hole_indexes": [0, 1]},
        {"count": 2},
        {"hole_indexes": [0, 1], "count": 4},
        {"hole_indexes": [0, 0], "count": 2},
        {"kind": "length", "axis": "x", "hole_indexes": [0], "count": 1},
    ],
)
def test_stored_data_with_a_wrong_count_does_not_load(over) -> None:
    with pytest.raises(ValidationError):
        _dim(**over)


@pytest.mark.parametrize("standard", ["ISO", "ASME"])
def test_the_drawing_reader_understands_the_callout(standard) -> None:
    """F25 reads the count and the diameter of our own text back."""
    found = _DIM.match(hole_callout(standard, 4, 6.5))
    assert found and (found["count"], found["num"]) == ("4", "6.5")


# ---- step 3: the operation measures every hole (mock) ---------------------------------------
@pytest.fixture
def m():
    adapter = mock(simulated=True)
    adapter.documents["plate"] = {"operations": ["create_box"]}
    adapter.inspections["plate"] = _plate()
    return adapter


def _add(m, **over):
    params = {"dimension_id": "g", "view_id": "top", "kind": "diameter"} | over
    sheet = "v2" if "v2" in m.documents else make(m, all_dims=False)
    return call(m, "add_dimension", params, sheet, f"out{len(m.documents)}")


def test_the_count_is_the_number_of_holes_measured(m) -> None:
    out = _add(m, hole_indexes=[0, 1, 2, 3], expected_mm=8.0)
    assert out.ok, out.error
    found = out.data["dimension"]
    assert (found["count"], found["value_mm"]) == (4, 8.0)
    assert found["hole_indexes"] == [0, 1, 2, 3]


def test_a_shared_position_takes_only_holes_at_that_position(m) -> None:
    # Hole order of the part: (10, 10), (10, 70), (110, 10), (110, 70).
    assert _add(m, kind="position", axis="x", hole_indexes=[0, 1]).ok
    out = _add(m, kind="position", axis="x", hole_indexes=[0, 2])
    assert not out.ok and out.error.details["reason"] == "holes_differ"
    assert out.error.details["hole_index"] == 2


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"diameter_mm": 8.02}, "holes_differ"),
        ({"depth_mm": 5.0}, "holes_differ"),
        ({"visible_from": ["-z"]}, "hole_not_visible"),
    ],
)
def test_one_hole_that_does_not_belong_refuses_the_callout(m, change, reason) -> None:
    m.inspections["plate"]["body"]["holes"][3].update(change)
    out = _add(m, hole_indexes=[0, 1, 2, 3])
    assert not out.ok and out.error.details["reason"] == reason
    assert out.error.details["hole_index"] == 3
    assert _add(m, hole_indexes=[0, 1, 2]).ok


def test_equal_means_within_a_hundredth_and_a_missing_hole_is_refused(m) -> None:
    m.inspections["plate"]["body"]["holes"][3]["diameter_mm"] = 8.005
    assert _add(m, hole_indexes=[0, 3]).ok
    assert not _add(m, hole_indexes=[0, 4]).ok
    assert not _add(m, view_id="front", hole_indexes=[0, 1]).ok


# ---- step 4: the planner -------------------------------------------------------------------
VIEWS = ["front", "top"]


def _part(*holes) -> dict:
    """The plate 120 x 80 x 10 with holes ``(x, y, diameter, depth, sides)`` along Z."""
    part = _plate()
    part["body"]["holes"] = [
        {"diameter_mm": d, "center_mm": [x, y, 0.0], "axis": [0.0, 0.0, 1.0], "depth_mm": depth}
        | ({"visible_from": sides} if sides else {})
        for x, y, d, depth, sides in holes
    ]  # fmt: skip
    return part


THROUGH = ["+z", "-z"]


def _callouts(plan) -> list:
    return [(d.expected_mm, d.count, d.hole_indexes) for d in plan.dimensions if d.kind == "diameter"]  # fmt: skip


def test_the_flagship_needs_eight_dimensions_instead_of_fifteen() -> None:
    part = _plate()
    assert len(plan_dimensions(part, VIEWS).dimensions) == 15
    plan = plan_grouped_dimensions(part, VIEWS)
    assert len(plan.dimensions) == 8 and plan.skipped == []
    assert _callouts(plan) == [(8.0, 4, [0, 1, 2, 3])]
    places = [(d.axis, d.expected_mm) for d in plan.dimensions if d.kind == "position"]
    assert places == [("x", 10.0), ("y", 10.0), ("y", 70.0), ("x", 110.0)]
    assert len({d.id for d in plan.dimensions}) == 8


def test_blind_and_through_holes_of_one_diameter_are_never_one_callout() -> None:
    plan = plan_grouped_dimensions(
        _part(
            (10, 10, 8.0, 10.0, THROUGH),
            (30, 10, 8.0, 5.0, ["+z"]),  # blind, 5 deep
            (50, 10, 8.0, 10.0, THROUGH),
            (70, 10, 8.0, 5.0, THROUGH),  # through a thin place: also 5 long
            (90, 10, 8.0, 3.0, ["+z"]),  # blind, 3 deep
        ),
        VIEWS,
    )
    assert [c[2] for c in _callouts(plan)] == [[0, 2], [1], [3], [4]]


def test_equal_is_a_hundredth_from_the_first_hole_and_does_not_creep() -> None:
    plan = plan_grouped_dimensions(
        _part(*((10 + 20 * k, 10 + 0.008 * k, 8.0 + 0.008 * k, 10.0, THROUGH) for k in range(4))),
        VIEWS,
    )  # fmt: skip
    assert [c[2] for c in _callouts(plan)] == [[0, 1], [2, 3]]
    rows = [d.hole_indexes for d in plan.dimensions if d.axis == "y" and d.kind == "position"]  # fmt: skip
    assert rows == [[0, 1], [2, 3]]


def test_twenty_holes_never_give_a_count_of_sixteen() -> None:
    grid = [(x, y, 4.0, 10.0) for x in range(10, 60, 10) for y in range(10, 50, 10)]
    holes = [(*h, THROUGH if k < 16 else None) for k, h in enumerate(grid)]
    holes[3] = (*grid[3][:2], 6.0, 10.0, THROUGH)  # one of its own diameter
    plan = plan_grouped_dimensions(_part(*holes), VIEWS)
    assert _callouts(plan) == [(6.0, 1, [3])]
    skipped = {s.id: s.reason for s in plan.skipped}
    assert "4 more hole(s) like these 15" in skipped["hole_group_0"]
    assert {f"hole_{k}" for k in range(16, 20)} <= set(skipped)
    # The positions stay, so the drawing is still known as a grouped one.
    assert any(d.kind == "position" and d.hole_indexes for d in plan.dimensions)


def test_a_hidden_hole_is_skipped_and_not_counted() -> None:
    holes = [(10, 10, 8.0, 5.0, ["+z"]), (30, 10, 8.0, 5.0, ["-z"])]
    plan = plan_grouped_dimensions(_part(*holes), VIEWS)
    assert _callouts(plan) == [(8.0, 1, [0])]
    assert [s.id for s in plan.skipped] == ["hole_1"]


def test_a_part_without_holes_has_the_same_plan_in_both_forms() -> None:
    part = _part()
    assert plan_grouped_dimensions(part, VIEWS) == plan_dimensions(part, VIEWS)
    assert plan_like(part, VIEWS, grouped=False) == plan_dimensions(part, VIEWS)
