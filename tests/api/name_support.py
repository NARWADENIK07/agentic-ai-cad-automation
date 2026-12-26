"""F58-PART-NAME: requests for a new part that say what the part is called, with a scripted model."""

from __future__ import annotations

from typing import Any

from api_support import V1
from changes_chat import Chat

from llm_gateway import FakeProvider

SIZE = "40 mm long, 30 mm wide and 20 mm high"
# The words of the owner's test with Claude Desktop, 2026-12-26.
OWNER = (
    "Create a completely new part named security_test_block: "
    "a rectangular block 40 × 30 × 20 mm."
)
KINDS = {
    "box": ("create_box", f"a box named {{name}}, {SIZE}"),
    "cylinder": (
        "create_cylinder",
        "a cylinder named {name}, 30 mm in diameter and 50 mm high",
    ),
    "plate": (
        "create_mounting_plate",
        "a mounting plate named {name}, 120 mm long, 80 mm wide and 10 mm thick with four 8 mm holes, "
        "10 mm from the edges",
    ),
}
_VALUES: dict[str, list[tuple[str, Any, str | None, str]]] = {
    "create_box": [
        ("length", 40, "mm", "40 mm long"),
        ("width", 30, "mm", "30 mm wide"),
        ("height", 20, "mm", "20 mm high"),
    ],
    "create_cylinder": [
        ("diameter", 30, "mm", "30 mm in diameter"),
        ("height", 50, "mm", "50 mm high"),
    ],
    "create_mounting_plate": [
        ("plate_length", 120, "mm", "120 mm long"),
        ("plate_width", 80, "mm", "80 mm wide"),
        ("plate_thickness", 10, "mm", "10 mm thick"),
        ("hole_count", 4, None, "four"),
        ("hole_diameter", 8, "mm", "8 mm holes"),
        ("hole_edge_offset", 10, "mm", "10 mm from the edges"),
    ],
}
_OWNER_VALUES = [
    ("length", 40, "mm", "40 × 30 × 20 mm"),
    ("width", 30, "mm", "30 × 20 mm"),
    ("height", 20, "mm", "20 mm"),
]


def script(
    text: str, intent: str = "create_box", model_name: str | None = None
) -> list[dict[str, Any]]:
    """The two answers of the model. ``model_name`` is a document name that the model reports by itself."""
    rows = list(_OWNER_VALUES if text == OWNER else _VALUES[intent])
    if model_name is not None:
        rows.append(("document_name", model_name, None, model_name))
    names = ("field", "value", "unit", "source_span")
    return [
        {"intent": intent, "confidence": 1.0, "reason": "test"},
        {"fields": [dict(zip(names, r, strict=True)) for r in rows]},
    ]


def ask(
    chat: Chat,
    text: str,
    intent: str = "create_box",
    model_name: str | None = None,
    **body: Any,
) -> dict[str, Any]:
    """Send a request for a new part in a conversation of its own; return the settled view."""
    chat.api.provider = FakeProvider(script(text, intent, model_name))
    sent = chat.api.client.post(
        f"{V1}/projects/{chat.project}/requests", json={"text": text} | body
    )
    assert sent.status_code == 202, sent.text
    return chat.api.settle(chat.project, sent.json()["id"], timeout=60)


def box(name: str) -> str:
    return f"Create a box named {name}, {SIZE}."


def planned(view: dict[str, Any]) -> str:
    assert view["awaiting"] == "approval", (view["questions"], view["error"])
    return view["approval"]["plan"]["document_name"]


def name_question(view: dict[str, Any]) -> dict[str, Any]:
    """The one question about the name. Fails with the plan's name when the request went on without asking."""
    plan = (view.get("approval") or {}).get("plan") or {}
    assert view["awaiting"] == "clarification", (
        f"not asked; the plan says {plan.get('document_name')!r}, notes {plan.get('limitations')}"
    )
    (question,) = view["questions"]
    assert question["field"] == "document_name", question
    return question


def documents(chat: Chat) -> list[str]:
    listed = chat.api.client.get(f"{V1}/projects/{chat.project}/documents")
    return sorted(d["name"] for d in listed.json()["items"])
