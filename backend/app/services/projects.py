"""Project service (F12). Authorization lives here: every call checks membership."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import Membership, Project
from backend.app.repositories import ProjectRepository
from backend.app.repositories.base import Scope
from backend.app.services.pagination import Page, paginate
from common.errors import CADError, ErrorCode


def project_view(row: Project) -> dict[str, Any]:
    return {"id": row.id, "organization_id": row.organization_id, "name": row.name,
            "description": row.description, "created_at": row.created_at}


class ProjectService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor

    def scope(self, project_id: str) -> Scope:
        """Membership-checked scope; ``NOT_FOUND`` for a project the actor cannot see."""
        with self.runtime.session_factory() as session:
            return ProjectRepository(session, self.actor).scope_for(project_id)

    def list(self, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        with self.runtime.session_factory() as session:
            rows = ProjectRepository(session, self.actor).list()
            return paginate([project_view(r) for r in rows], lambda r: r["id"], limit, cursor)

    def get(self, project_id: str) -> dict[str, Any]:
        with self.runtime.session_factory() as session:
            return project_view(ProjectRepository(session, self.actor).get(project_id))

    def create(self, name: str, description: str = "", organization_id: str | None = None) -> dict[str, Any]:
        with self.runtime.session_factory.begin() as session:
            org = organization_id or session.scalars(
                select(Membership.organization_id).where(Membership.user_id == self.actor).order_by(Membership.id)).first()
            if org is None:
                raise CADError(ErrorCode.PERMISSION_DENIED, "You do not belong to an organization.")
            return project_view(ProjectRepository(session, self.actor).create(org, name.strip(), description))
