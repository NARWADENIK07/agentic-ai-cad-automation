"""Persisted job state and events (F13). Every status change and its C10 event are written in
one transaction, and a change is a compare-and-set on the current status, so two workers (or a
worker and a cancel) can never both win. Nothing here knows about the agent or CAD.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.models import ExecutionJob, JobEvent
from backend.app.jobs.states import TERMINAL, EventType, JobStatus, sources_of
from backend.app.repositories.base import Scope, not_found
from common.ids import IdPrefix, new_id

MAX_EVENT_RETRIES = 5


def _now() -> str:
    return datetime.now(UTC).isoformat()


class JobStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory

    # ---- events ---------------------------------------------------------------------
    @staticmethod
    def _append(
        session: Session,
        job: ExecutionJob,
        type_: EventType,
        payload: dict[str, Any] | None,
    ) -> JobEvent:
        top = session.scalar(
            select(func.max(JobEvent.sequence)).where(JobEvent.job_id == job.id)
        )
        event = JobEvent(
            project_id=job.project_id,
            job_id=job.id,
            sequence=(top or 0) + 1,
            type=type_.value,
            payload=payload or {},
        )
        session.add(event)
        session.flush()
        return event

    def add_event(
        self, job_id: str, type_: EventType, payload: dict[str, Any] | None = None
    ) -> None:
        """Append an event without changing the status (progress, validation_started)."""
        for attempt in range(MAX_EVENT_RETRIES):
            try:
                with self.factory.begin() as session:
                    self._append(session, self._row(session, job_id), type_, payload)
                return
            except IntegrityError:  # another writer took this sequence number
                if attempt == MAX_EVENT_RETRIES - 1:
                    raise

    def events_after(
        self, job_id: str, after: int = 0, limit: int = 500
    ) -> list[dict[str, Any]]:
        with self.factory() as session:
            rows = session.scalars(
                select(JobEvent)
                .where(JobEvent.job_id == job_id, JobEvent.sequence > after)
                .order_by(JobEvent.sequence)
                .limit(limit)
            )
            return [
                {
                    "job_id": r.job_id,
                    "sequence": r.sequence,
                    "type": r.type,
                    "timestamp": r.timestamp,
                    "payload": r.payload,
                }
                for r in rows
            ]

    # ---- rows -----------------------------------------------------------------------
    @staticmethod
    def _row(session: Session, job_id: str) -> ExecutionJob:
        row = session.get(ExecutionJob, job_id)
        if row is None:
            raise not_found("job", id=job_id)
        return row

    def get(self, job_id: str) -> ExecutionJob:
        with self.factory() as session:
            return self._row(session, job_id)

    def create(
        self,
        scope: Scope,
        *,
        request_id: str | None,
        command: dict[str, Any],
        timeout_seconds: float | None,
        key: str | None = None,
        kind: str = "agent_request",
        not_before: str | None = None,
    ) -> ExecutionJob:
        """Insert a ``queued`` job and its ``queued`` event. ``not_before`` (UTC ISO-8601) defers the start (F27)."""
        with self.factory.begin() as session:
            job = ExecutionJob(
                id=new_id(IdPrefix.JOB),
                project_id=scope.project_id,
                request_id=request_id,
                status=JobStatus.QUEUED.value,
                idempotency_key=key,
                created_by=scope.actor,
                command=command,
                timeout_seconds=timeout_seconds,
                kind=kind,
                not_before=not_before,
            )
            session.add(job)
            session.flush()
            self._append(
                session, job, EventType.QUEUED, {"action": command.get("action")}
            )
            return job

    def transition(
        self,
        job_id: str,
        target: JobStatus,
        event: EventType | None = None,
        payload: dict[str, Any] | None = None,
        **fields: Any,
    ) -> bool:
        """Move to ``target`` if the current status allows it; write ``event`` in the same
        transaction. Returns False (and writes nothing) when another actor got there first."""
        if target in TERMINAL:
            fields.setdefault("finished_at", _now())
        for attempt in range(MAX_EVENT_RETRIES):
            try:
                with self.factory.begin() as session:
                    done = session.execute(
                        update(ExecutionJob)
                        .where(
                            ExecutionJob.id == job_id,
                            ExecutionJob.status.in_(
                                [s.value for s in sources_of(target)]
                            ),
                        )
                        .values(status=target.value, updated_at=_now(), **fields)
                    ).rowcount
                    if not done:
                        return False
                    if event is not None:
                        self._append(
                            session, self._row(session, job_id), event, payload
                        )
                    return True
            except IntegrityError:
                if attempt == MAX_EVENT_RETRIES - 1:
                    raise
        return False

    def claim(self, job_id: str, worker_id: str) -> ExecutionJob | None:
        """``queued`` -> ``started`` for exactly one caller. ``None`` if the job is not queued."""
        stamp = _now()
        with self.factory.begin() as session:
            row = self._row(session, job_id)
            first = row.started_at is None
            fields: dict[str, Any] = {"worker_id": worker_id}
            if first:
                fields["started_at"] = stamp
        event, payload = (
            (EventType.STARTED, {"worker": worker_id})
            if first
            else (EventType.PROGRESS, {"phase": "resumed", "worker": worker_id})
        )
        if not self.transition(job_id, JobStatus.STARTED, event, payload, **fields):
            return None
        return self.get(job_id)

    def resume(self, job_id: str, command: dict[str, Any]) -> bool:
        """A paused job gets its next command and goes back to ``queued``."""
        return self.transition(job_id, JobStatus.QUEUED, None, command=command)

    def flag_cancel(self, job_id: str) -> None:
        with self.factory.begin() as session:
            session.execute(
                update(ExecutionJob)
                .where(ExecutionJob.id == job_id)
                .values(cancel_requested=True)
            )

    def active_ids(self, *statuses: JobStatus) -> list[str]:
        with self.factory() as session:
            return list(
                session.scalars(
                    select(ExecutionJob.id)
                    .where(ExecutionJob.status.in_([s.value for s in statuses]))
                    .order_by(ExecutionJob.created_at)
                )
            )
