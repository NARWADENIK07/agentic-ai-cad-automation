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
# "1,000" is one thousand to some and one to others, so it is not read at all.
_NUM = (
    r"(?:\d+(?:\.\d+|,\d{1,2}(?!\d))?(?!\d|,\d{3})|(?:"
    + "|".join(NUMBER_WORDS)
    + r")\b)"
)
_UNIT = (
    r"(?:millimet(?:er|re)s?|centimet(?:er|re)s?|met(?:er|re)s?|inch(?:es)?|feet|foot|mm|cm|m"
    r"|in(?!\s+(?:the|a|an|each|this|document|mm|cm|millimet\w*|centimet\w*|inch\w*|feet)\b)|ft|\")(?![a-z0-9])"
)
# Between a number and its unit: "8 mm", "8-mm", "50 ±0.1 mm", "20 in mm", "20, in mm".
_SEP = r"(?:\s*(?:±|\+/?-)\s*\d+(?:[.,]\d+)?)?(?:,?\s+(?:all\s+)?in\s+|[\s-]*)"
_LENGTH = re.compile(rf"(?<![\w.])(?<!\d,)({_NUM})(?:{_SEP}({_UNIT}))?", re.I)
_CHAIN = re.compile(
    rf"\s*(?:x|×|\*|by\b|,?\s*and\b|&|,)\s*{_NUM}(?:{_SEP}({_UNIT}))?", re.I
)
_MAX_CHAIN = 8  # numbers that share one unit; keeps a hostile "1 x 1 x 1 ..." cheap
_UNIT_BEFORE = re.compile(rf"(?<![a-z])({_UNIT})\s*[\])]?\s*[:=]\s*$", re.I)
_GLOBAL_UNIT = re.compile(
    rf"\b(?:all|dimensions?|units?|sizes?|measurements?)(?:\s+(?:are|is))?(?:\s+(?:given|stated))?"
    rf"(?:\s+in\s+|\s*[:(\[]\s*)({_UNIT})",
    re.I,
)
# What the words right after a number say it is. "120 mm from edge to edge" is a size, not a distance.
_DISTANCE = re.compile(
    r"\s*(?:(?:away|in|inwards?)\s+)?from\s+(?:(?!to\b|and\b)[\w'’-]+\s+){0,3}?"
    r"(?:edge|corner|side|border|end)s?\b(?!\s+to\b)",
    re.I,
)
_HOLE = re.compile(
    r"[\s-]*(?:(?:diameter|dia\.?|round|clearance|through|thru|mounting|drilled|wide|bolt|screw)[\s-]+)*"
    r"holes?\b(?!\s+(?:offset|distance|spacing|inset|pitch|depth))",
    re.I,
)
_SIZE = re.compile(
    r"[\s-]*(?:thick(?:ness)?|long|length|high|height|tall)\b(?!\s+holes?\b)", re.I
)
_FROM_EDGES = re.compile(
    r"\s*(?:(?:away|in|inwards?)\s+)?"
    r"(from\s+(?:(?:the|each|all|every|both)\s+)?(?:plate\s+)?edges?\b)(?!\s+to\b)",
    re.I,
)
_FROM_ELSEWHERE = re.compile(
    r"\b(?:from|about|around|relative\s+to)\s+(?:[\w-]+\s+){0,3}?(?:corners?|cent(?:er|re)s?|middle)\b",
    re.I,
)
_FROM_CENTER = re.compile(
    r"\b(?:from|about|around|relative\s+to)\s+(?:[\w-]+\s+){0,3}?(?:cent(?:er|re)s?|middle)\b",
    re.I,
)
_FROM_CORNER = re.compile(r"\bfrom\s+(?:[\w-]+\s+){0,3}?corners?\b", re.I)
_PAIRS_THEN_UNIT = re.compile(
    rf"(?:\s*(?:,|;|and\b|&)*\s*\([^()]*\))*(?:{_SEP}{_UNIT})?", re.I
)
_COORDINATE_UNIT = re.compile(rf"[\d)]{_SEP}({_UNIT})", re.I)


@dataclass(frozen=True)
class WrittenLength:
    """One place in the source where a number is written."""

    value: float
    unit: str | None
    use: str | None  # "distance", "hole" or "size" when the next words say so

    @property
    def mm(self) -> float | None:
        return None if self.unit is None else self.value * LENGTH_TO_MM[self.unit]


def plain_number(value: Any) -> Any:
    """``"12"`` -> ``12.0``. Anything that is not purely a number, or is ambiguous (``"1,000"``), is unchanged."""
    if isinstance(value, str) and re.fullmatch(
        r"\d+(?:\.\d+|,\d{1,2})?", value.strip()
    ):
        return float(value.strip().replace(",", "."))
    return value


def _value_of(raw: str) -> float:
    word = NUMBER_WORDS.get(raw.lower())
    return float(word) if word is not None else float(raw.replace(",", "."))


def _global_unit(body: str) -> str | None:
    stated = _GLOBAL_UNIT.search(body)
    return canonical_unit(stated.group(1)) if stated else None


def _use_after(body: str, end: int) -> str | None:
    for use, pattern in (("distance", _DISTANCE), ("hole", _HOLE), ("size", _SIZE)):
        if pattern.match(body, end):
            return use
    return None


def written_lengths(value: float | None, span: str, text: str) -> list[WrittenLength]:
    """Every place inside ``span`` (looked up in ``text``) that states ``value``, with the unit written there.

    In "120 x 80 x 10 mm" and "50, 30 and 20 mm" the unit belongs to all numbers. "All dimensions in mm" covers
    numbers without one. ``value=None`` returns every number.
    """
    return [
        w
        for w in placed_lengths(span, text).values()
        if value is None or abs(w.value - value) <= 1e-9
    ]


def placed_lengths(span: str, text: str) -> dict[int, WrittenLength]:
    """Every number inside ``span``, by its position in ``text`` with single spaces."""
    body, needle = " ".join(text.split()), " ".join(span.split())
    default = _global_unit(body)
    found: dict[int, WrittenLength] = {}
    start = body.lower().find(needle.lower())
    while start >= 0:
        for m in _LENGTH.finditer(body, start):
            if m.start() >= start + len(needle):
                break
            number = _value_of(m.group(1))
            unit, end = m.group(2), m.end()
            for _ in range(_MAX_CHAIN):
                if unit is not None or not (link := _CHAIN.match(body, end)):
                    break
                unit, end = link.group(1), link.end()
            if unit is None and (
                before := _UNIT_BEFORE.search(body[max(m.start() - 20, 0) : m.start()])
            ):
                unit = before.group(1)
            found[m.start()] = WrittenLength(
                number, canonical_unit(unit) or default, _use_after(body, m.end())
            )
        start = body.lower().find(needle.lower(), start + 1)
    return found


def coordinate_units(span: str, text: str) -> set[str]:
    """The units written with the ``(x, y)`` pairs that ``span`` quotes; empty when none is written."""
    body, needle = " ".join(text.split()), " ".join(span.split())
    start = body.lower().find(needle.lower())
    if start < 0:
        return set()
    end = start + len(needle)
    tail = _PAIRS_THEN_UNIT.match(body, end)
    region = body[start : tail.end() if tail else end]
    region = region[
        max(region.find("("), 0) :
    ]  # not the "6 mm" of "6 mm holes at (..)"
    units = {canonical_unit(m.group(1)) for m in _COORDINATE_UNIT.finditer(region)}
    return {u for u in units or {_global_unit(body)} if u}


def edge_reference(text: str) -> str | None:
    """The words "from the edges" when a written distance comes before them, else None.

    None also when the text measures something from a corner or the center: then a person decides.
    """
    body = " ".join(text.split())
    if _FROM_ELSEWHERE.search(body):
        return None
    for m in _LENGTH.finditer(body):
        found = _FROM_EDGES.match(body, m.end())
        if found and (m.group(2) or m.group(1)[0].isdigit()):
            return found.group(1)
    return None


def names_center(text: str) -> bool:
    """True when ``text`` measures from the center."""
    return _FROM_CENTER.search(" ".join(text.split())) is not None


def names_corner(text: str) -> bool:
    """True when ``text`` measures from a corner and names no edge."""
    body = " ".join(text.split())
    return _FROM_CORNER.search(body) is not None and "edge" not in body.lower()


# ---- one length stated twice -------------------------------------------------------------
_MEANS = r"(?:that\s+is|which\s+is|that's|i\.\s?e\.|ie\b|equals|=)[\s:,]*"
_RESTATED = re.compile(
    rf"(?P<words>(?:\s+[a-z]+){{0,3}}?)\s*(?:\(\s*(?:(?:{_MEANS}|or\s+))?({_NUM}){_SEP}({_UNIT})\s*\)"
    rf"|,?\s*{_MEANS}({_NUM}){_SEP}({_UNIT}))",
    re.I,
)
_SIDES = {
    "long": "length", "length": "length", "wide": "width", "width": "width",
    "thick": "thickness", "thickness": "thickness", "high": "height", "height": "height",
    "tall": "height", "diameter": "diameter",
}  # fmt: skip
_MUST = r"(?:must|should|shall|has\s+to|needs\s+to)\s+be"
_LATER = re.compile(
    rf"\b(?:plate|box|block|cylinder|part|it)\s+{_MUST}\s+({_NUM}){_SEP}({_UNIT})\s+(long|wide|thick|high|tall)\b"
    rf"|\b(?:the|its|plate)\s+(length|width|thickness|height|diameter)\s+(?:{_MUST}|is)\s+({_NUM}){_SEP}({_UNIT})",
    re.I,
)
_SIDE_AFTER = re.compile(r"[\s-]*(long|wide|thick|high|tall)\b", re.I)
_ROUNDING_MM = 0.5


@dataclass(frozen=True)
class Contradiction:
    """Two different lengths in mm for one thing, and where the text (single spaces) says so."""

    first_mm: float
    second_mm: float
    side: str | None  # "length", "width", ... when the words name it
    use: str | None  # as in WrittenLength
    start: int
    end: int
    words: str


def _mm(number: str, unit: str) -> float:
    return _value_of(number) * LENGTH_TO_MM[canonical_unit(unit) or "mm"]


def _agree(first_mm: float, unit: str, number: str, second_unit: str) -> bool:
    """Equal, or equal up to rounding when one is metric and the other is in inches or feet."""
    units = {canonical_unit(unit), canonical_unit(second_unit)}
    allowed = 1e-6
    if len(units & {"in", "ft"}) == 1:
        decimals = (
            len(re.split(r"[.,]", number)[1]) if re.search(r"[.,]", number) else 0
        )
        allowed = min(0.5 * 10**-decimals * _mm("1", second_unit), _ROUNDING_MM)
    return abs(first_mm - _mm(number, second_unit)) <= allowed + 1e-9


def contradictions(text: str) -> list[Contradiction]:
    """Lengths that ``text`` states twice with different values: "10 cm long (120 mm)", "the height should be 35 mm"."""
    body = " ".join(text.split())
    found: list[Contradiction] = []
    sides: list[tuple[str, float, str, int, int]] = []
    for m in _LENGTH.finditer(body):
        if m.group(2) is None:
            continue
        first = _mm(m.group(1), m.group(2))
        if side := _SIDE_AFTER.match(body, m.end()):
            sides.append(
                (
                    _SIDES[side.group(1).lower()],
                    first,
                    m.group(2),
                    m.start(),
                    side.end(),
                )
            )
        again = _RESTATED.match(body, m.end())
        if not again:
            continue
        number, unit = (
            again.group(2) or again.group(4),
            again.group(3) or again.group(5),
        )
        if _agree(first, m.group(2), number, unit):
            continue
        named = [_SIDES[w] for w in again.group("words").lower().split() if w in _SIDES]
        found.append(
            Contradiction(
                first, _mm(number, unit), named[0] if named else None, _use_after(body, m.end()),
                m.start(), again.end(), body[m.start() : again.end()],
            )
        )  # fmt: skip
    for m in _LATER.finditer(body):
        side = _SIDES[(m.group(3) or m.group(4)).lower()]
        number, unit = m.group(1) or m.group(5), m.group(2) or m.group(6)
        for name, first, first_unit, start, end in sides:
            if (
                name == side
                and end <= m.start()
                and not _agree(first, first_unit, number, unit)
            ):
                found.append(
                    Contradiction(
                        first, _mm(number, unit), side, None, start, m.end(),
                        f"{body[start:end]} ... {m.group(0)}",
                    )
                )  # fmt: skip
    return found
