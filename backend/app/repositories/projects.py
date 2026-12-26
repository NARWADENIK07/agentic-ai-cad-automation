"""Users, organizations, memberships and projects (the unscoped side of the schema).

``ProjectRepository`` is bound to an actor: it only sees projects of organizations the
actor belongs to, and it is the single place that turns ``(actor, project_id)`` into a
``Scope``. Authentication (who the actor really is) is F14; so is the role check: ``scope_for``
and ``create`` consult ``backend.app.auth.permissions`` with the actor's role in the project's
organization. A non-member gets ``NOT_FOUND`` (the project is invisible), a member whose role lacks
the action gets ``PERMISSION_DENIED``.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.permissions import (
    ASSISTANT_ACTIONS,
    Action,
    AssistantGrant,
    allows,
)
from backend.app.database.base import utc_now
from backend.app.database.models import Membership, Organization, Project, User
from backend.app.repositories.base import Scope, not_found
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id


class AccountRepository:
    """Create users and organizations. Not project-scoped; F14 puts authentication in front."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_user(self, email: str, display_name: str = "") -> User:
        user = User(
            id=new_id(IdPrefix.USER),
            email=email.strip().lower(),
            display_name=display_name,
        )
        self.session.add(user)
        self.session.flush()
        return user

    def create_organization(self, name: str, owner_user_id: str) -> Organization:
        org = Organization(id=new_id(IdPrefix.ORGANIZATION), name=name)
        self.session.add(org)
        self.session.flush()
        self.session.add(
            Membership(organization_id=org.id, user_id=owner_user_id, role="owner")
        )
        self.session.flush()
        return org

    def add_member(
        self, organization_id: str, user_id: str, role: str = "engineer"
    ) -> Membership:
        row = Membership(organization_id=organization_id, user_id=user_id, role=role)
        self.session.add(row)
        self.session.flush()
        return row


class ProjectRepository:
    def __init__(
        self, session: Session, actor: str, assistant: AssistantGrant | None = None
    ) -> None:
        if not actor:
            raise CADError(ErrorCode.INVALID_PARAMETERS, "An actor is required.")
        self.session = session
        self.actor = actor
        self.assistant = assistant  # F58: limits projects and actions further

    def _visible(self):
        member_orgs = select(Membership.organization_id).where(
            Membership.user_id == self.actor
        )
        query = select(Project).where(
            Project.organization_id.in_(member_orgs), Project.deleted_at.is_(None)
        )
        if self.assistant is not None:
            query = query.where(
                Project.organization_id == self.assistant.organization_id
            )
        return query

    def get(self, project_id: str) -> Project:
        row = self.session.scalars(
            self._visible().where(Project.id == project_id)
        ).first()
        if row is None:
            raise not_found("project", id=project_id)
        return row

    def list(self) -> list[Project]:
        return list(self.session.scalars(self._visible().order_by(Project.id)))

    def create(
        self,
        organization_id: str,
        name: str,
        description: str = "",
        retention_days: int | None = None,
    ) -> Project:
        role = self.session.scalars(
            select(Membership.role).where(
                Membership.organization_id == organization_id,
                Membership.user_id == self.actor,
            )
        ).first()
        if self.assistant is not None or not allows(role, Action.PROJECT_CREATE):
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "You cannot create projects in this organization.",
            )
        project = Project(
            id=new_id(IdPrefix.PROJECT),
            organization_id=organization_id,
            name=name,
            description=description,
            created_by=self.actor,
            retention_days=retention_days,
        )
        self.session.add(project)
        self.session.flush()
        return project

    def role_in(self, project_id: str) -> str:
        """The actor's role in the project's organization (``NOT_FOUND`` for a non-member)."""
        project = self.get(project_id)
        return self.session.scalars(
            select(Membership.role).where(
                Membership.organization_id == project.organization_id,
                Membership.user_id == self.actor,
            )
        ).one()

    def scope_for(self, project_id: str, action: Action) -> Scope:
        """The only way to get a ``Scope``: membership check, then the role check for ``action``. An assistant also needs
        the action in ``ASSISTANT_ACTIONS``."""
        role = self.role_in(project_id)
        if self.assistant is not None and action not in ASSISTANT_ACTIONS:
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "An assistant cannot do this. A person does it in the web app.",
                details={"action": action.value, "role": role, "reason": "assistant"},
            )
        if not allows(role, action):
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "Your role does not allow this action.",
                details={"action": action.value, "role": role},
            )
        return Scope(self.actor, project_id)

    def soft_delete(self, project_id: str) -> None:
        self.get(project_id).deleted_at = utc_now()
        self.session.flush()
