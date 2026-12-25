"""CH-8: talk to the API like a person in one chat, with the recorded answers of ``llama3.1:8b`` (2026-12-25)."""

from __future__ import annotations

from typing import Any

from api_support import V1, Api

from llm_gateway import FakeProvider

BOX = "Create a box with length 100 mm, width 60 mm and height 30 mm."
PLATE = (
    "Create a mounting plate 120 mm long, 80 mm wide and 10 mm thick with four 8 mm holes, "
    "10 mm from the edges."
)
LIST = "Change the box dimensions to:\nLength: 120 mm\nWidth: 80 mm\nHeight: 40 mm"
SENTENCE = (
    "Modify the existing box. Set its length to 120 mm, width to 80 mm, "
    "and height to 40 mm."
)
WORDS = (
    "Modify the existing box. Set its length to one hundred and twenty millimeters, its width to "
    "eighty millimeters, and its height to forty millimeters. Keep the same rectangular box shape."
)


def _fields(*rows: tuple[str, Any, str | None, str | None]) -> dict[str, Any]:
    names = ("field", "value", "unit", "source_span")
    return {"fields": [dict(zip(names, r, strict=True)) for r in rows]}


# What the model answered to the extraction prompt. It rewrites words, drops values and leaves names out.
RECORDED: dict[str, dict[str, Any]] = {
    BOX: _fields(
        ("length", 100, "mm", "length 100 mm"),
        ("width", 60, "mm", "width 60 mm"),
        ("height", 30, "mm", "height 30 mm"),
    ),  # not recorded: any correct answer does
    PLATE: _fields(
        ("plate_length", 120, "mm", "120 mm long"),
        ("plate_width", 80, "mm", "80 mm wide"),
        ("plate_thickness", 10, "mm", "10 mm thick"),
        ("hole_count", 4, None, "four"),
        ("hole_diameter", 8, "mm", "8 mm holes"),
        ("hole_edge_offset", 10, "mm", "10 mm from the edges"),
    ),  # not recorded either
    LIST: _fields(
        (
            "document_name",
            "Change the box dimensions",
            None,
            "Change the box dimensions to:",
        ),
        ("parameter_name", "Length", "mm", "Length: 120 mm"),
        ("parameter_name", "Width", "mm", "Width: 80 mm"),
        ("parameter_name", "Height", "mm", "Height: 40 mm"),
        ("new_value", "120", "mm", "120 mm"),
        ("new_value", "80", "mm", "80 mm"),
        ("new_value", "40", "mm", "40 mm"),
    ),
    SENTENCE: _fields(
        ("document_name", "Modify the existing box", None, "Modify the existing box"),
        ("parameter_name", "length", "mm", "Set its length to 120 mm"),
        ("new_value", "120", "mm", "Set its length to 120 mm"),
        ("parameter_name", "width", None, "Set its width to 80 mm"),
        ("new_value", "80", "mm", "Set its width to 80 mm"),
        ("parameter_name", "height", None, "and height to 40 mm"),
    ),
    WORDS: _fields(
        ("document_name", "box", None, "Modify the existing box."),
        (
            "parameter_name",
            "length",
            "millimeters",
            "one hundred and twenty millimeters",
        ),
        ("parameter_name", "width", "millimeters", "its width to eighty millimeters"),
        ("parameter_name", "height", "millimeters", "its height to forty millimeters"),
    ),
    "Set the length to 120 mm.": _fields(
        ("new_value", "120", "mm", "Set the length to 120 mm."),
    ),
    "Set the height of the box to 40 mm.": _fields(
        ("document_name", None, None, None),
        ("parameter_name", "height", "mm", "Set the height of the box to 40 mm."),
        ("new_value", "40", "mm", "40 mm"),
    ),
    "Set the length to 120 mm. Set the length to 130 mm.": _fields(
        ("new_value", "120", "mm", "Set the length to 120 mm."),
        ("new_value", "130", "mm", "Set the length to 130 mm."),
    ),
    "Make the plate 12 mm thick.": _fields(
        ("document_name", "plate", None, "Make the plate 12 mm thick."),
        ("parameter_name", "12", "mm", "12 mm"),
    ),
}


def intent_of(text: str) -> str:
    return {BOX: "create_box", PLATE: "create_mounting_plate"}.get(
        text, "modify_parameter"
    )


class Chat:
    """One conversation of a project."""

    def __init__(self, api: Api, project: str) -> None:
        self.api, self.project = api, project
        self.id: str | None = None

    def say(self, text: str, extracted: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send ``text``, wait, return the request view."""
        # A new model per request: an answer nobody asked for must not reach the next one.
        self.api.provider = FakeProvider(
            [
                {"intent": intent_of(text), "confidence": 1.0, "reason": "test"},
                RECORDED[text] if extracted is None else extracted,
            ]
        )
        body = {"text": text} | ({"conversation_id": self.id} if self.id else {})
        sent = self.api.client.post(f"{V1}/projects/{self.project}/requests", json=body)
        assert sent.status_code == 202, sent.text
        view = self.api.settle(self.project, sent.json()["id"], timeout=60)
        self.id = view["conversation_id"]
        return view

    def answer(self, view: dict[str, Any], **answers: str) -> dict[str, Any]:
        return self.api.post_settled(
            self.project, view["id"], "clarifications", {"answers": answers}
        )

    def approve(self, view: dict[str, Any]) -> dict[str, Any]:
        assert view["awaiting"] == "approval", (view["questions"], view["error"])
        return self.api.post_settled(
            self.project,
            view["id"],
            "approve",
            {"plan_hash": view["approval"]["plan_hash"]},
        )

    def make(self, text: str = BOX) -> str:
        """Build a new part in this chat and return its document name."""
        done = self.approve(self.say(text))
        assert done["error"] is None and done["revision"], done
        return done["plan"]["document_name"]

    def revisions(self, document: str) -> list[dict[str, Any]]:
        return self.api.client.get(
            f"{V1}/projects/{self.project}/documents/{document}/revisions"
        ).json()["items"]

    def file(self, document: str, number: int = -1) -> bytes:
        """The revision file; the newest one by default."""
        revision = self.revisions(document)[number]
        return self.api.client.get(
            f"{V1}/projects/{self.project}/documents/{document}/revisions/{revision['id']}/download"
        ).content

    def changes(self) -> list[dict[str, Any]]:
        return self.api.client.get(f"{V1}/projects/{self.project}/changes").json()[
            "items"
        ]
