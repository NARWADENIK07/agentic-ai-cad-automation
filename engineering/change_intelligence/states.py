"""Change-request status machine (F21). ``applied``, ``rejected``, ``failed`` and ``unchanged`` are final."""

from __future__ import annotations

from common.errors import CADError, ErrorCode

TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"analyzed", "failed", "unchanged"}),
    "analyzed": frozenset(
        {"approved", "rejected", "stale", "analyzed"}
    ),  # analyzed -> analyzed = re-analysis
    "approved": frozenset({"applied", "stale", "failed"}),
    "stale": frozenset({"analyzed", "rejected"}),
    "applied": frozenset(),
    "rejected": frozenset(),
    "failed": frozenset(),
    "unchanged": frozenset(),  # every requested value was already there (D-074)
}
TERMINAL = frozenset(s for s, nxt in TRANSITIONS.items() if not nxt)


def check_transition(current: str, new: str) -> None:
    """Raise ``INVALID_OPERATION`` unless ``current -> new`` is allowed."""
    if new not in TRANSITIONS.get(current, frozenset()):
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            f"A change request cannot go from {current!r} to {new!r}.",
            details={"from": current, "to": new},
        )
