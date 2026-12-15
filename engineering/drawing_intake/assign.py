"""Role assignment for the mounting-plate intent (F25).

Which number is the plate length, the hole diameter and so on is a judgement. This module never decides it
silently: every item that is given a role becomes ``critical`` (a person must confirm it before it is used,
however clean it reads) and says where the role came from (``role_guess`` or ``role_proposed``).

Roles come from (a) optional proposals, for example from a vision model, which are verified (the item must
exist and the field must belong to the intent), and (b) one conservative guess: the largest length is the
plate length and a single diameter value is the hole diameter. Nothing else is guessed; the other fields stay
unassigned and the agent asks for them. Reading dimension lines to pair values is out of scope.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from engineering.drawing_intake.models import DrawingInterpretation

#: Fields of ``create_mounting_plate`` that a drawing can feed, and the item kinds each accepts.
PLATE_FIELDS: dict[str, tuple[str, ...]] = {
    "plate_length": ("length",),
    "plate_width": ("length",),
    "plate_thickness": ("length",),
    "hole_diameter": ("diameter", "length"),
}
#: Every field a drawing can feed is critical: it must be confirmed by a person (rule 5, ADR D-036).
CRITICAL_FIELDS = frozenset(PLATE_FIELDS)


class RoleProposal(BaseModel):
    """A proposed role for one item (from a vision model or another proposer). Unverified until ``assign``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item_id: str
    field: str


def assign_roles(
    interp: DrawingInterpretation, proposals: Iterable[RoleProposal] = ()
) -> DrawingInterpretation:
    """A copy of ``interp`` with roles set. Drops invalid proposals and says so in ``notes``."""
    out = interp.model_copy(deep=True)
    by_id = {i.id: i for i in out.items}
    taken: dict[str, list[str]] = {}
    for prop in proposals:
        item = by_id.get(prop.item_id)
        if item is None or prop.field not in PLATE_FIELDS:
            out.notes.append(
                f"Dropped a role proposal ({prop.item_id} -> {prop.field}): no such item or field."
            )
            continue
        if item.kind not in PLATE_FIELDS[prop.field]:
            out.notes.append(
                f"Dropped a role proposal ({prop.item_id} -> {prop.field}): wrong kind {item.kind}."
            )
            continue
        if item.field is None:
            item.field = prop.field
            item.reasons.append("role_proposed")
            taken.setdefault(prop.field, []).append(item.id)

    if not any(i.field for i in out.items):
        _guess(out)
    for item in out.items:
        if item.field in CRITICAL_FIELDS:
            item.critical = True
    _flag_duplicate_roles(out)
    return out


def _guess(out: DrawingInterpretation) -> None:
    lengths = [
        i
        for i in out.items
        if i.kind == "length" and i.value_mm is not None and i.status != "conflict"
    ]
    if lengths:
        top = max(i.value_mm or 0.0 for i in lengths)
        biggest = [i for i in lengths if i.value_mm == top]
        biggest[0].field = "plate_length"
        biggest[0].reasons.append("role_guess")
    diameters = [
        i for i in out.items if i.kind == "diameter" and i.value_mm is not None
    ]
    if diameters and len({i.value_mm for i in diameters}) == 1:
        diameters[0].field = "hole_diameter"
        diameters[0].reasons.append("role_guess")
    elif diameters:
        out.notes.append(
            "Several different hole diameters were found; none was assigned."
        )


def _flag_duplicate_roles(out: DrawingInterpretation) -> None:
    seen: dict[str, list] = {}
    for item in out.items:
        if item.field:
            seen.setdefault(item.field, []).append(item)
    for field, items in seen.items():
        if len({i.value_mm for i in items}) > 1:
            for i in items:
                i.status = "conflict" if i.status == "ok" else i.status
                if "duplicate_role" not in i.reasons:
                    i.reasons.append("duplicate_role")
            out.notes.append(f"Different values were proposed for {field}; pick one.")
