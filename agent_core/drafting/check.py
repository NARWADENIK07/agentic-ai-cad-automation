"""Compare a draft with the request (section B5) and find what has to be asked (B6).

Nothing is repaired: a value or choice that fails a check is dropped and asked. Three layout facts may be assumed, and
two positions are conventions (B4, D-103). Every sentence for a person is written here or in ``vocabulary``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from agent_core.drafting.format import PartDraft
from agent_core.drafting.geometry import EDGES_UNCLEAR, Part
from agent_core.drafting.owner import places, speaks_of
from agent_core.drafting.source import Request, Written, clean, fits, fits_leg
from agent_core.drafting.vocabulary import (
    BASES,
    CHOICES,
    EDGES,
    HOLES,
    ROUND,
    VALUES,
    Kind,
    meant,
    name_of,
    options,
    said_at,
    sentence,
    words_key,
)
from agent_core.requirements.numbers import (
    NUMBER_WORDS,
    canonical_unit,
    contradictions,
    parse_length_text,
)
from cad_engine.schemas.threads import COARSE_THREADS
from common.errors import CADError
from common.units import LENGTH_TO_MM

BOLT_CONVENTION = "Convention: first hole on the X axis"
KEYWAY_CONVENTION = "Convention: keyway on the negative Y axis"
_FACTS = {
    "bore_in_center": "Assumed: {name} is in the center",
    "circle_all_round": "Assumed: the holes of {name} go all the way round",
    "hole_goes_through": "Assumed: {name} goes right through",
}
_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
_ELSEWHERE = re.compile(
    r"\boff[ -]?(?:cent(?:er|re)|set|axis)|\beccentric|\b(?:near|close to|next to|beside|corners?|edges?|(?:left|right) (?:side|edge|end|half))\b"
    r"|\bfrom (?:the|its|one)\b"
)
_BLIND = re.compile(
    r"\bblind\b|\b(?:not|n't) (?:\w+ )?(?:all the way )?(?:through|thru)\b|\b(?:part|half)[ -]?way\b|\bpartly\b"
)
_PART_CIRCLE = re.compile(
    r"\b(?:half|quarter|semi-?circle|semi-?circular|arc|one side|segment)\b|\bpart of\b"
)
_TURNED = re.compile(
    r"°|\bdeg(?:rees?)?\b|\baligned?\b|\bin line\b|\bopposite\b|\bstraddl|\b[xy][ -]axis\b|o'clock"
)
_AT_SIDE = re.compile(r"\b(?:top|bottom|front|back|left|right) (?:side )?of the shaft\b")  # fmt: skip
_KEY = re.compile(r"\bkey-?\s?(?:ways?|seats?|slots?)\b")
_BOTH = re.compile(r"\bboth (?:walls|sides)\b")
_THIN = re.compile(r"\b(?:thin|thinner|small|smaller|narrow|narrower)\b")
_THICK = re.compile(r"\b(?:thick|thicker|large|larger|big|bigger|wide|wider)\b")
_LOW = re.compile(r"\b(?:first|left|bottom|lower)\b")
_HIGH = re.compile(r"\b(?:last|right|top|upper)\b")
_HOLLOW = re.compile(r"\b(?:hollow\w*|walls?|open|shell|wall thickness)\b")
LEAVE_OUT = "leave it out"


@dataclass(frozen=True)
class Problem:
    """What is wrong with the draft itself. ``message`` has fixed words and names only, so it may go to the model."""

    check: str
    message: str


@dataclass(frozen=True)
class Question:
    field: str
    reason: str
    question: str
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class Assumption:
    """A layout fact that is shown as "Assumed" and has to be ticked."""

    id: str
    feature: str
    text: str


@dataclass(frozen=True)
class Value:
    """``value`` in mm, degrees or a count. ``quote``: the words of the request; None for an answer of the person."""

    value: float
    unit: str
    quote: str | None
    source: str = "user"


@dataclass(frozen=True)
class DraftCheck:
    """A part can be made when there is no problem, no refusal and no question."""

    types: dict[str, str] = field(default_factory=dict)
    values: dict[str, Value] = field(default_factory=dict)
    choices: dict[str, str] = field(default_factory=dict)
    questions: list[Question] = field(default_factory=list)
    assumed: list[Assumption] = field(default_factory=list)
    conventions: list[str] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    smallest_gap: float | None = (
        None  # mm between a hole and the next edge or hole; for information, no limit
    )
    # what ``apply_answers`` needs again
    facts: _Facts | None = None

    @property
    def layout(self) -> Part:
        """With the assumed facts and conventions filled in."""
        assert self.facts is not None
        return _layout(self)


@dataclass(frozen=True)
class _Facts:
    request: Request
    spoken: dict[str, str]  # feature: the sentences that may speak of it
    why: dict[str, str]  # field: why its value was dropped
    unused: dict[str, str]  # "unused.1": the words of a number that no value uses
    odd_angle: bool  # an angle is written that no value uses
    answered: frozenset[str] = frozenset()  # fields that the person filled in


# ---- check 1: format -----------------------------------------------------------------------------
def _format_problems(draft: PartDraft) -> list[Problem]:
    said: list[str] = []
    types: dict[str, str] = {}
    for f in draft.features:
        if not _ID.fullmatch(f.id):
            said.append("A feature id needs lower case letters, digits and underscores only.")  # fmt: skip
        elif f.id in types:
            said.append(f"The feature id {f.id!r} is used twice.")
        else:
            types[f.id] = f.type
    order = [f.type for f in draft.features]
    row = next((i for i, t in enumerate(order) if t != "section"), len(order))
    first = max(row, 1)
    if not order or order[0] not in BASES:
        said.append("The first feature has to be a block, a disc, an angle or a section.")  # fmt: skip
    if any(t in BASES for t in order[first:]):
        said.append("A part has one base: a block, a disc, an angle or one row of sections.")  # fmt: skip
    if order.count("shell") > 1:
        said.append("A part can be hollowed out once.")
    base = order[0] if order else ""
    for f in draft.features:
        wrong = (
            (f.type == "corner_holes" and base != "block")
            or (f.type == "shell" and base not in ("block", "disc"))
            or (f.type in ("boss", "hole_circle", *EDGES) and base == "angle")
        )
        if wrong:
            said.append(f"A {f.type} cannot be made on a base of the type {base}.")
    for v in draft.values:
        if v.feature not in types:
            said.append("A value names a feature that is not in the list.")
        elif v.key not in VALUES[types[v.feature]]:
            said.append(f"A {types[v.feature]} has these values only: {', '.join(VALUES[types[v.feature]])}.")  # fmt: skip
    for c in draft.choices:
        if c.feature not in types:
            said.append("A choice names a feature that is not in the list.")
            continue
        known = CHOICES.get(types[c.feature], {})
        if c.key not in known:
            said.append(f"A {types[c.feature]} has these choices only: {', '.join(known) or 'none'}.")  # fmt: skip
        elif known[c.key] and c.choice.strip().lower() not in known[c.key]:
            said.append(f"The choice {c.key} of a {types[c.feature]} is one of: {', '.join(known[c.key])}.")  # fmt: skip
    return [Problem("format", text) for text in dict.fromkeys(said)]


# ---- checks 2 to 9 --------------------------------------------------------------------------------
def check_draft(draft: PartDraft, request: str) -> DraftCheck:
    """All checks of section B5. ``request`` is the text of the person, unchanged."""
    text = Request(request)
    if draft.not_expressible:
        if all(text.spans(q) for q in draft.not_expressible):
            return DraftCheck(refused=list(draft.not_expressible))
        return DraftCheck(problems=[Problem("quote", "Each entry of not_expressible has to be exact words of the request.")])  # fmt: skip
    if problems := _format_problems(draft):
        return DraftCheck(problems=problems)
    types = {f.id: f.type for f in draft.features}
    why: dict[str, str] = {}
    values, used, dropped = _values(draft, text, types, why)
    choices = _choices(draft, text, types, values, why)
    for name, choice in list(choices.items()):
        if name.endswith(".thread") and choice not in COARSE_THREADS:
            why[name] = "no_such_thread"
            del choices[name]
    unused, odd_angle = _left_over(draft, text, types, used, dropped, choices)
    facts = _Facts(text, _spoken(draft, text), why, unused, odd_angle)
    return _finish(types, values, choices, facts)


def _kind(types: dict[str, str], name: str) -> Kind | None:
    feature, key = name.split(".")
    return VALUES[types[feature]].get(key)


def _values(
    draft: PartDraft, text: Request, types: dict[str, str], why: dict[str, str]
) -> tuple[dict[str, Value], set[int], list[tuple[int, int]]]:
    """Checks 2 to 6 and 8. Returns the values, the numbers of the request that they use, and the dropped quotes."""
    dropped: list[tuple[int, int]] = []
    claims: list[tuple[str, list[int], Value]] = []
    seen: dict[str, tuple[float, str | None]] = {}

    def drop(name: str, reason: str, quote: str | None) -> None:
        why.setdefault(name, reason)
        dropped.extend(text.spans(quote))

    for v in draft.values:
        name = f"{v.feature}.{v.key}"
        if v.number is None:
            continue
        given = (v.number, v.unit)
        if name in seen:
            if seen[name] != given:
                why[name] = "conflict"
                dropped.extend(text.spans(v.quote))
            continue
        seen[name] = given
        kind = _kind(types, name)
        spans = text.spans(v.quote)
        if not spans:
            drop(name, "not_in_request", v.quote)
            continue
        at = [
            i for i, n in enumerate(text.numbers)
            if any(a <= n.start and n.end <= b for a, b in spans) and n.value is not None and abs(n.value - v.number) < 1e-9
        ]  # fmt: skip
        if not at:
            drop(name, "not_in_request", v.quote)
            continue
        at = [i for i in at if fits(types[v.feature], v.key, text.numbers[i], text)]
        if next(iter(types.values())) == "angle":
            at = [i for i in at if fits_leg(v.key, text.numbers[i], text)]
        if not at:
            drop(name, "other_meaning", v.quote)
            continue
        found = _with_unit(v.number, v.unit, kind, text.numbers[at[0]], v.quote)
        if isinstance(found, str):
            drop(name, found, v.quote)
            continue
        claims.append((name, at, found))
    values, used = _used_once(claims, text, types, why, dropped)
    _conflicts(text, values, why, used)
    for name in [n for n in values if why.get(n) == "conflict"]:
        del values[name]
    return values, used, dropped


def _with_unit(number: float, unit: str | None, kind: Kind | None, at: Written, quote: str | None) -> Value | str:  # fmt: skip
    """Check 4: the unit is the one that is written with the number."""
    words = (quote or "").strip()
    if kind == "count":
        return Value(number, "count", words)
    if at.unit is None:
        return "unit_missing"
    stated = None if unit is None else unit.strip().lower().rstrip(".")
    if kind == "angle":
        ok = at.unit == "deg" and stated in (None, "deg", "degree", "degrees", "°")
        return Value(number, "deg", words) if ok else "unit_wrong"
    if at.unit == "deg" or (stated is not None and canonical_unit(stated) != at.unit):
        return "unit_wrong"
    return Value(number * LENGTH_TO_MM[at.unit], "mm", words)


def _used_once(
    claims: list[tuple[str, list[int], Value]], text: Request, types: dict[str, str], why: dict[str, str],
    dropped: list[tuple[int, int]],
) -> tuple[dict[str, Value], set[int]]:  # fmt: skip
    """Check 6: each written number goes to one value, unless a word such as "each" shares it."""
    owner: dict[int, int] = {}

    def place(claim: int, tried: set[int]) -> bool:
        for i in claims[claim][1]:
            if i in tried:
                continue
            tried.add(i)
            if i not in owner or place(owner[i], tried):
                owner[i] = claim
                return True
        return False

    values: dict[str, Value] = {}
    alone = [c for c in range(len(claims)) if not place(c, set())]
    for c, (name, at, value) in enumerate(claims):
        if c in alone and not any(_may_share(name, claims[owner[i]][0], text.numbers[i], types) for i in at):  # fmt: skip
            why.setdefault(name, "number_used_twice")
            dropped.extend(text.spans(value.quote))
        else:
            values[name] = value
    return values, set(owner)


def _may_share(name: str, other: str, number: Written, types: dict[str, str]) -> bool:
    if number.shared:
        return True
    same = types[name.split(".")[0]] == types[other.split(".")[0]] and name.split(".")[1] == other.split(".")[1]  # fmt: skip
    return same and number.plural


def _conflicts(text: Request, values: dict[str, Value], why: dict[str, str], used: set[int]) -> None:  # fmt: skip
    """Check 8: the request states one thing twice, differently."""
    for c in contradictions(text.text):
        inside = [i for i, n in enumerate(text.numbers) if c.start <= n.start < c.end]
        for name, value in values.items():
            hit = any(
                text.numbers[i].value is not None and any(a <= text.numbers[i].start < b for a, b in text.spans(value.quote))
                for i in inside
            )  # fmt: skip
            if hit and value.unit == "mm" and min(abs(value.value - c.first_mm), abs(value.value - c.second_mm)) < 1e-6:  # fmt: skip
                why[name] = "conflict"
                used.update(inside)
    for a, b in (("diameter", "radius"), ("circle_diameter", "circle_radius")):
        for name in [n for n in values if n.endswith(f".{a}")]:
            other = name.removesuffix(a) + b
            if other in values and abs(values[name].value - 2 * values[other].value) > 1e-6:  # fmt: skip
                why[name] = why[other] = "conflict"


def _choices(
    draft: PartDraft, text: Request, types: dict[str, str], values: dict[str, Value], why: dict[str, str]
) -> dict[str, str]:  # fmt: skip
    """Check 9: a choice needs words that mean it, and only it, and that speak of its own feature."""
    found: dict[str, str] = {}
    where = places(draft, text, set(values))
    for c in draft.choices:
        name, choice = f"{c.feature}.{c.key}", c.choice.strip().lower()
        spans = text.spans(c.quote)
        if c.key == "thread":
            size = choice.upper()
            good = any(text.text[a:b] == choice and any(s <= a and b <= e for s, e in spans) for a, b in text.threads)  # fmt: skip
            result = size if good else None
        elif c.key == "from_end":
            result = _end_meant(clean(c.quote or ""), types, values) if spans else None
        else:
            allowed = options(types[c.feature], c.key, types)
            result = (
                meant(words_key(types[c.feature], c.key), clean(c.quote or ""), allowed)
                if spans
                else None
            )
            before = text.text[max(0, spans[0][0] - 12) : spans[0][0]] if spans else ""
            if re.search(r"(?:\bnot|\bno|n't)(?: \w+)?\s*$", before):
                result = None
        if c.key == "sizes" and not _HOLLOW.search(text.text):
            result = (
                None  # an "outside diameter" alone says nothing about a hollow part
            )
        if c.key != "thread" and result != choice:
            result = None
        words = clean(c.quote or "")
        said = words.find(choice) if c.key == "thread" else said_at(words_key(types[c.feature], c.key), words, choice)  # fmt: skip
        if result and not any(speaks_of(c.feature, c.key, a + said, text, types, where) for a, _ in spans):  # fmt: skip
            result = None
        if result is None or found.get(name, result) != result:
            why[name] = "not_stated" if result is None else "conflict"
            found.pop(name, None)
        elif name not in why:
            found[name] = result
    return found


def _end_meant(words: str, types: dict[str, str], values: dict[str, Value]) -> str | None:  # fmt: skip
    """Which end of the shaft "the thin end" is. Only the sizes can say it."""
    steps = [f for f, t in types.items() if t in ROUND]

    def size(feature: str) -> float:
        d, r = values.get(f"{feature}.diameter"), values.get(f"{feature}.radius")
        return d.value if d else 2 * r.value if r else 0.0

    first, last = size(steps[0]) if steps else 0.0, size(steps[-1]) if steps else 0.0
    if first and last and first != last:
        if _THIN.search(words):
            return "first" if first < last else "last"
        if _THICK.search(words):
            return "first" if first > last else "last"
    if _LOW.search(words):
        return "first"
    return "last" if _HIGH.search(words) else None


# ---- check 7 -----------------------------------------------------------------------------------
def _left_over(
    draft: PartDraft, text: Request, types: dict[str, str], used: set[int], dropped: list[tuple[int, int]],
    choices: dict[str, str],
) -> tuple[dict[str, str], bool]:  # fmt: skip
    """The numbers and threads of the request that nothing uses."""
    kinds = list(types.values())
    counts = {kinds.count(t) for t in set(kinds)}
    keys: dict[tuple[str, str, float | None], int] = {}
    for v in (
        draft.values
    ):  # "two 9 mm holes" beside another hole: two features have this value
        if v.feature in types:
            k = (types[v.feature], v.key, v.number)
            keys[k] = keys.get(k, 0) + 1
    counts |= set(keys.values())
    turned = [s for c in draft.choices if c.key == "spread" and f"{c.feature}.spread" in choices for s in text.spans(c.quote)]  # fmt: skip

    def covered(start: int, spans: list[tuple[int, int]]) -> bool:
        return any(a <= start < b for a, b in spans)

    left: list[str] = []
    odd = False
    for i, n in enumerate(text.numbers):
        if i in used or covered(n.start, dropped) or n.raw == "one":
            continue
        if n.unit is None and n.value in counts:
            continue
        if n.value == 360 and covered(n.start, turned):
            continue
        if n.unit == "deg":
            odd = True
            if any(t in ("hole_circle", "keyway") for t in kinds):
                continue  # asked as the start angle
        left.append(n.words)
    known = {c.lower() for name, c in choices.items() if name.endswith(".thread")}
    for a, b in text.threads:
        if text.text[a:b] not in known and not covered(a, dropped):
            if not any(c.key == "thread" and covered(a, text.spans(c.quote)) for c in draft.choices):  # fmt: skip
                left.append(text.text[a:b].upper())
    return {f"unused.{k}": words for k, words in enumerate(left, 1)}, odd


def _spoken(draft: PartDraft, text: Request) -> dict[str, str]:
    """Per feature the sentences that quote it, and those that quote nothing: they may speak of any."""
    quoted: dict[tuple[int, int], set[str]] = {s: set() for s in text.sentences}
    for item in [*draft.values, *draft.choices]:
        for a, _ in text.spans(item.quote):
            quoted[text.sentence_at(a)].add(item.feature)
    return {
        f.id: " ".join(text.text[a:b] for (a, b), of in quoted.items() if f.id in of or not of)
        for f in draft.features
    }  # fmt: skip


# ---- what is still open ---------------------------------------------------------------------------
class _Asking:
    """Collects the questions, assumptions and conventions for one state of the values."""

    def __init__(self, types: dict[str, str], values: dict[str, Value], choices: dict[str, str], facts: _Facts) -> None:  # fmt: skip
        self.types, self.values, self.choices, self.facts = types, values, choices, facts  # fmt: skip
        self.questions: dict[str, Question] = {}
        self.assumed: list[Assumption] = []
        self.conventions: list[str] = []
        self.base = next(iter(types))

    def name(self, feature: str) -> str:
        same = [f for f, t in self.types.items() if t == self.types[feature]]
        return name_of(self.types[feature], same.index(feature) + 1, len(same))

    def has(self, feature: str, *keys: str) -> bool:
        return any(f"{feature}.{k}" in self.values or f"{feature}.{k}" in self.choices for k in keys)  # fmt: skip

    def ask(self, feature: str, key: str, reason: str = "missing") -> None:
        field_, type_ = f"{feature}.{key}", self.types[feature]
        reason = self.facts.why.get(field_, reason)
        text = sentence(type_, key, self.name(feature), VALUES[type_].get(key), self.choices.get(f"{feature}.position"))  # fmt: skip
        known = CHOICES.get(type_, {})
        allowed = tuple(COARSE_THREADS) if key == "thread" else options(type_, key, self.types) if key in known else ()  # fmt: skip
        self.questions.setdefault(field_, Question(field_, reason, f"{_WHY.get(reason, '')}{text}", allowed))  # fmt: skip

    def need(self, feature: str, *keys: str) -> None:
        """One of ``keys`` has to be known; the first one is asked, or the one that was dropped."""
        if not self.has(feature, *keys):
            lost = [k for k in keys if f"{feature}.{k}" in self.facts.why]
            self.ask(feature, (lost or list(keys))[0])

    def assume(self, id_: str, feature: str) -> None:
        self.assumed.append(Assumption(id_, feature, _FACTS[id_].format(name=self.name(feature))))  # fmt: skip

    def says(self, feature: str, pattern: re.Pattern[str]) -> bool:
        return pattern.search(self.facts.spoken[feature]) is not None

    # ---- one feature
    def feature(self, f: str) -> None:
        kind = self.types[f]
        if kind == "block":
            for key in ("length", "width", "height"):
                self.need(f, key)
        elif kind in ROUND:
            self.need(f, "diameter", "radius")
            self.need(f, "height" if kind == "disc" else "length")
        elif kind == "angle":
            for key in ("leg_flat", "leg_upright", "thickness", "width", "legs_measured"):  # fmt: skip
                self.need(f, key)
        elif kind == "boss":
            self.need(f, "diameter", "radius")
            self.need(f, "height")
            self.need(f, "on")
            self.position(f)
        elif kind in HOLES:
            self.hole(f)
        elif kind == "keyway":
            for key in ("width", "depth", "length", "end_distance", "length_measured", "distance_to"):  # fmt: skip
                self.need(f, key)
            if len(self.types) > 2 or f"{f}.from_end" in self.facts.why:
                self.need(f, "from_end")  # a plain shaft with one keyway is the same from both ends  # fmt: skip
        elif kind == "shell":
            for key in ("thickness", "open_side", "sizes"):
                self.need(f, key)
        else:
            self.need(f, "radius" if kind == "fillet" else "size")
            self.need(f, "edges")

    def hole(self, f: str) -> None:
        kind = self.types[f]
        if self.has(f, "thread") and not self.has(f, "use"):
            self.need(f, "use")
        elif self.choices.get(f"{f}.use") == "tapped":
            self.need(f, "thread")
        else:
            self.need(f, "diameter", "radius")
        for entry in (("counterbore_diameter", "counterbore_depth"), ("countersink_diameter", "countersink_angle")):  # fmt: skip
            if self.has(f, *entry) or any(f"{f}.{k}" in self.facts.why for k in entry):
                for key in entry:
                    self.need(f, key)
        if kind != "hole":
            self.need(f, "count")
        if kind == "hole_circle":
            self.need(f, "circle_diameter", "circle_radius")
            self.spread(f)
        if kind == "corner_holes":
            self.need(f, "edge_distance")
            if "shell" in self.types.values() and self.choices.get(f"{f}.on") in EDGES_UNCLEAR:  # fmt: skip
                self.need(f, "corner")
        else:
            self.position(f)
        self.extent(f)
        base = self.types[self.base]
        special = self.has(f, "depth", "counterbore_diameter", "countersink_diameter") or self.choices.get(f"{f}.extent") == "blind"  # fmt: skip
        if base not in ROUND or special or f"{f}.on" in self.facts.why:
            self.need(f, "on")
        if base == "angle" and special:
            self.need(f, "side")

    def extent(self, f: str) -> None:
        told = self.choices.get(f"{f}.extent")
        if self.has(f, "depth"):
            if told in ("through", "one_wall"):
                self.ask(f, "extent", "conflict")
            return
        if told == "blind" or f"{f}.depth" in self.facts.why:
            self.need(f, "depth")
        elif told is None and self.says(f, _BLIND):
            self.need(f, "depth")
        elif told is None and f"{f}.extent" in self.facts.why:
            self.need(f, "extent")
        elif told in (None, "through") and self.two_walls(f):
            self.ask(f, "extent", "two_walls")
        elif told is None:
            self.assume("hole_goes_through", f)

    def two_walls(self, f: str) -> bool:
        """A hole through a hollow part may go through one wall or through both."""
        shell = next((s for s, t in self.types.items() if t == "shell"), None)
        side = self.choices.get(f"{f}.on")
        if shell is None or side in (None, "inside_floor") or f"{f}.extent" in self.facts.answered:  # fmt: skip
            return False
        across = {"top": "bottom", "front": "back", "left": "right"}
        across |= {b: a for a, b in across.items()}
        told = self.choices.get(f"{shell}.open_side")
        return told is not None and told != across[side] and not self.says(f, _BOTH)

    def spread(self, f: str) -> None:
        if not self.has(f, "spread"):
            if f"{f}.spread" in self.facts.why or self.says(f, _PART_CIRCLE):
                self.need(f, "spread")
            else:
                self.assume("circle_all_round", f)

    def position(self, f: str) -> None:
        kind, base = self.types[f], self.types[self.base]
        how = self.choices.get(f"{f}.position")
        if kind == "hole_circle" and base in ROUND:
            return
        if base == "angle":  # a hole in a leg has one kind of place only
            self.need(f, "x")
            self.need(f, "y")
            return
        if how is None:
            places = self.has(f, "x", "y", "angle") or any(f"{f}.{k}" in self.facts.why for k in ("x", "y", "angle", "position"))  # fmt: skip
            alone = kind == "hole" and [t for t in self.types.values()].count("hole") == 1  # fmt: skip
            if alone and not places and not self.says(f, _ELSEWHERE):  # fmt: skip
                self.assume("bore_in_center", f)
            else:
                self.need(f, "position")
        elif how == "from_center":
            self.need(f, "x")
            self.need(f, "angle", "y")
        elif how != "center":
            self.need(f, "x")
            self.need(f, "y")
            if "shell" in self.types.values():
                self.need(f, "corner")

    # ---- the whole part
    def angles(self) -> None:
        """The start angle of a hole circle and the place of a keyway: a convention when turning changes nothing."""
        layout = Part(self.types, {k: v.value for k, v in self.values.items()}, self.choices)  # fmt: skip
        off = [f for f in self.types if layout.off_axis(f)]
        for f in off:
            kind = self.types[f]
            free = layout.round and off == [f] and not self.facts.odd_angle
            if kind == "hole_circle" and not self.has(f, "start_angle"):
                if free and f"{f}.start_angle" not in self.facts.why and not self.says(f, _TURNED):  # fmt: skip
                    self.conventions.append(BOLT_CONVENTION)
                else:
                    self.ask(f, "start_angle", "position_matters")
            if kind == "keyway" and not self.has(f, "angle"):
                told = _KEY.search(self.facts.spoken[f]) and (self.says(f, _TURNED) or self.says(f, _AT_SIDE))  # fmt: skip
                if free and f"{f}.angle" not in self.facts.why and not told:
                    self.conventions.append(KEYWAY_CONVENTION)
                else:
                    self.ask(f, "angle", "position_matters" if layout.round else "not_round")  # fmt: skip


_WHY = {
    "conflict": "The request gives two different values. ",
    "unit_missing": "The unit is missing. ",
    "no_such_thread": "The studio does not have this thread. ",
    "position_matters": "Other features of the part depend on it, or the request names a position. ",
    "not_round": "A keyway can only be cut into a round shaft. ",
    "two_walls": "The part is hollow. ",
}


def _finish(types: dict[str, str], values: dict[str, Value], choices: dict[str, str], facts: _Facts) -> DraftCheck:  # fmt: skip
    """Checks 10 and 11, and every question. The same after an answer."""
    part = Part(types, {k: v.value for k, v in values.items()}, choices)
    values, choices, why = dict(values), dict(choices), dict(facts.why)
    for f, t in types.items():
        # The place of a keyway that the request names is always asked (D-103): "at 90 degrees" has nothing to start from.
        if t == "keyway" and (told := values.get(f"{f}.angle")) and told.quote is not None:  # fmt: skip
            del values[f"{f}.angle"]
            why[f"{f}.angle"] = "position_matters"
    first = _ask(types, values, choices, replace(facts, why=why))
    part = _layout(first)
    part.check()
    for name, reason in part.issues.items():
        values.pop(name, None)
        choices.pop(name, None)
        why[name] = "geometry"
        first = replace(first, questions=[q for q in first.questions if q.field != name])  # fmt: skip
    result = _ask(types, values, choices, replace(facts, why=why)) if part.issues else first  # fmt: skip
    asked = {q.field for q in result.questions}
    texts = {n: f"This does not fit: {why_}. " for n, why_ in part.issues.items()}
    questions = [replace(q, question=texts.get(q.field, "") + q.question) for q in result.questions]  # fmt: skip
    for name in part.issues.keys() - asked:  # an optional value, such as a depth
        f, key = name.split(".")
        asking = _Asking(types, values, choices, replace(facts, why=why))
        asking.ask(f, key)
        questions += [replace(q, question=texts[name] + q.question) for q in asking.questions.values()]  # fmt: skip
    refused = [f"{name_of(types[n.split('.')[0]], 1, 1)}: part of a circle" for n, c in choices.items() if n.endswith(".spread") and c == "part"]  # fmt: skip
    result = replace(
        result, questions=questions, refused=refused, facts=replace(facts, why=why),
        smallest_gap=min(part.gaps) if part.gaps and not part.issues else None,
    )  # fmt: skip
    return result if questions or refused else _buildable(result)


def _ask(types: dict[str, str], values: dict[str, Value], choices: dict[str, str], facts: _Facts) -> DraftCheck:  # fmt: skip
    asking = _Asking(types, values, choices, facts)
    for f in types:
        asking.feature(f)
    asking.angles()
    for name, words in facts.unused.items():
        text = f"The request says {words!r}, and nothing uses it. What is it for?"
        asking.questions[name] = Question(name, "number_not_used", text, (LEAVE_OUT,))
    return DraftCheck(
        types=types, values=values, choices=choices, questions=list(asking.questions.values()),
        assumed=asking.assumed, conventions=asking.conventions, facts=facts,
    )  # fmt: skip


def _layout(check: DraftCheck) -> Part:
    """The part with the assumed facts and the conventions filled in."""
    choices = dict(check.choices)
    for a in check.assumed:
        key, value = {"bore_in_center": ("position", "center"), "circle_all_round": ("spread", "all_round"),
                      "hole_goes_through": ("extent", "through")}[a.id]  # fmt: skip
        choices[f"{a.feature}.{key}"] = value
    asked = {q.field for q in check.questions}
    for f, t in check.types.items():
        if t == "hole_circle" and f"{f}.start_angle" not in asked:
            choices[f"{f}.start_angle"] = "convention"
        if t == "keyway" and f"{f}.from_end" not in asked:
            choices.setdefault(f"{f}.from_end", "first")
    return Part(check.types, {k: v.value for k, v in check.values.items()}, choices)


def _buildable(result: DraftCheck) -> DraftCheck:
    """Check 11: the part translates into the registered operations."""
    from agent_core.drafting.to_part_ir import to_part_ir
    from cad_ir.translators.to_operations import translate_to_operations

    try:
        translate_to_operations(to_part_ir(result, {}, name="part"))
    except CADError as exc:
        return replace(result, problems=[Problem("buildable", f"The operations refuse this part ({exc.code}).")])  # fmt: skip
    return result


# ---- answers ----------------------------------------------------------------------------------------
_COUNT = re.compile(r"\d{1,4}")
_ANGLE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(?:°|deg|degrees?)", re.I)


def _read(type_: str, key: str, types: dict[str, str], raw: str) -> Value | str | None:
    """One answer of the person, or None when it cannot be read. No unit, no value."""
    kind = VALUES[type_].get(key)
    words = clean(raw)
    if kind == "length":
        parsed = parse_length_text(raw)
        if parsed is None or parsed[1] is None:
            return None
        value = parsed[0] * LENGTH_TO_MM[parsed[1]]
        return Value(value, "mm", None) if value > 0 or key in ("x", "y") else None
    if kind == "angle":
        found = _ANGLE.fullmatch(words)
        return Value(float(found.group(1).replace(",", ".")), "deg", None) if found else None  # fmt: skip
    if kind == "count":
        number = NUMBER_WORDS.get(words) or (int(words) if _COUNT.fullmatch(words) else 0)  # fmt: skip
        return Value(float(number), "count", None) if number else None
    if key == "thread":
        return words.upper() if words.upper() in COARSE_THREADS else None
    allowed = options(type_, key, types)
    plain = words.replace(" ", "_").replace("-", "_")
    return plain if plain in allowed else meant(words_key(type_, key), words, allowed)


def apply_answers(check: DraftCheck, answers: dict[str, str]) -> DraftCheck:
    """Fill in what the person answered and look again. An answer that cannot be read stays a question."""
    if check.facts is None or not answers:
        return check
    values, choices, why = dict(check.values), dict(check.choices), dict(check.facts.why)  # fmt: skip
    unused = dict(check.facts.unused)
    answered = set(check.facts.answered)
    for name, raw in answers.items():
        if name in unused:
            if clean(raw) == LEAVE_OUT:
                del unused[name]
            continue
        feature, _, key = name.partition(".")
        type_ = check.types.get(feature, "")
        if key not in VALUES.get(type_, {}) and key not in CHOICES.get(type_, {}):
            continue
        found = _read(type_, key, check.types, raw)
        if found is None:
            continue
        why.pop(name, None)
        answered.add(name)
        if isinstance(found, Value):
            values[name] = found
            pair = {"diameter": "radius", "radius": "diameter", "circle_diameter": "circle_radius",
                    "circle_radius": "circle_diameter"}.get(key)  # fmt: skip
            values.pop(f"{feature}.{pair}", None)
        else:
            choices[name] = found
            if key == "extent" and found != "blind":
                values.pop(f"{feature}.depth", None)
    return _finish(check.types, values, choices, replace(check.facts, why=why, unused=unused, answered=frozenset(answered)))  # fmt: skip
