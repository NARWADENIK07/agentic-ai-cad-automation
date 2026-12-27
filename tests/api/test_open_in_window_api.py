"""D-077 part (b): ``POST .../revisions/{id}/show`` opens a saved version in the FreeCAD window."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from api_support import V1, Api
from changes_chat import PLATE, Chat
from test_live_changes_api import TWELVE, WindowPart

from cad_adapters.freecad_live import FreeCADLiveAdapter
from cad_adapters.freecad_live.client import HOME_ENV
from common.errors import CADError, ErrorCode


class LivePart(WindowPart):
    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.adapter_id = "freecad_live"


@pytest.fixture
def chat(tmp_path: Path):  # noqa: ANN201
    api = Api(
        tmp_path,
        adapter=LivePart(tmp_path / "exports"),
        default_adapter="freecad_live",
    )
    yield Chat(api, api.project())
    api.runtime.close()


def show(chat: Chat, document: str, revision: str, client=None):  # noqa: ANN001, ANN201
    return (client or chat.api.client).post(
        f"{V1}/projects/{chat.project}/documents/{document}/revisions/{revision}/show"
    )


def test_the_first_version_opens_and_nothing_in_the_project_changes(chat):
    plate = chat.make(PLATE)
    chat.approve(chat.say(TWELVE))
    before = chat.revisions(plate)
    chat.api.adapter.shown.clear()
    chat.api.adapter.answer = ("new_tab", "not_open")
    first = min(before, key=lambda r: r["number"])
    answer = show(chat, plate, first["id"])
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"document": plate, "number": 1, "shown": "new_tab"}
    (shown,) = chat.api.adapter.shown
    assert shown["title"] == f"{plate} r0001" and shown["revision"] == first["id"]
    assert shown["content"] == chat.file(plate, before.index(first))
    assert not shown.get("changes") and chat.revisions(plate) == before


def test_a_closed_window_says_what_to_do(chat):
    plate = chat.make(PLATE)
    chat.api.adapter.answer = CADError(
        ErrorCode.SESSION_UNAVAILABLE, "Start FreeCAD with the CAD Studio Live add-on."
    )
    answer = show(chat, plate, chat.revisions(plate)[0]["id"])
    assert answer.status_code == 503
    assert "Start FreeCAD" in answer.json()["error"]["message"]


def test_an_uploaded_document_is_not_opened(chat):
    plate = chat.make(PLATE)
    sent = chat.api.client.post(
        f"{V1}/projects/{chat.project}/documents/guest/import",
        content=chat.file(plate),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert sent.status_code == 201, sent.text
    answer = show(chat, "guest", chat.revisions("guest")[0]["id"])
    assert answer.status_code == 422, answer.text
    assert answer.json()["error"]["code"] == "CAPABILITY_UNSUPPORTED"
    assert chat.api.adapter.shown == []


def test_only_people_who_may_make_requests_open_a_tab(chat):
    plate = chat.make(PLATE)
    revision = chat.revisions(plate)[0]["id"]
    assert show(chat, plate, revision, chat.api.anonymous()).status_code == 401
    viewer = chat.api.add_member(chat.project, "vera@example.test", "viewer")
    assert show(chat, plate, revision, viewer).status_code == 403
    stranger = chat.api.sign_in("mallory@example.test")
    assert show(chat, plate, revision, stranger).status_code == 404
    other = chat.make(PLATE)
    assert show(chat, other, revision).status_code == 404  # of another document
    assert chat.api.adapter.shown == []


def test_without_the_setting_no_window_is_looked_for(tmp_path, monkeypatch):
    monkeypatch.delenv(HOME_ENV, raising=False)
    api = Api(tmp_path, adapter=WindowPart(tmp_path / "exports"))
    api.runtime.adapters.register_instance(FreeCADLiveAdapter())
    chat = Chat(api, api.project())
    plate = chat.make(PLATE)
    answer = show(chat, plate, chat.revisions(plate)[0]["id"])
    assert answer.status_code == 503 and HOME_ENV in json.dumps(answer.json())
    api.runtime.close()
