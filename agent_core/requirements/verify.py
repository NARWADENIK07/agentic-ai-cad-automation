"""Turn the LLM's extraction into verified requirements (F09).

The model proposes ``(field, value, unit, source_span)``. Code keeps a value only
when all of these hold, otherwise the field stays missing:

1. the field belongs to the intent (anything else the model invents is dropped);
2. ``source_span`` appears verbatim (whitespace and case ignored) in the request
   or in one attachment;
3. for numbers, the stated number appears inside that span, so "equally spaced
   from the edges" can never become 10;
4. lengths carry an accepted unit (C3: a missing unit is an error), and that unit
   is written in the source, not added by the model (D-069);
5. the words after the number do not give it to another field ("10 mm from the
   edges" is no diameter), and one written number does not fill two fields (D-069);
6. two different values for one field are a conflict, not a choice, also when the model reports only one of them
   and the text gives the other ("10 cm long (120 mm)", D-078).

No default is ever filled in. ``hole_reference`` alone may be read by code, from
the user's own words "<distance> from the edges".
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent_core.requirements.fields import FIELDS, INTENTS, FieldSpec, Kind
from agent_core.requirements.models import MissingItem, Requirement
from agent_core.requirements.numbers import (
    canonical_unit,
    contradictions,
    coordinate_units,
    edge_reference,
    names_center,
    names_corner,
    number_in_text,
    plain_number,
    written_lengths,
)
from common.config import Tolerances
from common.units import LENGTH_TO_MM

_WS = re.compile(r"\s+")
MAX_TEXT_LENGTH = 120


class ExtractedField(BaseModel):
    """One value the model claims the user stated."""

    model_config = ConfigDict(extra="forbid")

    field: str
    value: float | int | str | list[list[float]] | None = Field(
        default=None,
        description="The value exactly as written in the source, not converted.",
    )
    unit: str | None = Field(
        default=None, description="The unit exactly as written, or null."
    )
    source_span: str | None = Field(
        default=None, description="The exact words in the source that state the value."
    )


class ExtractionResult(BaseModel):
    """The model's answer for the extraction step."""

    model_config = ConfigDict(extra="forbid")

    fields: list[ExtractedField] = Field(default_factory=list)


@dataclass(frozen=True)
class Source:
    """A text the user supplied. ``label`` is ``request`` or ``attachment:<name>``."""

    label: str
    text: str

    @property
    def provenance(self) -> str:
        return "user" if self.label == "request" else "extracted"


DISTANCE_FIELDS = frozenset({"hole_edge_offset", "hole_offset_x", "hole_offset_y"})
# A field may not share its one written number with these. A square plate may use one number for two sides.
_NOT_SHARED: dict[str, tuple[str, ...]] = {
    "plate_thickness": ("plate_length", "plate_width"),
    "hole_diameter": ("plate_length", "plate_width", "plate_thickness"),
    "hole_edge_offset": (
        "plate_length",
        "plate_width",
        "plate_thickness",
        "hole_diameter",
    ),
}


def _not_for(field: str) -> frozenset[str]:
    """The uses (``WrittenLength.use``) that rule a written number out for ``field``."""
    if field == "new_value":
        return frozenset()  # "set the offset to 15 mm from the edges"
    if field in DISTANCE_FIELDS:
        return frozenset({"hole", "size"})
    if field == "hole_diameter":
        return frozenset({"distance", "size"})
    return frozenset({"distance", "hole"})


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip().lower()


def _find_source(span: str | None, sources: list[Source]) -> Source | None:
    """The first source containing ``span`` (the request is checked first)."""
    if not span or not span.strip():
        return None
    needle = _norm(span)
    return next((s for s in sources if needle in _norm(s.text)), None)


def _issue(field: str, reason: str, question: str, **details: Any) -> MissingItem:
    return MissingItem(field=field, reason=reason, question=question, details=details)  # type: ignore[arg-type]


def _build_one(
    spec: FieldSpec, item: ExtractedField, source: Source
) -> Requirement | MissingItem | None:
    span = item.source_span or ""
    value = item.value
    if value is None:
        return None
    base = {"field": spec.name, "kind": spec.kind.value, "provenance": source.provenance,
            "source": source.label, "span": span.strip()}  # fmt: skip

    if spec.kind in (Kind.LENGTH, Kind.COUNT):
        value = plain_number(value)  # some models write 12 as "12"

    if spec.kind is Kind.LENGTH:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            return None
        if not number_in_text(float(value), span):
            return None
        if item.unit is None:
            return _issue(
                spec.name,
                "unit_missing",
                f"The {spec.label} was given as {value:g} without a unit. Which unit: mm, cm, m, in or ft?",
            )
        unit = canonical_unit(item.unit)
        if unit is None:
            return _issue(
                spec.name,
                "unit_invalid",
                f"The unit {item.unit!r} for the {spec.label} is not supported. Use mm, cm, m, in or ft.",
            )
        written = [
            w
            for w in written_lengths(float(value), span, source.text)
            if w.use not in _not_for(spec.name)
        ]
        if not written:
            return None
        if all(w.unit is None for w in written):
            return _issue(
                spec.name,
                "unit_missing",
                f"The {spec.label} was given as {value:g} without a unit. Which unit: mm, cm, m, in or ft?",
            )
        if unit not in {w.unit for w in written}:
            return None
        mm = float(value) * LENGTH_TO_MM[unit]
        if mm <= 0:
            return None
        return Requirement(**base, value=mm, unit="mm")

    if spec.kind is Kind.COUNT:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if float(value) != int(value) or not 1 <= int(value) <= 1000:
            return None
        if not number_in_text(float(value), span):
            return None
        return Requirement(**base, value=int(value))

    if spec.kind is Kind.ENUM:
        if not isinstance(value, str) or value.strip().lower() not in spec.choices:
            return None
        choice = value.strip().lower()
        if spec.name == "hole_reference" and names_center(span) != (
            choice == "plate_center"
        ):
            return None  # the center puts the holes elsewhere
        if choice == "plate_edges" and names_corner(span):
            choice = "plate_corner"  # the same holes, but the plan must say what the user said
        return Requirement(**base, value=choice)

    if spec.kind is Kind.TEXT:
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > MAX_TEXT_LENGTH
        ):
            return None
        if _norm(value) not in _norm(source.text):
            return None
        return Requirement(**base, value=value.strip())

    # POSITIONS
    if not isinstance(value, list) or not value:
        return None
    if any(not isinstance(p, list) or len(p) != 2 for p in value):
        return None
    if not all(number_in_text(float(c), span) for p in value for c in p):
        return None
    unit = canonical_unit(item.unit)
    if item.unit is None:
        return _issue(
            spec.name,
            "unit_missing",
            f"The {spec.label} have no unit. Which unit: mm, cm, m, in or ft?",
        )
    if unit is None:
        return _issue(
            spec.name,
            "unit_invalid",
            f"The unit {item.unit!r} is not supported. Use mm, cm, m, in or ft.",
        )
    written_units = coordinate_units(span, source.text)
    if not written_units:
        return _issue(
            spec.name,
            "unit_missing",
            f"The {spec.label} have no unit. Which unit: mm, cm, m, in or ft?",
        )
    if unit not in written_units:
        return None
    pairs = [[float(c) * LENGTH_TO_MM[unit] for c in p] for p in value]
    return Requirement(**base, value=pairs, unit="mm")


def _same(a: Requirement, b: Requirement) -> bool:
    tol = Tolerances().linear_mm
    if isinstance(a.value, list) and isinstance(b.value, list):
        return len(a.value) == len(b.value) and all(
            abs(x - y) <= tol
            for p, q in zip(a.value, b.value, strict=True)
            for x, y in zip(p, q, strict=True)
        )
    if isinstance(a.value, str) or isinstance(b.value, str):
        return _norm(str(a.value)) == _norm(str(b.value))
    return abs(float(a.value) - float(b.value)) <= (
        tol if a.kind == Kind.LENGTH.value else 0
    )  # type: ignore[arg-type]


def _display(req: Requirement) -> str:
    if isinstance(req.value, float) and req.unit:
        return f'{req.value:g} {req.unit} ("{req.span}")'
    return f'{req.value} ("{req.span}")'


def _drop_borrowed(requirements: dict[str, Requirement], sources: list[Source]) -> None:
    """Drop a value whose only written number already belongs to another field (``_NOT_SHARED``)."""
    tol = Tolerances().linear_mm
    for name, owners in _NOT_SHARED.items():
        req = requirements.get(name)
        if req is None:
            continue
        others = [
            n
            for n in owners
            if n in requirements
            and requirements[n].source == req.source
            and _same(requirements[n], req)
        ]
        text = next(s.text for s in sources if s.label == req.source)
        uses = [
            w.use
            for w in written_lengths(None, text, text)
            if w.mm is not None and abs(w.mm - float(req.value)) <= tol  # type: ignore[arg-type]
        ]
        if any(u is not None and u not in _not_for(name) for u in uses):
            continue  # one place is said to be this very field
        # Places that only the others can use come first; what is left may be this field's.
        theirs = sum(
            u is not None and any(u not in _not_for(n) for n in others) for u in uses
        )
        if others and uses.count(None) <= max(len(others) - theirs, 0):
            del requirements[name]


def _contradicted(
    req: Requirement, text: str, allowed: set[str]
) -> tuple[float, float, str] | None:
    """``(first mm, second mm, words)`` when ``text`` also gives another value for the length ``req``."""
    if req.kind != Kind.LENGTH.value:
        return None
    tol, value = Tolerances().linear_mm, float(req.value)  # type: ignore[arg-type]
    body, span = _norm(text), _norm(req.span)
    at = body.find(span)
    for c in contradictions(text):
        if c.use in _not_for(req.field) or min(abs(value - c.first_mm), abs(value - c.second_mm)) > tol:  # fmt: skip
            continue
        if c.side and not req.field.endswith(c.side) and any(f.endswith(c.side) for f in allowed):  # fmt: skip
            continue  # the words name another field
        while at >= 0:
            if at < c.end and at + len(span) > c.start:
                return c.first_mm, c.second_mm, c.words
            at = body.find(span, at + 1)
        at = body.find(span)
    return None


def build_requirements(
    intent: str,
    extraction: ExtractionResult,
    *,
    request: str,
    attachments: list[tuple[str, str]] | None = None,
) -> tuple[dict[str, Requirement], list[MissingItem]]:
    """Verify an extraction.

    Args:
        intent: A key of ``INTENTS``.
        extraction: The schema-valid model answer.
        request: The user's request text.
        attachments: ``(name, text)`` pairs, all untrusted data.

    Returns:
        ``(requirements, issues)``: verified requirements by field, and issues
        (unit problems, conflicts) that ``find_missing`` turns into questions.
    """
    allowed = set(INTENTS[intent].field_names)
    sources = [Source("request", request)] + [
        Source(f"attachment:{n}", t) for n, t in attachments or []
    ]
    candidates: dict[str, list[Requirement]] = {}
    issues: list[MissingItem] = []
    for item in extraction.fields:
        if item.field not in allowed or item.field not in FIELDS:
            continue  # includes anything the model made up or an injected text asked for
        source = _find_source(item.source_span, sources)
        if source is None:
            continue
        built = _build_one(FIELDS[item.field], item, source)
        if isinstance(built, Requirement):
            candidates.setdefault(item.field, []).append(built)
        elif isinstance(built, MissingItem):
            issues.append(built)

    requirements: dict[str, Requirement] = {}
    for name, found in candidates.items():
        first = found[0]
        other = next((r for r in found[1:] if not _same(first, r)), None)
        if other is None:
            requirements[name] = first
        else:
            label = FIELDS[name].label
            issues.append(
                _issue(
                    name,
                    "conflict",
                    f"The {label} is stated twice with different values: {_display(first)} and "
                    f"{_display(other)}. Which one is correct?",
                )
            )
    _drop_borrowed(requirements, sources)
    for name, req in list(requirements.items()):
        text = next(s.text for s in sources if s.label == req.source)
        if twice := _contradicted(req, text, allowed):
            del requirements[name]
            first_mm, second_mm, words = twice
            issues.append(
                _issue(
                    name,
                    "conflict",
                    f"The {FIELDS[name].label} is stated twice with different values: {first_mm:g} mm and "
                    f'{second_mm:g} mm ("{words[:MAX_TEXT_LENGTH]}"). Which one is correct?',
                )
            )
    if (
        "hole_reference" in allowed
        and "hole_reference" not in requirements
        and not any(i.field == "hole_reference" for i in issues)
        and (words := edge_reference(request))
    ):
        requirements["hole_reference"] = Requirement(
            field="hole_reference",
            kind=Kind.ENUM.value,
            value="plate_edges",
            provenance="user",
            source="request",
            span=words,
        )
    # A unit problem on a field that another entry already settled is noise.
    issues = [
        i for i in issues if i.reason == "conflict" or i.field not in requirements
    ]
    return requirements, issues
