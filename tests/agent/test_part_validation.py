"""F39 step 3: from the request of a whole part to its validated revision, with a scripted model and a mock CAD system."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest
from drafting_support import GOOD, c, draft, v
from part_talk_support import FLANGE, FLANGE_DRAFT, Talk, said

from agent_core.execution import check_expectations, measurements_from
from agent_core.execution.runner import final_document
from agent_core.graph import resume_approval
from agent_core.planning import ExecutionPlan
from agent_core.planning.plan import PlanExpectation
from automation_engine.workflows.from_plan import workflow_from_plan
from cad_adapters.mock import MockAdapter

PI = math.pi
SIZE = PI / 4 * (120**2 - 50**2 - 6 * 9**2) * 15


def planned(tmp_path, request: str = FLANGE, answer: Any = FLANGE_DRAFT) -> tuple[Talk, Any]:  # fmt: skip
    adapter = MockAdapter(export_formats=["FCStd"], writes_files=True)
    talk = Talk(tmp_path, [said("create_cylinder"), answer], adapter=adapter)
    result = talk.start(request)
    assert result.status == "awaiting_approval", (result.error, result.questions)
    return talk, result


def by_type(plan: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for e in plan["expectations"]:
        out.setdefault(e["type"], []).append(e)
    return out


def finished(holes: int = 6) -> dict[str, Any]:
    """What an inspection of the finished flange gives."""
    up = [0.0, 0.0, 1.0]
    ring = [[45 * math.cos(i * PI / 3), 45 * math.sin(i * PI / 3), 0.0] for i in range(holes)]  # fmt: skip
    return {
        "body": {
            "solid_count": 1,
            "volume_mm3": SIZE,
            "bounding_box_mm": {"min": [-60, -60, 0], "max": [60, 60, 15], "size": [120, 120, 15]},
            "holes": [
                {"diameter_mm": d, "center_mm": at, "axis": up, "depth_mm": 15.0}
                for d, at in [(50.0, [0.0, 0.0, 0.0]), *((9.0, at) for at in ring)]
            ],
        },
        "features": [],
    }  # fmt: skip


def run(talk: Talk, result: Any, inspection: dict[str, Any] | None) -> Any:
    if inspection is not None:
        final = final_document(ExecutionPlan.model_validate(result.plan))
        talk.env.adapter.inspections[final] = inspection
    return resume_approval(talk.graph, result.request_id, "approve")


def checks(result: Any) -> dict[str, dict[str, Any]]:
    source = next(v for v in result.report["validated"] if v["source"] == "plan_expectations")  # fmt: skip
    return {c["id"]: c for c in source["checks"]}


def test_the_plan_holds_sizes_holes_and_volume(tmp_path):
    _, result = planned(tmp_path)
    found = by_type(result.plan)
    assert [found[f"bbox_{a}"][0]["expected"] for a in "xyz"] == pytest.approx([120, 120, 15])  # fmt: skip
    assert found["solid_count"][0]["expected"] == 1
    assert found["volume"][0]["expected"] == pytest.approx(SIZE)
    assert found["volume"][0]["tolerance"] == pytest.approx(SIZE * 1e-4)
    assert found["hole_total"][0]["expected"] == 7
    assert {(g["expected"], g["axis"], len(g["holes"])) for g in found["hole_group"]} == {(50, "Z", 1), (9, "Z", 6)}  # fmt: skip
    text = " ".join(result.plan["expected_outputs"])
    assert "120 × 120 × 15 mm" in text and "6 holes of diameter 9 mm" in text
    assert "volume" in text.lower()


def test_a_part_that_measures_as_planned_is_saved(tmp_path):
    talk, result = planned(tmp_path)
    done = run(talk, result, finished())
    assert done.status == "completed", done.error
    assert done.revision is not None
    assert {c["status"] for c in checks(done).values()} == {"pass"}


@pytest.mark.parametrize("wrong", ["volume", "one hole less", "diameter", "place"])
def test_a_part_that_measures_otherwise_is_not_saved(tmp_path, wrong):
    talk, result = planned(tmp_path)
    data = copy.deepcopy(finished(5 if wrong == "one hole less" else 6))
    if wrong == "volume":
        data["body"]["volume_mm3"] *= 1.001
    elif wrong == "diameter":
        data["body"]["holes"][0]["diameter_mm"] = 48.0
    elif wrong == "place":
        data["body"]["holes"][2]["center_mm"][0] += 1
    done = run(talk, result, data)
    assert done.status == "failed" and done.revision is None
    assert done.error["code"] == "VALIDATION_FAILED"


def test_a_part_that_cannot_be_measured_is_not_called_passed(tmp_path):
    talk, result = planned(tmp_path)
    done = run(talk, result, None)
    assert {c["status"] for c in checks(done).values()} == {"unmeasured"}
    assert done.revision["validation_status"] == "warn"
    assert any("could not be measured" in line for line in done.report["limitations"])


def test_what_cannot_be_worked_out_is_said_before_the_approval(tmp_path):
    request = (
        "Block 80 mm long, 50 mm wide and 20 mm high. A 6 mm hole in the center of the front goes through. In the center "
        "of the top is an 8 mm hole, all the way through."
    )
    answer = draft(
        "base:block f:hole t:hole",
        [
            v("base.length", 80, "80 mm long"), v("base.width", 50, "50 mm wide"), v("base.height", 20, "20 mm high"),
            v("f.diameter", 6, "6 mm hole"), v("t.diameter", 8, "8 mm hole"),
        ],
        [
            c("f.on", "front", "of the front"), c("f.position", "center", "in the center of the front"),
            c("f.extent", "through", "goes through"), c("t.on", "top", "of the top"),
            c("t.position", "center", "In the center of the top"), c("t.extent", "through", "all the way through"),
        ],
    )  # fmt: skip
    _, result = planned(tmp_path, request, answer)
    found = by_type(result.plan)
    assert [found[k][0]["expected"] for k in ("volume", "hole_group")] == [None, None]
    assert "hole_total" not in found
    assert sum("not measured" in line for line in result.plan["expected_outputs"]) == 2


def test_an_edit_changes_what_is_expected(tmp_path):
    talk, result = planned(tmp_path)
    edited = resume_approval(talk.graph, result.request_id, "edit", {"base.height": "20 mm"})  # fmt: skip
    found = by_type(edited.plan)
    assert found["bbox_z"][0]["expected"] == pytest.approx(20)
    assert found["volume"][0]["expected"] == pytest.approx(SIZE / 15 * 20)
    assert edited.approval["plan_hash"] != result.approval["plan_hash"]


@pytest.mark.parametrize("name", sorted(GOOD))
def test_each_reference_part_has_numbers_for_everything(tmp_path, name):
    _, result = planned(tmp_path, *GOOD[name])
    assert all(e["expected"] is not None for e in result.plan["expectations"])
    assert len({e["id"] for e in result.plan["expectations"]}) == len(result.plan["expectations"])  # fmt: skip


def test_a_workflow_of_a_whole_part_never_passes_holes_it_cannot_place(tmp_path):
    """A workflow keeps the numbers of a plan, not the places of the holes: they are then not measured."""
    _, result = planned(tmp_path)
    plan = ExecutionPlan.model_validate(result.plan)
    saved = workflow_from_plan(
        plan, name="flange", description="test", parameters=[], replacements=[], original_values={}
    )  # fmt: skip
    groups = [e for e in saved.expectations if e.type == "hole_group"]
    assert len(groups) == 2
    kept = [PlanExpectation.model_validate(e.model_dump()) for e in groups]
    report = check_expectations(kept, measurements_from(finished()))
    assert [c["status"] for c in report["checks"]] == ["unmeasured"] * 2
    assert report["status"] == "warn"
