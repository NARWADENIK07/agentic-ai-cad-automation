"""Batch rules that need no database or CAD (F27, CONTRACTS C21).

A batch is a parameter sweep over one workflow: every item creates a new document. The batch hash covers the workflow
version, every item's plan hash and the options, so a confirmation names exactly what will run.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence

from common.errors import CADError, ErrorCode

MAX_ITEMS = 200
BATCH_STATUSES = (
    "awaiting_confirmation",
    "queued",
    "running",
    "completed",
    "completed_with_errors",
    "failed",
    "cancelled",
)
ITEM_STATUSES = ("queued", "running", "completed", "failed", "cancelled", "skipped")
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def batch_hash(
    workflow_hash: str,
    plan_hashes: Sequence[str],
    *,
    stop_on_first_failure: bool,
    adapter_id: str,
) -> str:
    data = {
        "workflow": workflow_hash,
        "plans": list(plan_hashes),
        "stop_on_first_failure": stop_on_first_failure,
        "adapter": adapter_id,
    }
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def document_names(prefix: str, given: Sequence[str | None]) -> list[str]:
    """One unique, valid document name per item: the given one, else ``<prefix>_<nnn>`` (1-based)."""
    names: list[str] = []
    for i, name in enumerate(given):
        chosen = name or f"{prefix}_{i + 1:03d}"
        if not _NAME.match(chosen):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A document name is not allowed.",
                details={"item_index": i, "field": "document_name"},
            )
        if chosen in names:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "Two items would create the same document.",
                details={"item_index": i, "field": "document_name"},
            )
        names.append(chosen)
    return names


def check_item_count(count: int) -> None:
    if not 1 <= count <= MAX_ITEMS:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"A batch has 1 to {MAX_ITEMS} items.",
            details={"field": "items", "count": count},
        )


def final_status(item_statuses: Iterable[str], *, cancelled: bool = False) -> str:
    """The batch status once no item is queued or running.

    ``completed``: every item completed. ``completed_with_errors``: at least one completed and at least one did not.
    ``failed``: none completed. ``cancelled``: a person cancelled it (finished items are kept).
    """
    statuses = list(item_statuses)
    if cancelled:
        return "cancelled"
    done = statuses.count("completed")
    if done == len(statuses) and statuses:
        return "completed"
    return "failed" if done == 0 else "completed_with_errors"


def counts(item_statuses: Iterable[str]) -> dict[str, int]:
    statuses = list(item_statuses)
    return {s: statuses.count(s) for s in ITEM_STATUSES}
