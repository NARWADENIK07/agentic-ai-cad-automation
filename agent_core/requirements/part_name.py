"""The name that a request gives to a new part (D-081). Code reads it from the text; a model never does.

A name is used only when the text says it for sure. Everything else is a question: a word that is no name ("named
after the customer"), a name without a clear end ("named security test block"), a name that may belong to something
else ("a customer called Acme"), two names, and a naming word that is not understood ("name the part cover_a").
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from common.errors import CADError
from storage.revisions.paths import check_name

Trouble = Literal["no_name", "open_end", "other_owner", "several", "not_read"]
WINDOW = 400  # characters read before and after a phrase, so a long text stays quick
SHOWN = 40  # characters of the request that a question or a note repeats

_PHRASE = re.compile(
    r"\b(?:(?P<it>(?:name|call)\s+it)|(?P<of>named|called|with\s+the\s+name))\s+",
    re.IGNORECASE,
)
# Any word that can mean that the part gets a name. Alone it is no name, but a reason to ask (point 8).
_NAMING_WORD = re.compile(
    r"\b(?:(?:re)?nam(?:e|es|ed|ing)|title[ds]?|entitled|label(?:s|l?ed|l?ing)?|call(?:s|ed)?)\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"\"([^\"\n]+)\"|“([^”\n]+)”|'([^'\n]+)'(?!\w)|`([^`\n]+)`")
_WORD = re.compile(r"\S+")
_END = ",;:.!?)]"

# Words that can follow a phrase but are no name.
_NO_NAME = frozenset(
    "a about above accordingly after all also an and another any anything appropriately as at be because before below "
    "but by each either else every following for from her here his how however if in into is it its itself later like "
    "me my new no none nothing of on one or our per properly same similar simply so some somehow someone something "
    "suitably than that the their them then there these they this those to under unknown until up upon what whatever "
    "when where whichever who with without you your".split()
)
# What may stand right before "named": the part itself, its size, or a verb about it.
_ABOUT_THE_PART = frozenset(
    "part parts component piece object model document file solid body shape item box block cube cuboid prism plate "
    "bar rod cylinder disc disk pin it one "
    "long wide high tall thick deep diameter length width height thickness mm cm m in inch inches ft and".split()
)
# "the customer is called Acme": the word before these says who is called so.
_AUXILIARY = frozenset("is be was should must shall will can to".split())
_NEGATION = frozenset("not never don't dont isn't without".split())
# A word after the name that surely does not belong to it.
_GOES_ON = frozenset("having measuring please that which with".split())
_NUMBER = re.compile(r"[(Øø⌀]?\d")


@dataclass(frozen=True)
class SaidName:
    """``names``: the sure names, in the order of the text. ``trouble``: why the text is not clear, else ``None``.
    ``words``: the words of the request that a question can repeat."""

    names: tuple[str, ...] = ()
    trouble: Trouble | None = None
    words: str = ""


def name_problem(name: str) -> str | None:
    """Why ``name`` cannot be the name of a part, or ``None``. The rule is the one of the revision store."""
    try:
        check_name(name, "part name")
    except CADError:
        return (
            f"The name {shown(name)} cannot be used: a name has letters, digits, '_' or '-', starts with a letter or "
            "a digit, has at most 80 characters and is not a reserved device name."
        )
    return None


def shown(text: str) -> str:
    text = " ".join(text.split())
    return f"'{text if len(text) <= SHOWN else text[:SHOWN] + '…'}'"


def _owner_is_the_part(before: str) -> bool:
    """False when the word before "named" can be something else than the part: "a customer called Acme"."""
    before = before.rstrip()
    if not before or before[-1] in ",;:.!?(":
        return True
    word = ""
    for raw in reversed(before.split()):
        word = raw.lower().strip("()\"'")
        if word not in _AUXILIARY:
            break
    return word in _ABOUT_THE_PART or bool(
        re.fullmatch(r"[\d.,]+(?:mm|cm|m|in|ft)?", word)
    )


def _open_end(name: str, after: str) -> bool:
    """True when the next words can be more of the name. ``name`` had no punctuation behind it."""
    following = after.split()
    if not following or re.search(r"[_\d]", name):
        return False  # the end of the text, or a word written like an identifier
    word = following[0].lower().strip(_END)
    if word in _GOES_ON or following[0][0] in "-–(":
        return False
    if word in ("of", "and", "at") and len(following) > 1:
        return not _NUMBER.match(following[1])
    # "named cover 40 mm long" is a size, "named cover 2, 40 mm long" can be "cover 2".
    return not re.match(
        r"[Øø⌀]?\d+(?:[.,]\d+)?\s*(?:mm|cm|m|in|inch(?:es)?|ft|x|×|\*|by)\b|\d+(?:[.,]\d+)?\s*[×*]",
        after.lstrip(),
        re.IGNORECASE,
    )


def read_part_name(request: str) -> SaidName:
    """What ``request`` says about the name of a new part. Nothing said gives an empty ``SaidName``."""
    names: list[str] = []
    trouble: tuple[Trouble, str] | None = None
    for m in _PHRASE.finditer(request):
        rest = request[m.end() : m.end() + WINDOW]
        quoted = _QUOTED.match(rest)
        words = " ".join(request[m.start() : m.start() + WINDOW].split()[:7])
        before = request[max(0, m.start() - WINDOW) : m.start()]
        nearest = {w.lower().strip(_END) for w in before.split()[-2:]}
        found: Trouble | None = None
        if quoted:
            name = next(g for g in quoted.groups() if g is not None).strip()
        else:
            word = _WORD.match(rest)
            if word is None:
                continue
            name = word.group().rstrip(_END)
            if not name or name.lower().strip("\"'") in _NO_NAME:
                found = "no_name"
            elif name == word.group() and _open_end(name, rest[word.end() :]):
                found = "open_end"
        if found is None and (
            nearest & _NEGATION or (m.group("of") and not _owner_is_the_part(before))
        ):
            found = "other_owner"
        if found is not None:
            trouble = trouble or (found, words)
        elif name not in names:
            names.append(name)
            if len(names) > 5:
                break
    if trouble is not None:
        return SaidName(tuple(names), *trouble)
    if len(names) > 1:
        return SaidName(tuple(names), "several", ", ".join(shown(n) for n in names))
    if not names and (word := _NAMING_WORD.search(request)):
        start = max(request.rfind(c, 0, word.start()) for c in ",.;\n") + 1
        start = max(start, word.start() - SHOWN)
        return SaidName((), "not_read", request[start : start + WINDOW].strip())
    return SaidName(tuple(names))
