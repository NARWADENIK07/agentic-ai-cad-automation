"""Confirmed items to ``Requirement`` records (F25). Only confirmed items with a role produce anything."""

from __future__ import annotations

from agent_core.requirements.models import Requirement
from engineering.drawing_intake.models import DrawingInterpretation


def to_requirements(interp: DrawingInterpretation) -> dict[str, Requirement]:
    """Field name to requirement, provenance ``extracted``, ``confirmed=True``, span = the text on the sheet.

    An unconfirmed, rejected or valueless item produces nothing, so a field the person did not confirm stays
    missing and the agent asks for it. Raises nothing for a half-finished drawing: it just returns less.
    """
    out: dict[str, Requirement] = {}
    for item in interp.items:
        if (
            not item.confirmed
            or item.field is None
            or item.value_mm is None
            or item.status != "ok"
        ):
            continue
        if item.field in out:
            continue  # the first confirmed item of a field wins; duplicates with other values are conflicts upstream
        source = f"attachment:{interp.source_name}"
        out[item.field] = Requirement(
            field=item.field,
            kind="length",
            value=item.value_mm,
            unit="mm",
            provenance="extracted",
            source=source,
            span=item.raw_text,
            confirmed=True,
        )
        if item.field == "hole_diameter" and item.count:
            out["hole_count"] = Requirement(
                field="hole_count",
                kind="count",
                value=item.count,
                unit=None,
                provenance="extracted",
                source=source,
                span=item.raw_text,
                confirmed=True,
            )
    return out
