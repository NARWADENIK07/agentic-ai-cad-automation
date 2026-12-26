"""D-077 through the API: which change goes to the window, and what the answer says (no FreeCAD, no window)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api
from changes_chat import PLATE, SENTENCE, Chat
from parts_support import PartMock

from common.errors import CADError, ErrorCode

TWELVE = "Make the plate 12 mm thick."


class WindowPart(PartMock):
    """A part adapter with a window that writes down what it is asked to show."""

    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.named: list[tuple[str, str]] = []
        self.shown: list[dict[str, Any]] = []
        self.answer: tuple[str, str | None] | Exception = ("same_tab", None)

    def document_saved(self, document: str, revision: str, title: str) -> None:
        self.named.append((revision, title))

    def show_revision(self, file: Path, **fields: Any) -> tuple[str, str | None]:
        self.shown.append({"content": file.read_bytes(), **fields})
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def chat(tmp_path: Path):  # noqa: ANN201
    api = Api(tmp_path, adapter=WindowPart(tmp_path / "exports"))
    yield Chat(api, api.project())
    api.runtime.close()


def test_a_new_part_is_named_and_a_change_is_shown(chat):
    window = chat.api.adapter
    plate = chat.make(PLATE)
    first = chat.revisions(plate)[0]["id"]
    assert window.named == [(first, f"{plate} r0001")] and window.shown == []
    view = chat.say(TWELVE)
    assert window.shown == []  # nothing before approval
    done = chat.approve(view)
    (shown,) = window.shown
    assert shown["content"] == chat.file(plate)  # the saved revision, not a draft
    assert shown["base"] == first
    assert shown["revision"] == done["revision"]["revision_id"]
    assert shown["title"] == f"{plate} r0002"
    assert shown["changes"] == [("base_pad", "length", 12.0)]
    assert shown["size_mm"] == [120, 80, 12]
    assert shown["volume_mm3"] == pytest.approx(115200)
    assert "FreeCAD" not in json.dumps(done["report"]["limitations"])


def test_three_sizes_are_shown_in_one_go(chat):
    chat.make()
    chat.approve(chat.say(SENTENCE))
    (shown,) = chat.api.adapter.shown
    assert [c[2] for c in shown["changes"]] == [120, 80, 40]


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        (
            ("new_tab", "changed_by_hand"),
            "Shown in a new tab in FreeCAD, because the part was changed by hand there.",
        ),
        (
            CADError(ErrorCode.SESSION_UNAVAILABLE, "FreeCAD was closed."),
            "Not shown in FreeCAD: FreeCAD was closed.",
        ),
        (
            RuntimeError("/secret/path"),
            "Not shown in FreeCAD: the window did not answer as expected.",
        ),
    ],
)
def test_the_change_is_saved_whatever_the_window_does(chat, answer, text):
    plate = chat.make(PLATE)
    chat.api.adapter.answer = answer
    done = chat.approve(chat.say(TWELVE))
    assert done["error"] is None and len(chat.revisions(plate)) == 2
    assert text in done["report"]["limitations"]
    assert "/secret" not in json.dumps(done)


def test_nothing_to_change_and_a_rejected_change_show_nothing(chat):
    chat.make(PLATE)
    view = chat.say(TWELVE)
    chat.api.post_settled(chat.project, view["id"], "reject", {})
    chat.approve(chat.say(TWELVE))
    chat.say(TWELVE)
    assert len(chat.api.adapter.shown) == 1


def test_a_part_that_came_from_an_upload_is_never_opened_in_the_window(chat):
    """The same content, but uploaded: a full FreeCAD window opens a file with more rights."""
    plate = chat.make(PLATE)
    content = io.BytesIO(chat.file(plate))
    assert zipfile.is_zipfile(content)
    base = f"{V1}/projects/{chat.project}/documents"
    sent = chat.api.client.post(
        f"{base}/guest/import",
        content=content.getvalue(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert sent.status_code == 201, sent.text
    view = chat.say(
        "Set base_pad.length of guest to 12 mm.",
        {
            "fields": [
                {"field": f, "value": v, "unit": u, "source_span": x}
                for f, v, u, x in (
                    ("document_name", "guest", None, "guest"),
                    ("parameter_name", "base_pad.length", None, "base_pad.length"),
                    ("new_value", 12, "mm", "12 mm"),
                )
            ]
        },
    )
    done = chat.approve(view)
    assert done["error"] is None and chat.api.adapter.shown == []
    assert (
        "Not shown in FreeCAD: only parts made by the studio are opened there."
        in done["report"]["limitations"]
    )
