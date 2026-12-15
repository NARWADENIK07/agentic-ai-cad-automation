"""Audit trail (F10). ``AuditSink`` is the interface; F11 adds a database sink.

Every plan, approval, operation attempt, validation and artifact is recorded as an
``AuditEvent``. Events hold ids, statuses, counts and the plan itself, never model
prompts or secrets (values pass through ``redact``).
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from common.ids import IdPrefix, new_id
from common.logging import redact

AUDIT_KINDS = (
    "plan_created",
    "policy_decided",
    "approval_requested",
    "approval_decided",
    "operation_attempt",
    "validation",
    "recovery_decision",
    "artifact",
    "revision_promoted",
    "run_finished",
)


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str = Field(default_factory=lambda: new_id(IdPrefix.AUDIT))
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    request_id: str
    kind: str
    actor: str
    data: dict[str, Any] = Field(default_factory=dict)


class AuditSink(Protocol):
    def record(
        self, request_id: str, kind: str, actor: str, data: dict[str, Any]
    ) -> AuditEvent: ...

    def events(self, request_id: str | None = None) -> list[AuditEvent]: ...


def _event(request_id: str, kind: str, actor: str, data: dict[str, Any]) -> AuditEvent:
    return AuditEvent(
        request_id=request_id,
        kind=kind,
        actor=actor,
        data=redact(json.loads(json.dumps(data, default=str))),
    )


class InMemoryAuditSink:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []
        self._lock = threading.Lock()

    def record(
        self, request_id: str, kind: str, actor: str, data: dict[str, Any]
    ) -> AuditEvent:
        event = _event(request_id, kind, actor, data)
        with self._lock:
            self._events.append(event)
        return event

    def events(self, request_id: str | None = None) -> list[AuditEvent]:
        with self._lock:
            return [e for e in self._events if request_id in (None, e.request_id)]


class FileAuditSink:
    """Append-only JSON lines file. One line per event; never rewritten."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(
        self, request_id: str, kind: str, actor: str, data: dict[str, Any]
    ) -> AuditEvent:
        event = _event(request_id, kind, actor, data)
        line = event.model_dump_json() + "\n"
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return event

    def events(self, request_id: str | None = None) -> list[AuditEvent]:
        if not self.path.is_file():
            return []
        out = [
            AuditEvent.model_validate_json(line)
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        return [e for e in out if request_id in (None, e.request_id)]
