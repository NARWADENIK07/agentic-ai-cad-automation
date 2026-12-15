"""Scoped repositories for project knowledge and rule packs (F26). Every read adds the project filter."""

from __future__ import annotations

from sqlalchemy import select

from backend.app.database.base import utc_now
from backend.app.database.models import KnowledgeDocument, RulePackRow
from backend.app.repositories.base import ScopedRepository


class KnowledgeDocumentRepository(ScopedRepository[KnowledgeDocument]):
    model = KnowledgeDocument

    def active(self) -> list[KnowledgeDocument]:
        """Documents that exist (not soft deleted), oldest first."""
        return list(
            self.session.scalars(
                self._select().order_by(
                    KnowledgeDocument.created_at, KnowledgeDocument.id
                )
            )
        )

    def by_sha256(self, sha256: str) -> KnowledgeDocument | None:
        return self.session.scalars(
            self._select().where(KnowledgeDocument.sha256 == sha256)
        ).first()

    def mark_deleted(self, document_id: str) -> None:
        row = self.get(document_id)
        row.status = "deleted"
        row.deleted_at = utc_now()
        self.session.flush()


class RulePackRepository(ScopedRepository[RulePackRow]):
    model = RulePackRow

    def active(self) -> list[RulePackRow]:
        return list(
            self.session.scalars(
                self._select()
                .where(RulePackRow.active.is_(True))
                .order_by(RulePackRow.id)
            )
        )

    def all(self) -> list[RulePackRow]:
        return list(
            self.session.scalars(
                self._select().order_by(
                    RulePackRow.created_at.desc(), RulePackRow.id.desc()
                )
            )
        )

    def deactivate_pack(self, pack_id: str) -> None:
        for row in self.session.scalars(
            self._select().where(
                RulePackRow.pack_id == pack_id, RulePackRow.active.is_(True)
            )
        ):
            row.active = False
        self.session.flush()

    def count(self) -> int:
        return len(
            list(
                self.session.scalars(
                    select(RulePackRow.id).where(
                        RulePackRow.project_id == self.scope.project_id
                    )
                )
            )
        )
