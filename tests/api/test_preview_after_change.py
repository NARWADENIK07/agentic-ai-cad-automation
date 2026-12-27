"""CH-8-NO-PREVIEW: a changed part has a 3D preview of its new shape, like a new part (no FreeCAD).

Found by the owner in the app: after a change the Preview tab said "No 3D preview for this result".
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any

import pytest
from api_support import Api
from changes_chat import PLATE, SENTENCE, Chat
from parts_support import PartMock, sizes

from common.errors import ErrorCode
from common.results import ResultEnvelope

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from glb_support import load_runtime, read_glb, vertex_bounds  # noqa: E402

TWELVE = "Make the plate 12 mm thick."


class PreviewPart(PartMock):
    """Writes a GLB as large as the part. ``broken`` makes the preview fail, as a too large mesh does."""

    broken = False

    def get_capabilities(self):  # noqa: ANN201
        result = super().get_capabilities()
        result.data.features["preview_mesh"] = True
        return result

    def export_document(self, request) -> ResultEnvelope[dict[str, Any]]:  # noqa: ANN001
        if request.target_format != "GLB":
            return super().export_document(request)
        if self.broken:
            return ResultEnvelope.fail(ErrorCode.EXPORT_FAILED, "The mesh is too big.")
        size = sizes(self.inspections[request.document.name])
        path = self.folder / f"{request.document.name}.glb"
        path.write_bytes(
            load_runtime()._glb_bytes(
                [((0, 0, 0), (size[0], 0, 0), tuple(size))], [0, 0, 0], size
            )
        )
        return ResultEnvelope.ok_result(
            {
                "format": "GLB",
                "file": path.as_posix(),
                "triangle_count": 1,
                "bounds_mm": {"min": [0, 0, 0], "max": size},
            }
        )


@pytest.fixture
def chat(tmp_path: Path):  # noqa: ANN201
    api = Api(tmp_path, adapter=PreviewPart(tmp_path / "exports"))
    yield Chat(api, api.project())
    api.runtime.close()


def previews(view: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in view["artifacts"] if a["kind"] == "preview_mesh"]


def mesh(chat: Chat, view: dict[str, Any]) -> dict[str, Any]:
    """The preview of an answer as the web page loads it, with its checksum compared."""
    found = previews(view)
    assert len(found) == 1, f"{len(found)} previews in the answer, expected 1"
    response = chat.api.client.get(found[0]["preview_url"])
    assert response.status_code == 200, response.text
    assert hashlib.sha256(response.content).hexdigest() == found[0]["sha256"]
    return read_glb(response.content)


def shown_size(chat: Chat, view: dict[str, Any]) -> list[float]:
    low, high = vertex_bounds(mesh(chat, view)["positions"])
    return [b - a for a, b in zip(low, high, strict=True)]


def test_the_preview_after_a_change_shows_the_new_size(chat):
    chat.make(PLATE)
    done = chat.approve(chat.say(TWELVE))
    assert done["error"] is None
    assert shown_size(chat, done) == pytest.approx([120, 80, 12])
    (preview,) = previews(done)
    assert preview["revision_id"] == done["revision"]["revision_id"]
    assert preview["bounds_mm"]["max"] == [120, 80, 12]


def test_the_preview_after_a_change_of_three_sizes(chat):
    chat.make()
    done = chat.approve(chat.say(SENTENCE))
    assert shown_size(chat, done) == pytest.approx([120, 80, 40])


def test_a_preview_that_fails_does_not_stop_the_change(chat):
    plate = chat.make(PLATE)
    chat.api.adapter.broken = True
    done = chat.approve(chat.say(TWELVE))
    assert done["error"] is None and len(chat.revisions(plate)) == 2
    assert previews(done) == []
    assert "No 3D preview: The mesh is too big." in done["report"]["limitations"]


# ---- guards: these pass before the fix and must keep passing -------------------------------
def test_the_preview_of_the_first_answer_still_shows_the_old_size(chat):
    """Every answer in the chat keeps its own picture; a change must not write over an older file."""
    first = chat.approve(chat.say(PLATE))
    assert shown_size(chat, first) == pytest.approx([120, 80, 10])
    assert chat.approve(chat.say(TWELVE))["error"] is None
    assert shown_size(chat, first) == pytest.approx([120, 80, 10])


def test_nothing_to_change_makes_no_preview(chat):
    plate = chat.make(PLATE)
    assert chat.approve(chat.say(TWELVE))["error"] is None
    again = chat.say(TWELVE)
    assert again["awaiting"] is None and len(chat.revisions(plate)) == 2
    assert previews(again) == []


def test_a_rejected_change_makes_no_preview(chat):
    chat.make(PLATE)
    view = chat.say(TWELVE)
    done = chat.api.post_settled(chat.project, view["id"], "reject", {})
    assert done["status"] == "rejected" and previews(done) == []
