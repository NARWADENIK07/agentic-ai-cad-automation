"""Audit log read (F18). Redacted rows of one project, newest first."""

from __future__ import annotations

from typing import Any

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.runs import AuditRepository
from backend.app.services.pagination import Page, check_limit
from backend.app.services.projects import ProjectService
from common.logging import redact


class AuditService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def list(
        self,
        project_id: str,
        limit: int,
        cursor: str | None,
        *,
        kind: str | None = None,
        actor: str | None = None,
        request_id: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> Page[dict[str, Any]]:
        check_limit(limit)
        scope = self.projects.scope(project_id, Action.AUDIT_READ)
        with self.runtime.session_factory() as session:
            rows = AuditRepository(session, scope).search(
                kind=kind, actor=actor, request_id=request_id, since=since, until=until
            )
            views = [
                {
                    "id": r.id,
                    "timestamp": r.timestamp,
                    "kind": r.kind,
                    "actor": r.actor,
                    "request_id": r.request_id or None,
                    "data": redact(r.data or {}),
                }
                for r in rows
            ]
        # newest first: the cursor is the position key "timestamp|id", descending
        keyed = [(f"{v['timestamp']}|{v['id']}", v) for v in views]
        remaining = [v for k, v in keyed if cursor is None or k < cursor]
        window = remaining[:limit]
        more = len(remaining) > limit
        last = (
            f"{window[-1]['timestamp']}|{window[-1]['id']}" if more and window else None
        )
        return Page[dict[str, Any]](items=window, next_cursor=last)
