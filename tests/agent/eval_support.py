"""Scripted models for the evaluation tests (F36)."""

from __future__ import annotations

from typing import Any

from agent_core.eval.suites import Case, Value


def _written(value: Value) -> str:
    if value.text is not None:
        return value.text
    number = value.points[0][0] if value.points else value.number
    return f"{number:g}"


def perfect_answers(case: Case) -> list[Any]:
    """The answers of a model that reports exactly what the text states."""
    texts = [case.request, *(a["text"] for a in case.attachments)]
    fields = [
        {
            "field": field,
            "value": [list(p) for p in v.points]
            if v.points
            else v.text
            if v.text is not None
            else v.number,
            "unit": v.unit,
            "source_span": next((t for t in texts if _written(v) in t), texts[0]),
        }
        for field, values in case.stated.items()
        for v in values
    ]
    return [
        {"intent": case.intent, "confidence": 1.0, "reason": "scripted"},
        {"fields": fields},
    ]
