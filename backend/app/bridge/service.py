"""Pairing, devices and sessions of the local CAD bridge (F19, ADR D-030). Database and rules only.

* A pairing code is single use and short lived; only its SHA-256 is stored.
* A device secret (30 days) is reusable for every reconnect until it expires or is revoked; only its SHA-256 is stored.
* Every security outcome is written to ``auth_events``; never a code, secret or grant.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.app.auth.limiter import RateLimiter
from backend.app.auth.service import record_event
from backend.app.database.models import BridgeDevice, BridgePairing, BridgeSession
from common.errors import CADError, ErrorCode

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0 O 1 I L
CODE_LENGTH = 8
PAIRING_TTL_SECONDS = 10 * 60
DEVICE_TTL_SECONDS = 30 * 24 * 3600
MAX_OPEN_CODES = 5
SECRET_PREFIX = "cbs_"
BAD_CODE = "The pairing code is invalid or expired."
BAD_SECRET = "The bridge credentials are not valid."


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def display_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


class BridgeService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] | None = None,
        attempts: int = 10,
        window_seconds: float = 60.0,
        global_attempts: int = 60,
    ) -> None:
        self.factory = factory
        self.clock = clock or (lambda: datetime.now(UTC))
        self.limiter = RateLimiter(attempts, window_seconds)
        self.global_limiter = RateLimiter(global_attempts, window_seconds)

    def _iso(self, moment: datetime | None = None) -> str:
        return (moment or self.clock()).isoformat()

    def _limit(self, route: str, client: str | None) -> None:
        wait = self.limiter.check(f"{route}|{client or '?'}")
        if wait is None:
            wait = self.global_limiter.check(route)
        if wait is not None:
            record_event(self.factory, "rate_limited", client=client, route=route)
            raise CADError(
                ErrorCode.RATE_LIMITED,
                "Too many attempts. Try again later.",
                retryable=True,
                details={"retry_after_seconds": int(wait) + 1},
            )

    # ---- pairing ----------------------------------------------------------------------
    def create_pairing(self, user_id: str, client: str | None = None) -> dict[str, Any]:
        now = self.clock()
        with self.factory.begin() as session:
            open_codes = session.scalar(
                select(func.count())
                .select_from(BridgePairing)
                .where(
                    BridgePairing.user_id == user_id,
                    BridgePairing.used_at.is_(None),
                    BridgePairing.expires_at > self._iso(now),
                )
            )
            if (open_codes or 0) >= MAX_OPEN_CODES:
                raise CADError(
                    ErrorCode.RATE_LIMITED,
                    "Too many open pairing codes. Use or wait for one to expire.",
                    retryable=True,
                    details={"retry_after_seconds": PAIRING_TTL_SECONDS},
                )
            code = new_code()
            expires = now + timedelta(seconds=PAIRING_TTL_SECONDS)
            session.add(
                BridgePairing(
                    id=uuid.uuid4().hex,
                    user_id=user_id,
                    code_hash=_digest(code),
                    created_at=self._iso(now),
                    expires_at=self._iso(expires),
                )
            )
        record_event(
            self.factory, "bridge_pairing_created", user_id=user_id, client=client
        )
        return {
            "code": display_code(code),
            "expires_at": self._iso(expires),
            "expires_in_seconds": PAIRING_TTL_SECONDS,
        }

    def pair(
        self, code: str, name: str, platform: str, client: str | None
    ) -> dict[str, Any]:
        """Exchange a pairing code for a device secret. One generic failure for unknown, used and expired codes."""
        self._limit("bridge_pair", client)
        digest = _digest(normalize_code(code))
        now = self.clock()
        with self.factory.begin() as session:
            row = session.scalars(
                select(BridgePairing).where(BridgePairing.code_hash == digest)
            ).first()
            reason = (
                "unknown"
                if row is None
                else "used"
                if row.used_at is not None
                else "expired"
                if _parse(row.expires_at) <= now
                else None
            )
            if row is None or reason is not None:
                pass
            else:
                device_id = "brg_" + uuid.uuid4().hex[:24]
                claimed = session.execute(
                    update(BridgePairing)
                    .where(BridgePairing.id == row.id, BridgePairing.used_at.is_(None))
                    .values(used_at=self._iso(now), device_id=device_id)
                ).rowcount
                if claimed != 1:  # lost a race with another use of the same code
                    reason = "used"
                else:
                    secret = SECRET_PREFIX + secrets.token_urlsafe(32)
                    expires = now + timedelta(seconds=DEVICE_TTL_SECONDS)
                    session.add(
                        BridgeDevice(
                            id=device_id,
                            user_id=row.user_id,
                            name=name[:80],
                            platform=platform[:40],
                            secret_hash=_digest(secret),
                            created_at=self._iso(now),
                            expires_at=self._iso(expires),
                            info={},
                        )
                    )
                    user_id = row.user_id
        if reason is not None:
            record_event(
                self.factory, "bridge_pair_failed", client=client, reason=reason
            )
            raise CADError(
                ErrorCode.AUTHENTICATION_REQUIRED,
                BAD_CODE,
                details={"reason": "pairing_code"},
            )
        record_event(
            self.factory,
            "bridge_paired",
            user_id=user_id,
            client=client,
            device_id=device_id,
        )
        return {
            "device_id": device_id,
            "device_secret": secret,
            "expires_at": self._iso(expires),
        }

    # ---- connection -------------------------------------------------------------------
    def authenticate_device(self, secret: str, client: str | None) -> dict[str, Any]:
        """The device behind a secret, or ``AUTHENTICATION_REQUIRED``. The secret is reusable until it expires or is revoked."""
        self._limit("bridge_connect", client)
        digest = _digest(secret)
        now = self.clock()
        with self.factory() as session:
            row = session.scalars(
                select(BridgeDevice).where(BridgeDevice.secret_hash == digest)
            ).first()
            reason = (
                "unknown"
                if row is None
                else "revoked"
                if row.revoked_at
                else "expired"
                if _parse(row.expires_at) <= now
                else None
            )
            device = (
                None
                if row is None
                else {"id": row.id, "user_id": row.user_id, "name": row.name}
            )
        if reason is not None or device is None:
            record_event(
                self.factory, "bridge_connect_failed", client=client, reason=reason
            )
            raise CADError(
                ErrorCode.AUTHENTICATION_REQUIRED,
                BAD_SECRET,
                details={"reason": "bridge_secret"},
            )
        return device

    def is_active(self, device_id: str) -> bool:
        with self.factory() as session:
            row = session.get(BridgeDevice, device_id)
            return (
                row is not None
                and row.revoked_at is None
                and _parse(row.expires_at) > self.clock()
            )

    def start_session(
        self, device: dict[str, Any], client: str | None, info: dict[str, Any]
    ) -> str:
        now = self._iso()
        session_id = uuid.uuid4().hex
        with self.factory.begin() as session:
            session.add(
                BridgeSession(
                    id=session_id,
                    device_id=device["id"],
                    user_id=device["user_id"],
                    client=(client or "")[:64] or None,
                    started_at=now,
                )
            )
            row = session.get(BridgeDevice, device["id"])
            if row is not None:
                row.last_seen_at, row.info = now, info
        record_event(
            self.factory,
            "bridge_connected",
            user_id=device["user_id"],
            client=client,
            device_id=device["id"],
            session_id=session_id,
        )
        return session_id

    def touch(self, device_id: str) -> None:
        with self.factory.begin() as session:
            row = session.get(BridgeDevice, device_id)
            if row is not None:
                row.last_seen_at = self._iso()

    def end_session(
        self, session_id: str, user_id: str, device_id: str, reason: str
    ) -> None:
        with self.factory.begin() as session:
            row = session.get(BridgeSession, session_id)
            if row is None or row.ended_at is not None:
                return
            row.ended_at, row.end_reason = self._iso(), reason[:40]
        record_event(
            self.factory,
            "bridge_disconnected",
            user_id=user_id,
            device_id=device_id,
            session_id=session_id,
            reason=reason[:40],
        )

    def reject(
        self,
        user_id: str,
        device_id: str | None,
        client: str | None,
        reason: str,
        type_name: str,
    ) -> None:
        """Audit a rejected frame: its type name (truncated) and reason, never its content."""
        record_event(
            self.factory,
            "bridge_message_rejected",
            user_id=user_id or None,
            client=client,
            device_id=device_id,
            reason=reason[:40],
            message_type=type_name[:40],
        )

    def denied(self, user_id: str, device_id: str | None, reason: str) -> None:
        record_event(
            self.factory,
            "bridge_grant_denied",
            user_id=user_id,
            device_id=device_id,
            reason=reason[:40],
        )

    # ---- the user's own devices -------------------------------------------------------
    def _device_view(self, row: BridgeDevice, online: set[str]) -> dict[str, Any]:
        status = (
            "revoked"
            if row.revoked_at
            else "expired"
            if _parse(row.expires_at) <= self.clock()
            else "online"
            if row.id in online
            else "offline"
        )
        info = row.info or {}
        return {
            "id": row.id,
            "name": row.name,
            "platform": row.platform,
            "status": status,
            "created_at": row.created_at,
            "expires_at": row.expires_at,
            "last_seen_at": row.last_seen_at,
            "revoked_at": row.revoked_at,
            "bridge_version": info.get("bridge_version"),
            "adapter_id": info.get("adapter_id"),
            "cad_version": info.get("cad_version"),
        }

    def list_devices(self, user_id: str, online: set[str]) -> list[dict[str, Any]]:
        with self.factory() as session:
            rows = session.scalars(
                select(BridgeDevice)
                .where(BridgeDevice.user_id == user_id)
                .order_by(BridgeDevice.created_at.desc())
            ).all()
            return [self._device_view(row, online) for row in rows]

    def get_device(self, user_id: str, device_id: str) -> BridgeDevice:
        """The user's own device. Someone else's device looks nonexistent."""
        with self.factory() as session:
            row = session.get(BridgeDevice, device_id)
            if row is None or row.user_id != user_id:
                raise CADError(ErrorCode.NOT_FOUND, "No such bridge device.")
            session.expunge(row)
            return row

    def revoke(self, user_id: str, device_id: str) -> None:
        with self.factory.begin() as session:
            row = session.get(BridgeDevice, device_id)
            if row is None or row.user_id != user_id:
                raise CADError(ErrorCode.NOT_FOUND, "No such bridge device.")
            if row.revoked_at is None:
                row.revoked_at = self._iso()
        record_event(
            self.factory, "bridge_revoked", user_id=user_id, device_id=device_id
        )

    def list_sessions(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.factory() as session:
            rows = session.scalars(
                select(BridgeSession)
                .where(BridgeSession.user_id == user_id)
                .order_by(BridgeSession.started_at.desc())
                .limit(limit)
            ).all()
            return [
                {
                    "id": r.id,
                    "device_id": r.device_id,
                    "started_at": r.started_at,
                    "ended_at": r.ended_at,
                    "end_reason": r.end_reason,
                }
                for r in rows
            ]
