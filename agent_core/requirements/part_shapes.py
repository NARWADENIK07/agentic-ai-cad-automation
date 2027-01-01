"""Is a request a new part that only the draft of a whole part can express? (F39, D-103, section B7)

Code decides this from the person's words, never the model. It is asked only when the release switch ``whole_parts`` is on
and the request would be refused otherwise, so the three existing shapes keep their path. English words only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent_core.knowledge_answers import is_plain_question
from agent_core.requirements.shapes import (
    _A_CHANGE,
    _FLAT,
    _ITS_PLACE,
    _PURPOSE,
    _ROUND,
    _THINGS,
    _first,
    may_be_a_change,
    shape_problem,
)

CREATE_PART = "create_part"
# What the refusal says while new shapes are released.
RELEASED = "plates, boxes, cylinders, flanges, spacers, stepped shafts, L-shaped brackets and hollow boxes or cups"  # fmt: skip

_NAMES = (
    r"flange|spacer|washer|ring|bush|bushing|sleeve|collar|tube|bracket|enclosure|housing|case|casing|container|tray"
    r"|cup|lid|cover|hub"
)
_PARTS = rf"(?:{_NAMES}|{_FLAT}|{_ROUND})"
_KNOWN = set(_NAMES.split("|"))
_OF_A_CIRCLE = r"(?![ -](?:hole |screw )?(?:circle|pattern|pcd))"  # "bolt circle"
# "On the floor stand four bosses" is a verb; "with a stand on top" is a thing.
_VERB_STAND = r"(?!(?<!\ba )stands? (?:up|upright|on|in|at|\d+|one|two|three|four|five|six|eight|ten|an?|the)\b)"
# Shapes that the draft format has no word for (B7, B15). "key slot" is a keyway.
_CANNOT = (
    "|".join(
        rf"{_VERB_STAND if t == 'stand' else ''}{t}s?{_OF_A_CIRCLE if t in ('bolt', 'screw', 'stud') else ''}"
        for t in _THINGS.split("|")
        if t not in _KNOWN
    )
    + r"|teeth|sheet[ -]?metal|knurl(?:s|ed|ing)?|engrav(?:ed|ing)|emboss(?:ed|ing)|letter(?:s|ing)|assembl(?:y|ies)"
    r"|(?:free|sculpted)[ -]?form|tapered|conical|spherical|domed|curved|bent|folded|twisted|lofted|swept|wavy"
    r"|triangular|hexagonal|octagonal|pentagonal|trapezoidal|oval|elliptical"
    r"|(?<!key )(?<!key-)slots?|slotted|pockets?|grooves?|grooved|notch(?:es|ed)?|cut-?outs?|recess(?:es|ed)?|ribs?|ribbed"
    r"|lips?|modell?ed threads?"
    r"|(?:[a-km-z][ -]|(?:star|heart|tee|cross|egg|wedge|dome|cone|horseshoe)[ -])(?:shaped?|bracket|profile|section|beam|channel)"
)  # fmt: skip
_STEPS = re.compile(r"\b(?:steps?|stepped)\b", re.I)

_POLITE = (
    r"\W*(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|let'?s\s+)?"
    r"(?:(?:i|we)(?:\s+would|'d)?\s+(?=want|need|like))?"
)
_ORDER = re.compile(
    _POLITE
    + r"(?:create|make|build|design|draw|model|construct|generate|want|need|like)\s+(?:to\s+(?:have|create|make|build)\s+)?"
    r"(?:me\s+|us\s+)?(?P<article>an?\s+|one\s+|another\s+|some\s+)?",
    re.I,
)
_ARTICLE = re.compile(r"\W*(?:an?|one|another)\s+", re.I)
# A bare opening such as "Turned shaft with" may hold these words before the noun, and no others.
_BEFORE = re.compile(
    r"(?:(?:new|round|square|rectangular|turned|stepped|plain|solid|hollow|open|small|large|thin|flat|l[ -]shaped|l|angle"
    r"|mounting|steel|aluminium|aluminum|brass|plastic)[\s-]+)*",
    re.I,
)
_NOUN = re.compile(rf"(?P<noun>{_PARTS})\b(?!s\b)", re.I)
_NUMBER = re.compile(r"\d")


@dataclass(frozen=True)
class NewPart:
    """``cannot``: the person's words for something that no draft can say, else empty."""

    cannot: str = ""


def _names_a_part(request: str) -> bool:
    """The request opens with one new thing, and the thing is a part that a draft can have."""
    order = _ORDER.match(request)
    article = None if order else _ARTICLE.match(request)
    start = (order or article).end() if (order or article) else 0  # type: ignore[union-attr]
    rest = request[start:].lstrip()
    if order and order.group("article"):
        if _A_CHANGE.match(rest):
            return False
        thing = re.split(r"[.;:!?](?:\s|$)", rest, maxsplit=1)[0]
        place = _ITS_PLACE.search(thing)
        thing = thing[: place.start()] if place else thing
        return _first(_PARTS, _PURPOSE.sub(" ", thing)) is not None
    noun = _NOUN.match(rest, _BEFORE.match(rest).end())  # type: ignore[union-attr]
    if noun is None:
        return False
    return article is not None or (
        len(_NUMBER.findall(re.sub(r"\d+(?:[.,]\d+)?", "1", rest))) >= 2
        and not may_be_a_change(request)
    )


def read_new_part(request: str, *, existing: bool = False) -> NewPart | None:
    """The new part that ``request`` asks for, or None when today's answer stays.

    None for a change, a question, several parts, a thing without a shape we know, and a plain plate, box or cylinder.
    ``existing``: also take what one of the three existing shapes could be, because the chosen one refused it.
    """
    if is_plain_question(request):
        return None
    bare = _PURPOSE.sub(" ", request)
    words = _first(_CANNOT, bare, may_describe_holes=True)
    if words:
        return NewPart(words) if _opens(request) else None
    if not _names_a_part(request) or (not existing and is_existing(request)):
        return None
    return NewPart()


def _opens(request: str) -> bool:
    """An order for a new thing, or a description that is no change. Used only to word a refusal."""
    order = _ORDER.match(request)
    if order:
        return order.group("article") is not None
    return _ARTICLE.match(request) is not None or not may_be_a_change(request)


def is_existing(request: str) -> bool:
    """Is it one of the three shapes that exist beside the draft?"""
    if has_steps(request):
        return False
    return any(
        shape_problem(intent, request) is None
        for intent in ("create_box", "create_cylinder", "create_mounting_plate")
    )


def has_steps(request: str) -> bool:
    """A part with steps is not a plain cylinder, although the words "shaft" and "rod" are."""
    return _STEPS.search(_PURPOSE.sub(" ", request)) is not None
