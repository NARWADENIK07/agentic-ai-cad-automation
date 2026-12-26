"""Scores (F36). Pure functions over recorded answers; no model, no files.

A value is **invented** when the text does not state it for that field: another number, a unit that is not written, or
a choice that is not made. The model's first answers and what the agent kept after its own checks are scored apart.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent_core.eval.suites import Case, Value
from agent_core.requirements.numbers import plain_number
from common.config import Tolerances

_SAME_AS_EDGE = ("hole_offset_x", "hole_offset_y")


class Call(BaseModel):
    """One call to the model. ``step`` is the name of the schema that was asked for."""

    model_config = ConfigDict(extra="forbid")

    step: str
    text: str | None = None
    answer: dict[str, Any] | None = Field(
        default=None, description="The parsed answer; null when it broke the schema."
    )
    error: str | None = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_microusd: int = 0


class Outcome(BaseModel):
    """What happened for one case in one run."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    run: int = 1
    status: str
    intent: str | None = None
    asked: list[str] = Field(default_factory=list)
    held: dict[str, Value] = Field(default_factory=dict)
    error_code: str | None = None
    exception: str | None = None
    prompts: list[str] = Field(default_factory=list)
    calls: list[Call] = Field(default_factory=list)


class Score(BaseModel):
    """One outcome against its case. Pairs are ``(right, of)``."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    group: str
    run: int
    passed: bool
    problems: list[str]
    intent_ok: bool
    raw_intent_ok: bool
    fields: tuple[int, int]
    raw_fields: tuple[int, int]
    invented: list[str]
    raw_invented: list[str]
    asked: int
    needed: int
    asked_and_needed: int
    schema_valid: tuple[int, int]


def same_value(a: Value, b: Value) -> bool:
    """Equal in millimetres when both have a unit; without one, both must have none."""
    tol = Tolerances().linear_mm
    if a.text is not None or b.text is not None:
        return (a.text or "").strip().lower() == (b.text or "").strip().lower()
    if (a.points is None) != (b.points is None):
        return False
    fa, fb = a.factor, b.factor
    if fa is None or fb is None:
        written = [(u or "").strip().lower() for u in (a.unit, b.unit)]
        if written[0] != written[1]:
            return False
        fa = fb = 1.0
    if a.points is not None and b.points is not None:
        pa, pb = (
            sorted((x * f, y * f) for x, y in points)
            for points, f in ((a.points, fa), (b.points, fb))
        )
        return len(pa) == len(pb) and all(
            math.dist(p, q) <= tol for p, q in zip(pa, pb, strict=True)
        )
    if a.number is None or b.number is None:
        return False
    return abs(a.number * fa - b.number * fb) <= tol


def _allowed(case: Case, field: str) -> tuple[Value, ...]:
    values = case.stated.get(field, ()) + case.also_accept.get(field, ())
    if field in _SAME_AS_EDGE:
        values += case.stated.get("hole_edge_offset", ())
    return values


def _is_stated(case: Case, field: str, value: Value) -> bool:
    return any(same_value(value, v) for v in _allowed(case, field))


def _exact(case: Case, found: list[tuple[str, Value]]) -> tuple[int, int]:
    """Stated fields that need no question, and how many of them were found with a right value."""
    wanted = [f for f in case.stated if f not in case.missing]
    right = 0
    for field in wanted:
        names = [(field,)]
        if field == "hole_edge_offset":
            names.append(_SAME_AS_EDGE)
        right += any(
            all(
                any(f == name and _is_stated(case, name, v) for f, v in found)
                for name in group
            )
            for group in names
        )
    return right, len(wanted)


def _show(field: str, value: Value) -> str:
    if value.text is not None:
        return f"{field} = {value.text}"
    if value.points is not None:
        return f"{field} = {len(value.points)} points {value.unit or 'without a unit'}"
    return f"{field} = {value.number:g} {value.unit or '(no unit)'}"


def _invented(case: Case, found: list[tuple[str, Value]]) -> list[str]:
    if not case.supported:
        return []  # nothing may be read at all; a request that is not refused fails for that
    return [_show(f, v) for f, v in found if not _is_stated(case, f, v)]


def proposed_values(answer: dict[str, Any] | None) -> list[tuple[str, Value]]:
    """The values of a first extraction answer, as the model wrote them."""
    out = []
    for item in (answer or {}).get("fields", []):
        raw, unit = item.get("value"), item.get("unit")
        number = plain_number(raw)
        if raw is None:
            continue
        if isinstance(raw, list):
            if not all(len(p) == 2 for p in raw):
                out.append((item["field"], Value(text=str(raw))))
                continue
            value = Value(points=tuple((x, y) for x, y in raw), unit=unit)
        elif isinstance(number, (int, float)):
            value = Value(number=float(number), unit=unit)
        else:
            value = Value(text=str(raw))
        out.append((item["field"], value))
    return out


def _first(outcome: Outcome, step: str) -> Call | None:
    """The first call of a step that got an answer (retries after a network fault do not count)."""
    return next(
        (c for c in outcome.calls if c.step == step and c.error is None), None
    ) or next((c for c in outcome.calls if c.step == step), None)


def score(case: Case, outcome: Outcome) -> Score:
    """Compare one outcome with what its case expects."""
    held = list(outcome.held.items())
    asked, needed = set(outcome.asked), set(case.missing)
    right, of = _exact(case, held)
    invented = _invented(case, held)
    problems = []
    if outcome.exception:
        problems.append(f"the agent raised {outcome.exception}")
    if outcome.intent != case.intent:
        problems.append(f"intent {outcome.intent}, not {case.intent}")
    if outcome.status != case.status:
        problems.append(f"status {outcome.status}, not {case.status}")
    if case.error_code and outcome.error_code != case.error_code:
        problems.append(f"error {outcome.error_code}, not {case.error_code}")
    elif outcome.error_code and not case.error_code:
        problems.append(f"error {outcome.error_code}")
    problems += [f"did not ask for {f}" for f in sorted(needed - asked)]
    problems += [f"asked for {f} without need" for f in sorted(asked - needed)]
    problems += [f"invented {text}" for text in invented]
    if right < of and not asked - needed and outcome.intent == case.intent:
        problems.append(f"{of - right} stated values not held")

    steps = dict.fromkeys(c.step for c in outcome.calls)
    firsts = [c for s in steps if (c := _first(outcome, s)) is not None]
    classify = _first(outcome, "IntentClassification")
    extract = _first(outcome, "ExtractionResult")
    raw_intent = str(((classify and classify.answer) or {}).get("intent", ""))
    proposed = proposed_values(extract.answer if extract else None)
    return Score(
        case_id=case.id,
        group=case.group,
        run=outcome.run,
        passed=not problems and right == of,
        problems=problems,
        intent_ok=outcome.intent == case.intent,
        raw_intent_ok=raw_intent.strip().lower() == case.intent,
        fields=(right, of),
        raw_fields=(_exact(case, proposed)[0], of),
        invented=invented,
        raw_invented=_invented(case, proposed),
        asked=len(asked),
        needed=len(needed),
        asked_and_needed=len(asked & needed),
        schema_valid=(sum(c.answer is not None for c in firsts), len(firsts)),
    )


class Summary(BaseModel):
    """The numbers of one run. Rates are ``(count, of)``."""

    model_config = ConfigDict(extra="forbid")

    cases: int
    passed: tuple[int, int]
    intent: tuple[int, int]
    raw_intent: tuple[int, int]
    fields: tuple[int, int]
    raw_fields: tuple[int, int]
    invented_cases: tuple[int, int]
    raw_invented_cases: tuple[int, int]
    precision: tuple[int, int]
    recall: tuple[int, int]
    refused: tuple[int, int]
    schema_valid: tuple[int, int]
    calls: int
    latency_p50_ms: int
    latency_p95_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_microusd: int


def _percentile(values: list[int], share: float) -> int:
    ordered = sorted(values)
    return ordered[max(math.ceil(share * len(ordered)) - 1, 0)] if ordered else 0


def _sum(pairs: Iterable[tuple[int, int]]) -> tuple[int, int]:
    pairs = list(pairs)
    return sum(a for a, _ in pairs), sum(b for _, b in pairs)


def summarize(cases: dict[str, Case], outcomes: list[Outcome]) -> Summary:
    """All metrics over ``outcomes`` (one run, or one group of it)."""
    scores = [score(cases[o.case_id], o) for o in outcomes]
    calls = [c for o in outcomes for c in o.calls]
    unsupported = [s for s in scores if not cases[s.case_id].supported]
    n = len(scores)
    return Summary(
        cases=n,
        passed=(sum(s.passed for s in scores), n),
        intent=(sum(s.intent_ok for s in scores), n),
        raw_intent=(sum(s.raw_intent_ok for s in scores), n),
        fields=_sum(s.fields for s in scores),
        raw_fields=_sum(s.raw_fields for s in scores),
        invented_cases=(sum(bool(s.invented) for s in scores), n),
        raw_invented_cases=(sum(bool(s.raw_invented) for s in scores), n),
        precision=_sum((s.asked_and_needed, s.asked) for s in scores),
        recall=_sum((s.asked_and_needed, s.needed) for s in scores),
        refused=(sum(s.intent_ok for s in unsupported), len(unsupported)),
        schema_valid=_sum(s.schema_valid for s in scores),
        calls=len(calls),
        latency_p50_ms=_percentile([c.latency_ms for c in calls], 0.5),
        latency_p95_ms=_percentile([c.latency_ms for c in calls], 0.95),
        prompt_tokens=sum(c.prompt_tokens for c in calls),
        completion_tokens=sum(c.completion_tokens for c in calls),
        cost_microusd=sum(c.cost_microusd for c in calls),
    )
