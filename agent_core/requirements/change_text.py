"""Read "which dimension gets which length" from the user's own words (CH-8, D-072). Code, no model.

``read_changes`` gives one ``WrittenChange`` per dimension the text names, in the order written. A length that
belongs to no word is returned without a name, and a value that cannot be read for certain without a value, each
with a ``note`` that says why: the caller asks, nothing is dropped or guessed. All values are millimetres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from agent_core.requirements.numbers import _UNIT, UNIT_ALIASES, canonical_unit
from common.units import LENGTH_TO_MM

_ONES = {
    w: n
    for n, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen".split(),
        1,
    )
}
_TENS = {
    w: n * 10
    for n, w in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2
    )
}
_W = "(?:" + "|".join([*_TENS, *_ONES, "hundred", "thousand", "million", "point"]) + ")"
_WORDS = rf"\b(?:an?\s+(?=hundred|thousand))?{_W}\b(?:(?:[\s-]+and)?[\s-]+{_W}\b)*"
_DIGITS = r"(?<![\w.,/])(?:(?:\d+\s+(?:and\s+)?)?\d+/\d+|\d+(?:[.,]\d+)*(?![\w]*_|/))"
_LENGTH = re.compile(
    rf"({_DIGITS}|{_WORDS})(?:(?:,?\s+(?:all\s+)?in\s+|[\s-]*)({_UNIT}))?", re.I
)
_STATED_UNIT = re.compile(
    rf"\b(?:all|dimensions?|units?|sizes?|measurements?)(?:\s+(?:are|is))?(?:\s+(?:given|stated))?"
    rf"(?:\s+in\s+|\s*[:(\[]\s*)({_UNIT})",
    re.I,
)

_NOUN = r"length|width|height|thickness|diameter|radius|depth"
_ADJECTIVES = {
    "long": "length", "wide": "width", "high": "height", "tall": "height",
    "thick": "thickness", "deep": "depth",
    "longer": "length", "wider": "width", "higher": "height", "taller": "height",
    "thicker": "thickness", "deeper": "depth", "shorter": "length",
    "narrower": "width", "thinner": "thickness", "lower": "height",
}  # fmt: skip
_RELATIVE = re.compile(r"(?:er)$")
_IDENT = r"[A-Za-z]\w*\.\w+|[A-Za-z]\w*_\w*"
# "the box length", "length of base_pad", "hole's diameter", "box_length", "base_pad.length"
_NAME = (
    rf"(?<![\w.])(?:(?:(?P<before>[A-Za-z]\w*)(?:['’]s)?[ \t]+)?(?P<noun>{_NOUN})\b"
    rf"(?:[ \t]+(?:of|for)[ \t]+(?:(?:the|its|this|that|my|our|existing|current)[ \t]+)*(?P<of>[A-Za-z]\w*))?"
    rf"|(?P<ident>{_IDENT}))"
)
_UNIT_IN_BRACKETS = rf"[(\[]\s*(?P<unit>{_UNIT})\s*[)\]]"
_FILLER = (
    r"(?:\s+|[:=]|->|→|,(?=\s*to\b)|\b(?:dimension|parameter|value|size|should|must|will|shall|to|be|is|at|of|now|new|"
    r"become|becomes|equal|equals|exactly|about|instead|changed|set|increased|reduced|up|down|a|as)\b)*"
)
_NAME_BEFORE = re.compile(rf"(?:{_NAME})(?:\s*{_UNIT_IN_BRACKETS})?{_FILLER}$", re.I)
_NAME_LINK = re.compile(
    r"(?:\s*,\s*and\b|\s*[,/&]|\s+and\b)[ \t]*(?:(?:the|its)[ \t]+)?$", re.I
)
_AFTER = re.compile(
    rf"[ \t-]*(?:(?P<adj>{'|'.join(_ADJECTIVES)})|(?:in[ \t]+)?(?P<noun>{_NOUN}))\b(?![ \t]*(?:[:=]|->|→))"
    r"(?![ \t]+(?:to|is|should|must|be|at|of)\b)",
    re.I,
)
_BY = re.compile(r"\bby\s*$", re.I)
_FROM = re.compile(r"\bfrom\s*$", re.I)
_OLD_TO_NEW = re.compile(r"\s*(?:up\s+|down\s+)?(?:to|into|->|→)\s*", re.I)
_LIST_LINK = re.compile(r"\s*(?:,\s*and\b|,|and\b|&|/|x|×|\*|by\b)\s*", re.I)

PART_WORDS = frozenset({"box", "plate"})
# Words beside a dimension word that do not say which part of the model it is.
_PLAIN = PART_WORDS | frozenset(
    "the its it this that my our your a an and or to of with in for on set sets change changes changing make makes "
    "modify update edit adjust give put keep have has let want need new overall total full whole outer existing "
    "current same part body model solid block document object shape piece mounting please then also now increase "
    "decrease reduce raise lower extend shorten resize only just both but so must should dimension dimensions "
    "parameter size base one ones".split()
)


class WrittenChange(BaseModel):
    """One dimension and its new value. ``name``/``value_mm`` are ``None`` when the text does not say it surely.

    ``owner`` is the word that qualifies the name when it is not a plain part word ("base_pad", "slot"): the
    caller decides whether it is a document or a feature. ``note`` is the sentence that explains a missing value.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    owner: str | None = None
    value_mm: float | None = None
    span: str = ""
    note: str = ""


@dataclass
class _Number:
    start: int
    end: int
    raw: str
    value: float | None  # None: cannot be read for certain
    unit: str | None
    used: bool = False


@dataclass(frozen=True)
class _Name:
    start: int
    end: int
    name: str
    owner: str | None
    unit: str | None


def number_from_words(text: str) -> float | None:
    """``"one hundred and twenty"`` -> 120. ``None`` for anything that is not one English number up to 999."""
    words = [w for w in re.split(r"[\s-]+", text.lower().strip()) if w]
    if words[:1] in (["a"], ["an"]):
        words[0] = "one"
    total = 0
    if "hundred" in words:
        at = words.index("hundred")
        if at > 1 or (at == 1 and words[0] not in list(_ONES)[:9]):
            return None
        total, words = (100 if at == 0 else _ONES[words[0]] * 100), words[at + 1 :]
        if words[:1] == ["and"]:
            words = words[1:]
            if not words:
                return None
    if not words:
        return float(total) or None
    if words[0] in _TENS:
        total, words = total + _TENS[words[0]], words[1:]
        if words and (len(words) > 1 or words[0] not in list(_ONES)[:9]):
            return None
    if words:
        if len(words) != 1 or words[0] not in _ONES:
            return None
        total += _ONES[words[0]]
    return float(total)


def _value(raw: str) -> float | None:
    if not raw[0].isdigit():
        return number_from_words(raw)
    # "1,000" is one thousand to some and one to others
    return (
        float(raw.replace(",", "."))
        if re.fullmatch(r"\d+(?:\.\d+|,\d{1,2})?", raw)
        else None
    )


def _numbers(text: str) -> list[_Number]:
    found = [
        _Number(m.start(), m.end(), m.group(1), _value(m.group(1)), m.group(2))
        for m in _LENGTH.finditer(text)
        if m.group(2) or m.group(1).lower() != "one"  # "the length of this one"
    ]
    for i in range(len(found) - 2, -1, -1):  # "120 x 80 x 40 mm", "100 to 120 mm"
        between = text[found[i].end : found[i + 1].start]
        if found[i].unit is None and (
            _LIST_LINK.fullmatch(between) or _OLD_TO_NEW.fullmatch(between)
        ):
            found[i].unit = found[i + 1].unit
    return found


def _name(m: re.Match[str]) -> _Name:
    ident = m.group("ident")
    if ident:
        return _Name(m.start("ident"), m.end("ident"), ident, None, m.group("unit"))
    before, of = m.group("before"), m.group("of")
    kind = owner = None
    start = m.start("noun")
    for word in (before, of):
        if word is None:
            continue
        if word.lower() in PART_WORDS:
            kind = word.lower()
        elif word.lower() not in _PLAIN:
            owner = word
        else:
            continue
        start = min(start, m.start("before") if word is before else start)
    noun = m.group("noun").lower()
    return _Name(
        start, m.end("noun"), f"{kind} {noun}" if kind else noun, owner, m.group("unit")
    )


def _names_before(text: str, end: int, floor: int) -> list[_Name]:
    """The dimension names that end right before ``end``, in order: one, or a list ("length, width and height")."""
    m = _search_last(text, end, floor)
    if m is None:
        return []
    names = [_name(m)]
    while link := _NAME_LINK.search(
        text, max(floor, names[0].start - _LOOK_BACK), names[0].start
    ):
        previous = _search_last(text, link.start(), floor, filler=False)
        if previous is None:
            break
        names.insert(0, _name(previous))
    return names


_NAME_AT_END = re.compile(rf"(?:{_NAME})(?:\s*{_UNIT_IN_BRACKETS})?$", re.I)
_LOOK_BACK = 160  # characters before a number in which its name may start; keeps a hostile text cheap


def _search_last(
    text: str, end: int, floor: int, *, filler: bool = True
) -> re.Match[str] | None:
    """The match that ends at ``end`` and starts last, so "length 5 and width" gives the width."""
    pattern = _NAME_BEFORE if filler else _NAME_AT_END
    piece, at = text[:end], max(floor, end - _LOOK_BACK)
    found: list[re.Match[str]] = []
    while m := pattern.search(piece, at):
        found.append(m)
        at = m.start() + 1
    if not found:
        return None

    def core(m: re.Match[str]) -> int:
        return m.start("ident") if m.group("ident") else m.start("noun")

    last = max(core(m) for m in found)
    # "length of base_pad": base_pad says whose length it is and is not the name itself
    for m in found:
        if m.group("of") and m.start("of") == last:
            return m
    return next(
        m for m in found if core(m) == last
    )  # the first one has the word before


def _change(
    names: _Name | None, n: _Number, default: str | None, span: str, note: str = ""
) -> WrittenChange:
    unit = canonical_unit(n.unit or (names.unit if names else None)) or default
    raw = " ".join(n.raw.split())
    value = None
    if note:
        pass
    elif n.value is None:
        note = f"I could not read {raw!r} for certain."
    elif unit is None:
        note = f"The value was given as {n.value:g} without a unit."
    elif n.value <= 0:
        note = "The value must be greater than zero."
    else:
        value = n.value * LENGTH_TO_MM[unit]
    return WrittenChange(
        name=names.name if names else None,
        owner=names.owner if names else None,
        value_mm=value,
        span=" ".join(span.split())[:120],
        note=note,
    )


def read_changes(text: str) -> list[WrittenChange]:
    """Every dimension with its new length, plus the lengths that belong to no word, in the order written."""
    numbers = _numbers(text)
    stated = _STATED_UNIT.search(text)
    default = canonical_unit(stated.group(1)) if stated else None
    out: list[WrittenChange] = []
    floor = 0  # text before this is used up
    for at, n in enumerate(numbers):
        if n.used:
            continue
        i, head = at, n.start
        # "from 100 mm to 120 mm", "100 mm -> 120 mm": the first is the present value
        if i + 1 < len(numbers) and _OLD_TO_NEW.fullmatch(
            text, n.end, numbers[i + 1].start
        ):
            near = max(floor, n.start - _LOOK_BACK)
            came = _FROM.search(text, near, n.start) or _BY.search(text, near, n.start)
            head = came.start() if came else n.start
            n.used = True
            i, n = i + 1, numbers[i + 1]
        n.used = True
        negative = text[n.start - 1 : n.start] in ("-", "−") and not (
            n.start > 1 and text[n.start - 2].isalnum()
        )
        by = None
        if head == n.start and not (  # "120 mm by 80 mm" is a list
            i and _LIST_LINK.fullmatch(text, numbers[i - 1].end, n.start)
        ):
            by = _BY.search(text, max(floor, head - _LOOK_BACK), head)
        after = _AFTER.match(text, n.end)
        names = _names_before(text, by.start() if by else head - negative, floor)
        if by is None and names:
            j = i
            run = [n]  # "length, width and height to 120, 80 and 40 mm"
            while j + 1 < len(numbers) and _LIST_LINK.fullmatch(
                text, run[-1].end, numbers[j + 1].start
            ):
                j += 1
                run.append(numbers[j])
            floor = n.end
            if negative:
                n.value = -abs(n.value or 0)
            if len(names) == 1 or len(run) == 1:
                out += [
                    _change(one, n, default, text[names[0].start : n.end])
                    for one in names
                ]
                continue
            same = len(run) == len(names)
            for k, one in enumerate(names):
                out.append(
                    _change(
                        one,
                        run[k] if same else n,
                        default,
                        text[names[0].start : run[-1].end],
                        "" if same else "I could not tell which value belongs to it.",
                    )
                )
            for used in run:
                used.used = True
            floor = run[-1].end
            continue
        if after:
            word = (after.group("adj") or "").lower()
            noun = _ADJECTIVES.get(word) or after.group("noun").lower()
            relative = bool(_RELATIVE.search(word)) or by is not None
            found = _Name(after.start(), after.end(), noun, None, None)
            if n.unit is not None or default is not None or n.raw[0].isdigit():
                out.append(
                    _change(
                        found,
                        n,
                        default,
                        text[n.start : after.end()],
                        _relative_note(n) if relative else "",
                    )
                )
                floor = after.end()
                continue
        if by is not None and (n.unit or names):
            span = text[(names[0].start if names else by.start()) : n.end]
            out += [
                _change(one, n, default, span, _relative_note(n))
                for one in (names or [None])
            ]
            floor = n.end
            continue
        if n.unit is not None:
            out.append(_change(None, n, default, text[n.start : n.end]))
            floor = n.end
    return out


def _relative_note(n: _Number) -> str:
    raw = " ".join(f"{n.raw} {n.unit or ''}".split())
    return f"You gave a difference ({raw}), not a new value."


def is_no_name(text: str) -> bool:
    """True for an answer that is a unit or a bare number or length, so it cannot be a parameter name."""
    raw = text.strip().lower()
    return (
        raw in UNIT_ALIASES
        or not re.search(r"[a-z]", raw)
        or bool(_LENGTH.fullmatch(raw))
    )


def no_name_note(text: str) -> str:
    return f"{text.strip()[:40]!r} is a unit or a value, not the name of a parameter."


_DOCUMENT = re.compile(
    r"\bdocument\s+(?:(?:named|called)\s+)?[\"'“]?([A-Za-z0-9][\w-]*)", re.I
)


def written_document(text: str, known: list[str]) -> str | None:
    """The document of ``known`` that the text names for sure: "document box", or a name like ``box_2``."""
    names = {k.lower(): k for k in known}
    called = {names[w.lower()] for w in _DOCUMENT.findall(text) if w.lower() in names}
    if not called:
        words = {w.lower() for w in re.findall(r"[\w-]+", text)}
        called = {
            k for low, k in names.items() if low in words and re.search(r"[_\d-]", low)
        }
    return called.pop() if len(called) == 1 else None


def said_part(text: str) -> str | None:
    """``"box"`` or ``"plate"`` when the text speaks of one of them, else ``None``."""
    said = {w for w in re.findall(r"[a-z]+", text.lower()) if w in PART_WORDS}
    return said.pop() if len(said) == 1 else None
