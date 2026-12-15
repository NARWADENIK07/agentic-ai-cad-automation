"""Typed requirement records kept in the agent state (as plain JSON dicts)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Provenance = Literal["user", "extracted"]
MissingReason = Literal[
    "missing", "unit_missing", "unit_invalid", "conflict", "invalid_answer"
]


class Requirement(BaseModel):
    """One requirement value with its source.

    ``value``: millimetres for lengths and each coordinate in ``positions``; an
    int for counts; a string for enum and text. ``provenance`` is ``user`` for
    text the user wrote (request or clarification answer) and ``extracted`` for
    values read from an attachment. ``span`` is the exact source text.
    """

    model_config = ConfigDict(extra="forbid")

    field: str
    kind: str
    value: float | int | str | list[list[float]]
    unit: str | None = Field(
        default=None, description="mm for lengths and positions, else null."
    )
    provenance: Provenance
    source: str = Field(description="request | answer | attachment:<name>")
    span: str
    confirmed: bool = Field(
        default=False,
        description="A person confirmed this value (F25). Only meaningful for provenance extracted; user text counts as confirmed.",
    )


class MissingItem(BaseModel):
    """A requirement the agent cannot proceed without, plus the question to ask."""

    model_config = ConfigDict(extra="forbid")

    field: str
    reason: MissingReason
    question: str
    choices: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)
