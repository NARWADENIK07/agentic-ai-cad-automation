"""Hints from project knowledge for clarification questions (F26, ADR D-037).

A hint is **display data**: a quoted passage with its citation, shown next to a question so the person can decide.
It is never placed in a prompt, never parsed into a number and never written to a requirement. The only caller is the
``clarify`` node, which runs no model. Cited answers are another path: ``agent_core.knowledge_answers`` (F35).
"""

from __future__ import annotations

from typing import Any, Protocol

HINTS_NOTE = (
    "The closest passages in your uploaded documents, ranked by similarity. They may not be the most relevant ones, "
    "and they are reference text, not verified requirements."
)
UNAVAILABLE_NOTE = (
    "Project knowledge could not be searched right now, so no passages are shown."
)
MAX_QUOTE = 300

# One fixed query per field, written here and never taken from user or document text.
HINT_QUERIES: dict[str, str] = {
    "hole_edge_offset": "minimum distance from a hole center to the plate edge",
    "hole_diameter": "hole diameter",
    "plate_thickness": "plate thickness",
    "plate_width": "plate width",
    "plate_length": "plate length",
}
HINTS_PER_QUESTION = 2


class KnowledgeSource(Protocol):
    """Returns ``RetrievalHit``-shaped dicts (``score``, ``text``, ``citation``) for one of the project's own documents."""

    def passages(self, query: str, k: int) -> list[dict[str, Any]]: ...

    def search(self, query: str, k: int) -> list[dict[str, Any]] | None:
        """The closest passages for a question (F35); ``None`` when the project has no documents."""
        ...


def _hint(hit: dict[str, Any]) -> dict[str, Any]:
    c = hit["citation"]
    return {
        "quote": str(c["quote"])[:MAX_QUOTE],
        "score": float(hit["score"]),
        "citation": {
            key: c.get(key)
            for key in (
                "document_id",
                "document_name",
                "document_sha256",
                "chunk_id",
                "page",
                "heading_path",
            )
        },
    }


def add_hints(
    questions: list[dict[str, Any]], source: KnowledgeSource | None, floor: float
) -> list[dict[str, Any]]:
    """Questions with a ``hints`` list (and ``hints_note``) where the project's documents have something to show.

    A failing source leaves the questions as they are and adds ``hints_note`` saying so. The questions' own text and
    choices are never changed.
    """
    if source is None:
        return questions
    out: list[dict[str, Any]] = []
    for question in questions:
        query = HINT_QUERIES.get(str(question.get("field")))
        if query is None:
            out.append(question)
            continue
        try:
            hits = [
                h
                for h in source.passages(query, HINTS_PER_QUESTION)
                if float(h["score"]) >= floor
            ]
        except Exception:  # noqa: BLE001 - hints are optional display data; no failure here may stop the request
            out.append({**question, "hints": [], "hints_note": UNAVAILABLE_NOTE})
            continue
        out.append(
            {
                **question,
                "hints": [_hint(h) for h in hits[:HINTS_PER_QUESTION]],
                "hints_note": HINTS_NOTE,
            }
            if hits
            else question
        )
    return out
