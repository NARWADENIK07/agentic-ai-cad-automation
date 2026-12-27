"""FastAPI dependencies (F12): runtime, actor and services. Routes use only these."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Query
from starlette.requests import HTTPConnection

from backend.app.auth.assistants import is_assistant_token
from backend.app.auth.permissions import AssistantGrant
from backend.app.auth.service import record_event
from backend.app.core.runtime import LOCAL_ACTOR, ApiRuntime
from backend.app.services.agent_requests import AgentRequestService
from backend.app.services.audit import AuditService
from backend.app.services.changes import ChangeService
from backend.app.services.documents import DocumentService
from backend.app.services.drawing_sheets import DrawingSheetService
from backend.app.services.drawings import DrawingService
from backend.app.services.batches import BatchService
from backend.app.services.knowledge import KnowledgeService
from backend.app.services.workflow_runs import WorkflowRunService
from backend.app.services.workflows import WorkflowService
from backend.app.services.jobs import JobService
from backend.app.services.model_access import ModelSettingsService
from backend.app.services.organization import OrganizationService
from backend.app.services.pagination import DEFAULT_LIMIT, MAX_LIMIT
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


@dataclass(frozen=True)
class Principal:
    """Who is calling. ``session_id`` is ``None`` in single-user local mode."""

    user_id: str
    session_id: str | None = None
    assistant: AssistantGrant | None = (
        None  # F58: the call was made with an assistant token
    )


def client_host(connection: HTTPConnection) -> str | None:
    return connection.client.host if connection.client else None


def bearer_token(connection: HTTPConnection) -> str:
    header = connection.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def authenticate_connection(
    runtime: ApiRuntime, connection: HTTPConnection, token: str | None = None
) -> Principal:
    """The one place a request becomes a ``Principal``.

    ``required`` mode: a valid bearer token of a live session. ``local`` mode: no token, but only
    loopback clients (the socket peer address; forwarded headers are never trusted) act, as the local user.

    An assistant token (F58) works only in ``required`` mode and only for the routes of ``ASSISTANT_ROUTES``; every other
    route, and every WebSocket, answers ``PERMISSION_DENIED``.
    """
    presented = token if token is not None else bearer_token(connection)
    if runtime.auth_mode == "local":
        host = client_host(connection)
        if host not in LOOPBACK_HOSTS:
            record_event(runtime.session_factory, "local_mode_refused", client=host)
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "Local mode accepts connections from this computer only.",
                details={"reason": "not_loopback"},
            )
        if is_assistant_token(presented):  # it would act with every right of the person
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "This server runs in local mode, where an assistant could approve its own plans. Start it with sign-in.",
                details={"reason": "local_mode"},
            )
        return Principal(LOCAL_ACTOR)
    if is_assistant_token(presented):
        grant = runtime.assistants().authenticate(
            presented,
            connection.scope.get("method", connection.scope["type"]),
            connection.scope["path"],
            client_host(connection),
        )
        return Principal(grant.user_id, assistant=grant)
    claims = runtime.auth().authenticate(presented)
    return Principal(claims.user_id, claims.session_id)


def get_runtime(request: HTTPConnection) -> ApiRuntime:
    return request.app.state.get_runtime()


def get_principal(request: HTTPConnection) -> Principal:
    return authenticate_connection(get_runtime(request), request)


def legacy_guard(request: HTTPConnection) -> str:
    """Guard for the pre-F12 routes. They act on one shared output folder with no project scoping, so
    they stay available only in single-user local mode (authenticated as the local user, loopback only)."""
    runtime = get_runtime(request)
    if runtime.auth_mode != "local":
        raise CADError(
            ErrorCode.PERMISSION_DENIED,
            "These legacy routes are available in local mode only.",
            details={"reason": "legacy_route"},
        )
    return authenticate_connection(runtime, request).user_id


def get_current_actor(principal: Annotated[Principal, Depends(get_principal)]) -> str:
    """The authenticated user id (F14). Every protected route depends on this."""
    return principal.user_id


Runtime = Annotated[ApiRuntime, Depends(get_runtime)]
Actor = Annotated[str, Depends(get_current_actor)]
Current = Annotated[Principal, Depends(get_principal)]
Authenticated = [
    Depends(get_current_actor)
]  # router-level guard: ``APIRouter(dependencies=Authenticated)``


# Only these four know about assistants. The other services are out of reach for one: their routes are not in
# ``ASSISTANT_ROUTES``.
def projects_service(runtime: Runtime, caller: Current) -> ProjectService:
    return ProjectService(runtime, caller.user_id, caller.assistant)


def changes_service(runtime: Runtime, actor: Actor) -> ChangeService:
    return ChangeService(runtime, actor)


def documents_service(runtime: Runtime, caller: Current) -> DocumentService:
    return DocumentService(runtime, caller.user_id, caller.assistant)


def requests_service(runtime: Runtime, caller: Current) -> AgentRequestService:
    return AgentRequestService(runtime, caller.user_id, caller.assistant)


def drawings_service(runtime: Runtime, actor: Actor) -> DrawingService:
    return DrawingService(runtime, actor)


def drawing_sheets_service(runtime: Runtime, actor: Actor) -> DrawingSheetService:
    return DrawingSheetService(runtime, actor)


def knowledge_service(runtime: Runtime, actor: Actor) -> KnowledgeService:
    return KnowledgeService(runtime, actor)


def workflows_service(runtime: Runtime, actor: Actor) -> WorkflowService:
    return WorkflowService(runtime, actor)


def workflow_runs_service(runtime: Runtime, actor: Actor) -> WorkflowRunService:
    return WorkflowRunService(runtime, actor)


def batches_service(runtime: Runtime, actor: Actor) -> BatchService:
    return BatchService(runtime, actor)


def jobs_service(runtime: Runtime, caller: Current) -> JobService:
    return JobService(runtime, caller.user_id, caller.assistant)


def audit_service(runtime: Runtime, actor: Actor) -> AuditService:
    return AuditService(runtime, actor)


def organization_service(runtime: Runtime, actor: Actor) -> OrganizationService:
    return OrganizationService(runtime, actor)


def model_settings_service(runtime: Runtime, actor: Actor) -> ModelSettingsService:
    return ModelSettingsService(runtime, actor)


ModelSettings = Annotated[ModelSettingsService, Depends(model_settings_service)]
Projects = Annotated[ProjectService, Depends(projects_service)]
Documents = Annotated[DocumentService, Depends(documents_service)]
Changes = Annotated[ChangeService, Depends(changes_service)]
AgentRequests = Annotated[AgentRequestService, Depends(requests_service)]
Audit = Annotated[AuditService, Depends(audit_service)]
Organization = Annotated[OrganizationService, Depends(organization_service)]
Jobs = Annotated[JobService, Depends(jobs_service)]
Drawings = Annotated[DrawingService, Depends(drawings_service)]
DrawingSheets = Annotated[DrawingSheetService, Depends(drawing_sheets_service)]
Knowledge = Annotated[KnowledgeService, Depends(knowledge_service)]
Workflows = Annotated[WorkflowService, Depends(workflows_service)]
Batches = Annotated[BatchService, Depends(batches_service)]
WorkflowRuns = Annotated[WorkflowRunService, Depends(workflow_runs_service)]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Page size.")]
Cursor = Annotated[str | None, Query(description="`next_cursor` of the previous page.")]
IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        description="Makes a repeated POST return the same resource.",
    ),
]
DEFAULT_PAGE = DEFAULT_LIMIT
