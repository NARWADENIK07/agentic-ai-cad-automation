"""The names of a draft: which values and choices each feature type has, the words that mean them, and the questions."""

from __future__ import annotations

import re
from typing import Literal

Kind = Literal["length", "count", "angle"]
ROUND = ("disc", "section")
BASES = ("block", "disc", "section", "angle")
HOLES = ("hole", "hole_circle", "corner_holes")
EDGES = ("fillet", "chamfer")


def _lengths(names: str) -> dict[str, Kind]:
    return dict.fromkeys(names.split(), "length")


_BORE: dict[str, Kind] = {
    **_lengths("diameter radius depth counterbore_diameter counterbore_depth countersink_diameter"),
    "countersink_angle": "angle",
}  # fmt: skip
VALUES: dict[str, dict[str, Kind]] = {
    "block": _lengths("length width height"),
    "disc": _lengths("diameter radius height"),
    "section": _lengths("diameter radius length"),
    "angle": _lengths("leg_flat leg_upright thickness width"),
    "boss": {**_lengths("diameter radius height x y"), "angle": "angle"},
    "hole": {**_BORE, **_lengths("x y"), "angle": "angle"},
    "hole_circle": {**_BORE, **_lengths("circle_diameter circle_radius x y"), "count": "count", "start_angle": "angle"},
    "corner_holes": {**_BORE, **_lengths("edge_distance"), "count": "count"},
    "keyway": {**_lengths("width depth length end_distance"), "angle": "angle"},
    "shell": _lengths("thickness"),
    "fillet": _lengths("radius"),
    "chamfer": _lengths("size"),
}  # fmt: skip

SIDES = ("top", "bottom", "front", "back", "left", "right")
_BORE_CHOICES = {
    "thread": (),  # any "M8"; whether the studio has the size is asked, not a wrong format
    "use": ("tapped", "clearance"),
    "extent": ("through", "one_wall", "blind"),
    "on": (*SIDES, "inside_floor", "flat_leg", "upright_leg"),
}
CHOICES: dict[str, dict[str, tuple[str, ...]]] = {
    "angle": {"legs_measured": ("outside", "inside")},
    "boss": {
        "on": (*SIDES, "inside_floor"),
        "position": ("center", "from_center", "from_corner"),
        "corner": ("outside", "inside"),
    },
    "hole": {
        **_BORE_CHOICES,
        "position": ("center", "from_center", "from_corner", "from_end_and_side"),
        "corner": ("outside", "inside"),
        "side": ("outside", "inside"),
    },
    "hole_circle": {
        **_BORE_CHOICES,
        "position": ("center", "from_corner"),
        "corner": ("outside", "inside"),
        "spread": ("all_round", "part"),
    },
    "corner_holes": {**_BORE_CHOICES, "corner": ("outside", "inside")},
    "keyway": {
        "length_measured": ("overall", "centers"),
        "from_end": ("first", "last"),
        "distance_to": ("edge", "center"),
    },
    "shell": {"open_side": SIDES, "sizes": ("outside", "inside")},
    "fillet": {"edges": ("upright", "top_outline", "bottom_outline")},
    "chamfer": {"edges": ("upright", "top_outline", "bottom_outline")},
}


def options(type_: str, key: str, types: dict[str, str]) -> tuple[str, ...]:
    """The choices that make sense in a part with the features ``types`` (id: type)."""
    base, hollow = next(iter(types.values())), "shell" in types.values()
    found = CHOICES[type_][key]
    if not hollow:
        found = tuple(o for o in found if o not in ("inside_floor", "one_wall"))
    if key in ("on", "open_side"):
        if base == "angle":
            return ("flat_leg", "upright_leg")
        flat = {"flat_leg", "upright_leg"} | (set(SIDES[2:]) if base in ROUND else set())  # fmt: skip
        return tuple(o for o in found if o not in flat)
    if key == "position":
        if base == "angle":
            return ("from_end_and_side",)
        wrong = {"from_end_and_side", "from_corner" if base in ROUND else ""}
        return tuple(o for o in found if o not in wrong)
    if key == "edges" and base in ROUND:
        return ("top_outline", "bottom_outline")
    return found


# ---- the words that mean a choice ----------------------------------------------------------
# In this order; a choice named in ``unless`` takes the words away from the more general one.
_CENTER = r"cent(?:er|re)"
_WORDS: dict[str, dict[str, str]] = {
    "side_of_part": {
        "inside_floor": r"\bfloor\b|\binside (?:of the )?bottom\b",
        "flat_leg": r"\b(?:flat|horizontal|lying) leg\b",
        "upright_leg": r"\b(?:upright|vertical|standing) leg\b",
        "top": r"\b(?:top|upper face|upper side)\b",
        "bottom": r"\b(?:bottom|underside|lower face|lower side)\b",
        "front": r"\bfront\b",
        "back": r"\b(?:back|rear)\b",
        "left": r"\bleft\b",
        "right": r"\bright\b",
    },
    "position": {
        "from_end_and_side": r"\bfrom\b.*\b(?:end|edge)\b.*\b(?:side|edge)\b",
        "from_center": rf"\bfrom (?:the |its )?(?:\w+ )?{_CENTER}\b",
        "from_corner": r"\bcorner\b|\bleft\b.*\bfront\b|\bfront\b.*\bleft\b",
        "center": rf"\b(?:{_CENTER}|middle|cent(?:ered|red|ral|rally)|concentric|coaxial)\b",
    },
    "use": {"tapped": r"\b(?:tapped|threaded|threads?)\b", "clearance": r"\bclearance\b"},
    "extent": {
        "blind": r"\bblind\b|\bdeep\b",
        "one_wall": r"\b(?<!both )(?:wall|side)\b",
        "through": r"\b(?:through|thru|all the way)\b",
    },
    "spread": {
        "part": r"\b(?:half|quarter|semi-?circle|arc|part|one side)\b",
        "all_round": r"\b(?:all (?:the way )?a?round|full circle|whole circle|360)\b",
    },
    "length_measured": {
        "centers": rf"\b{_CENTER}s?\b",
        "overall": r"\b(?:overall|over all|in total|total|full length|end to end)\b",
    },
    "distance_to": {
        "center": rf"\b{_CENTER}\b",
        "edge": r"\b(?:edge|near(?:est|er)? end|start(?:s|ing)?|begin(?:s|ning)?)\b",
    },
    "inside_outside": {
        "outside": r"\b(?:outside|outer|external)\b",
        "inside": r"\b(?:inside|inner|internal)\b",
    },
    # With the word "corner": "inside floor" or "outside 100 mm" says nothing about the corner.
    "corner": {
        "outside": r"\b(?:outside|outer|external)\b(?: \w+){0,3} corner\b|\bcorner of the (?:outside|outer)\b",
        "inside": r"\b(?:inside|inner|internal)\b(?: \w+){0,3} corner\b|\bcorner of the (?:inside|inner)\b",
    },
    # For "10 mm from the edges" of a hollow part. "Inside floor" does not name the edges, "10 mm inside the edges" neither.
    "edge_corner": {
        "outside": r"\b(?:outside|outer|external)(?: (?!the\b)\w+)? edges?\b|\bedges? of the (?:outside|outer)\b",
        "inside": r"\b(?:inside|inner|internal)(?: (?!the\b)\w+)? edges?\b|\bedges? of the (?:inside|inner)\b",
    },
    "edges": {
        "upright": r"\b(?:upright|vertical)\b",
        "top_outline": r"\btop\b",
        "bottom_outline": r"\b(?:bottom|underside|foot)\b",
    },
}  # fmt: skip
_WORDS_OF = {
    "on": "side_of_part", "open_side": "side_of_part", "sizes": "inside_outside", "legs_measured": "inside_outside",
    "side": "inside_outside",
}  # fmt: skip
_TAKES = {
    "inside_floor": {"bottom", "top"},
    "from_end_and_side": {"from_corner"},
    "from_center": {"center"},
    "blind": {"through"},
    "one_wall": {"through"},
    "center": {"edge"},
}
_NOT = re.compile(r"\b(?:not|no|never|without|closed|cannot)\b|n't\b")
_OFF_CENTER = re.compile(rf"\boff[ -]{_CENTER}|\beccentric\b")


def words_key(type_: str, key: str) -> str:
    """Whose words count for a choice: "corner" of corner holes is named by the edges."""
    return "edge_corner" if (type_, key) == ("corner_holes", "corner") else key


def meant(key: str, words: str, allowed: tuple[str, ...]) -> str | None:
    """The one choice that ``words`` mean; None when they mean none or more than one."""
    if (key != "extent" and _NOT.search(words)) or _OFF_CENTER.search(words):
        return None
    table = _WORDS.get(_WORDS_OF.get(key, key), {})
    found = {o for o, pattern in table.items() if o in allowed and re.search(pattern, words)}  # fmt: skip
    for strong, weak in _TAKES.items():
        if strong in found:
            found -= weak
    if key == "extent" and _NOT.search(words):
        return None
    return found.pop() if len(found) == 1 else None


def said_at(key: str, words: str, choice: str) -> int:
    """Where in ``words`` the choice is said; 0 when no fixed word says it."""
    found = re.search(_WORDS.get(_WORDS_OF.get(key, key), {}).get(choice, ""), words)
    return found.start() if found else 0


# ---- what a question says --------------------------------------------------------------------
_NAMES = {
    "block": "block", "disc": "round part", "section": "step", "angle": "bracket", "boss": "boss", "hole": "hole",
    "hole_circle": "hole circle", "corner_holes": "corner holes", "keyway": "keyway", "shell": "hollow part",
    "fillet": "rounding", "chamfer": "chamfer",
}  # fmt: skip
_ORDER = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")


def name_of(type_: str, number: int, total: int) -> str:
    """ "the hole", or "the second hole" when there are more."""
    if total == 1:
        return f"the {_NAMES[type_]}"
    order = _ORDER[number - 1] if number <= len(_ORDER) else f"{number}."
    return f"the {order} {_NAMES[type_]}"


LABELS = {
    "leg_flat": "length of the flat leg", "leg_upright": "height of the upright leg", "count": "number of holes",
    "circle_diameter": "diameter of the bolt circle", "circle_radius": "radius of the bolt circle",
    "edge_distance": "distance from the edges", "end_distance": "distance from the end", "start_angle": "start angle",
    "counterbore_diameter": "diameter of the counterbore", "counterbore_depth": "depth of the counterbore",
    "countersink_diameter": "diameter of the countersink", "countersink_angle": "angle of the countersink",
    "x": "position in the first direction", "y": "position in the second direction",
}  # fmt: skip
_ANGLE = "0 degrees is the X axis, counted against the clock when seen from above."
_ASK = {
    "keyway.angle": f"At which angle around the shaft is {{name}}? {_ANGLE}",
    "hole_circle.start_angle": f"At which angle is the first hole of {{name}}? {_ANGLE}",
    "angle": f"In which direction from the center is {{name}}? {_ANGLE}",
    "x.from_center": "How far is {name} from the center?",
    "x.from_corner": "How far is {name} from the left end, or from the front end on a left or right face?",
    "y.from_corner": "How far is {name} from the front edge, or from the bottom on an upright face?",
    "x": "How far is {name} from the free end of the leg?",
    "y": "How far is {name} from the side of the bracket?",
    "thread": "Which thread does {name} have, for example M6?",
    "use": "Is {name} tapped (with a thread) or a clearance hole for a screw?",
    "extent": "How deep is {name}: right through, through one wall, or blind?",
    "position": "Where is {name}?",
    "corner_holes.corner": "Are {name} measured from the outside edges or the inside edges of the hollow part?",
    "corner": "Is {name} measured from the outside corner or the inside corner of the hollow part?",
    "on": "On which face is {name}?",
    "side": "From which side of the leg is {name} made, outside or inside?",
    "spread": "Do the holes of {name} go all the way round?",
    "length_measured": "Is the length of {name} the overall length or from center to center of its round ends?",
    "from_end": "From which end of the shaft is {name} measured, the first or the last step?",
    "distance_to": "Is the distance measured to the edge of {name} or to the center of its round end?",
    "open_side": "Which side of {name} is open?",
    "sizes": "Are the sizes of {name} outside or inside sizes?",
    "legs_measured": "Are the legs of {name} measured outside or inside?",
    "edges": "Which edges does {name} have: upright edges, the top outline or the bottom outline?",
}  # fmt: skip


def sentence(type_: str, key: str, name: str, kind: Kind | None, position: str | None) -> str:  # fmt: skip
    for found in (f"{type_}.{key}", f"{key}.{position}", key):
        if found in _ASK:
            return _ASK[found].format(name=name)
    text = f"What is the {LABELS.get(key, key.replace('_', ' '))} of {name}?"
    return f"{text} Please give a number with its unit." if kind == "length" else text
