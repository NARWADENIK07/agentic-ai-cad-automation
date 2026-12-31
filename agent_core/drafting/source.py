"""What the request says about each number: where it is written, with which unit, and which words belong to it.

Everything works on ``clean`` text: lower case, single spaces, "Ø 30" written as "diameter 30" and "R5" as "radius 5".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from agent_core.requirements.numbers import (
    NUMBER_WORDS,
    coordinate_units,
    placed_lengths,
)

_PAIR = re.compile(r"\(\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*(-?\d+(?:\.\d+)?)\s*\)")
_NUMBER = re.compile(
    r"(?<![\w.])(?<!\d,)(?:\d+(?:[.,]\d+)?|(?:" + "|".join(NUMBER_WORDS) + r")\b)"
)
_THREAD = re.compile(r"(?<![\w.])m\d+(?:\.\d+)?(?![\w])")
_DEGREES = re.compile(r"\s*-?\s*(?:°|deg(?:rees?)?\b)")
_UNIT = re.compile(
    r"^[\s-]*(?:millimet(?:er|re)s?|centimet(?:er|re)s?|met(?:er|re)s?|inch(?:es)?|feet|foot|mm|cm|m|ft|\""
    r"|in(?=\s*(?:$|[,;.)]|long|wide|high|thick|deep|diameter|bolt|holes?|bore))|°|deg(?:rees?)?)(?![a-z0-9])"
)
_CUT = re.compile(
    r"[,;:.()]|\b(?:and|with|on|at|that|which|for|goes|go|passes|through)\b|\bm?\d"
)
_LINK = re.compile(r"(?:\b(?:of|is|are|be|to)|=|:)\s*$")
_SENTENCE_END = re.compile(r"[.;!?](?=\s|$)")
_SHARED = re.compile(r"\b(?:each|both|every|square|all(?! the way| a?round))\b")
_PLURAL = re.compile(r"\b(?:holes|bosses|pins|pillars|studs|keyways)\b")

SIGNALS = {
    "radius": r"\bradi(?:us|i)\b",
    "diameter": r"\b(?:diameter|dia|across)\b",
    "circle": r"\b(?:circle|pcd|bcd)\b",
    "thick": r"\bthick(?:ness)?\b",
    "long": r"\b(?:long|length)\b",
    "wide": r"\b(?:wide|width)\b",
    "high": r"\b(?:high|height|tall)\b",
    "deep": r"\b(?:deep|depth)\b",
    "hole": r"\b(?:holes?|bores?)\b",
    "from": r"\bfrom\b|\b(?:edge|end) distance\b",
    "wall": r"\bwalls?\b",
    "counterbore": r"\bcounter-?bor(?:e|ed)\b",
    "countersink": r"\bcounter-?(?:sink|sunk)\b",
    "keyway": r"\bkey-?ways?\b",
    "rounding": r"\b(?:rounded|rounding|fillets?)\b",
    "chamfer": r"\bchamfer(?:s|ed)?\b",
    "flat": r"\b(?:flat|horizontal) leg\b",
    "upright": r"\b(?:upright|vertical) leg\b",
    "far": r"\b(?:right|back|rear|upper|top)\b",
}
# key: (the words that fit it, the words of which one has to be there)
_FITS: dict[str, tuple[str, str]] = {
    "disc.diameter": ("diameter wide", ""),
    "section.diameter": ("diameter wide", ""),
    "boss.diameter": ("diameter wide", ""),
    "diameter": ("diameter hole wide", ""),
    "radius": ("radius hole rounding", "radius"),
    "fillet.radius": ("radius rounding", ""),
    "chamfer.size": ("chamfer wide", ""),
    "circle_diameter": ("circle diameter hole", "circle"),
    "circle_radius": ("circle radius hole", "radius"),
    "block.length": ("long", ""),
    "block.width": ("wide deep", ""),
    "block.height": ("high thick", ""),
    "disc.height": ("high thick long", ""),
    "boss.height": ("high long", ""),
    "section.length": ("long high", ""),
    "leg_flat": ("long flat", ""),
    "leg_upright": ("long high upright", ""),
    "angle.thickness": ("thick", ""),
    "angle.width": ("wide long deep", ""),
    "shell.thickness": ("thick wall", ""),
    "depth": ("deep hole", "deep"),
    "keyway.depth": ("deep keyway", ""),
    "keyway.width": ("wide keyway", ""),
    "keyway.length": ("long keyway", ""),
    "counterbore_diameter": ("counterbore diameter wide hole", ""),
    "counterbore_depth": ("counterbore deep", ""),
    "countersink_diameter": ("countersink diameter wide hole", ""),
    "x": ("from hole", "from"),
    "y": ("from hole", "from"),
    "edge_distance": ("from hole", "from"),
    "end_distance": ("from keyway", "from"),
}
_IN_SENTENCE = {
    "counterbore_diameter": SIGNALS["counterbore"],
    "counterbore_depth": SIGNALS["counterbore"],
    "countersink_diameter": SIGNALS["countersink"],
    "countersink_angle": SIGNALS["countersink"],
    "start_angle": r"\bfirst\b|\bstart(?:s|ing)?\b",
    "count": r"\b(?:holes?|screws?|bolts?|studs?|times)\b|\dx\b",
}


def clean(text: str) -> str:
    text = re.sub(r"[Øø⌀]\s*", "diameter ", text).replace("’", "'").replace("−", "-")
    text = re.sub(r"\bR\s?(?=\d)", "radius ", text)
    text = _PAIR.sub(r"(\1, \2)", text)
    return " ".join(text.split()).lower()


@dataclass(frozen=True)
class Written:
    """One number of the request. ``value`` is None for a number that can be read in two ways ("1,000")."""

    start: int
    end: int
    raw: str
    value: float | None
    unit: str | None  # mm, cm, m, in, ft or deg
    signals: frozenset[str]
    role: str | None  # "first" or "second" of a pair "(12, 58)"
    sentence: tuple[int, int]
    shared: bool  # "each", "both", "all" or "square" stands with it
    plural: bool  # "two 9 mm holes"

    @property
    def words(self) -> str:
        return f"{self.raw} {'degrees' if self.unit == 'deg' else self.unit or ''}".strip()  # fmt: skip


@dataclass
class Request:
    """The request, read once."""

    raw: str
    text: str = ""
    numbers: list[Written] = field(default_factory=list)
    threads: list[tuple[int, int]] = field(default_factory=list)
    sentences: list[tuple[int, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.text = clean(self.raw)
        start = 0
        for m in _SENTENCE_END.finditer(self.text):
            self.sentences.append((start, m.end()))
            start = m.end()
        if start < len(self.text):
            self.sentences.append((start, len(self.text)))
        self.threads = [m.span() for m in _THREAD.finditer(self.text)]
        self._read_numbers()

    def spans(self, quote: str | None) -> list[tuple[int, int]]:
        """Every place where ``quote`` stands, whole words only."""
        words = clean(quote or "")
        if not words:
            return []
        pattern = rf"(?<!\w)(?<!\d[.,]){re.escape(words)}(?!\w)(?![.,]\d)"
        return [m.span() for m in re.finditer(pattern, self.text)]

    def sentence_at(self, position: int) -> tuple[int, int]:
        return next(s for s in self.sentences if s[0] <= position < s[1])

    def _read_numbers(self) -> None:
        text = self.text
        units = {at: w.unit for at, w in placed_lengths(text, text).items()}
        pairs = [m.span() for m in _PAIR.finditer(text)]
        found = [m for m in _NUMBER.finditer(text)]
        for i, m in enumerate(found):
            start, end = m.span()
            raw = m.group()
            value: float | None = NUMBER_WORDS.get(raw) or float(raw.replace(",", ".")) if not re.match(r"\d+,\d{3}", text[start:]) else None  # fmt: skip
            if value is not None and re.search(r"(?:^|[\s(])-$", text[:start]):
                value = -value
            pair = next((p for p in pairs if p[0] <= start < p[1]), None)
            role = None
            unit = units.get(start)
            if pair:
                role = "first" if text[pair[0] + 1 : start].strip(" -") == "" else "second"  # fmt: skip
                around = coordinate_units(text[pair[0] : pair[1]], text)
                unit = around.pop() if len(around) == 1 else None
            if _DEGREES.match(text, end):
                unit = "deg"
            sentence = self.sentence_at(start)
            left = max(found[i - 1].end() if i else 0, sentence[0])
            right = min(found[i + 1].start() if i + 1 < len(found) else len(text), sentence[1])  # fmt: skip
            near = text[max(sentence[0], start - 60) : start] + "|" + text[end : min(sentence[1], end + 14)]  # fmt: skip
            words = _before(text[left:start], i > 0 and left > sentence[0]) + " | " + _after(text[end:right])  # fmt: skip
            self.numbers.append(
                Written(
                    start, end, raw, value, unit,
                    _signals(words), role, sentence,
                    bool(_SHARED.search(near)), bool(_PLURAL.search(_after(text[end:right]))),
                )
            )  # fmt: skip


def _signals(words: str) -> frozenset[str]:
    """What the words say. "From the thick end" is a distance; its "thick" is no thickness."""
    own = re.sub(r"\bfrom\b[^|]*", "from ", words)
    found = {s for s, p in SIGNALS.items() if re.search(p, own)}
    return frozenset(found | ({"far"} if re.search(SIGNALS["far"], words) else set()))


def _before(gap: str, shared_gap: bool) -> str:
    """The words before a number that name it: "with a radius of" 6 mm. ``gap`` begins at the number before."""
    cuts = [m.end() for m in _CUT.finditer(gap) if not _LINK.match(gap, m.start())]
    if shared_gap and not cuts and not _LINK.search(gap):
        return ""  # "20 mm diameter 30 mm long": the words belong to the first number
    words = gap[cuts[-1] if cuts else 0 :]
    if re.search(SIGNALS["from"], words) and not _LINK.search(words):
        return ""  # "from the top a 10 mm hole" is no distance
    return words


def _after(gap: str) -> str:
    """The words after a number that name it: 90 "mm bolt circle"."""
    rest = _UNIT.sub("", gap)
    cut = _CUT.search(rest)
    if cut is None and _LINK.search(rest):
        return ""
    return rest[: cut.start()] if cut else rest


def fits(type_: str, key: str, number: Written, request: Request) -> bool:
    """Check 5: the words near the number do not give it to something else."""
    sentence = request.text[slice(*number.sentence)]
    needed = _IN_SENTENCE.get(key)
    if needed and not re.search(needed, sentence):
        return False
    if key == "count":
        near = request.text[max(number.sentence[0], number.start - 25) : min(number.sentence[1], number.end + 45)]  # fmt: skip
        return number.unit is None and re.search(needed or "", near) is not None
    if key == "angle" or key.endswith("_angle"):
        return True
    if key in ("x", "y"):
        if number.role:
            return number.role == ("first" if key == "x" else "second")
        if "far" in number.signals:
            return False  # measured from the other end than the part is drawn from
    allowed, wanted = _FITS.get(f"{type_}.{key}") or _FITS[key]
    found = number.signals - {"far"}
    if wanted and wanted not in found:
        return False
    return found <= set(allowed.split())


_END = re.compile(r"\bfrom\b.*\b(?:end|tip)\b")
_SIDE = re.compile(r"\bfrom\b.*\bside\b")


def fits_leg(key: str, number: Written, request: Request) -> bool:
    """A hole in a leg of a bracket: ``x`` is measured from the free end, ``y`` from the side."""
    if key not in ("x", "y") or number.role:
        return True
    rest = request.text[number.end : number.sentence[1]]
    cut = re.search(r"[,;]|\band\b|\d", rest)
    words = rest[: cut.start()] if cut else rest
    return not (_SIDE if key == "x" else _END).search(words)
