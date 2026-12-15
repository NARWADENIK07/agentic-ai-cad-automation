"""Job service (F12). Jobs are stubbed until F13: creating one records a ``queued`` job and its
``queued`` event (C10); nothing runs it. Reads go through the scoped repositories.
"""

from __future__ import annotations

from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.runs import AgentRequestRepository, JobEventRepository, JobRepository
from backend.app.services import idempotency
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.ids import IdPrefix, new_id, parse_id


def job_view(row: Any) -> dict[str, Any]:
    return {"id": row.id, "request_id": row.request_id, "status": row.status, "created_at": row.created_at,
            "updated_at": row.updated_at}


class JobService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def create(self, project_id: str, request_id: str | None, key: str | None) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id)

        def create() -> tuple[str, dict[str, Any]]:
            job_id = new_id(IdPrefix.JOB)
            with self.runtime.session_factory.begin() as session:
                if request_id is not None:
                    parse_id(request_id, IdPrefix.REQUEST)
                    AgentRequestRepository(session, scope).get(request_id)  # must be in this project
                row = JobRepository(session, scope)._add(  # noqa: SLF001 - the repository has no create yet (F13)
                    id=job_id, request_id=request_id, status="queued", created_by=self.actor, idempotency_key=key)
                JobEventRepository(session, scope).append(job_id, "queued", {"stub": True})
                view = job_view(row)
            return job_id, view

        return idempotency.run_once(self.runtime.session_factory, project_id, "job", key, {"request_id": request_id}, create)

    def list(self, project_id: str, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id)
        with self.runtime.session_factory() as session:
            return paginate([job_view(r) for r in JobRepository(session, scope).list(limit=500)],
                            lambda v: v["id"], limit, cursor)

    def get(self, project_id: str, job_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id)
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            return job_view(JobRepository(session, scope).get(job_id))

    def events(self, project_id: str, job_id: str) -> list[dict[str, Any]]:
        scope = self.projects.scope(project_id)
        parse_id(job_id, IdPrefix.JOB)
        with self.runtime.session_factory() as session:
            JobRepository(session, scope).get(job_id)
            rows = JobEventRepository(session, scope).list(limit=500)
            return [{"job_id": r.job_id, "sequence": r.sequence, "type": r.type, "timestamp": r.timestamp,
                     "payload": r.payload} for r in rows if r.job_id == job_id]
