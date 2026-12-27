"""CH-8: several dimensions in one change request, in the user's words, on the part of this chat (no FreeCAD).

Found by the owner in the F57 rehearsal (2026-12-25). What is checked is the saved file, not only the messages.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from api_support import V1, Api
from changes_chat import BOX, LIST, PLATE, RECORDED, SENTENCE, WORDS, Chat
from parts_support import PartMock, saved_sizes

LENGTH, WIDTH, HEIGHT = (
    ("base_sketch", "box_length"),
    ("base_sketch", "box_width"),
    ("base_pad", "length"),
)


@pytest.fixture
def api(tmp_path: Path):  # noqa: ANN201
    made = Api(tmp_path, adapter=PartMock(tmp_path / "exports"))
    yield made
    made.runtime.close()


@pytest.fixture
def chat(api: Api) -> Chat:
    return Chat(api, api.project())


def sizes_of(chat: Chat, document: str) -> list[float]:
    return saved_sizes(chat.file(document))


def named(document: str, parameter: str, value: str) -> tuple[str, dict]:
    """A request that already worked before CH-8: the document and the parameter by their exact names."""
    text = f"In document {document} set {parameter} to {value} mm."
    rows = [
        ("document_name", document, None, document),
        ("parameter_name", parameter, None, parameter),
        ("new_value", float(value), "mm", f"{value} mm"),
    ]
    names = ("field", "value", "unit", "source_span")
    return text, {"fields": [dict(zip(names, r, strict=True)) for r in rows]}


# ---- controls: these passed before CH-8 and must keep passing ------------------------------
def test_control_one_dimension_by_its_exact_name(chat):
    box = chat.make()
    done = chat.approve(chat.say(*named(box, "box_length", "120")))
    assert done["error"] is None and sizes_of(chat, box) == [120, 60, 30]
    assert [r["number"] for r in chat.revisions(box)] == [1, 2]


def test_control_a_refused_dimension_saves_nothing(api, chat):
    box = chat.make()
    api.adapter.refuse = 120.0
    failed = chat.say(*named(box, "box_length", "120"))
    assert failed["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert len(chat.revisions(box)) == 1 and sizes_of(chat, box) == [100, 60, 30]


# ---- several dimensions in one request -----------------------------------------------------
@pytest.mark.parametrize("text", [LIST, SENTENCE, WORDS], ids=["list", "text", "words"])
def test_three_dimensions_are_one_plan_one_approval_one_revision(chat, text):
    box = chat.make()
    before = chat.file(box)
    view = chat.say(text)
    assert view["awaiting"] == "approval", (view["questions"], view["error"])
    assert len(chat.revisions(box)) == 1  # nothing is saved before the approval

    plan = view["approval"]["plan"]
    shown = " ".join(s["description"] for s in plan["steps"])
    for part in ("100 mm to 120 mm", "60 mm to 80 mm", "30 mm to 40 mm"):
        assert part in shown, shown

    done = chat.approve(view)
    assert done["error"] is None and sizes_of(chat, box) == [120, 80, 40]
    assert [r["number"] for r in chat.revisions(box)] == [1, 2]
    assert len(chat.changes()) == 1  # one change request, so one report
    assert chat.file(box, 0) == before


def test_when_one_dimension_fails_nothing_is_saved(api, chat):
    box = chat.make()
    before = chat.file(box)
    api.adapter.refuse = 40.0  # the height, the last of the three
    failed = chat.say(SENTENCE)
    assert failed["awaiting"] is None and failed["error"] is not None, failed[
        "questions"
    ]
    assert failed["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert len(chat.revisions(box)) == 1 and chat.file(box) == before
    assert [c["status"] for c in chat.changes()] == ["failed"]


# ---- the right dimension -------------------------------------------------------------------
@pytest.mark.parametrize(
    ("make", "text", "expected"),
    [
        (BOX, "Set the length to 120 mm.", [120, 60, 30]),
        (BOX, "Set the height of the box to 40 mm.", [100, 60, 40]),
        (PLATE, "Make the plate 12 mm thick.", [120, 80, 12]),
    ],
    ids=["box-length", "box-height", "plate-thickness"],
)
def test_a_plain_word_changes_the_dimension_it_names(chat, make, text, expected):
    part = chat.make(make)
    done = chat.approve(chat.say(text))
    assert done["error"] is None and sizes_of(chat, part) == expected


@pytest.mark.parametrize(
    ("make", "word", "value", "expected"),
    [
        (BOX, "length", "120", [120, 60, 30]),
        (BOX, "width", "80", [100, 80, 30]),
        (BOX, "height", "40", [100, 60, 40]),
        (PLATE, "length", "150", [150, 80, 10]),
        (PLATE, "width", "90", [120, 90, 10]),
        (PLATE, "thickness", "12", [120, 80, 12]),
    ],
)
def test_the_word_is_mapped_even_when_the_model_reports_it_well(
    chat, make, word, value, expected
):
    part = chat.make(make)
    done = chat.approve(chat.say(*named(part, word, value)))
    assert done["error"] is None and sizes_of(chat, part) == expected


# ---- the right document --------------------------------------------------------------------
def test_the_part_of_this_chat_is_changed_not_one_with_the_same_word(api, chat):
    """The rehearsal: "the existing box" was read as document ``box`` of another chat, not ``box_2`` of this one."""
    other = Chat(api, chat.project)
    assert (other.make(), chat.make()) == ("box", "box_2")
    done = chat.approve(chat.say(SENTENCE))
    assert done["error"] is None and sizes_of(chat, "box_2") == [120, 80, 40]
    assert len(chat.revisions("box")) == 1 and sizes_of(chat, "box") == [100, 60, 30]


def test_two_parts_that_fit_in_this_chat_are_a_question(chat):
    chat.make(), chat.make()
    view = chat.say(SENTENCE)
    assert view["awaiting"] == "clarification", view["error"]
    question = next(q for q in view["questions"] if q["field"] == "document_name")
    assert sorted(question["choices"]) == ["box", "box_2"]
    assert len(view["questions"]) == 1  # the sizes were given and are not asked again
    done = chat.approve(chat.answer(view, document_name="box"))
    assert done["error"] is None and sizes_of(chat, "box") == [120, 80, 40]
    assert sizes_of(chat, "box_2") == [100, 60, 30]


# ---- a real contradiction, and answers that are no answer ----------------------------------
def test_two_values_for_one_dimension_are_a_question_about_that_dimension(chat):
    box = chat.make()
    view = chat.say("Set the length to 120 mm. Set the length to 130 mm.")
    assert view["awaiting"] == "clarification", view["error"]
    (question,) = view["questions"]
    for part in ("length", "120", "130"):
        assert part in question["question"]
    done = chat.approve(chat.answer(view, **{question["field"]: "130 mm"}))
    assert done["error"] is None and sizes_of(chat, box) == [130, 60, 30]


def test_a_unit_is_not_accepted_as_a_parameter_name(chat):
    """The rehearsal: ``mm`` was stored as the name of the parameter to change."""
    box = chat.make()
    text = f"In document {box} change something to 45 mm."
    rows = {"fields": RECORDED[LIST]["fields"][:0]}
    view = chat.say(text, rows)
    assert view["awaiting"] == "clarification", view["error"]
    again = chat.answer(view, document_name=box, parameter_name="mm", new_value="45 mm")
    assert again["awaiting"] == "clarification", again["error"]
    question = next(q for q in again["questions"] if q["field"] == "parameter_name")
    assert "'mm'" in question["question"] and question["choices"]
    assert "parameter_name" not in again["requirements"]
    assert len(chat.revisions(box)) == 1


# ---- the change API (C18) ------------------------------------------------------------------
def post(chat: Chat, document: str, *changes: tuple[tuple[str, str], float]):  # noqa: ANN201
    items = [
        {
            "feature_id": feature,
            "parameter": parameter,
            "new_value": {"value": value, "unit": "mm"},
        }
        for (feature, parameter), value in changes
    ]
    return chat.api.client.post(
        f"{V1}/projects/{chat.project}/changes",
        json={"document": document, "changes": items},
    )


def test_the_api_takes_several_changes_as_one_request(chat):
    box = chat.make()
    sent = post(chat, box, (LENGTH, 120), (WIDTH, 80), (HEIGHT, 40))
    assert sent.status_code == 201, sent.text
    view = sent.json()
    assert view["status"] == "analyzed" and view["approvable"]
    assert [(c["old_mm"], c["new_mm"]) for c in view["report"]["changes"]] == [
        (100, 120),
        (60, 80),
        (30, 40),
    ]
    volume = view["report"]["geometry"]["volume_mm3"]
    assert (volume["before"], volume["after"]) == (180000, 384000)
    applied = chat.api.client.post(
        f"{V1}/projects/{chat.project}/changes/{view['id']}/approve",
        json={"report_hash": view["report_hash"]},
    )
    assert applied.status_code == 200, applied.text
    assert len(chat.revisions(box)) == 2 and sizes_of(chat, box) == [120, 80, 40]


def test_the_api_refuses_the_same_parameter_twice(chat):
    box = chat.make()
    sent = post(chat, box, (LENGTH, 120), (LENGTH, 130))
    assert sent.status_code in (400, 422), sent.text
    error = sent.json()["error"]
    assert error["code"] == "INVALID_PARAMETERS" and "box_length" in str(error)
    assert chat.changes() == [] and len(chat.revisions(box)) == 1


def test_the_api_takes_one_form_only(chat):
    box = chat.make()
    url = f"{V1}/projects/{chat.project}/changes"
    one = {
        "feature_id": "base_pad",
        "parameter": "length",
        "new_value": {"value": 40, "unit": "mm"},
    }
    for body in (
        {**one, "changes": [one]},
        {},
        {"changes": []},
        {"changes": [one] * 21},
    ):
        sent = chat.api.client.post(url, json={"document": box, **body})
        assert sent.status_code == 422, sent.text
    assert chat.changes() == []


# ---- questions and edits -------------------------------------------------------------------
NOTHING: dict = {
    "fields": []
}  # the model may read nothing; the user's words are enough


def test_a_word_the_part_does_not_have_is_asked_with_the_present_values(chat):
    box = chat.make()
    view = chat.say("Set the thickness to 40 mm.", NOTHING)
    (question,) = view["questions"]
    assert question["field"] == "parameter_name"
    assert "base_pad.length 30 mm" in question["question"]
    assert "base_pad.length" in question["choices"]
    done = chat.approve(chat.answer(view, parameter_name="base_pad.length"))
    assert done["error"] is None and sizes_of(chat, box) == [100, 60, 40]


def test_a_length_without_a_word_is_asked_beside_the_others(chat):
    box = chat.make()
    view = chat.say("Set the length to 120 mm. Also use 45 mm.", NOTHING)
    (question,) = view["questions"]
    assert question["field"] == "parameter_name_2" and "45 mm" in question["question"]
    again = chat.answer(view, parameter_name_2="height")
    done = chat.approve(again)
    assert done["error"] is None and sizes_of(chat, box) == [120, 60, 45]


def test_a_length_that_is_no_change_can_be_left_out(chat):
    box = chat.make()
    view = chat.say("Set the length to 120 mm. The shelf has 45 mm.", NOTHING)
    choice = view["questions"][0]["choices"][-1]
    done = chat.approve(chat.answer(view, parameter_name_2=choice))
    assert done["error"] is None and sizes_of(chat, box) == [120, 60, 30]


def test_a_difference_is_asked_and_never_taken_as_the_new_value(chat):
    box = chat.make()
    view = chat.say("Increase the length by 20 mm.", NOTHING)
    (question,) = view["questions"]
    assert question["field"] == "new_value" and "difference" in question["question"]
    done = chat.approve(chat.answer(view, new_value="120 mm"))
    assert done["error"] is None and sizes_of(chat, box) == [120, 60, 30]


def test_one_value_of_several_can_be_edited_before_the_approval(chat):
    box = chat.make()
    view = chat.say(SENTENCE)
    edited = chat.api.post_settled(
        chat.project, view["id"], "edit", {"answers": {"new_value_2": "70 mm"}}
    )
    done = chat.approve(edited)
    assert done["error"] is None and sizes_of(chat, box) == [120, 70, 40]
    assert sorted(c["status"] for c in chat.changes()) == ["applied", "rejected"]


# ---- which document ------------------------------------------------------------------------
def test_a_document_named_for_sure_wins_over_the_part_of_the_chat(api, chat):
    other = Chat(api, chat.project)
    assert (other.make(), chat.make()) == ("box", "box_2")
    done = chat.approve(chat.say("In document box set the length to 120 mm.", NOTHING))
    assert done["error"] is None and sizes_of(chat, "box") == [120, 60, 30]
    assert len(chat.revisions("box_2")) == 1


def test_box_and_plate_in_one_chat_are_told_apart(chat):
    plate, box = chat.make(PLATE), chat.make()
    done = chat.approve(chat.say("Set the length of the plate to 150 mm.", NOTHING))
    assert done["error"] is None and sizes_of(chat, plate) == [150, 80, 10]
    assert len(chat.revisions(box)) == 1


def test_a_chat_without_a_part_asks_for_the_document(api, chat):
    chat.make()
    view = Chat(api, chat.project).say("Set the length to 120 mm.", NOTHING)
    (question,) = view["questions"]
    assert question["field"] == "document_name" and question["choices"] == ["box"]


def test_a_plate_in_the_chat_is_not_taken_for_a_box(api, chat):
    Chat(api, chat.project).make()
    plate = chat.make(PLATE)
    view = chat.say("Set the length of the box to 120 mm.", NOTHING)
    assert view["awaiting"] == "clarification", view["error"]
    assert view["questions"][0]["field"] == "document_name"
    assert len(chat.revisions(plate)) == 1


def test_parts_of_another_project_are_never_offered(api, chat):
    stranger = Chat(api, api.project())
    stranger.make()
    view = chat.say("Set the length to 120 mm.", NOTHING)
    assert view["questions"][0]["choices"] == []
