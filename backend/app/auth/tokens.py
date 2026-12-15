"""Access tokens (JWT, HS256 via PyJWT) and opaque refresh tokens.

* Access token: short lived, signed, carries ``sub`` (user id), ``sid`` (session id), ``iat``, ``exp``,
  ``typ=access``. It is only accepted while its session row is neither revoked nor expired, so logout
  takes effect at once.
* Refresh token: 32 random bytes (``secrets``), shown once; only its SHA-256 digest is stored.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

import jwt

ALGORITHM = "HS256"
ISSUER = "agentic-cad-studio"
MIN_SECRET_BYTES = 32


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    session_id: str
    expires_at: int


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_access_token(
    secret: str,
    user_id: str,
    session_id: str,
    ttl_seconds: int,
    now: float | None = None,
) -> str:
    issued = int(now if now is not None else time.time())
    return jwt.encode(
        {
            "iss": ISSUER,
            "sub": user_id,
            "sid": session_id,
            "typ": "access",
            "iat": issued,
            "exp": issued + ttl_seconds,
        },
        secret,
        algorithm=ALGORITHM,
    )


def read_access_token(secret: str, token: str) -> AccessClaims | None:
    """Claims of a valid, unexpired access token, else ``None`` (never raises on bad input)."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "sid"]},
        )
    except jwt.PyJWTError:
        return None
    if (
        claims.get("typ") != "access"
        or not isinstance(claims["sub"], str)
        or not isinstance(claims["sid"], str)
    ):
        return None
    return AccessClaims(claims["sub"], claims["sid"], int(claims["exp"]))
