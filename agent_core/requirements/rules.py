"""Completeness rules (F09). Code, not prompts.

``find_missing`` returns what is still needed for an intent. The rules per intent
live in ``fields.INTENTS``. A group such as the hole layout is satisfied only by a
complete alternative: "equally spaced from the edges" with no offset is missing.
"""

from __future__ import annotations

from agent_core.requirements.fields import FIELDS, INTENTS
from agent_core.requirements.models import MissingItem, Requirement


def _missing(field: str) -> MissingItem:
    spec = FIELDS[field]
    return MissingItem(
        field=field,
        reason="missing",
        question=spec.question,
        choices=list(spec.choices),
    )


def find_missing(
    intent: str,
    requirements: dict[str, Requirement],
    issues: list[MissingItem] | None = None,
) -> list[MissingItem]:
    """Everything still needed, one item per field, in a stable order.

    Args:
        intent: A key of ``INTENTS``.
        requirements: Verified requirements by field name.
        issues: Problems found earlier (unit missing, conflict, invalid answer).
            They replace the plain "missing" question for their field.
    """
    spec = INTENTS[intent]
    by_field = {i.field: i for i in issues or []}
    out: dict[str, MissingItem] = {}

    def need(field: str) -> None:
        if field not in requirements and field not in out:
            out[field] = by_field.get(field) or _missing(field)

    for field in spec.required:
        need(field)
    for group in spec.groups:
        if any(all(f in requirements for f in alt) for alt in group.alternatives):
            continue
        # Ask for the rest of the alternative that is closest to complete.
        best = max(
            group.alternatives, key=lambda alt: sum(f in requirements for f in alt)
        )
        if not any(f in requirements for f in best):
            best = (group.ask_field,)
        for field in best:
            need(field)

    # Conflicts on fields that are otherwise present (the requirement was dropped,
    # so they are caught by ``need``); consistency across fields is checked here.
    positions = requirements.get("hole_positions")
    count = requirements.get("hole_count")
    if (
        positions
        and count
        and isinstance(positions.value, list)
        and len(positions.value) != count.value
    ):
        out["hole_count"] = MissingItem(
            field="hole_count",
            reason="conflict",
            question=(
                f"You listed {len(positions.value)} hole positions but asked for {count.value} holes. "
                "How many holes should there be?"
            ),
        )
    return list(out.values())
