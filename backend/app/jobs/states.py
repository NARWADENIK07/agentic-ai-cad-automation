"""Job state machine (F13, ADR D-024). Pure data: no database, no threads.

Statuses (the ``execution_jobs.status`` column)::

    queued -> started -> approval_required   (paused: a person decides)
                      -> needs_clarification (paused: a person answers)
                      -> completed | failed | cancelled
    approval_required | needs_clarification -> queued (resumed) | cancelled | failed
    queued -> cancelled | failed

C10 event types are separate from statuses: ``needs_clarification`` has no event of its own
and is announced as ``progress`` with ``payload.phase == "clarification_required"``.
"""

from __future__ import annotations

from enum import StrEnum

from common.errors import CADError, ErrorCode


class JobStatus(StrEnum):
    QUEUED = "queued"
    STARTED = "started"
    APPROVAL_REQUIRED = "approval_required"
    NEEDS_CLARIFICATION = "needs_clarification"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EventType(StrEnum):
    """C10 job events."""

    QUEUED = "queued"
    STARTED = "started"
    PROGRESS = "progress"
    APPROVAL_REQUIRED = "approval_required"
    VALIDATION_STARTED = "validation_started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})
WAITING = frozenset({JobStatus.APPROVAL_REQUIRED, JobStatus.NEEDS_CLARIFICATION})
TERMINAL_EVENTS = frozenset(
    {EventType.COMPLETED, EventType.FAILED, EventType.CANCELLED}
)

TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.QUEUED: frozenset(
        {JobStatus.STARTED, JobStatus.CANCELLED, JobStatus.FAILED}
    ),
    JobStatus.STARTED: frozenset(
        {
            JobStatus.APPROVAL_REQUIRED,
            JobStatus.NEEDS_CLARIFICATION,
            JobStatus.COMPLETED,
            JobStatus.FAILED,
            JobStatus.CANCELLED,
        }
    ),
    JobStatus.APPROVAL_REQUIRED: frozenset(
        {JobStatus.QUEUED, JobStatus.CANCELLED, JobStatus.FAILED}
    ),
    JobStatus.NEEDS_CLARIFICATION: frozenset(
        {JobStatus.QUEUED, JobStatus.CANCELLED, JobStatus.FAILED}
    ),
    JobStatus.COMPLETED: frozenset(),
    JobStatus.FAILED: frozenset(),
    JobStatus.CANCELLED: frozenset(),
}


def sources_of(target: JobStatus) -> frozenset[JobStatus]:
    """Statuses from which ``target`` may be entered."""
    return frozenset(s for s, targets in TRANSITIONS.items() if target in targets)


def check_transition(current: JobStatus, target: JobStatus) -> None:
    if target not in TRANSITIONS[current]:
        raise CADError(
            ErrorCode.CONFLICT,
            f"A job cannot move from {current.value} to {target.value}.",
            details={"status": current.value},
        )
