"""Confirmation of interpreted items (F25). A person's decision is the only way an item becomes usable.

``accept`` keeps the item as read; ``correct`` replaces the value (and optionally the role or kind); ``reject``
removes it from consideration. A conflict item or one with no value cannot be accepted, only corrected or
rejected. Confirmations never change the source file and never touch other items.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from common.errors import CADError, ErrorCode
from engineering.drawing_intake.assign import (
    CRITICAL_FIELDS,
    PLATE_FIELDS,
    assign_roles,
)
from engineering.drawing_intake.models import (
    DrawingInterpretation,
    InterpretedItem,
    ItemKind,
    TextBox,
)
from engineering.drawing_intake.parse import classify_text


class Confirmation(BaseModel):
    """One decision about one item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item_id: str
    action: Literal["accept", "correct", "reject"]
    value_mm: float | None = Field(
        default=None, gt=0, description="Required for correct. Millimetres."
    )
    field: str | None = Field(
        default=None, description="Optional: assign or change the role."
    )
    kind: Literal["length", "diameter", "radius"] | None = None


def _bad(message: str, **details: object) -> CADError:
    return CADError(ErrorCode.INVALID_PARAMETERS, message, details=dict(details))


def set_sheet_unit(interp: DrawingInterpretation, unit: str) -> DrawingInterpretation:
    """A person states the sheet's unit (``mm`` or ``in``) because the drawing did not say.

    Items that were waiting for a unit are read again with it; roles are guessed again if none was set. It does not
    overwrite a unit the drawing stated itself, and it confirms nothing: every critical item still needs a decision.
    """
    if unit not in ("mm", "in"):
        raise _bad("The unit must be mm or in.", unit=unit)
    if interp.unit is not None and interp.unit != unit:
        raise _bad(
            "The drawing states its own unit; correct single items instead.",
            stated=interp.unit,
        )
    out = interp.model_copy(deep=True)
    out.unit = unit
    out.notes = [n for n in out.notes if not n.startswith("No unit note")] + [
        f"The sheet unit ({unit}) was stated by a person."
    ]
    for pos, item in enumerate(out.items):
        if "unit_unknown" not in item.reasons:
            continue
        box = TextBox(
            text=item.raw_text,
            page=item.page,
            x=item.x,
            y=item.y,
            w=item.w,
            h=item.h,
            confidence=item.confidence,
            source=item.source,
        )
        fresh = classify_text(box, unit_note=unit, item_id=item.id)
        if fresh is not None:
            fresh.field, fresh.critical = item.field, item.critical
            out.items[pos] = fresh
    return assign_roles(out)


def apply_confirmations(
    interp: DrawingInterpretation, confirmations: Iterable[Confirmation]
) -> DrawingInterpretation:
    """A copy of ``interp`` with the decisions applied. Raises ``INVALID_PARAMETERS`` for a decision that cannot hold."""
    out = interp.model_copy(deep=True)
    by_id = {i.id: i for i in out.items}
    for c in confirmations:
        item = by_id.get(c.item_id)
        if item is None:
            raise _bad("No such item in this drawing.", item_id=c.item_id)
        if c.field is not None and c.field not in PLATE_FIELDS:
            raise _bad(
                "That field cannot be filled from a drawing.",
                item_id=c.item_id,
                field=c.field,
            )
        if c.action == "reject":
            item.status = "rejected"
            item.confirmed = False
            item.field = None
            item.critical = False
            continue
        if c.action == "accept":
            if item.value_mm is None or item.status == "conflict":
                raise _bad(
                    "This item has no usable value; correct it or reject it.",
                    item_id=c.item_id,
                )
            if item.status == "rejected":
                raise _bad("This item was rejected.", item_id=c.item_id)
        else:  # correct
            if c.value_mm is None:
                raise _bad(
                    "A correction needs a value in millimetres.", item_id=c.item_id
                )
            item.value_mm = c.value_mm
            item.status = "ok"
            item.candidates = []
            item.reasons = [
                r for r in item.reasons if r in ("role_guess", "role_proposed")
            ] + ["user_corrected"]
        if c.kind is not None:
            kind: ItemKind = c.kind
            item.kind = kind
        if c.field is not None:
            item.field = c.field
        if item.field in CRITICAL_FIELDS:
            item.critical = True
        item.status = "ok" if item.status == "uncertain" else item.status
        item.confirmed = True
    _refuse_two_values_for_one_role(out)
    return out


def _refuse_two_values_for_one_role(interp: DrawingInterpretation) -> None:
    """One role has one value (F34). Without this the first confirmed item would win and the other be dropped silently."""
    first: dict[str, InterpretedItem] = {}
    for item in interp.items:
        if not item.confirmed or item.field is None or item.value_mm is None:
            continue
        other = first.setdefault(item.field, item)
        same_value = math.isclose(other.value_mm or 0.0, item.value_mm, abs_tol=1e-6)
        counts = {c for c in (other.count, item.count) if c is not None}
        if same_value and len(counts) < 2:
            continue
        raise _bad(
            f"Two different values are confirmed for {item.field.replace('_', ' ')}: "
            f'"{other.raw_text}" and "{item.raw_text}". Keep one and reject or reassign the other.',
            reason="duplicate_role",
            field=item.field,
            item_ids=[other.id, item.id],
        )


def pending_confirmations(interp: DrawingInterpretation) -> list[dict[str, object]]:
    """What a person still has to look at: id, raw text, proposed role and value, reasons."""
    by_id = {i.id: i for i in interp.items}
    return [
        {
            "item_id": i,
            "raw_text": by_id[i].raw_text,
            "field": by_id[i].field,
            "value_mm": by_id[i].value_mm,
            "kind": by_id[i].kind,
            "status": by_id[i].status,
            "reasons": list(by_id[i].reasons),
            "candidates": list(by_id[i].candidates),
            "critical": by_id[i].critical,
        }
        for i in interp.pending_ids
    ]
