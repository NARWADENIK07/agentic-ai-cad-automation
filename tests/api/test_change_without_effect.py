"""CH-8-NOOP: a change whose values are already the present ones saves nothing and says so (no FreeCAD).

Found by the owner in the app: "Make the plate 12 mm thick" sent twice saved a second, equal revision.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api
from changes_chat import PLATE, SENTENCE, Chat
from parts_support import PartMock, saved_sizes

TWELVE = "Make the plate 12 mm thick."


@pytest.fixture
def chat(tmp_path: Path):  # noqa: ANN201
    api = Api(tmp_path, adapter=PartMock(tmp_path / "exports"))
    yield Chat(api, api.project())
    api.runtime.close()


def problems(chat: Chat, view: dict[str, Any], document: str, revisions: int) -> list:
    """What is wrong with the answer to a request that asks for what is already there."""
    found = []
    if view["awaiting"] is not None:
        found.append(f"the app waits for: {view['awaiting']}")
    if "nothing to change" not in json.dumps(view).lower():
        found.append("the answer does not say that there is nothing to change")
    if view["awaiting"] == "approval":
        chat.approve(view)
    count = len(chat.revisions(document))
    if count != revisions:
        found.append(f"{count} revisions, expected {revisions}")
    return found


def test_the_same_thickness_twice_saves_one_revision(chat):
    plate = chat.make(PLATE)
    assert chat.approve(chat.say(TWELVE))["error"] is None
    before = chat.file(plate)
    assert problems(chat, chat.say(TWELVE), plate, 2) == []
    assert chat.file(plate) == before


def test_three_sizes_that_are_all_present_save_nothing(chat):
    box = chat.make()
    assert chat.approve(chat.say(SENTENCE))["error"] is None
    assert saved_sizes(chat.file(box)) == [120, 80, 40]
    assert problems(chat, chat.say(SENTENCE), box, 2) == []


def test_the_changes_route_offers_nothing_to_approve(chat):
    box = chat.make()
    body = {
        "document": box,
        "feature_id": "base_pad",
        "parameter": "length",
        "new_value": {"value": 30, "unit": "mm"},
    }
    answer = chat.api.client.post(f"{V1}/projects/{chat.project}/changes", json=body)
    assert "nothing to change" in answer.text.lower()
    assert not answer.json().get("approvable")
    assert len(chat.revisions(box)) == 1


# ---- guards: these pass before the fix and must keep passing -------------------------------
def test_one_new_size_among_present_ones_is_still_a_change(chat):
    box = chat.make()
    names = ("field", "value", "unit", "source_span")
    rows = [
        ("parameter_name", "length", None, "length"),
        ("new_value", 100, "mm", "100 mm"),
        ("parameter_name", "height", None, "height"),
        ("new_value", 40, "mm", "40 mm"),
    ]
    view = chat.say(
        "Set the length of the box to 100 mm and the height to 40 mm.",
        {"fields": [dict(zip(names, r, strict=True)) for r in rows]},
    )
    assert chat.approve(view)["error"] is None
    assert saved_sizes(chat.file(box)) == [100, 60, 40]
    assert len(chat.revisions(box)) == 2


def test_a_small_difference_is_still_a_change(chat):
    plate = chat.make(PLATE)
    view = chat.say("Make the plate 10.1 mm thick.", {"fields": []})
    assert chat.approve(view)["error"] is None
    assert saved_sizes(chat.file(plate)) == [120, 80, 10.1]
    assert len(chat.revisions(plate)) == 2


# ---- the answer and its limits (D-074) -----------------------------------------------------
def length_change(document: str, value: float) -> dict[str, Any]:
    return {
        "document": document,
        "feature_id": "base_pad",
        "parameter": "length",
        "new_value": {"value": value, "unit": "mm"},
    }


def test_the_answer_uses_the_words_of_the_user(chat):
    plate = chat.make(PLATE)
    view = chat.say("Make the plate 10 mm thick.", {"fields": []})
    assert view["status"] == "completed" and view["error"] is None
    assert view["revision"] is None and view["plan"] is None
    assert view["report"]["outcome"] == (
        f"Nothing to change: the thickness of {plate} is already 10 mm. No new revision was saved."
    )
    assert view["report"]["validated"] == []
    assert view["report"]["change"]["status"] == "unchanged"


def test_the_answer_for_three_sizes(chat):
    box = chat.make()
    chat.approve(chat.say(SENTENCE))
    assert chat.say(SENTENCE)["report"]["outcome"] == (
        f"Nothing to change: in {box} the length is already 120 mm, the width is already 80 mm "
        "and the height is already 40 mm. No new revision was saved."
    )


def test_an_unchanged_request_runs_no_operation_and_cannot_be_approved(chat):
    box = chat.make()
    url = f"{V1}/projects/{chat.project}/changes"
    ran: list[Any] = []
    chat.api.adapter.modify_effect = lambda *a: ran.append(a)
    answer = chat.api.client.post(url, json=length_change(box, 30))
    view = answer.json()
    assert answer.status_code == 201 and view["status"] == "unchanged"
    assert view["report"]["outcome"] == "unchanged" and view["error"] is None
    assert view["report"]["warnings"] == [
        {
            "code": "NOTHING_TO_CHANGE",
            "message": f"Nothing to change: base_pad.length of {box} is already 30 mm. No new revision was saved.",
        }
    ]
    assert ran == []
    refused = chat.api.client.post(
        f"{url}/{view['id']}/approve", json={"report_hash": view["report_hash"]}
    )
    assert refused.json()["error"]["code"] == "INVALID_OPERATION"
    assert len(chat.revisions(box)) == 1


@pytest.mark.parametrize(
    ("value", "status"),
    [(30.009, "unchanged"), (30.02, "analyzed")],
    ids=["inside-tolerance", "outside-tolerance"],
)
def test_the_same_means_within_the_tolerance_of_0_01_mm(chat, value, status):
    box = chat.make()
    url = f"{V1}/projects/{chat.project}/changes"
    view = chat.api.client.post(url, json=length_change(box, value)).json()
    assert view["status"] == status


def test_a_value_the_solid_does_not_show_runs_as_before(chat):
    """The settings hold 30 mm, the solid measures 28 mm: the app must not say that all is right."""
    box = chat.make()
    real = chat.api.adapter.inspect_document

    def shorter(ref):  # noqa: ANN001, ANN202
        result = real(ref)
        result.data["body"]["bounding_box_mm"]["size"][2] = 28.0
        return result

    chat.api.adapter.inspect_document = shorter
    url = f"{V1}/projects/{chat.project}/changes"
    view = chat.api.client.post(url, json=length_change(box, 30)).json()
    assert view["status"] == "analyzed"
