"""Authentication use cases (F14): register, sign in, refresh, sign out, authenticate a token.

Every outcome that matters for security is written to ``auth_events`` (never a password or token).
Failures that reveal whether an account exists use one message: "Email or password is wrong."
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.auth import passwords, tokens
from backend.app.auth.limiter import RateLimiter
from backend.app.database.base import utc_now
from backend.app.database.models import (
    AuthEvent,
    AuthSession,
    Membership,
    Organization,
    User,
)
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")
BAD_LOGIN = "Email or password is wrong."


@dataclass(frozen=True)
class AuthSettings:
    secret: str
    access_ttl_seconds: int = 15 * 60
    refresh_ttl_seconds: int = 30 * 24 * 3600
    registration_open: bool = True
    rate_limit: int = 10
    rate_window_seconds: float = 60.0


@dataclass(frozen=True)
class Session_:
    """What sign-in and refresh return. Tokens appear only here and in the HTTP response."""

    access_token: str
    refresh_token: str
    expires_in: int
    user_id: str


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def record_event(
    factory: sessionmaker[Session],
    kind: str,
    *,
    user_id: str | None = None,
    project_id: str | None = None,
    client: str | None = None,
    **data: Any,
) -> None:
    """Append one security event in its own transaction (so it survives a rolled-back caller)."""
    with factory.begin() as session:
        session.add(
            AuthEvent(
                id=new_id(IdPrefix.AUDIT),
                kind=kind,
                user_id=user_id,
                on_project=project_id,
                client=(client or "")[:64] or None,
                data=data,
            )
        )


class AuthService:
    def __init__(self, factory: sessionmaker[Session], settings: AuthSettings) -> None:
        if len(settings.secret.encode()) < tokens.MIN_SECRET_BYTES:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "The token signing secret is too short.",
                details={"reason": "auth_secret"},
            )
        self.factory, self.settings = factory, settings
        self.limiter = RateLimiter(settings.rate_limit, settings.rate_window_seconds)

    # ---- helpers ----------------------------------------------------------------------
    def _limit(self, route: str, client: str | None, extra: str = "") -> None:
        for key in (
            f"{route}|ip|{client or '?'}",
            *([f"{route}|id|{extra}"] if extra else []),
        ):
            wait = self.limiter.check(key)
            if wait is not None:
                record_event(self.factory, "rate_limited", client=client, route=route)
                raise CADError(
                    ErrorCode.RATE_LIMITED,
                    "Too many attempts. Try again later.",
                    retryable=True,
                    details={"retry_after_seconds": int(wait) + 1},
                )

    def _open_session(self, session: Session, user_id: str) -> Session_:
        refresh = tokens.new_refresh_token()
        row = AuthSession(
            id=uuid.uuid4().hex,
            user_id=user_id,
            refresh_hash=tokens.digest(refresh),
            expires_at=_iso(
                _now() + timedelta(seconds=self.settings.refresh_ttl_seconds)
            ),
        )
        session.add(row)
        session.flush()
        return self._pair(row.id, user_id, refresh)

    def _pair(self, session_id: str, user_id: str, refresh: str) -> Session_:
        access = tokens.issue_access_token(
            self.settings.secret, user_id, session_id, self.settings.access_ttl_seconds
        )
        return Session_(access, refresh, self.settings.access_ttl_seconds, user_id)

    # ---- use cases --------------------------------------------------------------------
    def register(
        self, email: str, password: str, display_name: str, client: str | None
    ) -> dict[str, Any]:
        """Create a user with a personal organization (the user is its owner). Does not sign in."""
        if not self.settings.registration_open:
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "Registration is closed.",
                details={"reason": "registration_closed"},
            )
        self._limit("register", client)
        email = email.strip().lower()
        if not EMAIL_RE.match(email):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "The email address is not valid.",
                details={"field": "email"},
            )
        if (
            not passwords.MIN_PASSWORD_LENGTH
            <= len(password)
            <= passwords.MAX_PASSWORD_LENGTH
        ):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"The password must be {passwords.MIN_PASSWORD_LENGTH}-{passwords.MAX_PASSWORD_LENGTH} characters.",
                details={"field": "password"},
            )
        digest = passwords.hash_password(password)
        try:
            with self.factory.begin() as session:
                user = User(
                    id=new_id(IdPrefix.USER),
                    email=email,
                    display_name=display_name.strip()[:200],
                    password_hash=digest,
                )
                session.add(user)
                session.flush()
                org = Organization(
                    id=new_id(IdPrefix.ORGANIZATION),
                    name=(display_name.strip() or email)[:190] + " (personal)",
                )
                session.add(org)
                session.flush()
                session.add(
                    Membership(organization_id=org.id, user_id=user.id, role="owner")
                )
                user_id, org_id = user.id, org.id
        except IntegrityError:
            record_event(
                self.factory, "register_rejected", client=client, reason="email_taken"
            )
            raise CADError(
                ErrorCode.CONFLICT,
                "An account with this email already exists.",
                details={"field": "email"},
            ) from None
        record_event(self.factory, "register", user_id=user_id, client=client)
        return {"user_id": user_id, "organization_id": org_id, "email": email}

    def login(self, email: str, password: str, client: str | None) -> Session_:
        email = email.strip().lower()
        self._limit("login", client, extra=email)
        with self.factory.begin() as session:
            user = session.scalars(
                select(User).where(User.email == email, User.deleted_at.is_(None))
            ).first()
            ok = passwords.verify_password(
                user.password_hash if user else None, password
            )
            if not ok or user is None:
                failed = user.id if user else None
            else:
                if user.password_hash and passwords.needs_rehash(user.password_hash):
                    user.password_hash = passwords.hash_password(password)
                result = self._open_session(session, user.id)
                failed = None
        if failed is not None or not ok:
            record_event(self.factory, "login_failed", user_id=failed, client=client)
            raise CADError(ErrorCode.AUTHENTICATION_REQUIRED, BAD_LOGIN)
        record_event(self.factory, "login", user_id=result.user_id, client=client)
        return result

    def refresh(self, refresh_token: str, client: str | None) -> Session_:
        """Rotate: the presented token is replaced. Presenting an already replaced token revokes the session."""
        self._limit("refresh", client)
        presented = tokens.digest(refresh_token)
        reuse: str | None = None
        with self.factory.begin() as session:
            row = session.scalars(
                select(AuthSession).where(AuthSession.refresh_hash == presented)
            ).first()
            if row is None:
                stale = session.scalars(
                    select(AuthSession).where(
                        AuthSession.previous_refresh_hash == presented
                    )
                ).first()
                if stale is not None and stale.revoked_at is None:
                    stale.revoked_at, stale.revoked_reason = utc_now(), "refresh_reuse"
                    reuse = stale.user_id
            elif row.revoked_at is None and row.expires_at > _iso(_now()):
                new_refresh = tokens.new_refresh_token()
                row.previous_refresh_hash, row.refresh_hash = (
                    presented,
                    tokens.digest(new_refresh),
                )
                row.last_used_at = utc_now()
                return self._pair(row.id, row.user_id, new_refresh)
        if reuse:
            record_event(self.factory, "refresh_reuse", user_id=reuse, client=client)
        else:
            record_event(self.factory, "refresh_rejected", client=client)
        raise CADError(
            ErrorCode.AUTHENTICATION_REQUIRED, "The refresh token is not valid."
        )

    def logout(self, session_id: str, user_id: str, client: str | None) -> None:
        with self.factory.begin() as session:
            session.execute(
                update(AuthSession)
                .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
                .values(revoked_at=utc_now(), revoked_reason="logout")
            )
        record_event(self.factory, "logout", user_id=user_id, client=client)

    def profile(self, user_id: str, mode: str) -> dict[str, Any]:
        """The user and the organizations (with roles) they belong to."""
        with self.factory() as session:
            user = session.get(User, user_id)
            if user is None or user.deleted_at is not None:
                raise CADError(
                    ErrorCode.AUTHENTICATION_REQUIRED, "Sign in to continue."
                )
            members = session.scalars(
                select(Membership)
                .where(Membership.user_id == user_id)
                .order_by(Membership.id)
            )
            return {
                "id": user.id,
                "email": user.email,
                "display_name": user.display_name,
                "mode": mode,
                "organizations": [
                    {"id": m.organization_id, "role": m.role} for m in members
                ],
            }

    def authenticate(self, token: str) -> tokens.AccessClaims:
        """Claims of a valid access token whose session is live and whose user exists. Else ``AUTHENTICATION_REQUIRED``."""
        claims = (
            tokens.read_access_token(self.settings.secret, token) if token else None
        )
        if claims is not None:
            with self.factory() as session:
                row = session.get(AuthSession, claims.session_id)
                user = session.get(User, claims.user_id)
                if (
                    row is not None
                    and row.user_id == claims.user_id
                    and row.revoked_at is None
                    and row.expires_at > _iso(_now())
                    and user is not None
                    and user.deleted_at is None
                ):
                    return claims
        raise CADError(ErrorCode.AUTHENTICATION_REQUIRED, "Sign in to continue.")
