"""Workflow definition models (F27, CONTRACTS C21). Lengths are mm.

A workflow is data. A value inside a step is a literal or a *reference*:
``{"param": id}``, ``{"param": id, "scale": n}`` or ``{"terms": [{"param": id, "scale": n}, ...], "offset": n}``.
A reference resolves to ``sum(scale * value) + offset``. There is no other computation.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_STEPS = 60
MAX_PARAMETERS = 40
MAX_BYTES = 256 * 1024
_TEXT_RE = re.compile(
    r"^[^\x00-\x08\x0b-\x1f\x7f]*$"
)  # printable: tabs and newlines allowed


def printable(value: str, limit: int, what: str) -> str:
    if len(value) > limit or not _TEXT_RE.match(value):
        raise ValueError(f"{what} must be printable text of at most {limit} characters")
    return value


class WorkflowParameter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    kind: Literal["length", "count"]
    unit: Literal["mm"] | None = None
    default: float | None = None
    min: float
    max: float

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("id must be snake_case, at most 40 characters")
        return v

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return printable(v, 80, "label")

    @model_validator(mode="after")
    def _bounds(self) -> WorkflowParameter:
        if self.kind == "length" and self.unit != "mm":
            raise ValueError("a length parameter has unit mm")
        if self.kind == "count" and self.unit is not None:
            raise ValueError("a count parameter has no unit")
        if self.min > self.max:
            raise ValueError("min must not exceed max")
        if self.default is not None and not (self.min <= self.default <= self.max):
            raise ValueError("default must lie between min and max")
        if self.kind == "count" and any(
            float(x) != int(x)
            for x in (
                self.min,
                self.max,
                *([self.default] if self.default is not None else []),
            )
        ):
            raise ValueError("a count parameter uses whole numbers")
        return self


class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str  # becomes the feature id of the planned step
    operation: str
    params: dict[str, Any]

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("step id must be snake_case, at most 40 characters")
        return v


class WorkflowExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    expected: Any = None  # a number, a reference, or null (unmeasured)
    unit: str | None = None
    tolerance: float | None = None
    feature_id: str | None = None
    index: int | None = None


class WorkflowSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str | None = None
    plan_hash: str | None = None


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1"] = "1"
    name: str
    description: str = ""
    parameters: list[WorkflowParameter] = Field(default_factory=list)
    steps: list[WorkflowStep]
    expectations: list[WorkflowExpectation] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    source: WorkflowSource = Field(default_factory=WorkflowSource)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be empty")
        return printable(v, 80, "name")

    @field_validator("description")
    @classmethod
    def _description(cls, v: str) -> str:
        return printable(v, 500, "description")

    @field_validator("limitations")
    @classmethod
    def _limitations(cls, v: list[str]) -> list[str]:
        return [printable(x, 300, "limitation") for x in v[:20]]
