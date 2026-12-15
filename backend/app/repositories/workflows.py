"""Scoped repositories for workflows, batch runs and batch items (F27)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from backend.app.database.base import utc_now
from backend.app.database.models import BatchItem, BatchRun, WorkflowRow
from backend.app.repositories.base import ScopedRepository, not_found


class WorkflowRepository(ScopedRepository[WorkflowRow]):
    model = WorkflowRow

    def current(self, workflow_id: str) -> WorkflowRow:
        """The highest version that exists."""
        row = self.session.scalars(
            self._select()
            .where(WorkflowRow.id == workflow_id)
            .order_by(WorkflowRow.version.desc())
        ).first()
        if row is None:
            raise not_found("workflow", id=workflow_id)
        return row

    def version(self, workflow_id: str, version: int) -> WorkflowRow:
        row = self.session.scalars(
            self._select().where(
                WorkflowRow.id == workflow_id, WorkflowRow.version == version
            )
        ).first()
        if row is None:
            raise not_found("workflow version", id=workflow_id, version=version)
        return row

    def latest_of_each(self) -> list[WorkflowRow]:
        newest = (
            select(WorkflowRow.id, func.max(WorkflowRow.version).label("v"))
            .where(
                WorkflowRow.project_id == self.scope.project_id,
                WorkflowRow.deleted_at.is_(None),
            )
            .group_by(WorkflowRow.id)
            .subquery()
        )
        query = self._select().join(
            newest,
            (WorkflowRow.id == newest.c.id) & (WorkflowRow.version == newest.c.v),
        )
        return list(self.session.scalars(query.order_by(WorkflowRow.id)))

    def history(self, workflow_id: str) -> list[WorkflowRow]:
        return list(
            self.session.scalars(
                self._select()
                .where(WorkflowRow.id == workflow_id)
                .order_by(WorkflowRow.version)
            )
        )

    def delete_all_versions(self, workflow_id: str) -> None:
        self.current(workflow_id)
        for row in self.history(workflow_id):
            row.deleted_at = utc_now()
        self.session.flush()


class BatchRepository(ScopedRepository[BatchRun]):
    model = BatchRun

    def for_project(self) -> list[BatchRun]:
        return list(self.session.scalars(self._select().order_by(BatchRun.id)))

    def items(self, batch_id: str) -> list[BatchItem]:
        return list(
            self.session.scalars(
                select(BatchItem)
                .where(
                    BatchItem.project_id == self.scope.project_id,
                    BatchItem.batch_id == batch_id,
                )
                .order_by(BatchItem.idx)
            )
        )

    def add_items(self, batch_id: str, items: list[dict[str, Any]]) -> None:
        for item in items:
            self.session.add(
                BatchItem(project_id=self.scope.project_id, batch_id=batch_id, **item)
            )
        self.session.flush()
