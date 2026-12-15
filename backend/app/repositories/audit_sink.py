"""Database ``AuditSink`` (F11). Same interface as the in-memory and file sinks.

Each event is written to ``audit_logs`` and, where it carries run data, also to the typed
tables: ``plan_created`` -> ``execution_plans``, ``approval_decided`` -> ``approvals``,
``operation_attempt`` -> ``cad_operations``, ``validation`` -> ``validation_reports``.
One event is one transaction, so the audit row and its projection commit together.
A failure to write raises (an unaudited action must not look successful).
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from agent_core.audit import AuditEvent
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import (
    ApprovalRepository,
    AuditRepository,
    OperationRepository,
    PlanRepository,
    ValidationReportRepository,
)
from common.logging import redact


class DbAuditSink:
    def __init__(self, session_factory: sessionmaker[Session], scope: Scope) -> None:
        self._factory = session_factory
        self.scope = scope

    def record(
        self, request_id: str, kind: str, actor: str, data: dict[str, Any]
    ) -> AuditEvent:
        event = AuditEvent(
            request_id=request_id,
            kind=kind,
            actor=actor,
            data=redact(json.loads(json.dumps(data, default=str))),
        )
        with self._factory.begin() as session:
            AuditRepository(session, self.scope).add(
                event.audit_id, request_id, kind, actor, event.data, event.timestamp
            )
            self._project(session, event)
        return event

    def _project(self, session: Session, event: AuditEvent) -> None:
        data, rid = event.data, event.request_id
        if (
            event.kind == "plan_created"
            and data.get("plan_id")
            and isinstance(data.get("plan"), dict)
        ):
            PlanRepository(session, self.scope).add(
                data["plan_id"], rid, str(data.get("plan_hash", "")), data["plan"]
            )
        elif event.kind == "approval_decided":
            ApprovalRepository(session, self.scope).add(
                rid,
                str(data.get("plan_hash", "")),
                str(data.get("decision", "")),
                event.actor,
                str(data.get("reason", "")),
            )
        elif event.kind == "operation_attempt" and data.get("operation_id"):
            OperationRepository(session, self.scope).add(rid, data)
        elif event.kind == "validation" and data.get("status") in (
            "pass",
            "warn",
            "fail",
        ):
            ValidationReportRepository(session, self.scope).add(
                rid, data["status"], data
            )

    def events(self, request_id: str | None = None) -> list[AuditEvent]:
        with self._factory() as session:
            rows = AuditRepository(session, self.scope).for_request(request_id)
            return [
                AuditEvent(
                    audit_id=r.id,
                    timestamp=r.timestamp,
                    request_id=r.request_id,
                    kind=r.kind,
                    actor=r.actor,
                    data=r.data,
                )
                for r in rows
            ]
