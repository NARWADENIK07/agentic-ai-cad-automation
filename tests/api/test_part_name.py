"""F58-PART-NAME: a new part gets the name that the request says, or the person is asked (no FreeCAD).

Found by the owner on 2026-12-26: asked for ``security_test_block``, the plan said ``box_6``, without a word about it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from api_support import V1, Api
from changes_chat import BOX, Chat
from name_support import (
    KINDS,
    OWNER,
    SIZE,
    ask,
    box,
    documents,
    name_question,
    planned,
    script,
)
from parts_support import PartMock, saved_sizes

from llm_gateway import FakeProvider


@pytest.fixture
def chat(tmp_path: Path):  # noqa: ANN201
    api = Api(tmp_path, adapter=PartMock(tmp_path / "exports"))
    yield Chat(api, api.project())
    api.runtime.close()


def notes(view: dict) -> str:
    return " ".join(view["approval"]["plan"]["limitations"])


# ---- a stated name is used -----------------------------------------------------------------
def test_the_owners_request_gets_its_name(chat):
    assert planned(ask(chat, OWNER)) == "security_test_block"


@pytest.mark.parametrize("kind", KINDS)
def test_a_stated_name_is_the_name_of_the_plan_and_of_the_saved_part(chat, kind):
    intent, words = KINDS[kind]
    view = ask(chat, f"Create {words.format(name='Test-part_7')}.", intent)
    if (
        view["awaiting"] == "clarification"
    ):  # the plate asks from where holes are measured
        assert [q["field"] for q in view["questions"]] == ["hole_reference"]
        view = chat.answer(view, hole_reference="edges")
    assert planned(view) == "Test-part_7"
    assert "'Test-part_7'" in view["approval"]["plan"]["summary"]
    if kind == "cylinder":
        return  # PartMock keeps no cylinder; the saved one is checked with real FreeCAD
    done = chat.approve(view)
    assert done["error"] is None and documents(chat) == ["Test-part_7"]


@pytest.mark.parametrize(
    "words",
    [
        "Create a box called cover_a, {size}.",
        "Create a box, {size}. Name it cover_a.",
        "Create a box, {size}. Call it cover_a.",
        'Create a box named "cover_a", {size}.',
        "Create a box with the name cover_a, {size}.",
    ],
)
def test_the_usual_ways_to_say_a_name(chat, words):
    assert planned(ask(chat, words.format(size=SIZE))) == "cover_a"


def test_an_edited_plan_keeps_the_name(chat):
    view = ask(chat, box("cover_a"))
    edited = chat.api.post_settled(
        chat.project, view["id"], "edit", {"answers": {"length": "45 mm"}}
    )
    assert planned(edited) == "cover_a"


# ---- a name that cannot be used is asked, never replaced without a word -----------------------
def test_a_taken_name_is_asked_and_the_other_part_stays(chat):
    first = chat.approve(ask(chat, box("cover_a")))
    assert first["plan"]["document_name"] == "cover_a"
    before = chat.file("cover_a")
    view = ask(chat, box("cover_a"))
    question = name_question(view)
    assert "cover_a" in question["question"] and "already" in question["question"]
    assert question["choices"] == ["cover_a_2", "box"]  # both are free
    answered = chat.answer(view, document_name="cover_a_2")
    assert planned(answered) == "cover_a_2" and "'cover_a'" in notes(answered)
    assert chat.approve(answered)["error"] is None
    assert documents(chat) == ["cover_a", "cover_a_2"]
    assert chat.file("cover_a") == before and len(chat.revisions("cover_a")) == 1


@pytest.mark.parametrize(
    "said",
    ['"cover plate"', "../secret", "a/b", "nul", "_cover", "x" * 81, "größe"],
)
def test_a_name_that_is_not_allowed_is_asked(chat, said):
    view = ask(chat, box(said))
    question = name_question(view)
    assert "letters, digits" in question["question"]
    assert question["choices"] == ["box"]
    answered = chat.answer(view, document_name="cover_b")
    assert planned(answered) == "cover_b" and "was not used" in notes(answered)


@pytest.mark.parametrize(
    ("said", "choices"),
    [
        ('"cover plate"', ["box_3"]),
        ("after the customer", ["box_3"]),
        ("box", ["box_3"]),  # the numbered name and the automatic one are the same
        ("box_2", ["box_2_2", "box_3"]),
    ],
)
def test_the_choices_are_distinct_when_boxes_exist(chat, said, choices):
    """The owner's try, 2026-12-26: "box" and "box_2" exist."""
    for name in ("box", "box_2"):
        view = ask(chat, f"Create a box {SIZE}.")
        assert planned(view) == name and chat.approve(view)["error"] is None
    assert name_question(ask(chat, box(said)))["choices"] == choices


def test_an_answer_is_checked_like_the_request(chat):
    chat.approve(ask(chat, box("cover_a")))
    view = ask(chat, box("a/b"))
    name_question(view)
    again = chat.answer(view, document_name="../secret")
    assert "letters, digits" in name_question(again)["question"]
    taken = chat.answer(again, document_name="cover_a")
    assert "already" in name_question(taken)["question"]


def test_two_names_are_asked(chat):
    text = f"Create a box named cover_a, {SIZE}. Call it cover_b."
    question = name_question(ask(chat, text))
    assert question["choices"] == ["cover_a", "cover_b"]


def test_an_unclear_end_of_the_name_is_asked(chat):
    """ "named security test block": one word would be a guess."""
    question = name_question(ask(chat, box("security test block")))
    assert "security" in question["question"]


# ---- what must stay as it is ------------------------------------------------------------------
def test_control_without_a_name_the_parts_are_numbered(chat):
    assert chat.make() == "box"
    second = chat.say(BOX)
    assert planned(second) == "box_2" and "name" not in notes(second)


def test_control_a_name_that_only_the_model_says_is_not_used(chat):
    view = ask(chat, f"Create a box {SIZE}.", model_name="gear_cover")
    assert planned(view) == "box"


def test_control_a_name_taken_before_the_approval_is_a_conflict(chat):
    """Two plans with one name: the second approval fails and the first part stays."""
    one, two = ask(chat, box("cover_a")), ask(chat, box("cover_a"))
    assert planned(one) == planned(two)
    name = planned(one)
    assert chat.approve(one)["error"] is None
    before = chat.file(name)
    late = chat.approve(two)
    assert late["error"]["code"] == "CONFLICT"
    assert chat.file(name) == before and saved_sizes(before) == [40, 30, 20]
    assert len(chat.revisions(name)) == 1


def test_a_named_part_can_be_changed_by_its_name(chat):
    chat.approve(ask(chat, box("cover_a")))
    assert "cover_a" in documents(chat)
    names = ("field", "value", "unit", "source_span")
    rows = [
        ("document_name", "cover_a", None, "cover_a"),
        ("parameter_name", "box_length", None, "box_length"),
        ("new_value", 50, "mm", "50 mm"),
    ]
    changed = chat.approve(
        chat.say(
            "In document cover_a set box_length to 50 mm.",
            {"fields": [dict(zip(names, r, strict=True)) for r in rows]},
        )
    )
    assert changed["error"] is None and len(chat.revisions("cover_a")) == 2


def test_an_assistant_is_asked_and_gets_the_name(chat):
    made = chat.api.client.post(
        f"{V1}/assistant-tokens", json={"name": "Claude Desktop"}
    ).json()
    helper = {"Authorization": f"Bearer {made['token']}"}
    base = f"{V1}/projects/{chat.project}/requests"

    text = box("a/b")
    chat.api.provider = FakeProvider(script(text))
    sent = chat.api.client.post(base, json={"text": text}, headers=helper).json()
    view = chat.api.settle(chat.project, sent["id"])
    name_question(view)
    answered = chat.api.client.post(
        f"{base}/{sent['id']}/clarifications",
        json={"answers": {"document_name": "cover_a"}},
        headers=helper,
    )
    assert answered.status_code == 202
    assert planned(chat.api.settle(chat.project, sent["id"])) == "cover_a"


# ---- words that are no names (D-081, point 7) --------------------------------------------------
@pytest.mark.parametrize(
    "said",
    [
        "named after the customer",
        "named After the customer",
        "called as in the drawing",
        "named by the customer",
        "called like the old one",
        "named the same as before",
        "called a cover",
        "called an insert",
        "named this",
        "called that",
        "named it",
        "called something",
        "named something useful",
        "called for in the order",
        "named accordingly",
        "with the name of the customer",
    ],
)
def test_a_word_that_is_no_name_is_asked(chat, said):
    question = name_question(ask(chat, f"Create a box {said}, {SIZE}."))
    assert question["choices"] == ["box"]


@pytest.mark.parametrize(
    "said", ["Name it after the customer.", "Call it something.", "Call it a cover."]
)
def test_a_sentence_without_a_name_is_asked(chat, said):
    name_question(ask(chat, f"Create a box, {SIZE}. {said}"))


@pytest.mark.parametrize(
    "said",
    [
        "for a customer called Acme",
        "with a corner named c1",
        "not named cover_a",
    ],
)
def test_a_name_that_may_belong_to_something_else_is_asked(chat, said):
    name_question(ask(chat, f"Create a box {said}, {SIZE}."))


@pytest.mark.parametrize("said", ["cover 2", "salt and pepper", "cover for the pump"])
def test_a_name_that_may_go_on_is_asked(chat, said):
    name_question(ask(chat, box(said)))


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("The customer is called Acme.", None),
        ("The material should be called S235.", None),
        ("The part is called cover_a.", "cover_a"),
        ("It should be named cover_a.", "cover_a"),
    ],
)
def test_who_is_called_so(chat, said, name):
    view = ask(chat, f"Create a box, {SIZE}. {said}")
    if name is None:
        name_question(view)
    else:
        assert planned(view) == name


# ---- a naming word that the reader does not understand (D-081, point 8) --------------------------
@pytest.mark.parametrize(
    "said",
    [
        "Name the part cover_a.",
        "Please name this box cover_a.",
        "The name is cover_a.",
        "Part name: cover_a.",
        "Name: cover_a",
        "Title: cover_a",
        "The title should be cover_a.",
        "Label it cover_a.",
        "Label the part cover_a.",
        "It is labelled cover_a.",
        "Titled cover_a.",
        "Use cover_a as its name.",
        "Rename it to cover_a.",
        "Call the part cover_a.",
        "It must be named",
    ],
)
def test_a_naming_word_without_a_name_is_asked(chat, said):
    view = ask(chat, f"Create a box, {SIZE}. {said}")
    assert name_question(view)["choices"] == ["box"]
    assert planned(chat.answer(view, document_name="cover_a")) == "cover_a"


def test_control_a_naming_word_beside_a_clear_name_is_not_asked(chat):
    text = f"Create a box named cover_a, {SIZE}. The title of the order is Smith."
    assert planned(ask(chat, text)) == "cover_a"


def test_control_a_naming_word_inside_another_word_is_not_asked(chat):
    text = f"Create a box, {SIZE}, for the tournament and the entitlement file_name."
    assert planned(ask(chat, text)) == "box"


def test_the_owners_example_never_gives_a_part_called_after(chat):
    """ "bracket" is refused by the shape guard (D-071) before any name is read."""
    view = ask(chat, f"Create a bracket named after the customer, {SIZE}.")
    assert view["error"]["code"] == "CAPABILITY_UNSUPPORTED"
    assert view["approval"] is None and documents(chat) == []
