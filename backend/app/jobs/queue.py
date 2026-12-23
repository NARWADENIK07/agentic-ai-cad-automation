"""``JobQueue`` interface and the in-process implementation (F13, ADR D-024).

The queue only decides *when* a job runs; state lives in ``execution_jobs`` through
``JobStore``. A different implementation (Celery, a separate worker process polling the table)
only has to provide the same four methods.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import UTC, datetime
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from backend.app.core.runtime import ApiRuntime
from backend.app.jobs.batch_run import reconcile_lost
from backend.app.jobs.runner import JobRunner
from backend.app.jobs.states import EventType, JobStatus
from backend.app.jobs.store import JobStore
from common.cancellation import CancelToken
from common.errors import ErrorCode

log = logging.getLogger("backend.jobs")
DEFAULT_TIMEOUT_SECONDS = 900.0
RECOVERY_ERROR = {
    "code": ErrorCode.INTERNAL_ERROR.value,
    "retryable": False,
    "details": {"reason": "worker_lost"},
    "message": "The worker stopped while this job was running. Start the request again.",
}


class JobQueue(Protocol):
    def submit(self, job_id: str) -> None:
        """Run the queued job soon. Returns immediately."""

    def cancel(self, job_id: str) -> None:
        """Stop the job's current segment as soon as possible (kills its CAD process)."""

    def recover(self) -> int:
        """After a restart: fail jobs left ``started``, re-submit jobs left ``queued``. Returns how many were touched."""

    def shutdown(self, wait: bool = True) -> None: ...


class InProcessJobQueue:
    def __init__(
        self,
        runtime: ApiRuntime,
        store: JobStore | None = None,
        *,
        max_workers: int = 2,
        default_timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        schedule_tick_seconds: float = 5.0,
    ) -> None:
        self.store = store or JobStore(runtime.session_factory)
        self.worker_id = f"w_{uuid.uuid4().hex[:8]}"
        self.runtime = runtime
        self.runner = JobRunner(runtime, self.store, self.worker_id)
        self.default_timeout = default_timeout_seconds
        self._pool = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="job"
        )
        # A job can be submitted twice (``recover`` and the caller that created the queue). Only one run claims it,
        # so each run adds and removes its own token: the other one must not take the running job's token away.
        self._tokens: dict[str, list[CancelToken]] = {}
        self._lock = threading.Lock()
        # F27 deferred start: jobs with ``not_before`` in the future wait here until due (one-shot, no recurrence).
        self._waiting: dict[str, datetime] = {}
        self._tick = schedule_tick_seconds
        self._stop = threading.Event()
        self._timer: threading.Thread | None = None

    def submit(self, job_id: str) -> None:
        due = self._due_at(job_id)
        if due is not None and due > datetime.now(UTC):
            with self._lock:
                self._waiting[job_id] = due
                if self._timer is None:
                    self._timer = threading.Thread(
                        target=self._watch, name="job-schedule", daemon=True
                    )
                    self._timer.start()
            return
        self._pool.submit(self._run, job_id)

    def _due_at(self, job_id: str) -> datetime | None:
        value = self.store.get(job_id).not_before
        return datetime.fromisoformat(value) if value else None

    def scheduled(self) -> list[str]:
        with self._lock:
            return sorted(self._waiting)

    def _watch(self) -> None:
        while not self._stop.wait(self._tick):
            now = datetime.now(UTC)
            with self._lock:
                due = [j for j, when in self._waiting.items() if when <= now]
                for job_id in due:
                    del self._waiting[job_id]
            for job_id in due:
                self._pool.submit(self._run, job_id)

    def _run(self, job_id: str) -> None:
        try:
            row = self.store.get(job_id)
            token = CancelToken(row.timeout_seconds or self.default_timeout)
            with self._lock:
                self._tokens.setdefault(job_id, []).append(token)
            try:
                self.runner.run(job_id, token)
            finally:
                with self._lock:
                    self._tokens[job_id].remove(token)
                    if not self._tokens[job_id]:
                        del self._tokens[job_id]
        except Exception:  # noqa: BLE001 - the runner already fails its job; this is the last resort
            log.exception("job %s: worker error", job_id)
            self.store.transition(
                job_id,
                JobStatus.FAILED,
                EventType.FAILED,
                {"error": RECOVERY_ERROR},
                error=RECOVERY_ERROR,
            )

    def cancel(self, job_id: str) -> None:
        with self._lock:
            tokens = list(self._tokens.get(job_id, ()))
        for token in tokens:
            token.cancel()

    def recover(self) -> int:
        lost = self.store.active_ids(JobStatus.STARTED)
        for job_id in lost:
            self.store.transition(
                job_id,
                JobStatus.FAILED,
                EventType.FAILED,
                {"error": RECOVERY_ERROR},
                error=RECOVERY_ERROR,
            )
            row = self.store.get(job_id)
            if (
                row.kind == "batch_run"
            ):  # F27: settle the batch so its finished items are reported, not left "running"
                try:
                    reconcile_lost(self.runtime, row)
                except Exception:  # noqa: BLE001 - recovery must not stop the server from starting
                    log.exception("batch of job %s could not be reconciled", job_id)
        queued = self.store.active_ids(JobStatus.QUEUED)
        for job_id in queued:
            self.submit(job_id)
        return len(lost) + len(queued)

    def shutdown(self, wait: bool = True) -> None:
        self._stop.set()
        self._pool.shutdown(wait=wait, cancel_futures=True)
