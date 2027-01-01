"""F39 step 3: a whole part is measured: several hole sizes, holes along any axis, volume. mm, mm^3.

"Not measured" is a state of its own. It makes the report a warning and never counts as passed.
"""

from __future__ import annotations

import copy

import pytest

from agent_core.execution.measure import check_expectations, measurements_from
from agent_core.planning import plan as plans


def group(id_: str, diameter: float, axis: str, *holes: tuple) -> plans.PlanExpectation:
    return plans.PlanExpectation(
        id=id_, type="hole_group", expected=diameter, unit="mm", tolerance=0.01, axis=axis,
        holes=[plans.PlanHole(at=at, depth=depth) for at, depth in holes],
    )  # fmt: skip


def number(type_: str, expected: float | None, tol: float, unit: str | None = None):
    return plans.PlanExpectation(id=f"exp_{type_}", type=type_, expected=expected, unit=unit, tolerance=tol)  # fmt: skip


def wanted() -> list[plans.PlanExpectation]:
    return [
        number("volume", 10000.0, 1.0, "mm^3"),
        group("exp_holes_1", 9, "Z", ((10, 10, 0), 5), ((30, 10, 0), 5)),
        group("exp_holes_2", 6, "Y", ((20, 0, 15), 2), ((20, 48, 15), 2)),
        number("hole_total", 4, 0),
    ]


AXES = {"X": [1.0, 0.0, 0.0], "Y": [0.0, 1.0, 0.0], "Z": [0.0, 0.0, 1.0]}


def hole(d: float, axis: str, at: tuple, depth: float) -> dict:
    return {"diameter_mm": d, "axis": AXES[axis], "center_mm": list(at), "depth_mm": depth}  # fmt: skip


def inspection() -> dict:
    return {
        "body": {
            "solid_count": 1,
            "volume_mm3": 10000.4,
            "holes": [
                hole(6, "Y", (20, 48, 15), 2), hole(9, "Z", (30, 10, 0), 5),
                hole(6, "Y", (20, 0, 15), 2), hole(9, "Z", (10, 10.004, 0), 5),
            ],
        }
    }  # fmt: skip


def report(data: dict | None, expectations=None) -> dict:  # noqa: ANN001
    return check_expectations(expectations or wanted(), measurements_from(data))


def states(found: dict) -> dict[str, str]:
    return {c["id"]: c["status"] for c in found["checks"]}


def test_a_part_as_planned_passes_each_check():
    found = report(inspection())
    assert found["status"] == "pass", found
    assert set(states(found)) == {
        "exp_volume", "exp_hole_total",
        *(f"exp_holes_{g}_{end}" for g in (1, 2) for end in ("count", "1_place", "1_depth", "2_place", "2_depth")),
    }  # fmt: skip


@pytest.mark.parametrize(
    "index, key, value, caught",
    [
        (1, "diameter_mm", 9.5, {"exp_holes_1_count", "exp_holes_1_2_place"}),  # one of two sizes
        (0, "diameter_mm", 9, {"exp_holes_2_count", "exp_holes_2_2_place"}),
        (2, "axis", AXES["X"], {"exp_holes_2_count", "exp_holes_2_2_place"}),  # another direction
        (2, "center_mm", [20, 0, 17], {"exp_holes_2_1_place"}),  # the height in an upright wall
        (0, "center_mm", [20, 40, 15], {"exp_holes_2_2_place"}),
        (1, "depth_mm", 4, {"exp_holes_1_2_depth"}),
    ],
)  # fmt: skip
def test_one_wrong_hole_fails(index, key, value, caught):
    data = inspection()
    data["body"]["holes"][index][key] = value
    found = report(data)
    assert found["status"] == "fail"
    assert caught <= {i for i, s in states(found).items() if s == "fail"}, found


def test_a_hole_too_many_and_a_hole_too_few_fail():
    more, less = inspection(), inspection()
    more["body"]["holes"].append(hole(3, "X", (0, 5, 5), 1))
    assert states(report(more))["exp_hole_total"] == "fail"
    del less["body"]["holes"][0]
    assert states(report(less))["exp_hole_total"] == "fail"
    assert report(less)["status"] == "fail"


def test_a_wrong_volume_fails():
    data = inspection()
    data["body"]["volume_mm3"] = 10001.5
    assert states(report(data))["exp_volume"] == "fail"


@pytest.mark.parametrize("gone", ["volume_mm3", "holes"])
def test_what_the_inspection_does_not_give_is_not_measured(gone):
    data = inspection()
    del data["body"][gone]
    found = report(data)
    assert found["status"] == "warn"
    open_ = {i for i, s in states(found).items() if s == "unmeasured"}
    assert open_ == ({"exp_volume"} if gone == "volume_mm3" else set(states(found)) - {"exp_volume"})  # fmt: skip


@pytest.mark.parametrize("gone", ["axis", "depth_mm"])
def test_a_hole_without_a_direction_or_a_depth_is_not_measured(gone):
    data = inspection()
    for h in data["body"]["holes"]:
        del h[gone]
    found = report(data)
    assert found["status"] == "warn" and "fail" not in states(found).values()
    assert states(found)["exp_holes_1_count"] == "unmeasured"
    assert states(found)["exp_hole_total"] == "pass"  # the number is known all the same


@pytest.mark.parametrize("type_", ["volume", "hole_total", "hole_group", "outer_size"])
def test_what_was_not_worked_out_is_not_measured_even_when_the_part_is_known(type_):
    found = report(inspection(), [number(type_, None, 0.01)])
    (one,) = found["checks"]
    assert (one["status"], found["status"]) == ("unmeasured", "warn")
    assert one["measured"] is None and "not checked" in one["message"]


def test_the_report_of_the_operation_itself_is_no_measurement_of_the_volume():
    """Only the inspection of the saved document counts."""
    found = measurements_from({"geometry": {"volume_mm3": 10000.0, "solid_count": 1}})
    assert "volume_mm3" not in found


def test_a_group_without_places_is_not_measured():
    """A workflow keeps the diameter of a group, not its places."""
    found = report(inspection(), [group("g", 9, "Z")])
    assert [c["status"] for c in found["checks"]] == ["unmeasured"]


def test_nothing_is_changed_in_what_was_measured():
    data = inspection()
    before = copy.deepcopy(data)
    report(data)
    assert data == before


def test_the_new_fields_are_left_out_when_they_are_empty():
    plain = plans.PlanExpectation(id="e", type="bbox_x", expected=1, unit="mm", tolerance=0.01)  # fmt: skip
    assert set(plain.model_dump()) == {"id", "type", "expected", "unit", "tolerance", "feature_id", "index"}  # fmt: skip
