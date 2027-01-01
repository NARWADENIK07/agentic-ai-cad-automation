"""Which feature the words of a choice speak of (check 9 of section B5).

"Eight holes go through it" says that the holes go through. It says nothing about the bore of the sentence before. A
feature is known by its own numbers and its thread. Words that stand with another feature are not taken; then the choice
is dropped and asked.
"""

from __future__ import annotations

import re

from agent_core.drafting.format import PartDraft
from agent_core.drafting.source import Request
from agent_core.drafting.vocabulary import CHOICES

# Said of one feature right where they stand. The other choices, such as the face, may hold for a whole sentence.
_HOLE_WORDS = ("extent", "use", "thread")
_NEAR = (*_HOLE_WORDS, "edges")
_CLAUSE = re.compile(r"[,;:](?!\d)|\b(?:and|with|plus)\b")
_EDGE_CLAUSE = re.compile(
    r"[,;:](?!\d)|\band\b"
)  # "the outline of the top with a radius of 2 mm" is one
_BOTH = re.compile(r"\bboth\b|\ball\b(?! (?:the way|a?round|\w+ (?:holes|bosses)|holes|bosses)\b)")  # fmt: skip
_MANY = re.compile(r"\b(?:holes|they|these|them)\b")
_ONE = re.compile(r"\b(?:hole|bore)\b")

Places = dict[str, list[int]]


def places(draft: PartDraft, text: Request, kept: set[str]) -> Places:
    """Where the numbers and the thread of each feature stand. ``kept``: the values that passed their checks."""
    out: Places = {f.id: [] for f in draft.features}
    for v in draft.values:
        if f"{v.feature}.{v.key}" in kept:
            spans = text.spans(v.quote)
            out[v.feature] += [n.start for n in text.numbers if n.value == v.number and any(a <= n.start < b for a, b in spans)]  # fmt: skip
    sized = {name.split(".")[0] for name in kept if name.endswith((".diameter", ".radius"))}  # fmt: skip
    threads: dict[int, set[str]] = {}
    for c in draft.choices:
        if c.key == "thread":
            for a, b in text.threads:
                if any(s <= a and b <= e for s, e in text.spans(c.quote)):
                    threads.setdefault(a, set()).add(c.feature)
    for at, claimed in threads.items():
        for feature in claimed - sized:  # a hole with its own diameter is known by that
            out[feature].append(at)
    return out


def speaks_of(feature: str, key: str, at: int, text: Request, types: dict[str, str], where: Places) -> bool:  # fmt: skip
    """Whether the words at position ``at`` of the request can be about ``feature``."""
    start, end = text.sentence_at(at)
    own = any(start <= p < end for p in where[feature])
    rivals = {f: where[f] for f, t in types.items() if key in CHOICES.get(t, {})}
    numbered = any(start <= p < end for ps in rivals.values() for p in ps)
    sentence = text.text[start:end]
    if not numbered:
        return key not in _HOLE_WORDS or _noun_fits(feature, sentence, types)
    if key not in _NEAR or not own:
        return own
    if _BOTH.search(sentence):
        return True
    cuts = [
        start,
        *(
            start + m.start()
            for m in (_EDGE_CLAUSE if key == "edges" else _CLAUSE).finditer(sentence)
        ),
        end,
    ]
    clauses = list(zip(cuts, cuts[1:], strict=False))
    here = next(i for i, (a, b) in enumerate(clauses) if a <= at < b)
    for a, b in [*reversed(clauses[: here + 1]), *clauses[here + 1 :]]:
        found = {f for f, ps in rivals.items() if any(a <= p < b for p in ps)}
        if found:
            return feature in found
    return False


def _noun_fits(feature: str, sentence: str, types: dict[str, str]) -> bool:
    """A sentence without a number: "the holes go through" is not about a single bore."""
    many, one = _MANY.search(sentence), _ONE.search(sentence)
    if types[feature] == "hole":
        return not many or one is not None or list(types.values()).count("hole") > 1
    return not one or many is not None
