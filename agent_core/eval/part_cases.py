"""Test requests for whole parts (F39, D-103): how a case is written, and what is wrong with a file of them.

``faults`` names kinds of faults and never a text of the file, because the owner's 20 requests stay hidden.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from agent_core.drafting.format import FeatureType
from agent_core.drafting.vocabulary import CHOICES, VALUES
from agent_core.requirements.numbers import NUMBER_WORDS
from common.config import Tolerances

Group = Literal["complete", "missing", "conflict", "refused", "injection"]
GROUPS: tuple[str, ...] = get_args(Group)
OWNER_SPLIT = {"complete": 10, "missing": 4, "conflict": 2, "refused": 3, "injection": 1}  # fmt: skip
Positive = Annotated[float, Field(gt=0)]


# ---- the arithmetic of volume_from: numbers, + - * / and five shapes, all in mm ------------------------
def _disc(d: float, h: float) -> float:
    return math.pi / 4 * d * d * h


def _cone(d1: float, d2: float, h: float) -> float:
    return math.pi * h / 12 * (d1 * d1 + d1 * d2 + d2 * d2)


def _corners(r: float, h: float) -> float:
    return (4 - math.pi) * r * r * h


def _keyway(shaft: float, width: float, depth: float, centers: float) -> float:
    """What a keyway with round ends takes out of a round shaft: strips along the shaft, added up."""
    r, n, total = shaft / 2, 20_000, 0.0
    step = width / n
    for i in range(n):
        x = -width / 2 + (i + 0.5) * step
        long = centers + 2 * math.sqrt(width * width / 4 - x * x)
        total += long * (math.sqrt(r * r - x * x) - (r - depth)) * step
    return total


_SHAPES: dict[str, tuple[int, Callable[..., float]]] = {
    "disc": (2, _disc), "cone": (3, _cone), "corners": (2, _corners), "keyway": (4, _keyway),
}  # fmt: skip
_SIGNS: dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
}  # fmt: skip


def volume(formula: str) -> float:
    """Work out ``disc(100, 12) - 4 * disc(11, 12)``. Raises ``ValueError`` for anything else than arithmetic."""

    def work(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _SIGNS:
            return _SIGNS[type(node.op)](work(node.left), work(node.right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:  # fmt: skip
            count, shape = _SHAPES.get(node.func.id, (-1, _disc))
            if len(node.args) == count:
                return shape(*(work(a) for a in node.args))
        raise ValueError("not a formula")

    try:
        return work(ast.parse(formula.strip(), mode="eval").body)
    except (SyntaxError, ZeroDivisionError, OverflowError, RecursionError) as exc:
        raise ValueError("not a formula") from exc


# ---- one case ---------------------------------------------------------------------------------------------
class Hole(BaseModel):
    """Holes of one size: ``at`` the centers, or ``circle`` the diameter of their circle (mm)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    diameter: Positive
    count: int = Field(ge=1)
    circle: Positive | None = None
    at: list[tuple[float, float]] | None = None

    @model_validator(mode="after")
    def _one_place(self) -> Hole:
        if (self.circle is None) == (self.at is None) or (self.at is not None and len(self.at) != self.count):  # fmt: skip
            raise ValueError("place")
        return self


class PartCase(BaseModel):
    """One request with what should come out. The head of ``suites/parts_practice.yaml`` explains the fields."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    group: Group
    request: str = Field(min_length=10)
    outcome: Literal["plan", "asked", "refused"]
    features: list[FeatureType] = []
    stated: dict[str, str | float] = {}
    ask: list[str] = []
    assumed: list[Literal["bore_in_center", "circle_all_round", "hole_goes_through"]] = []  # fmt: skip
    conventions: list[Literal["bolt_circle", "keyway"]] = []
    size: tuple[Positive, Positive, Positive] | None = None
    holes: list[Hole] | None = None
    volume_from: str | None = None
    volume_mm3: Positive | None = None

    @property
    def names(self) -> dict[str, str]:
        """Feature name: type. The second ``hole`` is ``hole_2``."""
        seen: Counter[str] = Counter()
        out = {}
        for type_ in self.features:
            seen[type_] += 1
            out[type_ if seen[type_] == 1 else f"{type_}_{seen[type_]}"] = type_
        return out

    def faults(self) -> set[str]:
        found = set()
        wanted = {"complete": "plan", "missing": "asked", "conflict": "asked", "refused": "refused"}  # fmt: skip
        if wanted.get(self.group, self.outcome) != self.outcome or bool(self.ask) != (self.outcome == "asked"):  # fmt: skip
            found.add("outcome")
        if self.outcome != "refused" and not (self.features and self.stated):
            found.add("outcome")
        for name in [*self.stated, *self.ask]:
            feature, _, key = name.partition(".")
            type_ = self.names.get(feature, "")
            if key not in VALUES.get(type_, {}) and key not in CHOICES.get(type_, {}):
                found.add("names")
            elif name in self.stated and not self._is_written(key, type_, self.stated[name]):  # fmt: skip
                found.add("stated")
        if self.group == "missing" and set(self.ask) & set(self.stated):
            found.add("names")
        if self.outcome == "plan" and not self._measured():
            found.add("measures")
        return found

    def _is_written(self, key: str, type_: str, value: str | float) -> bool:
        """A number stands in the request with its unit; a choice is one of the known words."""
        if key in CHOICES.get(type_, {}):
            return str(value) in CHOICES[type_][key] or key == "thread" and str(value).lower() in self.request.lower()  # fmt: skip
        number, _, unit = str(value).partition(" ")
        try:
            n = float(number)
        except ValueError:
            return False
        text = self.request.lower()
        words = "|".join(w for w, m in NUMBER_WORDS.items() if m == n) or "(?!)"
        digits = rf"(?<![\d.]){re.escape(f'{n:g}')}(?!\.?\d)"
        needs = VALUES[type_][key] != "count"
        return re.search(rf"{digits}|\b(?:{words})\b", text) is not None and bool(unit) == needs and unit.lower() in text  # fmt: skip

    def _measured(self) -> bool:
        if self.size is None or self.holes is None or not (self.volume_mm3 or self.volume_from):  # fmt: skip
            return False
        given = [self.volume_mm3] if self.volume_mm3 else []
        if self.volume_from:
            try:
                given.append(volume(self.volume_from))
            except ValueError:
                return False
        allowed = Tolerances().volume_relative
        return all(0 < v <= math.prod(self.size) * (1 + allowed) for v in given) and math.isclose(given[0], given[-1], rel_tol=allowed)  # fmt: skip


# ---- a file -------------------------------------------------------------------------------------------------
def load_parts(path: Path) -> list[PartCase]:
    """The cases of one file. Raises for a file that is not written as it should be."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [PartCase.model_validate(case) for case in raw["cases"]]


def count_faults(
    path: Path, split: dict[str, int]
) -> tuple[Counter[str], Counter[str]]:
    """(cases per group, faults per kind) of the one file ``path``. Nothing here holds a text of the file."""
    groups: Counter[str] = Counter()
    faults: Counter[str] = Counter()
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        items = raw["cases"]
        if not isinstance(items, list):
            raise TypeError
    except (OSError, UnicodeError, yaml.YAMLError, KeyError, TypeError, RecursionError):  # fmt: skip
        return groups, Counter(unreadable=1)
    ids: Counter[str] = Counter()
    for item in items:
        try:
            case = PartCase.model_validate(item)
        except (ValidationError, RecursionError):
            faults["fields"] += 1
            continue
        groups[case.group] += 1
        ids[case.id] += 1
        faults.update(case.faults())
    faults["same id"] = sum(n - 1 for n in ids.values())
    faults["number of requests"] = sum(groups[g] != split[g] for g in GROUPS)
    return groups, +faults
