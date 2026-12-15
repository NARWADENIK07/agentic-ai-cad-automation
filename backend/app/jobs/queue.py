"""``JobQueue`` interface and the in-process implementation (F13, ADR D-024).

The queue only decides *when* a job runs; state lives in ``execution_jobs`` through
``JobStore``. A different implementation (Celery, a separate worker process polling the table)
only has to provide the same four methods.
"""

from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from backend.app.core.runtime import ApiRuntime
from backend.app.jobs.runner import JobRunner
from backend.app.jobs.states import EventType, JobStatus
from backend.app.jobs.store import JobStore
from common.cancellation import CancelToken
from common.errors import ErrorCode

log = logging.getLogger("backend.jobs")
DEFAULT_TIMEOUT_SECONDS = 900.0
RECOVERY_ERROR = {"code": ErrorCode.INTERNAL_ERROR.value, "retryable": False, "details": {"reason": "worker_lost"},
                  "message": "The worker stopped while this job was running. Start the request again."}


class JobQueue(Protocol):
    def submit(self, job_id: str) -> None:
        """Run the queued job soon. Returns immediately."""

    def cancel(self, job_id: str) -> None:
        """Stop the job's current segment as soon as possible (kills its CAD process)."""

    def recover(self) -> int:
        """After a restart: fail jobs left ``started``, re-submit jobs left ``queued``. Returns how many were touched."""

    def shutdown(self, wait: bool = True) -> None: ...


class InProcessJobQueue:
    def __init__(self, runtime: ApiRuntime, store: JobStore | None = None, *, max_workers: int = 2,
                 default_timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self.store = store or JobStore(runtime.session_factory)
        self.worker_id = f"w_{uuid.uuid4().hex[:8]}"
        self.runner = JobRunner(runtime, self.store, self.worker_id)
        self.default_timeout = default_timeout_seconds
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="job")
        self._tokens: dict[str, CancelToken] = {}
        self._lock = threading.Lock()

    def submit(self, job_id: str) -> None:
        self._pool.submit(self._run, job_id)

    def _run(self, job_id: str) -> None:
        try:
            row = self.store.get(job_id)
            token = CancelToken(row.timeout_seconds or self.default_timeout)
            with self._lock:
                self._tokens[job_id] = token
            try:
                self.runner.run(job_id, token)
            finally:
                with self._lock:
                    self._tokens.pop(job_id, None)
        except Exception:  # noqa: BLE001 - the runner already fails its job; this is the last resort
            log.exception("job %s: worker error", job_id)
            self.store.transition(job_id, JobStatus.FAILED, EventType.FAILED, {"error": RECOVERY_ERROR}, error=RECOVERY_ERROR)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            token = self._tokens.get(job_id)
        if token is not None:
            token.cancel()

    def recover(self) -> int:
        lost = self.store.active_ids(JobStatus.STARTED)
        for job_id in lost:
            self.store.transition(job_id, JobStatus.FAILED, EventType.FAILED, {"error": RECOVERY_ERROR}, error=RECOVERY_ERROR)
        queued = self.store.active_ids(JobStatus.QUEUED)
        for job_id in queued:
            self.submit(job_id)
        return len(lost) + len(queued)

    def shutdown(self, wait: bool = True) -> None:
        self._pool.shutdown(wait=wait, cancel_futures=True)
