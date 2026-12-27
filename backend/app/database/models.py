"""Table definitions (F11). Documented in CODEMAP.

Rules: ids are C4 prefixed strings; CAD binaries are never stored here (only
``storage_key``, ``sha256`` and metadata); every table that belongs to a project
carries ``project_id`` and is only reached through ``ScopedRepository``.
``deleted_at`` is soft delete; ``retain_until`` is a retention deadline (ISO-8601)
after which a purge job may remove the row.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import Base, utc_now

# Tables whose rows belong to exactly one project (scope column ``project_id``).
SCOPED_TABLES: list[str] = []


def _scoped(cls: type[Base]) -> type[Base]:
    SCOPED_TABLES.append(cls.__tablename__)
    return cls


def _project_fk() -> Mapped[str]:
    return mapped_column(ForeignKey("projects.id"), index=True)


# ---- identity and tenancy (authentication itself is F14) ---------------------------------
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str | None] = mapped_column(
        String(255), default=None
    )  # argon2id; None = cannot sign in (F14)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


class AuthSession(Base):
    """One sign-in (F14). The refresh token is stored only as a SHA-256 digest; ``previous_refresh_hash``
    detects a replayed (already rotated) token, which revokes the whole session."""

    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    previous_refresh_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    last_used_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    expires_at: Mapped[str] = mapped_column(String(40))
    revoked_at: Mapped[str | None] = mapped_column(String(40), default=None)
    revoked_reason: Mapped[str | None] = mapped_column(String(32), default=None)


class AuthEvent(Base):
    """Append-only security log: sign-in, sign-out, refresh, permission denial. Never holds a password or token."""

    __tablename__ = "auth_events"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # aud_
    kind: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str | None] = mapped_column(String(48), default=None, index=True)
    on_project: Mapped[str | None] = mapped_column(
        String(48), default=None
    )  # the project a denial concerned (not a scope column)
    client: Mapped[str | None] = mapped_column(String(64), default=None)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    timestamp: Mapped[str] = mapped_column(String(40), default=utc_now)


class BridgePairing(Base):
    """A one-time pairing code (F19). Only its SHA-256 is stored. Single use, short lived."""

    __tablename__ = "bridge_pairings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    expires_at: Mapped[str] = mapped_column(String(40))
    used_at: Mapped[str | None] = mapped_column(String(40), default=None)
    device_id: Mapped[str | None] = mapped_column(String(32), default=None)


class BridgeDevice(Base):
    """A paired workstation (F19). Bound to one user. The secret is stored only as a SHA-256 digest and is
    reusable for reconnects until ``expires_at`` or ``revoked_at``."""

    __tablename__ = "bridge_devices"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(40), default="")
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    expires_at: Mapped[str] = mapped_column(String(40))
    revoked_at: Mapped[str | None] = mapped_column(String(40), default=None)
    last_seen_at: Mapped[str | None] = mapped_column(String(40), default=None)
    info: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict
    )  # last hello: bridge version, adapter, CAD version


class AssistantToken(Base):
    """A program that proposes work for a person (F58). Acts as its user in one organization, only for the actions in
    ``ASSISTANT_ACTIONS``. The token is stored only as a SHA-256 digest; rows are revoked, never deleted."""

    __tablename__ = "assistant_tokens"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # ast_
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(80))
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    expires_at: Mapped[str] = mapped_column(String(40))
    revoked_at: Mapped[str | None] = mapped_column(String(40), default=None)
    last_used_at: Mapped[str | None] = mapped_column(String(40), default=None)


class BridgeSession(Base):
    """One connection of a device (F19)."""

    __tablename__ = "bridge_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("bridge_devices.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    client: Mapped[str | None] = mapped_column(String(64), default=None)
    started_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    ended_at: Mapped[str | None] = mapped_column(String(40), default=None)
    end_reason: Mapped[str | None] = mapped_column(String(40), default=None)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(
        String(32), default="engineer"
    )  # owner | admin | engineer | reviewer | viewer
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(48))
    retention_days: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


# ---- documents and revisions ----------------------------------------------------------
# ``unknown`` is the honest default: an uploaded file may hold a part, an assembly or a drawing (D-051).
DOCUMENT_TYPES = ("part", "drawing", "assembly", "unknown")


@_scoped
class CadDocument(Base):
    __tablename__ = "cad_documents"
    __table_args__ = (
        UniqueConstraint("project_id", "name"),
        CheckConstraint(f"document_type IN {DOCUMENT_TYPES}", name="document_type"),
    )
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    project_id: Mapped[str] = _project_fk()
    name: Mapped[str] = mapped_column(String(128))
    document_type: Mapped[str] = mapped_column(
        String(16), default="unknown", server_default="unknown"
    )
    adapter_id: Mapped[str | None] = mapped_column(String(64), default=None)
    head_revision_id: Mapped[str | None] = mapped_column(
        String(48), default=None
    )  # no FK: circular
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class CadRevision(Base):
    """Immutable. The file lives at ``storage_key`` (relative to the workspace root)."""

    __tablename__ = "cad_revisions"
    __table_args__ = (UniqueConstraint("document_id", "number"),)
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    project_id: Mapped[str] = _project_fk()
    document_id: Mapped[str] = mapped_column(ForeignKey("cad_documents.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    parent_revision_id: Mapped[str | None] = mapped_column(String(48), default=None)
    storage_key: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(
        String(16)
    )  # initial | promote | rollback | overwrite
    adapter_id: Mapped[str | None] = mapped_column(String(64), default=None)
    adapter_version: Mapped[str | None] = mapped_column(String(64), default=None)
    operation_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    validation_status: Mapped[str] = mapped_column(String(8), default="none")
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    validation_override_reason: Mapped[str | None] = mapped_column(Text, default=None)
    rolled_back_to: Mapped[str | None] = mapped_column(String(48), default=None)
    change_request_id: Mapped[str | None] = mapped_column(
        String(48), default=None, index=True
    )  # F21
    actor: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class DrawingSpecRow(Base):
    """The exact ``DrawingSpec`` (C22) that made one drawing revision (F33). Immutable, one per revision."""

    __tablename__ = "drawing_specs"
    __table_args__ = (
        UniqueConstraint("revision_id"),
        Index("ix_drawing_specs_project_source", "project_id", "source_document_id"),
    )
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    project_id: Mapped[str] = _project_fk()
    document_id: Mapped[str] = mapped_column(ForeignKey("cad_documents.id"), index=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("cad_revisions.id"))
    source_document_id: Mapped[str] = mapped_column(ForeignKey("cad_documents.id"))
    source_revision_id: Mapped[str] = mapped_column(ForeignKey("cad_revisions.id"))
    source_sha256: Mapped[str] = mapped_column(String(64))
    standard: Mapped[str] = mapped_column(String(8))
    projection: Mapped[str] = mapped_column(String(16))
    sheet: Mapped[str] = mapped_column(String(16))
    scale_text: Mapped[str] = mapped_column(String(16))  # the scale drawn, e.g. "1:2"
    spec: Mapped[dict[str, Any]] = mapped_column(JSON)
    spec_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class RevisionLink(Base):
    """``revision_id`` was made from ``target_revision_id`` (F33: ``drawing_of``). Immutable."""

    __tablename__ = "revision_links"
    __table_args__ = (UniqueConstraint("revision_id", "target_revision_id", "kind"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    revision_id: Mapped[str] = mapped_column(ForeignKey("cad_revisions.id"))
    target_revision_id: Mapped[str] = mapped_column(
        ForeignKey("cad_revisions.id"), index=True
    )
    kind: Mapped[str] = mapped_column(String(24))
    target_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


# ---- agent runs ------------------------------------------------------------------------
@_scoped
class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    project_id: Mapped[str] = _project_fk()
    title: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))  # user | assistant | system | tool
    content: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    retain_until: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class ExecutionPlan(Base):
    __tablename__ = "execution_plans"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # plan_
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str] = mapped_column(String(48), index=True)
    plan_hash: Mapped[str] = mapped_column(String(64))
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str] = mapped_column(String(48), index=True)
    plan_hash: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(
        String(16)
    )  # approved | auto_approved | rejected | edit
    actor: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class CadOperation(Base):
    """One execution attempt of one plan step (a retry is a new row with a higher ``attempt``)."""

    __tablename__ = "cad_operations"
    __table_args__ = (UniqueConstraint("request_id", "operation_id", "attempt"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str] = mapped_column(String(48), index=True)
    operation_id: Mapped[str] = mapped_column(String(48))  # op_
    step: Mapped[int | None] = mapped_column(Integer, default=None)
    feature_id: Mapped[str | None] = mapped_column(String(128), default=None)
    operation: Mapped[str] = mapped_column(String(64))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    validation_status: Mapped[str | None] = mapped_column(String(8), default=None)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class ValidationReport(Base):
    __tablename__ = "validation_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str] = mapped_column(String(48), index=True)
    revision_id: Mapped[str | None] = mapped_column(
        String(48), default=None, index=True
    )
    status: Mapped[str] = mapped_column(String(8))  # pass | warn | fail
    report: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class ExecutionJob(Base):
    __tablename__ = "execution_jobs"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # job_
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str | None] = mapped_column(String(48), default=None, index=True)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), default=None)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    # F13: what the worker runs next (``{"action": "start" | "clarify" | "decide" | "cancel", ...}``),
    # the final outcome, the public error, limits and bookkeeping.
    kind: Mapped[str] = mapped_column(String(32), default="agent_request")
    command: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    timeout_seconds: Mapped[float | None] = mapped_column(Float, default=None)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    worker_id: Mapped[str | None] = mapped_column(String(64), default=None)
    started_at: Mapped[str | None] = mapped_column(String(40), default=None)
    finished_at: Mapped[str | None] = mapped_column(String(40), default=None)
    not_before: Mapped[str | None] = mapped_column(
        String(40), default=None
    )  # F27: deferred start (UTC ISO-8601)
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key"),)


@_scoped
class JobEvent(Base):
    """C10 job event. ``sequence`` increases by one per job."""

    __tablename__ = "job_events"
    __table_args__ = (UniqueConstraint("job_id", "sequence"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    job_id: Mapped[str] = mapped_column(ForeignKey("execution_jobs.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    timestamp: Mapped[str] = mapped_column(String(40), default=utc_now)
    retain_until: Mapped[str | None] = mapped_column(String(40), default=None)


# ---- audit and change tracking ------------------------------------------------------
@_scoped
class AuditLog(Base):
    """Append-only. The repository offers no update or delete."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_project_id_request_id", "project_id", "request_id"),
    )
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # aud_
    project_id: Mapped[str] = _project_fk()
    request_id: Mapped[str] = mapped_column(String(48))
    kind: Mapped[str] = mapped_column(String(48))
    actor: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    timestamp: Mapped[str] = mapped_column(String(40), default=utc_now)
    retain_until: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class ChangeRequest(Base):  # F21
    """Status values: ``engineering.change_intelligence.states`` (draft analyzed approved rejected applied stale failed unchanged)."""

    __tablename__ = "change_requests"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # chg_
    project_id: Mapped[str] = _project_fk()
    document_id: Mapped[str | None] = mapped_column(
        ForeignKey("cad_documents.id"), default=None
    )
    status: Mapped[str] = mapped_column(String(16), default="draft")
    request: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    base_revision_id: Mapped[str | None] = mapped_column(String(48), default=None)
    result_revision_id: Mapped[str | None] = mapped_column(String(48), default=None)
    decided_by: Mapped[str | None] = mapped_column(String(64), default=None)
    decided_at: Mapped[str | None] = mapped_column(String(40), default=None)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


@_scoped
class ImpactReport(Base):  # F21
    __tablename__ = "impact_reports"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # imp_
    project_id: Mapped[str] = _project_fk()
    change_request_id: Mapped[str] = mapped_column(
        ForeignKey("change_requests.id"), index=True
    )
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report_hash: Mapped[str | None] = mapped_column(String(80), default=None)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


# ---- project knowledge and rule packs (F26, ADR D-037) -------------------------------------
@_scoped
class KnowledgeDocument(Base):
    """An uploaded reference file. The chunks live in the vector index and in ``<id>.chunks.json``; this row is the
    authority on which documents exist (a deleted row hides its chunks even if the index still holds them)."""

    __tablename__ = "knowledge_documents"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # art_
    project_id: Mapped[str] = _project_fk()
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))  # pdf | docx | markdown | text
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embedder_id: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(
        String(16), default="indexed"
    )  # indexed | deleted
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class RulePackRow(Base):
    """One uploaded version of a rule pack. At most one active row per ``(project_id, pack_id)``."""

    __tablename__ = "rule_packs"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # art_
    project_id: Mapped[str] = _project_fk()
    pack_id: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    rule_count: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


# ---- API (F12, ADR D-023) ---------------------------------------------------------------
@_scoped
class IdempotencyRecord(Base):
    """One ``Idempotency-Key`` use: which request it was, and which resource it created.

    ``fingerprint`` is a hash of method, route and body. The same key with a different
    fingerprint is a ``CONFLICT``; the same key and fingerprint returns ``response``.
    """

    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("project_id", "scope", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    scope: Mapped[str] = mapped_column(String(32))  # request | job
    key: Mapped[str] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(String(48))
    response: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class AgentRequest(Base):
    """One agent request: binds a request id (also the checkpoint thread id) to a project.

    Created by ``POST .../requests``. The state of the run lives in the checkpoint; this row
    is what authorizes access to it and remembers which adapter the run was started with.
    """

    __tablename__ = "agent_requests"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # req_
    project_id: Mapped[str] = _project_fk()
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    adapter_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    assistant_token_id: Mapped[str | None] = mapped_column(
        String(48), default=None
    )  # F58: the assistant that proposed it; None = a person


# ---- workflows and batches (F27, ADR D-038) -----------------------------------------------
@_scoped
class WorkflowRow(Base):
    """One version of a saved workflow. ``id`` (``wf_``) names the workflow; every edit adds a row with ``version + 1``
    and old rows stay. The current version is the highest one that is not soft deleted."""

    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("project_id", "id", "version"),)
    row_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(48), index=True)  # wf_
    project_id: Mapped[str] = _project_fk()
    version: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(80))
    origin: Mapped[str] = mapped_column(
        String(16), default="created"
    )  # created | from_request | imported
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    source_request_id: Mapped[str | None] = mapped_column(String(48), default=None)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    deleted_at: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class BatchRun(Base):
    __tablename__ = "batch_runs"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # bat_
    project_id: Mapped[str] = _project_fk()
    workflow_id: Mapped[str] = mapped_column(String(48), index=True)
    workflow_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="awaiting_confirmation")
    stop_on_first_failure: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_hash: Mapped[str] = mapped_column(String(64))
    adapter_id: Mapped[str] = mapped_column(String(64), default="")
    job_id: Mapped[str | None] = mapped_column(String(48), default=None)
    run_at: Mapped[str | None] = mapped_column(String(40), default=None)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
    confirmed_by: Mapped[str | None] = mapped_column(String(64), default=None)
    confirmed_at: Mapped[str | None] = mapped_column(String(40), default=None)
    finished_at: Mapped[str | None] = mapped_column(String(40), default=None)


@_scoped
class BatchItem(Base):
    __tablename__ = "batch_items"
    __table_args__ = (UniqueConstraint("batch_id", "idx"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = _project_fk()
    batch_id: Mapped[str] = mapped_column(String(48), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    values: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    plan_hash: Mapped[str] = mapped_column(String(64), default="")
    document_name: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default="queued")
    revision_id: Mapped[str | None] = mapped_column(String(48), default=None)
    validation_status: Mapped[str | None] = mapped_column(String(8), default=None)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    started_at: Mapped[str | None] = mapped_column(String(40), default=None)
    finished_at: Mapped[str | None] = mapped_column(String(40), default=None)


# ---- models (F36) ------------------------------------------------------------------------
@_scoped
class ProjectSettings(Base):
    """One row for a project whose settings were changed. No row: the defaults, local models only."""

    __tablename__ = "project_settings"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    llm_policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[str] = mapped_column(String(40), default=utc_now)


@_scoped
class LLMCall(Base):
    """One call to a model: counts, cost and outcome. Never a prompt or an answer.

    ``outcome`` is ``reserved`` while the call runs; ``cost_microusd`` is then the most it can cost.
    """

    __tablename__ = "llm_calls"
    __table_args__ = (
        Index("ix_llm_calls_project_created", "project_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # llm_
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    request_id: Mapped[str | None] = mapped_column(String(48), default=None, index=True)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    is_local: Mapped[bool] = mapped_column(Boolean)
    step: Mapped[str] = mapped_column(String(64), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_microusd: Mapped[int] = mapped_column(BigInteger, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    outcome: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[str] = mapped_column(String(40), default=utc_now)
