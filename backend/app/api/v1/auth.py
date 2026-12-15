"""Authentication routes (F14): register, login, refresh, logout, me. Public except `logout` and `me`.

Tokens: a short-lived access JWT (`Authorization: Bearer ...`) and an opaque refresh token that is
rotated on every use. Responses carrying tokens are `Cache-Control: no-store`. Auth routes are rate limited
(`RATE_LIMITED`, HTTP 429). Passwords and tokens are never logged or stored in the clear.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from backend.app.api.deps import Current, Runtime, client_host
from backend.app.api.v1.schemas import Credentials, RefreshBody, Registration
from backend.app.auth.service import Session_

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _tokens(pair: Session_, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "token_type": "bearer",
        "access_token": pair.access_token,
        "refresh_token": pair.refresh_token,
        "expires_in": pair.expires_in,
        "user_id": pair.user_id,
    }


@router.post("/register", status_code=201)
def register(body: Registration, runtime: Runtime, request: Request) -> dict[str, Any]:
    """Create an account and its personal organization (you are its owner). Sign in separately."""
    return runtime.auth().register(
        body.email, body.password, body.display_name, client_host(request)
    )


@router.post("/login")
def login(
    body: Credentials, runtime: Runtime, request: Request, response: Response
) -> dict[str, Any]:
    return _tokens(
        runtime.auth().login(body.email, body.password, client_host(request)), response
    )


@router.post("/refresh")
def refresh(
    body: RefreshBody, runtime: Runtime, request: Request, response: Response
) -> dict[str, Any]:
    """Exchange a refresh token for a new pair. The old refresh token stops working; replaying it revokes the session."""
    return _tokens(
        runtime.auth().refresh(body.refresh_token, client_host(request)), response
    )


@router.post("/logout", status_code=204)
def logout(principal: Current, runtime: Runtime, request: Request) -> Response:
    """Revoke the session of the presented access token (it stops working at once)."""
    if principal.session_id is not None:
        runtime.auth().logout(
            principal.session_id, principal.user_id, client_host(request)
        )
    return Response(status_code=204)


@router.get("/me")
def me(principal: Current, runtime: Runtime) -> dict[str, Any]:
    """The signed-in user and the organizations (with roles) they belong to."""
    return runtime.auth().profile(principal.user_id, runtime.auth_mode)
