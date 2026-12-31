"""Repositories for agent-run data. All are project scoped (see ``ScopedRepository``)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select

from backend.app.database.models import (
    AgentRequest,
    Approval,
    AuditLog,
    CadDocument,
    CadOperation,
    CadRevision,
    ChangeRequest,
    Conversation,
    DrawingSpecRow,
    ExecutionJob,
    ExecutionPlan,
    ImpactReport,
    JobEvent,
    Message,
    RevisionLink,
    ValidationReport,
)
from backend.app.repositories.base import ScopedRepository, not_found


class ConversationRepository(ScopedRepository[Conversation]):
    model = Conversation

    def create(self, conversation_id: str, title: str = "") -> Conversation:
        return self._add(id=conversation_id, title=title, created_by=self.scope.actor)


class MessageRepository(ScopedRepository[Message]):
    model = Message

    def add(
        self,
        conversation_id: str,
        role: str,
        content: str,
        data: dict[str, Any] | None = None,
    ) -> Message:
        ConversationRepository(self.session, self.scope).get(
            conversation_id
        )  # must be in this project
        return self._add(
            conversation_id=conversation_id, role=role, content=content, data=data or {}
        )

    def for_conversation(self, conversation_id: str) -> list[Message]:
        return list(
            self.session.scalars(
                self._select()
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.id)
            )
        )

    def add_answer(self, request_id: str, content: str, data: dict[str, Any]) -> None:
        """The answer to a question (F35), once per request: a run that is repeated adds nothing."""
        request = AgentRequestRepository(self.session, self.scope).get(request_id)
        if any(
            m.role == "assistant" and m.data.get("request_id") == request_id
            for m in self.for_conversation(request.conversation_id)
        ):
            return
        self.add(
            request.conversation_id,
            "assistant",
            content,
            {"request_id": request_id, **data},
        )

    def drawing_of(self, request_id: str) -> str | None:
        """The uploaded drawing that was attached to this request (F34)."""
        request = AgentRequestRepository(self.session, self.scope).get(request_id)
        for message in self.for_conversation(request.conversation_id):
            if message.data.get("request_id") == request_id:
                return message.data.get("drawing_id")
        return None


class PlanRepository(ScopedRepository[ExecutionPlan]):
    model = ExecutionPlan

    def add(
        self, plan_id: str, request_id: str, plan_hash: str, plan: dict[str, Any]
    ) -> ExecutionPlan:
        return self._add(
            id=plan_id,
            request_id=request_id,
            plan_hash=plan_hash,
            plan=plan,
            created_by=self.scope.actor,
        )

    def for_request(self, request_id: str) -> list[ExecutionPlan]:
        return list(
            self.session.scalars(
                self._select()
                .where(ExecutionPlan.request_id == request_id)
                .order_by(ExecutionPlan.created_at)
            )
        )


class ApprovalRepository(ScopedRepository[Approval]):
    model = Approval

    def add(
        self,
        request_id: str,
        plan_hash: str,
        decision: str,
        actor: str,
        reason: str = "",
    ) -> Approval:
        return self._add(
            request_id=request_id,
            plan_hash=plan_hash,
            decision=decision,
            actor=actor,
            reason=reason,
        )

    def for_request(self, request_id: str) -> list[Approval]:
        return list(
            self.session.scalars(
                self._select()
                .where(Approval.request_id == request_id)
                .order_by(Approval.id)
            )
        )


class OperationRepository(ScopedRepository[CadOperation]):
    model = CadOperation

    def add(self, request_id: str, record: dict[str, Any]) -> CadOperation:
        return self._add(
            request_id=request_id,
            operation_id=record["operation_id"],
            step=record.get("step"),
            feature_id=record.get("feature_id"),
            operation=record["operation"],
            attempt=int(record.get("attempt") or 1),
            ok=bool(record["ok"]),
            error=record.get("error"),
            validation_status=record.get("validation_status"),
        )

    def for_request(self, request_id: str) -> list[CadOperation]:
        return list(
            self.session.scalars(
                self._select()
                .where(CadOperation.request_id == request_id)
                .order_by(CadOperation.id)
            )
        )

    def done(self, operation_ids: list[str]) -> list[CadOperation]:
        """The successful operations with these ids."""
        return list(
            self.session.scalars(
                self._select().where(
                    CadOperation.operation_id.in_(operation_ids),
                    CadOperation.ok.is_(True),
                )
            )
        )


class ValidationReportRepository(ScopedRepository[ValidationReport]):
    model = ValidationReport

    def add(
        self,
        request_id: str,
        status: str,
        report: dict[str, Any],
        revision_id: str | None = None,
    ) -> ValidationReport:
        return self._add(
            request_id=request_id, status=status, report=report, revision_id=revision_id
        )

    def for_request(self, request_id: str) -> list[ValidationReport]:
        return list(
            self.session.scalars(
                self._select()
                .where(ValidationReport.request_id == request_id)
                .order_by(ValidationReport.id)
            )
        )


class DocumentRepository(ScopedRepository[CadDocument]):
    model = CadDocument

    def saved_in_conversation(self, conversation_id: str) -> list[str]:
        """Names of the documents that got a revision from a request of this conversation, newest first (CH-8)."""
        asked = select(AgentRequest.id).where(
            AgentRequest.project_id == self.scope.project_id,
            AgentRequest.conversation_id == conversation_id,
        )
        events = self.session.scalars(
            select(AuditLog)
            .where(
                AuditLog.project_id == self.scope.project_id,
                AuditLog.request_id.in_(asked),
                AuditLog.kind.in_(("revision_promoted", "change_applied")),
            )
            .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        )
        revisions = [e.data.get("revision_id") for e in events]
        names = dict(
            self.session.execute(
                select(CadRevision.id, CadDocument.name)
                .join(CadDocument, CadDocument.id == CadRevision.document_id)
                .where(
                    CadRevision.project_id == self.scope.project_id,
                    CadRevision.id.in_([r for r in revisions if r]),
                    CadDocument.deleted_at.is_(None),
                )
            ).all()
        )
        return list(dict.fromkeys(names[r] for r in revisions if r in names))

    def names(self) -> list[str]:
        """Every document that has a revision, by name."""
        rows = self.session.scalars(self._select().order_by(CadDocument.name))
        return [d.name for d in rows if d.head_revision_id is not None]

    def by_name(self, name: str) -> CadDocument:
        row = self.session.scalars(
            self._select().where(CadDocument.name == name)
        ).first()
        if row is None:
            raise not_found("document", name=name)
        return row

    def find_by_name(self, name: str) -> CadDocument | None:
        return self.session.scalars(
            self._select().where(CadDocument.name == name)
        ).first()


class RevisionRepository(ScopedRepository[CadRevision]):
    """Revisions are immutable: there is no update and no delete here."""

    model = CadRevision

    def for_document(self, document_id: str) -> list[CadRevision]:
        return list(
            self.session.scalars(
                self._select()
                .where(CadRevision.document_id == document_id)
                .order_by(CadRevision.number)
            )
        )

    def next_number(self, document_id: str) -> int:
        top = self.session.scalar(
            select(func.max(CadRevision.number)).where(
                CadRevision.project_id == self.scope.project_id,
                CadRevision.document_id == document_id,
            )
        )
        return (top or 0) + 1

    def add(self, **fields: Any) -> CadRevision:
        return self._add(**fields)


class DrawingSpecRepository(ScopedRepository[DrawingSpecRow]):
    """One row per drawing revision (F33). Written only by ``DbRevisionStore``."""

    model = DrawingSpecRow

    def add(self, **fields: Any) -> DrawingSpecRow:
        return self._add(**fields)

    def for_revision(self, revision_id: str) -> DrawingSpecRow | None:
        return self.session.scalars(
            self._select().where(DrawingSpecRow.revision_id == revision_id)
        ).first()

    def source_names(self, revision_ids: Iterable[str]) -> dict[str, str]:
        """The part's name for each of these revisions that is a drawing of this project."""
        rows = self.session.scalars(
            self._select().where(DrawingSpecRow.revision_id.in_(list(revision_ids)))
        )
        return {row.revision_id: row.spec["source_document"] for row in rows}


class RevisionLinkRepository(ScopedRepository[RevisionLink]):
    """Which revision was made from which (F33). Written only by ``DbRevisionStore``."""

    model = RevisionLink

    def add(self, **fields: Any) -> RevisionLink:
        return self._add(**fields)

    def for_revision(self, revision_id: str) -> list[RevisionLink]:
        return list(
            self.session.scalars(
                self._select()
                .where(RevisionLink.revision_id == revision_id)
                .order_by(RevisionLink.id)
            )
        )


class JobRepository(ScopedRepository[ExecutionJob]):
    model = ExecutionJob

    def for_request(self, request_id: str) -> list[ExecutionJob]:
        """Every job of this request, however many other jobs the project has (F13-JOB-500)."""
        return list(
            self.session.scalars(
                self._select().where(ExecutionJob.request_id == request_id)
            )
        )

    def unfinished(self) -> list[ExecutionJob]:
        """Jobs that are queued, running or paused."""
        return list(
            self.session.scalars(
                self._select().where(
                    ExecutionJob.status.not_in(["completed", "failed", "cancelled"])
                )
            )
        )


class JobEventRepository(ScopedRepository[JobEvent]):
    model = JobEvent

    def append(
        self, job_id: str, type_: str, payload: dict[str, Any] | None = None
    ) -> JobEvent:
        JobRepository(self.session, self.scope).get(job_id)
        top = self.session.scalar(
            select(func.max(JobEvent.sequence)).where(JobEvent.job_id == job_id)
        )
        return self._add(
            job_id=job_id, sequence=(top or 0) + 1, type=type_, payload=payload or {}
        )


class AuditRepository(ScopedRepository[AuditLog]):
    """Append-only: ``add`` and reads only."""

    model = AuditLog

    def add(
        self,
        audit_id: str,
        request_id: str,
        kind: str,
        actor: str,
        data: dict[str, Any],
        timestamp: str,
    ) -> AuditLog:
        return self._add(
            id=audit_id,
            request_id=request_id,
            kind=kind,
            actor=actor,
            data=data,
            timestamp=timestamp,
        )

    def for_request(self, request_id: str | None = None) -> list[AuditLog]:
        query = self._select().order_by(AuditLog.timestamp, AuditLog.id)
        if request_id is not None:
            query = query.where(AuditLog.request_id == request_id)
        return list(self.session.scalars(query))

    def search(
        self,
        *,
        kind: str | None = None,
        actor: str | None = None,
        request_id: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[AuditLog]:
        """Newest first. Timestamps are ISO 8601 UTC strings, so string comparison orders them."""
        query = self._select().order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        for column, value in (
            (AuditLog.kind, kind),
            (AuditLog.actor, actor),
            (AuditLog.request_id, request_id),
        ):
            if value:
                query = query.where(column == value)
        if since:
            query = query.where(AuditLog.timestamp >= since)
        if until:
            query = query.where(AuditLog.timestamp <= until)
        return list(self.session.scalars(query))


class ChangeRequestRepository(ScopedRepository[ChangeRequest]):
    model = ChangeRequest

    def for_project(self) -> list[ChangeRequest]:
        return list(self.session.scalars(self._select().order_by(ChangeRequest.id)))


class ImpactReportRepository(ScopedRepository[ImpactReport]):
    model = ImpactReport

    def latest_for(self, change_request_id: str) -> ImpactReport | None:
        return self.session.scalars(
            self._select()
            .where(ImpactReport.change_request_id == change_request_id)
            .order_by(ImpactReport.created_at.desc(), ImpactReport.id.desc())
        ).first()


class AgentRequestRepository(ScopedRepository[AgentRequest]):
    model = AgentRequest

    def create(
        self,
        request_id: str,
        conversation_id: str,
        adapter_id: str,
        assistant_token_id: str | None = None,
    ) -> AgentRequest:
        return self._add(
            id=request_id,
            conversation_id=conversation_id,
            adapter_id=adapter_id,
            created_by=self.scope.actor,
            assistant_token_id=assistant_token_id,
        )
