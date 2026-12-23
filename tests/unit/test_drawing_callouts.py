"""Grouped hole callouts (D-056): operation, data, planner, sheet and checks, on the mock."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cad_engine.schemas.drawing import AddDimensionParams, normalize_drawing_params
from engineering.drawing_engine.models import DimensionModel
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
