"""Number and unit text helpers shared by source verification and answer parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from common.units import LENGTH_TO_MM

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}  # fmt: skip
_DECIMAL_COMMA = re.compile(r"(\d),(\d{1,2})(?!\d)")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_WORD = re.compile(r"[a-z]+")
UNIT_ALIASES = {
    "mm": "mm", "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
    "cm": "cm", "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "in": "in", "inch": "in", "inches": "in", '"': "in",
    "ft": "ft", "foot": "ft", "feet": "ft",
}  # fmt: skip
NUMBER_PATTERN = r"-?\d+(?:[.,]\d+)?"
_UNIT_RE = re.compile(r"^(" + NUMBER_PATTERN + r")\s*([a-zA-Z\"]*)$")


def numbers_in(text: str) -> list[float]:
    """All numbers written in ``text`` as digits or as the words one..twelve."""
    cleaned = _DECIMAL_COMMA.sub(r"\1.\2", text.lower())
    found = [float(m.group()) for m in _NUMBER.finditer(cleaned)]
    found += [
        float(NUMBER_WORDS[w]) for w in _WORD.findall(cleaned) if w in NUMBER_WORDS
    ]
    return found


def number_in_text(value: float, text: str, tolerance: float = 1e-9) -> bool:
    """True when ``value`` is one of the numbers written in ``text``."""
    return any(abs(n - value) <= tolerance for n in numbers_in(text))


def canonical_unit(raw: str | None) -> str | None:
    """Map a written unit (``inches``, ``MM``) to an accepted one, else None."""
    if raw is None:
        return None
    unit = raw.strip().lower().rstrip(".")
    unit = UNIT_ALIASES.get(unit, unit)
    return unit if unit in LENGTH_TO_MM else None


def parse_length_text(text: str) -> tuple[float, str | None] | None:
    """Parse ``"15 mm"`` into ``(15.0, "mm")``; unit is None when absent or unknown.

    Returns None when ``text`` is not a number with an optional unit.
    """
    match = _UNIT_RE.match(text.strip())
    if not match:
        return None
    return float(match.group(1).replace(",", ".")), canonical_unit(
        match.group(2) or None
    )


# ---- where a length is written, and with which unit --------------------------------------
_NUM = r"(?:\d+(?:[.,]\d+)?|" + "|".join(NUMBER_WORDS) + r")"
_UNIT = r"(?:millimet(?:er|re)s?|centimet(?:er|re)s?|met(?:er|re)s?|inch(?:es)?|feet|foot|mm|cm|m|in(?!\s+(?:the|a|an|each|this|document)\b)|ft|\")(?![a-z])"
_LENGTH = re.compile(rf"(?<![\w.,])({_NUM})(?![\d])\s*({_UNIT})?", re.I)
_CHAIN = re.compile(rf"\s*(?:x|×|\*|by)\s*{_NUM}\s*({_UNIT})?", re.I)
_DISTANCE = re.compile(
    r"\s*(?:away\s+)?from\s+(?:the\s+|each\s+|all\s+|every\s+)?(?:plate\s+)?(?:edge|corner|side|border|end)",
    re.I,
)
_GLOBAL_UNIT = re.compile(
    rf"\b(?:all|dimensions?|units?|sizes?|measurements?)(?:\s+(?:are|is))?(?:\s+(?:given|stated))?(?:\s+in|\s*:)\s*({_UNIT})",
    re.I,
)


@dataclass(frozen=True)
class WrittenLength:
    """One place in the source where a number is written."""

    value: float
    unit: str | None
    is_distance: bool  # followed by "from the edges", "from the corners", ...

    @property
    def mm(self) -> float | None:
        return None if self.unit is None else self.value * LENGTH_TO_MM[self.unit]


def plain_number(value: Any) -> Any:
    """``"12"`` -> ``12.0``. Anything that is not purely a number is returned unchanged."""
    if isinstance(value, str) and re.fullmatch(r"\d+(?:[.,]\d+)?", value.strip()):
        return float(value.strip().replace(",", "."))
    return value


def _value_of(raw: str) -> float:
    word = NUMBER_WORDS.get(raw.lower())
    return float(word) if word is not None else float(raw.replace(",", "."))


def written_lengths(value: float | None, span: str, text: str) -> list[WrittenLength]:
    """Every place inside ``span`` (looked up in ``text``) that states ``value``, with the unit written there.

    In "120 x 80 x 10 mm" the unit belongs to all three numbers. "All dimensions in mm" covers numbers without one.
    """
    body, needle = " ".join(text.split()), " ".join(span.split())
    stated = _GLOBAL_UNIT.search(body)
    default = canonical_unit(stated.group(1)) if stated else None
    found: dict[int, WrittenLength] = {}
    start = body.lower().find(needle.lower())
    while start >= 0:
        for m in _LENGTH.finditer(body, start):
            if m.start() >= start + len(needle):
                break
            number = _value_of(m.group(1))
            if value is not None and abs(number - value) > 1e-9:
                continue
            unit, end = m.group(2), m.end()
            while unit is None and (link := _CHAIN.match(body, end)):
                unit, end = link.group(1), link.end()
            found[m.start()] = WrittenLength(
                number,
                canonical_unit(unit) or default,
                bool(_DISTANCE.match(body, m.end())),
            )
        start = body.lower().find(needle.lower(), start + 1)
    return list(found.values())
