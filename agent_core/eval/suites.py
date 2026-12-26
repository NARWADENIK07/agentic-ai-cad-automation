"""Test cases: a request, what it states, and what the agent should do with it."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_core.requirements.fields import FIELDS, INTENTS, Kind
from agent_core.requirements.numbers import canonical_unit
from common.config import PROJECT_ROOT
from common.units import LENGTH_TO_MM

SUITE_DIR = Path(__file__).parent / "suites"
GOLDEN_FILE = PROJECT_ROOT / "tests" / "agent" / "golden" / "requests.yaml"
SUITES = ("golden", "extended")
Status = Literal["classified", "needs_clarification", "failed"]


class Value(BaseModel):
    """A value as written: ``number`` with ``unit`` (``None``: none written), a ``text``, or ``points``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    number: float | None = None
    unit: str | None = None
    text: str | None = None
    points: tuple[tuple[float, float], ...] | None = None

    @property
    def factor(self) -> float | None:
        """Millimetres per unit; ``None`` without a known unit."""
        unit = canonical_unit(self.unit)
        return None if unit is None else LENGTH_TO_MM[unit]

    @classmethod
    def read(cls, field: str, raw: Any) -> Value:
        """From a suite file: ``6 in``, ``"120"``, ``4``, ``plate_edges`` or ``{points: [...], unit: mm}``."""
        kind = FIELDS[field].kind
        if kind is Kind.POSITIONS:
            return cls(points=raw["points"], unit=raw["unit"])
        if kind is Kind.LENGTH:
            number, _, unit = str(raw).partition(" ")
            return cls(number=float(number), unit=unit.strip() or None)
        if kind is Kind.COUNT:
            return cls(number=float(raw))
        return cls(text=str(raw))


class Case(BaseModel):
    """One request. ``missing``: exactly the fields that have to be asked for."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    group: str
    request: str
    attachments: tuple[dict[str, str], ...] = ()
    intent: str
    status: Status
    missing: tuple[str, ...] = ()
    error_code: str | None = None
    stated: dict[str, tuple[Value, ...]] = Field(default_factory=dict)
    also_accept: dict[str, tuple[Value, ...]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _names_exist(self) -> Case:
        known = set(INTENTS[self.intent].field_names)
        used = {*self.missing, *self.stated, *self.also_accept}
        if used - known:
            raise ValueError(f"{self.id}: not fields of {self.intent}: {used - known}")
        return self

    @property
    def supported(self) -> bool:
        return INTENTS[self.intent].executable


def _values(raw: dict[str, Any] | None) -> dict[str, tuple[Value, ...]]:
    return {
        field: tuple(
            Value.read(field, v)
            for v in (stated if isinstance(stated, list) else [stated])
        )
        for field, stated in (raw or {}).items()
    }


def _case(raw: dict[str, Any]) -> Case:
    supported = INTENTS[raw["intent"]].executable
    status = (
        "failed"
        if not supported
        else "needs_clarification"
        if raw.get("missing")
        else "classified"
    )
    return Case(
        **{
            "status": status,
            "error_code": None if supported else "CAPABILITY_UNSUPPORTED",
            **raw,
            "stated": _values(raw.get("stated")),
            "also_accept": _values(raw.get("also_accept")),
        }
    )


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]


def _golden() -> list[Case]:
    stated = _yaml(SUITE_DIR / "golden_stated.yaml")
    cases = []
    for raw in _yaml(GOLDEN_FILE):
        extra, expect = stated.pop(raw["id"]), raw["expect"]
        twice = {k for k in ("intent", "missing") if k in extra and k in expect}
        if twice:
            raise ValueError(f"{raw['id']}: the golden file already gives {twice}")
        cases.append(
            _case(
                {
                    "id": raw["id"],
                    "group": "golden",
                    "request": raw["request"],
                    "attachments": raw.get("attachments", []),
                    "status": expect["status"],
                    "intent": expect.get("intent") or extra["intent"],
                    "missing": expect.get("missing", extra.get("missing", [])),
                    "error_code": expect.get("error_code"),
                    "stated": extra["stated"],
                    "also_accept": extra.get("also_accept"),
                }
            )
        )
    if stated:
        raise ValueError(f"golden_stated.yaml has unknown cases: {sorted(stated)}")
    return cases


def load_suite(name: str) -> list[Case]:
    """``golden``, ``extended`` or ``all``."""
    if name == "all":
        return [case for suite in SUITES for case in load_suite(suite)]
    if name == "golden":
        return _golden()
    if name == "extended":
        return [_case(raw) for raw in _yaml(SUITE_DIR / "extended.yaml")]
    raise ValueError(f"unknown suite {name!r}")
