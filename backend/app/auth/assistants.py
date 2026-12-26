"""Assistant tokens (F58, ADR D-080): a program such as an MCP client that proposes work for a person.

* The token (90 days) is shown once; only its SHA-256 is stored.
* It acts as its user, in one organization, and may do only what ``ASSISTANT_ACTIONS`` lists. Two gates, both closed by
  default: the routes in ``ASSISTANT_ROUTES`` (checked where a request becomes a ``Principal``) and the action check in
  ``ProjectRepository.scope_for``.
* Creation, revocation, refused use and use of a dead token are written to ``auth_events``, never the token.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.auth.limiter import RateLimiter
from backend.app.auth.permissions import AssistantGrant
from backend.app.auth.service import record_event
from backend.app.database.models import AssistantToken, Membership, User
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id

TOKEN_PREFIX = "cas_"
TOKEN_TTL_SECONDS = 90 * 24 * 3600
TOUCH_SECONDS = 60  # ``last_used_at`` is written at most once a minute
BAD_TOKEN = (
    "The assistant token is not valid. Create a new one under Settings, Assistants."
)

_PROJECT = "/api/v1/projects/{id}"
# Everything else answers PERMISSION_DENIED, also a route that is added later. Not here on purpose: deciding drawing
# values (`/drawing-confirmations`) is a person's confirmation although it shares the action `request.clarify`.
ASSISTANT_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/v1/projects"),
        ("GET", _PROJECT),
        ("GET", f"{_PROJECT}/documents"),
        ("GET", f"{_PROJECT}/documents/{{id}}"),
        ("GET", f"{_PROJECT}/documents/{{id}}/inspect"),
        ("GET", f"{_PROJECT}/documents/{{id}}/revisions"),
        ("GET", f"{_PROJECT}/requests"),
        ("POST", f"{_PROJECT}/requests"),
        ("GET", f"{_PROJECT}/requests/{{id}}"),
        ("GET", f"{_PROJECT}/requests/{{id}}/plan"),
        ("POST", f"{_PROJECT}/requests/{{id}}/clarifications"),
        ("GET", f"{_PROJECT}/jobs"),
        ("GET", f"{_PROJECT}/jobs/{{id}}"),
        ("GET", f"{_PROJECT}/jobs/{{id}}/events"),
    }
)
_PATTERNS = [
    (method, re.compile(path.replace("{id}", "[^/]+")))
    for method, path in ASSISTANT_ROUTES
]


def is_assistant_token(token: str) -> bool:
    return token.startswith(TOKEN_PREFIX)


def route_allowed(method: str, path: str) -> bool:
    return any(m == method and p.fullmatch(path) for m, p in _PATTERNS)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AssistantTokenService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] | None = None,
        failures: int = 10,
        window_seconds: float = 60.0,
    ) -> None:
        self.factory = factory
        self.clock = clock or (lambda: datetime.now(UTC))
        self.limiter = RateLimiter(failures, window_seconds)

    # ---- the person's own tokens --------------------------------------------------------
    def create(
        self, user_id: str, name: str, organization_id: str | None, client: str | None
    ) -> dict[str, Any]:
        """A new token for one organization of the user (default: the first one). The secret is only in this answer."""
        now = self.clock()
        name = " ".join(name.split())
        if not name or not name.isprintable():
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "Give the token a name, for example the program that will use it.",
                details={"field": "name"},
            )
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        with self.factory.begin() as session:
            mine = session.scalars(
                select(Membership.organization_id)
                .where(Membership.user_id == user_id)
                .order_by(Membership.id)
            ).all()
            if organization_id is None and mine:
                organization_id = mine[0]
            if organization_id is None or organization_id not in mine:
                raise CADError(
                    ErrorCode.NOT_FOUND, "You do not belong to this organization."
                )
            row = AssistantToken(
                id=new_id(IdPrefix.ASSISTANT_TOKEN),
                user_id=user_id,
                organization_id=organization_id,
                name=name,
                secret_hash=_digest(token),
                created_at=now.isoformat(),
                expires_at=(now + timedelta(seconds=TOKEN_TTL_SECONDS)).isoformat(),
            )
            session.add(row)
            session.flush()
            view = self._view(row)
        record_event(
            self.factory,
            "assistant_token_created",
            user_id=user_id,
            client=client,
            assistant_id=view["id"],
        )
        return {**view, "token": token}

    def list(self, user_id: str) -> list[dict[str, Any]]:
        with self.factory() as session:
            rows = session.scalars(
                select(AssistantToken)
                .where(AssistantToken.user_id == user_id)
                .order_by(AssistantToken.created_at.desc(), AssistantToken.id)
            ).all()
            return [self._view(r) for r in rows]

    def revoke(self, user_id: str, token_id: str, client: str | None) -> None:
        """Someone else's token looks nonexistent. Revoking twice is not an error."""
        with self.factory.begin() as session:
            row = session.get(AssistantToken, token_id)
            if row is None or row.user_id != user_id:
                raise CADError(ErrorCode.NOT_FOUND, "No such assistant token.")
            if row.revoked_at is not None:
                return
            row.revoked_at = self.clock().isoformat()
        record_event(
            self.factory,
            "assistant_token_revoked",
            user_id=user_id,
            client=client,
            assistant_id=token_id,
        )

    def _state(self, row: AssistantToken) -> str:
        if row.revoked_at is not None:
            return "revoked"
        if datetime.fromisoformat(row.expires_at) <= self.clock():
            return "expired"
        return "active"

    def _view(self, row: AssistantToken) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "organization_id": row.organization_id,
            "status": self._state(row),
            "created_at": row.created_at,
            "expires_at": row.expires_at,
            "revoked_at": row.revoked_at,
            "last_used_at": row.last_used_at,
        }

    # ---- a call with a token --------------------------------------------------------------
    def authenticate(
        self, token: str, method: str, path: str, client: str | None
    ) -> AssistantGrant:
        """The grant of a live token for an allowed route. One message for unknown, expired and revoked tokens."""
        now = self.clock()
        with self.factory.begin() as session:
            row = session.scalars(
                select(AssistantToken).where(
                    AssistantToken.secret_hash == _digest(token)
                )
            ).first()
            state = "unknown" if row is None else self._state(row)
            user = session.get(User, row.user_id) if row else None
            if state == "active" and (user is None or user.deleted_at is not None):
                state = "user_deleted"
            grant = (
                AssistantGrant(row.id, row.name, row.user_id, row.organization_id)
                if row
                else None
            )
            if (
                row is not None
                and state == "active"
                and (
                    row.last_used_at is None
                    or now - datetime.fromisoformat(row.last_used_at)
                    >= timedelta(seconds=TOUCH_SECONDS)
                )
            ):
                row.last_used_at = now.isoformat()
        if grant is None or state != "active":
            wait = self.limiter.check(client or "?")  # also bounds the audit entries
            if wait is not None:
                raise CADError(
                    ErrorCode.RATE_LIMITED,
                    "Too many attempts. Try again later.",
                    retryable=True,
                    details={"retry_after_seconds": int(wait) + 1},
                )
            record_event(
                self.factory,
                "assistant_token_rejected",
                user_id=grant.user_id if grant else None,
                client=client,
                reason=state,
                **({"assistant_id": grant.token_id} if grant else {}),
            )
            raise CADError(
                ErrorCode.AUTHENTICATION_REQUIRED,
                BAD_TOKEN,
                details={"reason": "assistant_token"},
            )
        if not route_allowed(method, path):
            record_event(
                self.factory,
                "permission_denied",
                user_id=grant.user_id,
                client=client,
                assistant_id=grant.token_id,
                method=method[:16],
                path=path[:200],
            )
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "An assistant can propose, answer and read. A person does this in the web app.",
                details={"reason": "assistant"},
            )
        return grant
