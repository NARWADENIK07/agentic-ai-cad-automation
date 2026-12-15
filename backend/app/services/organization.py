"""Organization and members (F18 basics). The organization is the caller's first one (as for project creation).

No invites or e-mail: a member must already have an account. The last owner cannot be demoted or removed.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.auth.permissions import Action, Role, allows
from backend.app.auth.service import record_event
from backend.app.core.runtime import ApiRuntime
from backend.app.database.models import Membership, Organization, User
from common.errors import CADError, ErrorCode

ROLES = tuple(r.value for r in Role)


class OrganizationService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor

    def _membership(self, session: Session) -> Membership:
        row = session.scalars(
            select(Membership)
            .where(Membership.user_id == self.actor)
            .order_by(Membership.id)
        ).first()
        if row is None:
            raise CADError(ErrorCode.NOT_FOUND, "You do not belong to an organization.")
        return row

    def _need(self, mine: Membership, action: Action) -> None:
        if not allows(mine.role, action):
            record_event(
                self.runtime.session_factory,
                "permission_denied",
                user_id=self.actor,
                action=action.value,
                organization_id=mine.organization_id,
                role=mine.role,
            )
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "Your role does not allow this action.",
                details={"action": action.value, "role": mine.role},
            )

    @staticmethod
    def _members(session: Session, org_id: str) -> list[dict[str, Any]]:
        rows = session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.organization_id == org_id, User.deleted_at.is_(None))
            .order_by(Membership.id)
        ).all()
        return [
            {
                "user_id": u.id,
                "email": u.email,
                "display_name": u.display_name,
                "role": m.role,
                "joined_at": m.created_at,
            }
            for m, u in rows
        ]

    def _view(self, session: Session, mine: Membership) -> dict[str, Any]:
        org = session.get(Organization, mine.organization_id)
        return {
            "id": mine.organization_id,
            "name": org.name if org else "",
            "role": mine.role,
            "roles": list(ROLES),
            "members": self._members(session, mine.organization_id),
        }

    def get(self) -> dict[str, Any]:
        with self.runtime.session_factory() as session:
            mine = self._membership(session)
            self._need(mine, Action.MEMBER_READ)
            return self._view(session, mine)

    def require_admin(self) -> None:
        """Admin or owner of the caller's organization, else ``PERMISSION_DENIED`` (audited)."""
        with self.runtime.session_factory() as session:
            self._need(self._membership(session), Action.MEMBER_MANAGE)

    @staticmethod
    def _check_role(role: str) -> None:
        if role not in ROLES:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "Unknown role.",
                details={"field": "role", "allowed": list(ROLES)},
            )

    def add(self, email: str, role: str) -> dict[str, Any]:
        self._check_role(role)
        with self.runtime.session_factory.begin() as session:
            mine = self._membership(session)
            self._need(mine, Action.MEMBER_MANAGE)
            user = session.scalars(
                select(User).where(
                    User.email == email.strip().lower(), User.deleted_at.is_(None)
                )
            ).first()
            if user is None:
                raise CADError(
                    ErrorCode.NOT_FOUND,
                    "No account has this e-mail. The person must register first.",
                )
            if session.scalars(
                select(Membership).where(
                    Membership.organization_id == mine.organization_id,
                    Membership.user_id == user.id,
                )
            ).first():
                raise CADError(ErrorCode.CONFLICT, "This person is already a member.")
            if role == "owner" and mine.role != "owner":
                raise CADError(
                    ErrorCode.PERMISSION_DENIED, "Only an owner can add an owner."
                )
            session.add(
                Membership(
                    organization_id=mine.organization_id, user_id=user.id, role=role
                )
            )
            session.flush()
            view = self._view(session, mine)
        record_event(
            self.runtime.session_factory,
            "member_added",
            user_id=self.actor,
            target=user.id,
            role=role,
        )
        return view

    def _owners(self, session: Session, org_id: str) -> int:
        return (
            session.scalar(
                select(func.count())
                .select_from(Membership)
                .where(Membership.organization_id == org_id, Membership.role == "owner")
            )
            or 0
        )

    def set_role(self, user_id: str, role: str) -> dict[str, Any]:
        self._check_role(role)
        with self.runtime.session_factory.begin() as session:
            mine = self._membership(session)
            self._need(mine, Action.MEMBER_MANAGE)
            target = session.scalars(
                select(Membership).where(
                    Membership.organization_id == mine.organization_id,
                    Membership.user_id == user_id,
                )
            ).first()
            if target is None:
                raise CADError(ErrorCode.NOT_FOUND, "This person is not a member.")
            if (role == "owner" or target.role == "owner") and mine.role != "owner":
                raise CADError(
                    ErrorCode.PERMISSION_DENIED,
                    "Only an owner can change an owner role.",
                )
            if (
                target.role == "owner"
                and role != "owner"
                and self._owners(session, mine.organization_id) <= 1
            ):
                raise CADError(ErrorCode.CONFLICT, "The last owner cannot be demoted.")
            target.role = role
            session.flush()
            view = self._view(session, mine)
        record_event(
            self.runtime.session_factory,
            "member_role_changed",
            user_id=self.actor,
            target=user_id,
            role=role,
        )
        return view
