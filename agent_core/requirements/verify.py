"""Turn the LLM's extraction into verified requirements (F09).

The model proposes ``(field, value, unit, source_span)``. Code keeps a value only
when all of these hold, otherwise the field stays missing:

1. the field belongs to the intent (anything else the model invents is dropped);
2. ``source_span`` appears verbatim (whitespace and case ignored) in the request
   or in one attachment;
3. for numbers, the stated number appears inside that span, so "equally spaced
   from the edges" can never become 10;
4. lengths carry an accepted unit (C3: a missing unit is an error);
5. two different values for one field are a conflict, not a choice.

No default is ever filled in.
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


# A number followed by "from the edges" is a distance. Only these fields may use it.
DISTANCE_FIELDS = frozenset({"hole_edge_offset", "hole_offset_x", "hole_offset_y"})
# "10 mm from the edges" states the reference. "Equally spaced from the edges" has no distance and still asks.
_FROM_EDGES = re.compile(
    r"\d\s*(?:mm|cm|m|in|inch|inches|ft|\")?\s*"
    r"(from\s+(?:the\s+|each\s+|all\s+)?(?:plate\s+)?edges?\b)",
    re.IGNORECASE,
)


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
        written = written_lengths(float(value), span, source.text)
        if spec.name not in DISTANCE_FIELDS:
            written = [w for w in written if not w.is_distance]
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
        return Requirement(**base, value=value.strip().lower())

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


def _drop_borrowed_diameter(requirements: dict[str, Requirement], request: str) -> None:
    """Drop a hole diameter whose only written number already belongs to another size of the part."""
    hole = requirements.get("hole_diameter")
    if hole is None or hole.source != "request":
        return
    others = [
        r for n, r in requirements.items()
        if n != "hole_diameter" and n not in DISTANCE_FIELDS and r.kind == Kind.LENGTH.value and _same(r, hole)
    ]  # fmt: skip
    free = [w for w in written_lengths(None, request, request) if not w.is_distance and w.mm is not None
            and abs(w.mm - float(hole.value)) <= Tolerances().linear_mm]  # type: ignore[arg-type]  # fmt: skip
    if others and len(free) <= len(others):
        del requirements["hole_diameter"]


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
    _drop_borrowed_diameter(requirements, request)
    if "hole_reference" in allowed and "hole_reference" not in requirements:
        found = _FROM_EDGES.search(request)
        if found:  # the user's own words, read by code
            requirements["hole_reference"] = Requirement(
                field="hole_reference", kind=Kind.ENUM.value, value="plate_edges",
                provenance="user", source="request", span=found.group(1),
            )  # fmt: skip
    # A unit problem on a field that another entry already settled is noise.
    issues = [
        i for i in issues if i.reason == "conflict" or i.field not in requirements
    ]
    return requirements, issues
