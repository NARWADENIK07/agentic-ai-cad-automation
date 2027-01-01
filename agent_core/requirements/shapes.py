"""Does the user's own text ask for a shape the studio can build? (CH-7, ADR D-071)

The model picks the intent, and a small model calls an L-shaped bracket a box and a sphere a cylinder. Code therefore
checks the request, in two ways:

1. no word may ask for something the intent cannot build: another shape ("sphere", "L-shaped"), a change of the shape
   ("hollow", "tapered") or an extra feature ("slot", "chamfer", a hole in a box);
2. the text must name the shape that the intent builds, so an unknown word ("gusset") is refused too.

English words only, like the other text checks (D-069). A wrong refusal costs the user a new sentence; a wrong part
costs more. Nothing here chooses another intent or fills in a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

BUILDABLE = "a rectangular plate with holes, a box or a plain cylinder"

_FLAT = r"box|block|cube|cuboid|brick|slab|plate|panel|rectangular (?:prism|solid|bar)|square bar"
_ROUND = r"cylinder|cylindrical|rod|round bar|round stock|shaft|dis[ck]|dowel|pin"
_NAMED = {
    "create_box": _FLAT,
    "create_mounting_plate": _FLAT,
    "create_cylinder": _ROUND,
}

# Other things. They count only as the thing to make, not in "a plate for a gear motor" or "bolt holes".
_THINGS = (
    r"sphere|ball|dome|hemisphere|cone|pyramid|wedge|prism|torus|donut|doughnut|ellipsoid|egg|helix|coil|spring"
    r"|tube|tubing|pipe|ring|washer|bush|bushing|sleeve|bearing|bracket|gusset|clamp|clip|hinge|hook|handle|knob"
    r"|gear|gearbox|sprocket|pulley|wheel|cam|crank|crankshaft|camshaft|impeller|propeller|turbine|nut|bolt|screw|stud"
    r"|flange|housing|enclosure|casing|container|tray|lid|cup|bottle|tank|vase|bowl|funnel|frame|channel|beam|angle iron"
    r"|heat ?sink|manifold|valve|piston|nozzle|adapter|coupling|yoke|fork|lever|arm|stand|holder|mount|table|chair"
)
# Shapes and features that no intent has. "round" and "circular" are fine before "hole".
# "steps" also when it means something else, as "stepped" (L-29). Not "step": "export a STEP file".
_CHANGED = (
    r"hollow|tapered|conical|spherical|domed|curved|bent|folded|twisted|triangular|hexagonal|octagonal|pentagonal"
    r"|trapezoidal|oval|elliptical|rounded|stepped|steps|lofted|swept|sheet metal|semi-?circular"
    r"|slots?|slotted|pockets?|grooves?|grooved|notch(?:es|ed)?|cut-?outs?|recess(?:es|ed)?|cavity|cavities|keyways?"
    r"|chamfers?|chamfered|bevels?|beveled|bevelled|fillets?|filleted|threads?|threaded|tapped|knurled"
    r"|counter-?s[iu]nks?|counter-?bores?|counter-?bored|blind holes?|ribs?|ribbed|bosses|lips?|engraved|embossed"
    r"|(?:inner|inside|internal) (?:diameter|radius)|wall thickness|thin-?walled|walls|shelled|open top"
)
_LETTER = (
    r"(?:in the )?shape of an? (?!(?:" + _FLAT + "|" + _ROUND + r")\b)\w+"
    r"|(?!(?:a|an|the|and|rectangular|square|cylindrical|"
    + _FLAT
    + "|"
    + _ROUND
    + r")[\s-])\w+[\s-]shaped"
    r"|[b-z][\s-](?:shape|bracket|profile|section|beam|channel)"
)
_HOLES = {"create_box": r"holes?|drilled|bored?", "create_cylinder": r"holes?|drilled|bored?"}  # fmt: skip
_OTHER = {
    "create_box": _ROUND + r"|round|circular",
    "create_mounting_plate": _ROUND + r"|round|circular",
    "create_cylinder": _FLAT + r"|square|rectangular",
}

# "without holes", "no slot or chamfer", "not hollow": the word is ruled out by the user.
_NEGATED = re.compile(r"\b(?:no|not|without|non)[\s-]+(?:(?:a|an|any)\s+)?(?:\w+\s+(?:or|nor)\s+)?$")  # fmt: skip
# "pin holes", "round 8 mm holes": the word describes the holes.
_OF_HOLES = re.compile(r"^[\s-]+(?:\d+(?:\.\d+)?\s*(?:mm|cm|m|in|inch|inches)?\s+|(?:through|clearance|mounting)[\s-]+)*holes?\b")  # fmt: skip
# "for an M8 bolt", "to hold a pipe": what the part is for, up to the next comma or full stop.
_PURPOSE = re.compile(r"\b(?:for|to (?:hold|fit|mount|support|carry|cover|attach|fix|fasten))\b[^,;:\n]*?(?=[,;:\n]|\.(?!\d)|\bwith\b|$)")  # fmt: skip


@dataclass(frozen=True)
class ShapeProblem:
    """Why the request is refused. ``words``: the user's words, empty when no shape that can be built is named."""

    words: str
    can: str = BUILDABLE

    @property
    def reason(self) -> str:
        """The fixed word for ``details.reason`` (C2). Clients choose their help text by it (D-082)."""
        return "unsupported_shape" if self.words else "no_shape_named"

    @property
    def message(self) -> str:
        if self.words:
            return (
                f'The studio cannot build this shape yet: the request says "{self.words}". '
                f"It can build {self.can}. Nothing was built."
            )
        return (
            f"The request does not name a shape that the studio can build. It can build {self.can}. "
            "Name the one you want, with its dimensions. Nothing was built."
        )


def _first(pattern: str, text: str, *, may_describe_holes: bool = False) -> str | None:
    for match in re.finditer(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
        if _NEGATED.search(text[max(match.start() - 60, 0) : match.start()].lower()):
            continue
        if may_describe_holes and _OF_HOLES.match(
            text[match.end() : match.end() + 60].lower()
        ):
            continue
        return match.group()
    return None


def _not_buildable(intent: str, text: str) -> str | None:
    bare = _PURPOSE.sub(" ", text)
    return (
        _first(_LETTER, text)
        or _first(_CHANGED, text)
        or (_first(_HOLES[intent], text) if intent in _HOLES else None)
        or _first(rf"(?:{_THINGS})s?", bare, may_describe_holes=True)
        or _first(_OTHER[intent], bare, may_describe_holes=True)
    )


def shape_problem(
    intent: str, request: str, attachments: list[str] | None = None, *, drawing: bool = False
) -> ShapeProblem | None:  # fmt: skip
    """``None`` when ``request`` asks for what ``intent`` builds, else why it does not.

    Args:
        intent: The accepted intent. Only the three ``create_*`` intents are checked.
        request: The user's own text.
        attachments: Texts of uploaded files (untrusted). They are read only when the request itself names no shape,
            and can only add a refusal or name the shape.
        drawing: The part comes from a drawing that a person confirms value by value (F25). The request need not
            name the shape then.
    """
    named = _NAMED.get(intent)
    if named is None:
        return None
    words = _not_buildable(intent, request)
    if words:
        return ShapeProblem(words)
    if drawing or _first(named, request):
        return None
    for text in attachments or []:
        words = _not_buildable(intent, text)
        if words:
            return ShapeProblem(words)
    if any(_first(named, text) for text in attachments or []):
        return None
    return ShapeProblem("")


# ---- a request to build something, whatever the model says (F35, D-085) --------------------
_BUILD = re.compile(
    r"^\W*(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|let'?s\s+"
    r"|i\s+(?:want|need)\s+(?:you\s+)?to\s+|i\s+would\s+like\s+(?:you\s+)?to\s+)?"
    r"(?:create|make|build|design|draw|model|sketch|construct|generate)\s+(?:me\s+|us\s+)?"
    r"(?:an?|the|one|another|some|this|that|\d+)\s+(?!(?:\w+\s+)?(?:list|summary|overview)\b)",
    re.I,
)


def refused_build(request: str) -> ShapeProblem | None:
    """The problem when ``request`` opens as an order to build something that no intent builds, else None.

    For requests that the model calls unsupported or a question about documents. ``words`` is empty when no known word
    of a shape is in the text ("Design a car"). An order that names a shape the studio can build gives None.
    """
    if not _BUILD.match(request):
        return None
    bare = _PURPOSE.sub(" ", request)
    words = (
        _first(_LETTER, request)
        or _first(_CHANGED, request)
        or _first(rf"(?:{_THINGS})s?", bare, may_describe_holes=True)
    )
    if words:
        return ShapeProblem(words)
    return None if _first(rf"{_FLAT}|{_ROUND}", request) else ShapeProblem("")


_A_CHANGE = re.compile(
    r"(?:\w+\s+){0,2}(?:change|modification|adjustment|update|edit|correction|copy)\b",
    re.I,
)


# Where the thing itself ends: "a hole | in the bracket". "in the shape of" still describes it.
_ITS_PLACE = re.compile(r"\b(?:in(?! the shape)|on|to|into|from|inside|at)\b", re.I)


def refused_new_part(request: str) -> ShapeProblem | None:
    """``refused_build`` for a request that the model calls a change or an inspection (F35, D-086).

    Only an order to build a new thing ("an L-shaped bracket") that is itself a shape or feature no intent builds.
    "Make the slot wider", "make a change to the slot" and "make a hole in the bracket bigger" stay changes.
    """
    opening = _BUILD.match(request)
    if (
        opening is None
        or not re.search(r"\b(?:an?|another|some)\s+$", opening.group(), re.I)
        or _A_CHANGE.match(request, opening.end())
    ):
        return None
    place = _ITS_PLACE.search(request, opening.end())
    problem = refused_build(request[: place.start()] if place else request)
    return problem if problem is not None and problem.words else None


# ---- a new part, whatever the model says (F36-BOX-NAME) ----------------------------------
_NEW_PART = re.compile(
    r"\s*(?:please\s+)?(?:(?:(?:create|make|build|design|draw|need|want)\s+(?:me\s+)?)?an?\s+)?"
    r"(?:(?:new|solid|rectangular|round|mounting)\s+)*(?P<noun>box|block|plate|cylinder)\b"
    r"[\s,:]*(?:with\s+|of\s+)?(?=\d)",
    re.I,
)
_MAY_BE_A_CHANGE = re.compile(
    r"\b(?:chang\w*|modif\w*|set|updat\w*|edit\w*|adjust\w*|resiz\w*|increas\w*|reduc\w*|decreas\w*|rais\w*"
    r"|lower|extend\w*|shorten\w*|existing|current|document|file|instead|now|was|were|previous\w*|old)\b",
    re.I,
)
_NUMBERS_OF = {
    "box": ("create_box", 3),
    "block": ("create_box", 3),
    "plate": ("create_mounting_plate", 3),
    "cylinder": ("create_cylinder", 2),
}


def may_be_a_change(text: str) -> bool:
    """Does ``text`` have a word that can mean a change of an existing part?"""
    return _MAY_BE_A_CHANGE.search(text) is not None


def new_part_intent(request: str) -> str | None:
    """The create intent when ``request`` opens with a shape and all its dimensions, else None.

    "Box 80 mm long, 50 mm wide and 20 mm high" describes a new part. Any word that can mean a change of an
    existing part leaves the decision to the model.
    """
    opening = _NEW_PART.match(request)
    if opening is None or _MAY_BE_A_CHANGE.search(request):
        return None
    intent, needed = _NUMBERS_OF[opening.group("noun").lower()]
    first_sentence = re.split(r"[.;!?](?:\s|$)", request, maxsplit=1)[0]
    return (
        intent
        if len(re.findall(r"\d+(?:[.,]\d+)?", first_sentence)) >= needed
        else None
    )
