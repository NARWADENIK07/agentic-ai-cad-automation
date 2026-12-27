"""Parse the user's answers to clarification questions (F09).

Answers are short texts keyed by field name, e.g. ``{"hole_edge_offset": "10 mm"}``.
Parsing is deterministic (no LLM). An answer that cannot be parsed stays missing
and is asked again with the reason. Accepted answers have provenance ``user``.
"""

from __future__ import annotations

import re

from agent_core.requirements.change_text import is_no_name, no_name_note
from agent_core.requirements.fields import FIELDS, INTENTS, FieldSpec, Kind
from agent_core.requirements.models import MissingItem, Requirement
from agent_core.requirements.numbers import (
    NUMBER_PATTERN,
    NUMBER_WORDS,
    canonical_unit,
    parse_length_text,
)
from common.units import LENGTH_TO_MM

MAX_TEXT_LENGTH = 120
_PAIR = re.compile(
    r"\(\s*(" + NUMBER_PATTERN + r")\s*[,;]\s*(" + NUMBER_PATTERN + r")\s*\)"
)


def _invalid(spec: FieldSpec, why: str) -> MissingItem:
    return MissingItem(
        field=spec.name,
        reason="invalid_answer",
        question=f"{why} {spec.question}",
        choices=list(spec.choices),
    )


def _parse(
    spec: FieldSpec, raw: str
) -> tuple[float | int | str | list[list[float]], str | None] | MissingItem:
    text = raw.strip()
    if spec.kind is Kind.LENGTH:
        parsed = parse_length_text(text)
        if parsed is None:
            return _invalid(spec, f"I could not read {text[:40]!r} as a length.")
        value, unit = parsed
        if unit is None:
            return _invalid(spec, "The answer needs a unit (mm, cm, m, in or ft).")
        if value <= 0:
            return _invalid(spec, "The value must be greater than zero.")
        return value * LENGTH_TO_MM[unit], "mm"
    if spec.kind is Kind.COUNT:
        word = NUMBER_WORDS.get(text.lower())
        try:
            number = word if word is not None else float(text.replace(",", "."))
        except ValueError:
            return _invalid(spec, f"I could not read {text[:40]!r} as a whole number.")
        if number != int(number) or not 1 <= int(number) <= 1000:
            return _invalid(spec, "The answer must be a whole number of at least 1.")
        return int(number), None
    if spec.kind is Kind.ENUM:
        key = re.sub(r"[\s-]+", "_", text.lower())
        for choice in spec.choices:
            short = choice.removeprefix("plate_")
            if key in (choice, short, short.rstrip("s"), f"plate_{key}"):
                return choice, None
        return _invalid(spec, f"{text[:40]!r} is not one of {', '.join(spec.choices)}.")
    if spec.kind is Kind.TEXT:
        if not text or len(text) > MAX_TEXT_LENGTH:
            return _invalid(spec, "The answer must be a short name.")
        if spec.name == "parameter_name" and is_no_name(text):
            return _invalid(spec, no_name_note(text))
        return text, None
    pairs = _PAIR.findall(text)
    unit = canonical_unit(_PAIR.sub("", text).strip(" ,;"))
    if not pairs or unit is None:
        return _invalid(spec, "Give positions like (10, 10), (110, 10) mm.")
    return [
        [
            float(a.replace(",", ".")) * LENGTH_TO_MM[unit],
            float(b.replace(",", ".")) * LENGTH_TO_MM[unit],
        ]
        for a, b in pairs
    ], "mm"


def parse_answer(field: str, raw: str) -> float | str:
    """One length answer in mm, or the sentence that says why it cannot be read."""
    parsed = _parse(FIELDS[field], raw)
    if isinstance(parsed, MissingItem):
        return parsed.question.removesuffix(FIELDS[field].question).strip()
    return float(parsed[0])  # type: ignore[arg-type]


def apply_answers(
    intent: str,
    requirements: dict[str, Requirement],
    answers: dict[str, str],
) -> tuple[dict[str, Requirement], list[MissingItem]]:
    """Merge answers into ``requirements``.

    Fields outside the intent are ignored. An answer replaces an earlier value
    (that is how a conflict is settled).

    Returns:
        ``(requirements, issues)`` where issues are answers that could not be read.
    """
    allowed = {*INTENTS[intent].field_names, *INTENTS[intent].optional}
    merged = dict(requirements)
    issues: list[MissingItem] = []
    for field, raw in answers.items():
        if field not in allowed or field not in FIELDS or not isinstance(raw, str):
            continue
        spec = FIELDS[field]
        parsed = _parse(spec, raw)
        if isinstance(parsed, MissingItem):
            issues.append(parsed)
            merged.pop(field, None)
            continue
        value, unit = parsed
        merged[field] = Requirement(
            field=field,
            kind=spec.kind.value,
            value=value,
            unit=unit,
            provenance="user",
            source="answer",
            span=raw.strip()[:MAX_TEXT_LENGTH],
        )
    return merged, issues
