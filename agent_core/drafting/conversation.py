"""The draft of a part during a conversation (F39 step 3): answers, questions and the words of the plan.

Only the draft and the answers are stored. ``replay`` reads them again through the same checks each time, so an answer has
no other way into the part than a number of the request has. No model is called here.
"""

from __future__ import annotations

from typing import Any

from agent_core.drafting.check import (
    LEAVE_OUT,
    DraftCheck,
    Question,
    _Asking,
    _read,
    apply_answers,
    check_draft,
)
from agent_core.drafting.format import PartDraft
from agent_core.drafting.source import Request
from agent_core.drafting.vocabulary import CHOICES, VALUES, name_of
from agent_core.requirements.models import MissingItem, MissingReason
from agent_core.requirements.numbers import parse_length_text
from agent_core.requirements.part_name import read_part_name, shown

MAX_ANSWER = 120
_REASONS: dict[str, MissingReason] = {"unit_missing": "unit_missing", "unit_wrong": "unit_invalid", "conflict": "conflict"}  # fmt: skip


def plan_ids(check: DraftCheck) -> dict[str, str]:
    """Line of the plan ("hole_2_diameter"): field of the draft ("bore.diameter"). The ids are those of ``to_part_ir``."""
    return {
        f"{type_}_{i}_{key}": f"{feature}.{key}"
        for i, (feature, type_) in enumerate(check.types.items(), 1)
        for key in (*VALUES[type_], *CHOICES.get(type_, {}))
    }


def _in_the_name(check: DraftCheck, request: str) -> dict[str, str]:
    """A number that only the name of the part holds ("call it 12") is no leftover of the request."""
    if check.facts is None or not check.facts.unused:
        return {}
    said = read_part_name(request)
    if said.trouble is not None or not said.names:
        return {}
    inside = [n.words for n in Request(said.names[0]).numbers]
    everywhere = [n.words for n in Request(request).numbers]
    return {
        field: LEAVE_OUT
        for field, words in check.facts.unused.items()
        if words in inside and everywhere.count(words) == inside.count(words)
    }


def replay(
    draft: PartDraft, request: str, rounds: list[dict[str, str]]
) -> tuple[DraftCheck, dict[str, str]]:
    """The checked draft with every answer so far, and the answers that could not be read (field: text)."""
    check = check_draft(draft, request)
    check = apply_answers(check, _in_the_name(check, request))
    unread: dict[str, str] = {}
    for answers in rounds:
        if check.facts is None:
            break
        names = plan_ids(check)
        good: dict[str, str] = {}
        for said, raw in answers.items():
            name = names.get(said, said)
            if not _known(check, name):
                continue
            if len(raw) <= MAX_ANSWER and _readable(check, name, raw):
                good[name] = raw
                unread.pop(name, None)
            else:
                unread[name] = raw
        check = apply_answers(check, good)
    return check, unread


def _known(check: DraftCheck, name: str) -> bool:
    assert check.facts is not None
    feature, _, key = name.partition(".")
    type_ = check.types.get(feature, "")
    return (
        name in check.facts.unused
        or key in VALUES.get(type_, {})
        or key in CHOICES.get(type_, {})
    )


def _readable(check: DraftCheck, name: str, raw: str) -> bool:
    assert check.facts is not None
    if name in check.facts.unused:
        return " ".join(raw.split()).lower() == LEAVE_OUT
    feature, _, key = name.partition(".")
    return _read(check.types[feature], key, check.types, raw) is not None


def _why(check: DraftCheck, name: str, raw: str) -> str:
    """Why an answer does not count, in one sentence."""
    assert check.facts is not None
    if name in check.facts.unused:
        return f"The only answer here is '{LEAVE_OUT}'. To say what it is for, cancel and write a new request."
    feature, _, key = name.partition(".")
    kind = VALUES[check.types[feature]].get(key)
    if kind == "length" and len(raw) <= MAX_ANSWER and (found := parse_length_text(raw)):  # fmt: skip
        if found[1] is None:
            return "The answer needs a unit (mm, cm, m, in or ft)."
        return "The value must be greater than zero."
    hint = {
        "angle": " It needs an angle in degrees, for example 45 degrees.",
        "count": " It needs a whole number of at least 1.",
    }.get(kind or "", "")
    return f"I could not read {shown(raw)}.{hint}"


def open_items(check: DraftCheck, unread: dict[str, str]) -> list[MissingItem]:
    """Every open question. An answer that could not be read is asked again, also when a value was there before."""
    questions = {q.field: q for q in check.questions}
    for name in unread.keys() - questions.keys():
        questions[name] = _question(check, name)
    return [
        MissingItem(
            field=q.field,
            reason="invalid_answer"
            if q.field in unread
            else _REASONS.get(q.reason, "missing"),  # fmt: skip
            question=f"{_why(check, q.field, unread[q.field])} {q.question}"
            if q.field in unread
            else q.question,  # fmt: skip
            choices=list(q.choices),
        )
        for q in questions.values()
    ]


def _question(check: DraftCheck, name: str) -> Question:
    assert check.facts is not None
    feature, _, key = name.partition(".")
    asking = _Asking(check.types, check.values, check.choices, check.facts)
    asking.ask(feature, key)
    return asking.questions[name]


# ---- the words of the plan ---------------------------------------------------------------------
_WHAT = {
    "on": "Face of {}", "position": "Place of {}", "extent": "Depth of {}", "thread": "Thread of {}", "use": "Kind of {}",
    "corner": "Corner from which {} is measured", "side": "Side of the leg for {}", "spread": "Holes of {}",
    "open_side": "Open side of {}", "sizes": "Sizes of {}", "legs_measured": "Legs of {}, measured",
    "length_measured": "Length of {}, measured", "from_end": "End from which {} is measured",
    "distance_to": "Distance of {}, measured to", "edges": "Edges of {}",
}  # fmt: skip
_SAID = {
    "center": "in the center", "from_center": "from the center", "from_corner": "from the left front corner",
    "from_end_and_side": "from the free end and the side", "through": "right through", "one_wall": "through one wall",
    "all_round": "all the way round", "centers": "from center to center", "overall": "over the full length",
    "first": "the first step", "last": "the last step", "clearance": "clearance hole", "tapped": "tapped hole",
    "upright": "upright edges",
}  # fmt: skip


def stated_words(check: DraftCheck) -> list[dict[str, Any]]:
    """What the person said in words and not in numbers, as lines of the plan."""
    out = []
    numbers = {f: i for i, f in enumerate(check.types, 1)}
    for field, choice in check.choices.items():
        feature, _, key = field.partition(".")
        type_ = check.types[feature]
        same = [f for f, t in check.types.items() if t == type_]
        name = name_of(type_, same.index(feature) + 1, len(same))
        plain = choice if key == "thread" else _SAID.get(choice, choice.replace("_", " "))  # fmt: skip
        if key == "distance_to":
            plain = {"center": "the center of its end", "edge": "its edge"}[choice]
        out.append({"id": f"{type_}_{numbers[feature]}_{key}", "name": _WHAT[key].format(name), "text": plain})  # fmt: skip
    return out
