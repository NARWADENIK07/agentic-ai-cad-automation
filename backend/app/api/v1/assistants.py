"""Assistant tokens (F58, ADR D-080): the caller's own tokens. An assistant token cannot call these routes.

The token is shown once, in the answer of ``POST``. It lets a program such as an MCP client propose, answer and read;
approving stays with a person.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.deps import Actor, Runtime, client_host
from common.errors import CADError, ErrorCode

router = APIRouter(prefix="/assistant-tokens", tags=["Assistants"])


class AssistantTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)]
    organization_id: Annotated[str | None, Field(max_length=48)] = None


@router.get("")
def list_assistant_tokens(actor: Actor, runtime: Runtime) -> dict[str, Any]:
    """Your assistant tokens: status `active`, `expired` or `revoked`. Never the token itself."""
    return {"items": runtime.assistants().list(actor), "next_cursor": None}


@router.post("", status_code=201)
def create_assistant_token(
    body: AssistantTokenCreate,
    actor: Actor,
    runtime: Runtime,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """A new token, valid 90 days, for one of your organizations (default: your first). `token` is shown only here.
    Refused in local mode: there every program on the computer may approve, so a token would protect nothing."""
    if runtime.auth_mode == "local":
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            "Assistant tokens need a server where people sign in. This server runs in local mode.",
            details={"reason": "local_mode"},
        )
    response.headers["Cache-Control"] = "no-store"
    return runtime.assistants().create(
        actor, body.name, body.organization_id, client_host(request)
    )


@router.delete("/{token_id}", status_code=204)
def revoke_assistant_token(
    token_id: str, actor: Actor, runtime: Runtime, request: Request
) -> Response:
    """Revoke a token: its next call is refused. What it proposed stays, and still needs a person's approval."""
    runtime.assistants().revoke(actor, token_id, client_host(request))
    return Response(status_code=204)
