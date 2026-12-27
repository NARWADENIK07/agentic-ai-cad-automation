"""Project service (F12). Authorization lives here: every call checks membership."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from backend.app.auth.permissions import Action, AssistantGrant
from backend.app.auth.service import record_event
from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import Membership, Project
from backend.app.repositories import ProjectRepository
from backend.app.repositories.base import Scope
from backend.app.services.pagination import Page, paginate
from common.errors import CADError, ErrorCode


def project_view(row: Project, role: str | None = None) -> dict[str, Any]:
    """``role`` is the caller's role in the project's organization (F18); the UI uses it only to hide actions."""
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "name": row.name,
        "description": row.description,
        "created_at": row.created_at,
        "role": role,
    }


class ProjectService:
    def __init__(
        self,
        runtime: ApiRuntime,
        actor: str,
        assistant: AssistantGrant | None = None,
    ) -> None:
        self.runtime, self.actor = runtime, actor
        self.assistant = assistant

    def scope(self, project_id: str, action: Action) -> Scope:
        """Membership- and role-checked scope. ``NOT_FOUND`` for a project the actor cannot see,
        ``PERMISSION_DENIED`` (audited) when the role does not allow ``action``."""
        try:
            with self.runtime.session_factory() as session:
                return ProjectRepository(session, self.actor, self.assistant).scope_for(
                    project_id, action
                )
        except CADError as exc:
            if exc.code is ErrorCode.PERMISSION_DENIED:
                record_event(
                    self.runtime.session_factory,
                    "permission_denied",
                    user_id=self.actor,
                    project_id=project_id,
                    action=action.value,
                    role=exc.details.get("role"),
                    **(
                        {"assistant_id": self.assistant.token_id}
                        if self.assistant
                        else {}
                    ),
                )
            raise

    def list(self, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        with self.runtime.session_factory() as session:
            repo = ProjectRepository(session, self.actor, self.assistant)
            roles = dict(
                session.execute(
                    select(Membership.organization_id, Membership.role).where(
                        Membership.user_id == self.actor
                    )
                ).all()
            )
            return paginate(
                [project_view(r, roles.get(r.organization_id)) for r in repo.list()],
                lambda r: r["id"],
                limit,
                cursor,
            )

    def get(self, project_id: str) -> dict[str, Any]:
        self.scope(project_id, Action.PROJECT_READ)
        with self.runtime.session_factory() as session:
            repo = ProjectRepository(session, self.actor, self.assistant)
            view = project_view(repo.get(project_id), repo.role_in(project_id))
        from backend.app.services.model_access import (
            project_model,  # local: that module imports this one
        )

        return {**view, "model": project_model(self.runtime, project_id)}

    def create(
        self, name: str, description: str = "", organization_id: str | None = None
    ) -> dict[str, Any]:
        try:
            return self._create(name, description, organization_id)
        except CADError as exc:
            if exc.code is ErrorCode.PERMISSION_DENIED:
                record_event(
                    self.runtime.session_factory,
                    "permission_denied",
                    user_id=self.actor,
                    action=Action.PROJECT_CREATE.value,
                    organization_id=organization_id,
                )
            raise

    def _create(
        self, name: str, description: str, organization_id: str | None
    ) -> dict[str, Any]:
        with self.runtime.session_factory.begin() as session:
            org = (
                organization_id
                or session.scalars(
                    select(Membership.organization_id)
                    .where(Membership.user_id == self.actor)
                    .order_by(Membership.id)
                ).first()
            )
            if org is None:
                raise CADError(
                    ErrorCode.PERMISSION_DENIED, "You do not belong to an organization."
                )
            row = ProjectRepository(session, self.actor, self.assistant).create(
                org, name.strip(), description
            )
            return project_view(
                row,
                session.scalars(
                    select(Membership.role).where(
                        Membership.organization_id == org,
                        Membership.user_id == self.actor,
                    )
                ).first(),
            )
