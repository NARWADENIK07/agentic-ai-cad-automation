"""``Idempotency-Key`` handling for request and job creation (C11, ADR D-023).

``run_once`` executes ``create`` at most once per ``(project, scope, key)``. A repeat with
the same body returns the stored response (``replayed=True``); the same key with a
different body is a ``CONFLICT`` (the client reused a key by mistake). Without a key the
call is simply executed.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.models import IdempotencyRecord
from common.errors import CADError, ErrorCode

KEY_RE = re.compile(r"[A-Za-z0-9._:-]{1,128}")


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
) -> tuple[dict[str, Any], bool]:
    """Return ``(response, replayed)``. ``create`` returns ``(resource_id, response)``."""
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

    def replay(row: IdempotencyRecord) -> tuple[dict[str, Any], bool]:
        if row.fingerprint != fp:
            raise CADError(
                ErrorCode.CONFLICT,
                "This Idempotency-Key was already used with a different request.",
            )
        return row.response, True

    if (row := stored()) is not None:
        return replay(row)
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
