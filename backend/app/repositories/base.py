"""Scoped repository base (F11). Project scoping is enforced here, not in callers.

``Scope`` pairs an actor with one project. Every query of a project-owned table is built
by ``ScopedRepository._select`` and always carries ``project_id == scope.project_id``.
There is deliberately no unscoped ``get_by_id``: a row of another project looks exactly
like a row that does not exist (``NOT_FOUND``), so ids do not leak across projects.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Generic, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from backend.app.database.base import Base
from common.errors import CADError, ErrorCode

M = TypeVar("M", bound=Base)


@dataclass(frozen=True)
class Scope:
    """Who is acting, in which project. Build one with ``ProjectRepository.scope_for``."""

    actor: str
    project_id: str

    def __post_init__(self) -> None:
        if not self.actor or not self.project_id:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS, "A scope needs an actor and a project."
            )


def not_found(what: str, **details: Any) -> CADError:
    return CADError(
        ErrorCode.NOT_FOUND,
        f"The {what} does not exist in this project.",
        details=details,
    )


class ScopedRepository(Generic[M]):
    """Base for repositories of project-owned tables. Subclasses set ``model``."""

    model: ClassVar[type[Base]]

    def __init__(self, session: Session, scope: Scope) -> None:
        self.session = session
        self.scope = scope

    @property
    def _soft_deletes(self) -> bool:
        return hasattr(self.model, "deleted_at")

    def _select(self) -> Select[Any]:
        """Every read starts here: project filter, and soft-deleted rows hidden."""
        query = select(self.model).where(self.model.project_id == self.scope.project_id)  # type: ignore[attr-defined]
        if self._soft_deletes:
            query = query.where(self.model.deleted_at.is_(None))  # type: ignore[attr-defined]
        return query

    def get(self, row_id: str | int) -> M:
        row = self.session.scalars(
            self._select().where(self.model.id == row_id)
        ).first()  # type: ignore[attr-defined]
        if row is None:
            raise not_found(
                self.model.__tablename__.removesuffix("s").replace("_", " "),
                id=str(row_id),
            )
        return row  # type: ignore[return-value]

    def list(self, *, limit: int = 100, after_id: str | int | None = None) -> list[M]:
        query = self._select().order_by(self.model.id).limit(max(1, min(limit, 500)))  # type: ignore[attr-defined]
        if after_id is not None:
            query = query.where(self.model.id > after_id)  # type: ignore[attr-defined]
        return list(self.session.scalars(query))

    def _add(self, **fields: Any) -> M:
        """Insert a row in this scope. A caller-supplied different ``project_id`` is refused."""
        given = fields.pop("project_id", self.scope.project_id)
        if given != self.scope.project_id:
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "A row cannot be written to another project.",
            )
        row = self.model(project_id=self.scope.project_id, **fields)
        self.session.add(row)
        self.session.flush()
        return row  # type: ignore[return-value]

    def soft_delete(self, row_id: str | int) -> None:
        if not self._soft_deletes:
            raise CADError(
                ErrorCode.INVALID_OPERATION, "This resource cannot be deleted."
            )
        from backend.app.database.base import utc_now

        self.get(row_id).deleted_at = utc_now()  # type: ignore[attr-defined]
        self.session.flush()
