"""Number and unit text helpers shared by source verification and answer parsing."""

from __future__ import annotations

import re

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
