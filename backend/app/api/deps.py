"""FastAPI dependencies (F12): runtime, actor and services. Routes use only these."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Query
from starlette.requests import HTTPConnection

from backend.app.core.runtime import LOCAL_ACTOR, ApiRuntime
from backend.app.services.agent_requests import AgentRequestService
from backend.app.services.documents import DocumentService
from backend.app.services.jobs import JobService
from backend.app.services.pagination import DEFAULT_LIMIT, MAX_LIMIT
from backend.app.services.projects import ProjectService


def get_runtime(request: HTTPConnection) -> ApiRuntime:
    return request.app.state.get_runtime()


def get_current_actor() -> str:
    """The single local actor until F14 (authentication) replaces this dependency."""
    return LOCAL_ACTOR


Runtime = Annotated[ApiRuntime, Depends(get_runtime)]
Actor = Annotated[str, Depends(get_current_actor)]


def projects_service(runtime: Runtime, actor: Actor) -> ProjectService:
    return ProjectService(runtime, actor)


def documents_service(runtime: Runtime, actor: Actor) -> DocumentService:
    return DocumentService(runtime, actor)


def requests_service(runtime: Runtime, actor: Actor) -> AgentRequestService:
    return AgentRequestService(runtime, actor)


def jobs_service(runtime: Runtime, actor: Actor) -> JobService:
    return JobService(runtime, actor)


Projects = Annotated[ProjectService, Depends(projects_service)]
Documents = Annotated[DocumentService, Depends(documents_service)]
AgentRequests = Annotated[AgentRequestService, Depends(requests_service)]
Jobs = Annotated[JobService, Depends(jobs_service)]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Page size.")]
Cursor = Annotated[str | None, Query(description="`next_cursor` of the previous page.")]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key", description="Makes a repeated POST return the same resource.")]
DEFAULT_PAGE = DEFAULT_LIMIT
