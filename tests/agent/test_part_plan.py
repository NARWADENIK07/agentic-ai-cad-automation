"""F39 step 3: what a person reads before approving a whole part, and what an edit does."""

from __future__ import annotations

import json

import pytest
from drafting_support import c, draft, v
from part_talk_support import (
    FLANGE,
    FLANGE_DRAFT,
    THIN,
    THIN_DRAFT,
    Talk,
    asked,
    question,
    said,
)

from agent_core.graph import resume_approval, resume_request
from agent_core.planning import plan_hash

SHAFT = "Shaft 24 mm in diameter and 90 mm long with one keyway, 8 mm wide, 4 mm deep and 30 mm long overall. The keyway starts 10 mm from the end of the shaft."  # fmt: skip
SHAFT_DRAFT = draft(
    "s:section key:keyway",
    [
        v("s.diameter", 24, "24 mm in diameter"), v("s.length", 90, "90 mm long"), v("key.width", 8, "8 mm wide"),
        v("key.depth", 4, "4 mm deep"), v("key.length", 30, "30 mm long overall"),
        v("key.end_distance", 10, "10 mm from the end"),
    ],
    [c("key.length_measured", "overall", "long overall"), c("key.distance_to", "edge", "The keyway starts")],
)  # fmt: skip
BOX = "Box 120 mm long, 80 mm wide and 50 mm high on the outside, open at the top, with walls 3 mm thick."
BOX_DRAFT = draft(
    "b:block inside:shell",
    [
        v("b.length", 120, "120 mm long"), v("b.width", 80, "80 mm wide"), v("b.height", 50, "50 mm high"),
        v("inside.thickness", 3, "walls 3 mm thick"),
    ],
    [c("inside.open_side", "top", "open at the top"), c("inside.sizes", "outside", "on the outside")],
)  # fmt: skip


def plan_of(tmp_path, request=FLANGE, answer=FLANGE_DRAFT, **kw):
    talk = Talk(tmp_path, [said("create_box"), answer], **kw)
    result = talk.start(request)
    assert result.status == "awaiting_approval", (result.error, result.questions)
    return talk, result


def params(result) -> dict[str, dict]:
    return {p["id"]: p for p in result.plan["parameters"]}


def test_every_value_has_its_source(tmp_path):
    _, result = plan_of(tmp_path)
    found = params(result)
    stated = {"disc_1_diameter": 120, "disc_1_height": 15, "hole_2_diameter": 50, "hole_circle_3_count": 6,
              "hole_circle_3_diameter": 9, "hole_circle_3_circle_diameter": 90}  # fmt: skip
    for id_, value in stated.items():
        assert found[id_]["value"] == value and found[id_]["source"] == "user"
    assert found["disc_1_radius"]["source"] == "derived"
    assert {p["source"] for p in found.values()} <= {"user", "derived", "default"}


def test_the_three_assumptions_stand_in_words(tmp_path):
    _, result = plan_of(tmp_path)
    assert sorted(result.plan["assumptions"]) == [
        "Assumed: the hole circle goes right through",
        "Assumed: the hole goes right through",
        "Assumed: the hole is in the center",
        "Assumed: the holes of the hole circle go all the way round",
    ]  # fmt: skip


def test_a_convention_is_no_assumption(tmp_path):
    _, result = plan_of(tmp_path)
    assert result.plan["conventions"] == ["Convention: first hole on the X axis"]
    assert not any("Convention" in a for a in result.plan["assumptions"])
    _, result = plan_of(tmp_path / "s", SHAFT, SHAFT_DRAFT)
    assert result.plan["conventions"] == ["Convention: keyway on the negative Y axis"]
    assert result.plan["assumptions"] == []


def test_a_word_that_was_stated_is_shown_as_stated(tmp_path):
    _, result = plan_of(tmp_path, BOX, BOX_DRAFT)
    found = params(result)
    assert found["shell_2_open_side"] == {
        "id": "shell_2_open_side", "name": "Open side of the hollow part", "value": None, "unit": "", "text": "top",
        "source": "user", "confirmed": True,
    }  # fmt: skip
    assert found["shell_2_sizes"]["text"] == "outside"
    assert "conventions" not in result.plan and result.plan["assumptions"] == []
    assert all("text" not in p for p in found.values() if p["value"] is not None)


def test_no_step_speaks_of_a_plate_for_a_round_part(tmp_path):
    _, result = plan_of(tmp_path)
    steps = " ".join(s["description"] for s in result.plan["steps"])
    assert "plate" not in steps and "1 holes" not in steps
    assert "50 mm" in steps and "Repeat" in steps


@pytest.mark.parametrize(("request_", "answer"), [(FLANGE, FLANGE_DRAFT), (SHAFT, SHAFT_DRAFT)])  # fmt: skip
def test_a_new_shape_always_waits_for_a_person(tmp_path, request_, answer):
    """Also with low-risk auto-run on, and also without any assumption."""
    talk, result = plan_of(tmp_path, request_, answer, auto_run=True)
    assert result.approval["policy"]["approval_required"] is True
    assert any("new shape" in r for r in result.approval["policy"]["reasons"])
    assert result.revision is None


def test_auto_run_of_the_existing_shapes_is_unchanged(tmp_path):
    fields = [{"field": f, "value": n, "unit": "mm", "source_span": s} for f, n, s in (("length", 80, "80 mm long"), ("width", 50, "50 mm wide"), ("height", 20, "20 mm high"))]  # fmt: skip
    talk = Talk(tmp_path, [said("create_box"), {"fields": fields}], auto_run=True)
    result = talk.start("Box 80 mm long, 50 mm wide and 20 mm high.")
    assert result.approval is None and result.status != "awaiting_approval"


def test_the_hash_covers_every_word_of_the_plan(tmp_path):
    _, result = plan_of(tmp_path)
    plan = json.loads(json.dumps(result.plan))
    assert result.approval["plan_hash"] == plan_hash(plan)
    for field in ("assumptions", "conventions"):
        less = {**plan, field: plan[field][:-1]}
        assert plan_hash(less) != plan_hash(plan)


# ---- edit -----------------------------------------------------------------------------------------
def test_an_edit_gives_a_new_plan_and_a_new_hash(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"bore.diameter": "52 mm"})  # fmt: skip
    assert after.status == "awaiting_approval"
    assert params(after)["hole_2_diameter"]["value"] == 52
    assert after.approval["plan_hash"] != before.approval["plan_hash"]
    assert len(talk.env.provider.calls) == 2


def test_an_edit_can_name_the_line_of_the_plan(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"hole_2_diameter": "52 mm"})  # fmt: skip
    assert params(after)["hole_2_diameter"]["value"] == 52


def test_an_edit_that_cannot_be_read_is_asked_and_not_passed_over(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"bore.diameter": "fifty-two"})  # fmt: skip
    assert after.status == "needs_clarification" and asked(after) == {"bore.diameter"}
    assert "could not read" in question(after, "bore.diameter")["question"]
    after = resume_request(talk.graph, before.request_id, {"bore.diameter": "52 mm"})
    assert params(after)["hole_2_diameter"]["value"] == 52


def test_an_edit_of_an_assumption_removes_it(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"bore.extent": "blind"})  # fmt: skip
    assert {"bore.depth", "bore.on"} <= asked(after)
    after = resume_request(talk.graph, before.request_id, {"bore.depth": "8 mm", "bore.on": "top"})  # fmt: skip
    assert after.status == "awaiting_approval"
    assert "Assumed: the hole goes right through" not in after.plan["assumptions"]


def test_an_edit_goes_through_the_checks(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"bore.diameter": "95 mm"})  # fmt: skip
    assert after.status == "needs_clarification" and after.approval is None


def test_an_edit_can_change_the_name(tmp_path):
    talk, before = plan_of(tmp_path)
    after = resume_approval(talk.graph, before.request_id, "edit", {"document_name": "cover"})  # fmt: skip
    assert after.plan["document_name"] == "cover"


def test_too_many_edits_end_the_request(tmp_path):
    talk, result = plan_of(tmp_path)
    for size in ("51 mm", "52 mm", "53 mm", "54 mm"):
        result = resume_approval(talk.graph, result.request_id, "edit", {"bore.diameter": size})  # fmt: skip
    assert result.status == "failed" and result.error["code"] == "CLARIFICATION_REQUIRED"  # fmt: skip


def test_a_rejected_plan_builds_nothing(tmp_path):
    talk, result = plan_of(tmp_path)
    result = resume_approval(talk.graph, result.request_id, "reject")
    assert result.status == "rejected" and result.revision is None


def test_an_answered_value_counts_as_the_persons_own(tmp_path):
    talk = Talk(tmp_path, [said("create_box"), THIN_DRAFT])
    result = resume_request(talk.graph, talk.start(THIN).request_id, {"base.height": "15 mm"})  # fmt: skip
    assert params(result)["disc_1_height"]["source"] == "user"
    assert params(result)["hole_2_position"]["text"] == "in the center"
    assert params(result)["hole_2_extent"]["text"] == "right through"
    assert result.plan["assumptions"] == []


def test_the_size_of_the_holes_and_of_their_circle_cannot_be_mixed_up(tmp_path):
    _, result = plan_of(tmp_path)
    found = params(result)
    assert found["hole_circle_3_diameter"]["name"] == "Diameter of each hole of the hole circle"  # fmt: skip
    assert found["hole_circle_3_circle_diameter"]["name"] == "Diameter of the bolt circle"  # fmt: skip
    assert found["hole_circle_3_count"]["name"] == "Number of holes of the hole circle"
    assert found["hole_2_diameter"]["name"] == "Diameter of the hole"
