"""``Idempotency-Key`` handling for request and job creation (C11, ADR D-023).

``run_once`` executes ``create`` at most once per ``(project, scope, key)``. A repeat with
the same body returns the stored response (``replayed=True``); the same key with a
different body is a ``CONFLICT`` (the client reused a key by mistake). Without a key the
call is simply executed.

``scope`` is a fixed word for the kind of action (the column is ``VARCHAR(32)``, and only PostgreSQL checks it).
Names and other user values belong into ``body``. A long scope is refused before ``create`` runs, because the
record is written after it.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.models import IdempotencyRecord
from common.errors import CADError, ErrorCode

KEY_RE = re.compile(r"[A-Za-z0-9._:-]{1,128}")
SCOPE_LENGTH: int = IdempotencyRecord.__table__.c.scope.type.length  # type: ignore[attr-defined]


@dataclass(frozen=True)
class OldScope:
    """How an action stored its keys before its scope was fixed: ``prefix`` plus a name, and the body of then."""

    prefix: str
    name: str
    body: Any

    @property
    def scope(self) -> str:
        return self.prefix + self.name


def check_key(key: str | None) -> str | None:
    if key is None:
        return None
    if not KEY_RE.fullmatch(key):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "Idempotency-Key must be 1-128 letters, digits or . _ : -",
            details={"field": "Idempotency-Key"},
        )
    return key


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, default=str).encode()
    ).hexdigest()


def run_once(
    factory: sessionmaker[Session],
    project_id: str,
    scope: str,
    key: str | None,
    body: Any,
    create: Callable[[], tuple[str, dict[str, Any]]],
    old: OldScope | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return ``(response, replayed)``. ``create`` returns ``(resource_id, response)``.

    With ``old``, a key stored under the old scope still counts: the same request is replayed, and any other use
    of the key is a ``CONFLICT``.
    """
    if len(scope) > SCOPE_LENGTH:
        raise ValueError(f"idempotency scope longer than {SCOPE_LENGTH}: {scope!r}")
    key = check_key(key)
    if key is None:
        return create()[1], False
    fp = fingerprint(scope, body)

    def stored() -> IdempotencyRecord | None:
        with factory() as session:
            return session.scalars(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.project_id == project_id,
                    IdempotencyRecord.scope == scope,
                    IdempotencyRecord.key == key,
                )
            ).first()

    def stored_before() -> IdempotencyRecord | None:
        """The row of the old scope: the one of this name, else of any other name."""
        if old is None:
            return None
        with factory() as session:
            rows = session.scalars(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.project_id == project_id,
                    IdempotencyRecord.scope.startswith(old.prefix, autoescape=True),
                    IdempotencyRecord.key == key,
                )
                .order_by(IdempotencyRecord.id)
            ).all()
        return next((r for r in rows if r.scope == old.scope), next(iter(rows), None))

    def replay(
        row: IdempotencyRecord, expected: str = fp
    ) -> tuple[dict[str, Any], bool]:
        if row.fingerprint != expected:
            raise CADError(
                ErrorCode.CONFLICT,
                "This Idempotency-Key was already used with a different request.",
            )
        return row.response, True

    if (row := stored()) is not None:
        return replay(row)
    if old is not None and (row := stored_before()) is not None:
        return replay(row, fingerprint(old.scope, old.body))
    resource_id, response = create()
    try:
        with factory.begin() as session:
            session.add(
                IdempotencyRecord(
                    project_id=project_id,
                    scope=scope,
                    key=key,
                    fingerprint=fp,
                    resource_id=resource_id,
                    response=response,
                )
            )
    except IntegrityError:  # a concurrent call with the same key won the race
        if (row := stored()) is not None:
            return replay(row)
        raise
    return response, False
