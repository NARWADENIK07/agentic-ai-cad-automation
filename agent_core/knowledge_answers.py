"""Cited answers from project documents (F35, ADR D-084).

The model gets the question and a few passages (untrusted text) and returns sentences with passage ids. Code decides
whether they are shown: every item cites a passage that was sent, and every number in it stands in a cited passage. A
real id does not prove that the passage says the sentence; the person can open the passage.

An answer is text for the screen. It is never read back into a requirement, a plan or another prompt.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_core.requirements.numbers import NUMBER_WORDS, canonical_unit
from agent_core.requirements.shapes import may_be_a_change

MAX_QUESTION_CHARS = 500
PASSAGES_SENT = 8  # at most about 9,600 characters: fits a context of 8192 tokens
PASSAGES_SHOWN = 5  # under an answer that was not written
MAX_SENTENCES = 6

Outcome = Literal[
    "answered", "passages_only", "not_found", "cloud_model", "no_documents"
]


class CitedSentence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=600)
    passages: list[str] = Field(description="ids of the passages that say this")


class ModelAnswer(BaseModel):
    """What the model returns. It is shown only after ``refusal`` has found nothing."""

    model_config = ConfigDict(extra="forbid")

    found: bool
    sentences: list[CitedSentence] = Field(
        default_factory=list, max_length=MAX_SENTENCES
    )


class AnswerCheck(BaseModel):
    """The second look of the local model (D-085): do the sentences give what the question asks for?

    ``asked_for`` comes first, so that the model names it before it decides. It is not used otherwise.
    """

    model_config = ConfigDict(extra="forbid")

    asked_for: str
    answers: bool


# ---- a refused request that is a question (D-085, 2B) -------------------------------------
_ASKS = re.compile(
    r"^\W*(?:(?:for|at|in|on|by|to|from|with|under|after)\s+)?"
    r"(?:what|which|who|whom|whose|when|where|why|how)\b(?!\s+about\s+(?:an?|another)\b)",
    re.I,
)
_ABOUT_BUILDING = re.compile(
    r"\b(?:creat(?:e|es|ed|ing)|mak(?:e|es|ing)|made|build|builds|building|built|design|designs|designing|designed"
    r"|draw|draws|drawing|drawn|model|models|modell?ing|sketch|generate|generating|construct|constructing)\b"
    r"|\d\s*(?:mm|cm|m|in|inch|inches|\")(?![a-z])",
    re.I,
)


def is_plain_question(text: str) -> bool:
    """May a request that the classification refused still be looked up in the documents?

    Only when it opens with a question word, says nothing about building something and gives no length. Whatever
    could be a request to build or change a part keeps its refusal.
    """
    return (
        len(text) <= MAX_QUESTION_CHARS
        and _ASKS.search(text) is not None
        and _ABOUT_BUILDING.search(text) is None
    )


_MOVES = re.compile(r"\b(?:mov(?:e|es|ing)|shift(?:s|ing)?)\b", re.I)


def is_question_not_change(text: str) -> bool:
    """Is a request that the model calls a change of a part a question about the documents (D-086, 1A)?

    A plain question without a digit and without a word that can mean a change. Everything else stays a change.
    """
    return (
        is_plain_question(text)
        and not any(c.isdigit() for c in text)
        and not may_be_a_change(text)
        and _MOVES.search(text) is None
    )


# ---- a question that asks for a number (D-086, 2A) ----------------------------------------
_ASKS_A_NUMBER = re.compile(
    r"\bhow many\b"
    r"|\bin (?:milli|centi)?met(?:re|er)s?\b|\bin (?:mm|cm|inch(?:es)?|degrees|percent|seconds|minutes|hours|days"
    r"|weeks|months|years|grams|kg|kilograms?|kilos|lit(?:re|er)s?|bar|psi|rpm)\b",
    re.I,
)
_STATES_A_NUMBER = re.compile(
    r"(?<![a-z\d])\d"  # not the digit of a name: T6, M8
    r"|\b(?:one(?!\s+of\b)|"
    + "|".join(w for w in NUMBER_WORDS if w != "one")
    + r"|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty"
    r"|ninety|hundred|thousand|dozen|half|once|twice|single)\b",
    re.I,
)


def lacks_the_number(question: str, sentences: list[dict[str, Any]]) -> bool:
    """Does ``question`` ask for a number ("how many", "in millimetres") that no sentence states?

    "How far", "how long" and the like are left out on purpose: "well away from the edge" can answer them.
    """
    return _ASKS_A_NUMBER.search(question) is not None and not any(
        _STATES_A_NUMBER.search(s["text"]) for s in sentences
    )


# ---- numbers -----------------------------------------------------------------------------
_NUMBER = re.compile(
    r"(?P<n>\d+(?:[.,]\d+)*)(?:\s*-?\s*(?P<u>[a-z°%\"]+))?(?P<next>\s+[a-z]+)?", re.I
)
_WORDS = re.compile(
    # "one" is left out: "one of the plates" states no number
    r"\b(?P<n>"
    + "|".join(w for w in NUMBER_WORDS if w != "one")
    + r")\b(?:[\s-]+(?P<u>[a-z°%\"]+))?(?P<next>\s+[a-z]+)?",
    re.I,
)
_ARTICLES = frozenset({"the", "a", "an", "each", "this", "that", "our"})
_OTHER_UNITS = {
    "%": "%", "percent": "%", "°": "deg", "degree": "deg", "°c": "°c", "°f": "°f", "bar": "bar", "psi": "psi",
    "rpm": "rpm", "n": "n", "nm": "nm", "kg": "kg", "g": "g", "lb": "lb", "µm": "um", "um": "um", "second": "second",
    "minute": "minute", "min": "minute", "hour": "hour", "h": "hour", "day": "day", "week": "week", "month": "month",
    "year": "year",
}  # fmt: skip


def _value(raw: str) -> float | str:
    """``8``, ``8.0`` and ``8,0`` are equal; ``1,000`` (one or one thousand?) equals only itself."""
    if re.fullmatch(r"\d+(?:\.\d+|,\d{1,2})?", raw):
        return float(raw.replace(",", "."))
    return raw


def _unit(raw: str | None, following: str | None) -> str | None:
    if not raw:
        return None
    word = raw.lower()
    if word == "in" and (following or "").strip().lower() in _ARTICLES:
        return None  # "4 in the corner"
    singular = word[:-1] if len(word) > 3 and word.endswith("s") else word
    return canonical_unit(word) or _OTHER_UNITS.get(word) or _OTHER_UNITS.get(singular)


def quantities(text: str) -> list[tuple[float | str, str | None]]:
    """Every number written in ``text`` (digits, also inside ``M8``, or two..twelve) with the unit that follows it."""
    found = [(_value(m["n"]), _unit(m["u"], m["next"])) for m in _NUMBER.finditer(text)]
    found += [
        (float(NUMBER_WORDS[m["n"].lower()]), _unit(m["u"], m["next"]))
        for m in _WORDS.finditer(text)
    ]
    return found


def _stated(number: float | str, unit: str | None, source: str) -> bool:
    """Is the number in ``source``, and not only with another unit?"""
    units = [u for n, u in quantities(source) if n == number]
    return bool(units) and (unit is None or unit in units or None in units)


# ---- the validator -----------------------------------------------------------------------
def refusal(answer: ModelAnswer, passages: Mapping[str, str]) -> str | None:
    """Why the answer must not be shown, or ``None``. One bad item refuses the whole answer.

    ``passages`` maps the ids that were sent to the texts that were sent.
    """
    if not answer.sentences:
        return "no_sentences"
    for item in answer.sentences:
        if not item.text.strip():
            return "empty_text"
        if not item.passages:
            return "no_citation"
        if any(p not in passages for p in item.passages):
            return "unknown_passage"
        source = "\n".join(passages[p] for p in item.passages)
        if not all(_stated(n, u, source) for n, u in quantities(item.text)):
            return "number_not_in_passage"
    return None


def without_repeats(answer: ModelAnswer) -> list[dict[str, Any]]:
    """The sentences to show. One that was there already (spaces, case and the final period ignored) is left out, and
    its citations go to the first. Call it after ``refusal``, which has to see every item."""
    shown: dict[str, dict[str, Any]] = {}
    for item in answer.sentences:
        key = " ".join(item.text.split()).rstrip(". ").casefold()
        first = shown.setdefault(key, {"text": item.text.strip(), "citations": []})
        first["citations"] += [
            p for p in dict.fromkeys(item.passages) if p not in first["citations"]
        ]
    return list(shown.values())


# ---- passages ----------------------------------------------------------------------------
def passage_text(hit: Mapping[str, Any]) -> str:
    """What the model reads of one passage: its headings and its text. Not the file name."""
    headings = " > ".join(hit["citation"].get("heading_path") or [])
    return f"Section: {headings}\n{hit['text']}" if headings else str(hit["text"])


def reference(passage_id: str, hit: Mapping[str, Any]) -> dict[str, Any]:
    """Where a passage is. Its text is not kept: it is read from the stored document when the answer is shown."""
    c = hit["citation"]
    return {
        "id": passage_id,
        "document_id": c["document_id"],
        "document_name": c["document_name"],
        "chunk_id": c["chunk_id"],
        "page": c.get("page"),
        "heading_path": list(c.get("heading_path") or []),
    }
