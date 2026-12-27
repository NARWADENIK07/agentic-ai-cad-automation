"""Which dimensions of which document a change request is about (CH-8, D-072). Code, no model.

``ChangeTarget`` is one dimension on its way from the user's words to a parameter of the document. The
``prepare_change`` node builds the targets, asks for what is missing and applies the answers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from agent_core.requirements import MissingItem, Requirement
from agent_core.requirements.answers import parse_answer
from agent_core.requirements.change_text import (
    WrittenChange,
    is_no_name,
    no_name_note,
    read_changes,
)
from agent_core.requirements.fields import FIELDS
from common.config import Tolerances

ChangeTarget = WrittenChange
LEAVE_OUT = "leave it out"
# The words that code maps to a dimension of a part. For any other word the model's name may say more.
_SIZE_WORDS = ("length", "width", "height", "thickness")


def field_of(base: str, number: int, count: int) -> str:
    """The question field of target ``number`` (0-based): the plain field for one target, else ``new_value_2``."""
    return base if count == 1 else f"{base}_{number + 1}"


def read_targets(text: str, requirements: dict[str, Requirement]) -> list[ChangeTarget]:
    """The targets the user's text names. The model's name and value fill in only where the text gives no pair."""
    targets = read_changes(text)
    name, value = requirements.get("parameter_name"), requirements.get("new_value")
    said = None if name is None or is_no_name(str(name.value)) else str(name.value)
    mm = None if value is None else float(value.value)  # type: ignore[arg-type]
    if any(t.name for t in targets):
        only = targets[0]
        if (
            len(targets) == 1
            and said
            and only.value_mm is not None
            and mm is not None
            and _same(only.value_mm, mm)
            and only.name not in _SIZE_WORDS
        ):
            only.name, only.owner = said, None
        return targets
    spare = next(
        (
            t
            for t in targets
            if mm is not None and t.value_mm is not None and _same(t.value_mm, mm)
        ),
        None,
    )
    if said and spare:  # the text gives no pair, the model names this very length
        spare.name = said
    elif not targets or (said and mm is not None):
        targets.insert(
            0, ChangeTarget(name=said, value_mm=mm, span=value.span if value else "")
        )
    elif said and len(targets) == 1:
        targets[0].name = said
    return targets


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= Tolerances().linear_mm


def spoken(target: ChangeTarget) -> str:
    return " ".join(p for p in (target.owner, target.name) if p)


def lookup_name(target: ChangeTarget, documents: Iterable[str]) -> str | None:
    """The name to look up in a document. An owner that is a document name says nothing about the parameter."""
    if target.name is None or target.name in documents:
        return None
    if target.owner and target.owner not in documents:
        # "base_pad" is a feature; "hole" is a word that the feature's name must contain
        return f"{target.owner}{'.' if '_' in target.owner else ' '}{target.name}"
    return target.name


def merge_same(targets: list[ChangeTarget], keys: list[Any]) -> list[ChangeTarget]:
    """One target per key (``None`` never merges). Two values for one key are a contradiction, not a choice."""
    out: list[tuple[Any, ChangeTarget, list[float]]] = []
    for key, target in zip(keys, targets, strict=True):
        known = next((o for o in out if key is not None and o[0] == key), None)
        if known is None:
            values = [] if target.value_mm is None else [target.value_mm]
            out.append((key, target.model_copy(), values))
        elif target.value_mm is None:
            known[1].note = known[1].note or target.note
            known[1].value_mm = None
        elif not any(_same(v, target.value_mm) for v in known[2]):
            known[2].append(target.value_mm)
    for _, target, values in out:
        if len(values) > 1:
            shown = " and ".join(f"{v:g} mm" for v in values)
            target.value_mm = None
            target.note = (
                f"You gave different values for the {spoken(target)}: {shown}."
            )
    return [t for _, t, _ in out]


def value_questions(targets: list[ChangeTarget]) -> list[MissingItem]:
    """One question per target without a value."""
    out = []
    for i, t in enumerate(targets):
        if t.value_mm is not None:
            continue
        ask = (
            f"What should the new value of the {spoken(t)} be (a length with a unit)?"
            if t.name
            else FIELDS["new_value"].question
        )
        out.append(
            MissingItem(
                field=field_of("new_value", i, len(targets)),
                reason="conflict"
                if t.note.startswith("You gave different")
                else "missing",
                question=f"{t.note} {ask}".strip(),
            )
        )
    return out


def name_question(
    targets: list[ChangeTarget], number: int, why: str, choices: list[str]
) -> MissingItem:
    several = len(targets) > 1
    return MissingItem(
        field=field_of("parameter_name", number, len(targets)),
        reason="invalid_answer",
        question=why,
        choices=choices[: 19 if several else 20] + ([LEAVE_OUT] if several else []),
    )


def apply_target_answers(
    targets: list[ChangeTarget], answers: dict[str, str]
) -> list[ChangeTarget]:
    """The targets with the user's answers. An answer that cannot be read is asked again and says why."""
    out: list[ChangeTarget] = []
    for i, target in enumerate(targets):
        t = target.model_copy()
        name = answers.get(field_of("parameter_name", i, len(targets)), "").strip()
        value = answers.get(field_of("new_value", i, len(targets)), "").strip()
        if len(targets) > 1 and name.lower() == LEAVE_OUT:
            continue
        if name and is_no_name(name):
            t.name, t.owner, t.note = None, None, no_name_note(name)
        elif name:
            t.name, t.owner, t.note = name.split(" (", 1)[0], None, ""
        if value:
            parsed = parse_answer("new_value", value)
            if isinstance(parsed, str):
                t.value_mm, t.note = None, parsed
            else:
                t.value_mm, t.span = parsed, value[:120]
                if t.name:
                    t.note = ""
        out.append(t)
    return out


def sync_requirements(
    requirements: dict[str, Requirement], targets: list[ChangeTarget]
) -> dict[str, Requirement]:
    """One target is shown as ``parameter_name`` and ``new_value``, as before; several are shown by the plan."""
    reqs = dict(requirements)
    only = targets[0] if len(targets) == 1 else None
    for field, value, unit in (
        ("parameter_name", spoken(only) if only and only.name else None, None),
        ("new_value", only.value_mm if only else None, "mm"),
    ):
        if value is None:
            reqs.pop(field, None)
        elif field not in reqs or reqs[field].value != value:
            reqs[field] = Requirement(
                field=field,
                kind=FIELDS[field].kind.value,
                value=value,
                unit=unit,
                provenance="user",
                source="request",
                span=only.span if only else "",
            )
    return reqs
