"""Database-backed ``RevisionStore`` (F11, ADR D-022).

Files stay on disk (``<workspace>/<project>/<document>/revisions/rNNNN.FCStd``); the
database holds the manifest: storage key, sha256, size and metadata. Atomicity rule:

* a revision file is written first (atomic copy), then the DB rows are committed in one
  transaction; if the commit fails the file is removed again. A crash between the two
  leaves at most an *orphan file* (ignored, replaced by the next promote), never a DB row
  that points at a missing file.
* every read verifies the sha256 against the row.

A drawing revision (F33) is saved with ``drawing=DrawingSave(...)``: the revision row, its ``drawing_specs`` row
and its ``revision_links`` row are in that same transaction, so there is never one without the others. A document
of type ``drawing`` takes no revision without them. A rollback of a drawing copies all three, and the stored report
(what was drawn, the checks and the preview), from the revision it goes back to.

Staging areas stay on the filesystem exactly as in ``FilesystemRevisionStore``. The store
acts for one fixed ``actor``; every query goes through the scoped repositories, and the
project must exist and not be soft deleted (else ``NOT_FOUND``).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from backend.app.database.base import utc_now
from backend.app.database.models import CadDocument, CadRevision, Project
from backend.app.repositories.base import Scope, not_found
from backend.app.repositories.runs import (
    DocumentRepository,
    DrawingSpecRepository,
    RevisionLinkRepository,
    RevisionRepository,
    ValidationReportRepository,
)
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from engineering.drawing_engine.models import scale_from_label, scale_label
from engineering.drawing_engine.spec import DrawingSpec
from storage.revisions.lock import DEFAULT_STALE_SECONDS, document_lock
from storage.revisions.models import DocumentManifest, RevisionRecord, StagingArea
from storage.revisions.paths import check_name, ensure_inside
from storage.revisions.store import (
    MANIFEST_NAME,
    SUFFIX,
    WORKING_DIR,
    WORKING_NAME,
    _atomic_copy,
    _atomic_write_bytes,
    sha256_of,
)


DRAWING_OF = "drawing_of"


def measured_type(report: dict[str, Any] | None) -> str:
    """``part`` when the report measured exactly one solid, else ``unknown``. Never a guess (D-051).

    ``exp_solid_count`` is measured on the finished document; without it the last ``solid_count`` counts.
    """
    found: dict[str, Any] = {}
    for check in (report or {}).get("checks") or []:
        if isinstance(check, dict) and check.get("id") in ("solid_count", "exp_solid_count"):  # fmt: skip
            found[check["id"]] = check.get("measured")
    solids = found.get("exp_solid_count", found.get("solid_count"))
    if isinstance(solids, bool) or not isinstance(solids, (int, float)):
        return "unknown"
    return "part" if solids == 1 else "unknown"


@dataclass(frozen=True)
class DrawingSave:
    """What a drawing revision was made from. ``scale`` is the ratio drawn (``spec.scale`` may be ``auto``)."""

    spec: DrawingSpec
    scale: float


class DbRevisionStore:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        workspace_root: Path | str,
        actor: str,
        stale_lock_seconds: float = DEFAULT_STALE_SECONDS,
    ) -> None:
        self._factory = session_factory
        self.root = Path(workspace_root).resolve()
        self.actor = actor
        self.stale_lock_seconds = stale_lock_seconds

    # ---- helpers -------------------------------------------------------------------
    def _doc_dir(self, project: str, document: str) -> Path:
        check_name(project, "project")
        check_name(document, "document")
        return ensure_inside(self.root, self.root / project / document, "document path")

    def _scope(self, session: Session, project: str) -> Scope:
        row = session.get(
            Project, project
        )  # existence check of the scope itself, not a scoped read
        if row is None or row.deleted_at is not None:
            raise not_found("project", id=project)
        return Scope(self.actor, project)

    @staticmethod
    def _record(row: CadRevision) -> RevisionRecord:
        return RevisionRecord(
            revision_id=row.id,
            number=row.number,
            parent_revision_id=row.parent_revision_id,
            file=row.storage_key,
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            kind=row.kind,  # type: ignore[arg-type]
            adapter_id=row.adapter_id,
            adapter_version=row.adapter_version,
            operation_ids=list(row.operation_ids or []),
            validation_status=row.validation_status,  # type: ignore[arg-type]
            validation_report_ref=f"db:cad_revisions/{row.id}/validation_report"
            if row.validation_report
            else None,
            validation_override_reason=row.validation_override_reason,
            rolled_back_to=row.rolled_back_to,
            created_at=row.created_at,
            actor=row.actor,
        )

    def _manifest(
        self, session: Session, scope: Scope, project: str, document: str
    ) -> tuple[CadDocument, DocumentManifest]:
        doc = DocumentRepository(session, scope).find_by_name(document)
        if doc is None:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist in this project.",
                details={"project": project, "document": document},
            )
        rows = RevisionRepository(session, scope).for_document(doc.id)
        return doc, DocumentManifest(
            project=project,
            document=document,
            head_revision_id=doc.head_revision_id,
            revisions=[self._record(r) for r in rows],
        )

    @staticmethod
    def _row(
        session: Session, scope: Scope, doc: CadDocument, revision_id: str
    ) -> CadRevision:
        row = RevisionRepository(session, scope).get(revision_id)
        if row.document_id != doc.id:
            raise CADError(
                ErrorCode.NOT_FOUND,
                "The revision does not exist.",
                details={"revision_id": revision_id},
            )
        return row

    def _verified(self, row: CadRevision) -> Path:
        path = ensure_inside(self.root, self.root / row.storage_key, "revision file")
        if not path.is_file():
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "A revision file is missing.",
                details={"reason": "REVISION_FILE_MISSING", "revision_id": row.id},
            )
        if sha256_of(path) != row.sha256:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "A revision file failed its integrity check.",
                details={"reason": "CHECKSUM_MISMATCH", "revision_id": row.id},
            )
        return path

    @staticmethod
    def _need_actor(actor: str) -> None:
        if not isinstance(actor, str) or not actor.strip():
            raise CADError(ErrorCode.INVALID_PARAMETERS, "An actor is required.")

    @staticmethod
    def _drawing_source(
        session: Session,
        scope: Scope,
        doc: CadDocument,
        drawing: DrawingSave | None,
        status: str | None,
    ) -> CadRevision | None:
        """The part revision ``drawing`` was made from, or ``None`` for an ordinary save.

        Refuses, before any file is written, a drawing whose source is not that stored revision, and a
        revision that would leave a drawing without its spec or give a spec to another kind of document.
        """
        if drawing is None:
            if doc.document_type == "drawing":
                raise CADError(
                    ErrorCode.INVALID_OPERATION,
                    "A drawing can only be saved together with its drawing spec.",
                    details={"reason": "drawing_needs_spec"},
                )
            return None
        if doc.document_type != "drawing":
            raise CADError(
                ErrorCode.CONFLICT,
                "The document is not a drawing.",
                details={"reason": "not_a_drawing", "document": doc.name},
            )
        if status not in ("pass", "warn"):
            raise CADError(
                ErrorCode.VALIDATION_FAILED,
                "A drawing is saved only when its checks passed.",
                details={"validation_status": status},
            )
        spec = drawing.spec
        part = DocumentRepository(session, scope).find_by_name(spec.source_document)
        if part is None:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The source document does not exist in this project.",
                details={"document": spec.source_document},
            )
        if part.document_type == "drawing":
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A drawing cannot be made from another drawing.",
                details={"reason": "source_is_a_drawing"},
            )
        source = DbRevisionStore._row(session, scope, part, spec.source_revision_id)
        if source.sha256 != spec.source_sha256:
            raise CADError(
                ErrorCode.CONFLICT,
                "The source part is not the revision this drawing was made from.",
                details={"reason": "source_checksum"},
            )
        return source

    @staticmethod
    def _saved_drawing(
        session: Session, scope: Scope, doc: CadDocument, row: CadRevision
    ) -> DrawingSave | None:
        """What the drawing revision ``row`` was made from; ``None`` for a document that is not a drawing."""
        if doc.document_type != "drawing":
            return None
        made = DrawingSpecRepository(session, scope).for_revision(row.id)
        if made is None:  # ``_drawing_source`` then refuses the save
            return None
        return DrawingSave(
            DrawingSpec.model_validate(made.spec), scale_from_label(made.scale_text)
        )

    @staticmethod
    def _add_drawing_rows(
        session: Session,
        scope: Scope,
        row: CadRevision,
        drawing: DrawingSave,
        source: CadRevision,
    ) -> None:
        spec = drawing.spec
        DrawingSpecRepository(session, scope).add(
            id=new_id(IdPrefix.DRAWING_SPEC),
            document_id=row.document_id,
            revision_id=row.id,
            source_document_id=source.document_id,
            source_revision_id=source.id,
            source_sha256=source.sha256,
            standard=spec.standard,
            projection=spec.projection,
            sheet=spec.sheet,
            scale_text=scale_label(drawing.scale),
            spec=spec.model_dump(mode="json"),
            spec_hash=spec.spec_hash,
            created_by=row.actor,
            created_at=row.created_at,
        )
        RevisionLinkRepository(session, scope).add(
            revision_id=row.id,
            target_revision_id=source.id,
            kind=DRAWING_OF,
            target_sha256=source.sha256,
            created_at=row.created_at,
        )

    def _append(
        self,
        session: Session,
        scope: Scope,
        doc: CadDocument,
        doc_dir: Path,
        source: Path,
        *,
        kind: str,
        actor: str,
        validation_report: dict[str, Any] | None = None,
        validation_status: str = "none",
        override_reason: str | None = None,
        adapter_id: str | None = None,
        adapter_version: str | None = None,
        operation_ids: list[str] | None = None,
        rolled_back_to: str | None = None,
        request_id: str | None = None,
        change_request_id: str | None = None,
        drawing: DrawingSave | None = None,
    ) -> tuple[RevisionRecord, Path]:
        """Write the file, then add the rows (flushed, not committed).

        If adding the rows fails the file is removed. The caller holds the document lock and
        must call ``_commit`` (which removes the file again if the commit fails).
        """
        made_from = self._drawing_source(
            session, scope, doc, drawing, validation_status
        )
        revisions = RevisionRepository(session, scope)
        number = revisions.next_number(doc.id)
        rev_dir = doc_dir / "revisions"
        rev_dir.mkdir(parents=True, exist_ok=True)
        target = rev_dir / f"r{number:04d}{SUFFIX}"
        if target.exists():  # orphan of a crashed promote: it has no row
            target.unlink()
        _atomic_copy(source, target)
        try:
            row = revisions.add(
                id=new_id(IdPrefix.REVISION),
                document_id=doc.id,
                number=number,
                parent_revision_id=doc.head_revision_id,
                storage_key=target.relative_to(self.root).as_posix(),
                sha256=sha256_of(target),
                size_bytes=target.stat().st_size,
                kind=kind,
                adapter_id=adapter_id,
                adapter_version=adapter_version,
                operation_ids=list(operation_ids or []),
                validation_status=validation_status,
                validation_report=validation_report,
                validation_override_reason=override_reason,
                rolled_back_to=rolled_back_to,
                change_request_id=change_request_id,
                actor=actor,
                created_at=utc_now(),
            )
            doc.head_revision_id = row.id
            if validation_report is not None and validation_status != "none":
                ValidationReportRepository(session, scope).add(
                    request_id or "",
                    validation_status,
                    validation_report,
                    revision_id=row.id,
                )
            if drawing is not None and made_from is not None:
                self._add_drawing_rows(session, scope, row, drawing, made_from)
            session.flush()
            record = self._record(row)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return record, target

    @staticmethod
    def _commit(session: Session, target: Path) -> None:
        """Commit; on failure roll back and delete the file so no orphan survives."""
        try:
            session.commit()
        except BaseException:
            session.rollback()
            target.unlink(missing_ok=True)
            raise

    # ---- the RevisionStore interface -------------------------------------------------
    def init_document(
        self,
        project: str,
        document: str,
        source_file: Path,
        *,
        actor: str,
        overwrite: bool = False,
        validation_report: dict[str, Any] | None = None,
        adapter_id: str | None = None,
        adapter_version: str | None = None,
        operation_ids: list[str] | None = None,
        drawing: DrawingSave | None = None,
    ) -> RevisionRecord:
        """Revision 1 of a new document. With ``drawing`` the document is a drawing (see the module text)."""
        self._need_actor(actor)
        source = Path(source_file)
        if source.suffix.lower() != SUFFIX.lower() or not source.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The source must be an existing .FCStd file.",
            )
        doc_dir = self._doc_dir(project, document)
        status = (validation_report or {}).get("status")
        with self._factory() as session:
            scope = self._scope(session, project)
            doc_dir.mkdir(parents=True, exist_ok=True)
            with document_lock(doc_dir / ".lock", self.stale_lock_seconds):
                doc = DocumentRepository(session, scope).find_by_name(document)
                if doc is not None and not overwrite:
                    raise CADError(
                        ErrorCode.CONFLICT,
                        "The document already exists; pass overwrite to add a new revision.",
                        details={"project": project, "document": document},
                    )
                created = doc is None
                if doc is None:
                    doc = DocumentRepository(session, scope)._add(
                        id=new_id(IdPrefix.DOCUMENT),
                        name=document,
                        adapter_id=adapter_id,
                        document_type="drawing"
                        if drawing
                        else measured_type(validation_report),
                    )
                record, target = self._append(
                    session,
                    scope,
                    doc,
                    doc_dir,
                    source,
                    kind="initial" if created else "overwrite",
                    actor=actor,
                    validation_report=validation_report,
                    validation_status=status
                    if status in ("pass", "warn", "fail")
                    else "none",
                    adapter_id=adapter_id,
                    adapter_version=adapter_version,
                    operation_ids=operation_ids,
                    drawing=drawing,
                )
                self._commit(session, target)
                return record

    def get_manifest(self, project: str, document: str) -> DocumentManifest:
        self._doc_dir(project, document)
        with self._factory() as session:
            scope = self._scope(session, project)
            return self._manifest(session, scope, project, document)[1]

    def revision_path(
        self, project: str, document: str, revision_id: str | None = None
    ) -> Path:
        self._doc_dir(project, document)
        with self._factory() as session:
            scope = self._scope(session, project)
            doc, manifest = self._manifest(session, scope, project, document)
            wanted = revision_id or manifest.head_revision_id
            if wanted is None:
                raise CADError(
                    ErrorCode.NOT_FOUND,
                    "The revision does not exist.",
                    details={"revision_id": revision_id},
                )
            return self._verified(self._row(session, scope, doc, wanted))

    def stage(
        self, project: str, document: str, revision_id: str | None = None
    ) -> StagingArea:
        doc_dir = self._doc_dir(project, document)
        source = self.revision_path(project, document, revision_id)
        manifest = self.get_manifest(project, document)
        wanted = revision_id or manifest.head_revision_id
        staging_id = "stg_" + new_id(IdPrefix.REVISION)[len(IdPrefix.REVISION.value) :]
        stage_dir = doc_dir / "staging" / staging_id
        stage_dir.mkdir(parents=True)
        working = stage_dir / WORKING_DIR / WORKING_NAME
        working.parent.mkdir()
        _atomic_copy(source, working)
        area = StagingArea(
            staging_id=staging_id,
            project=project,
            document=document,
            base_revision_id=str(wanted),
            base_sha256=sha256_of(source),
            directory=str(stage_dir),
            working_path=str(working),
            created_at=utc_now(),
        )
        _atomic_write_bytes(
            stage_dir / "staging.json", area.model_dump_json(indent=2).encode()
        )
        return area

    def _load_staging(self, staging: StagingArea) -> tuple[Path, Path, StagingArea]:
        doc_dir = self._doc_dir(staging.project, staging.document)
        check_name(staging.staging_id, "staging_id")
        stage_dir = ensure_inside(
            doc_dir, doc_dir / "staging" / staging.staging_id, "staging"
        )
        meta = stage_dir / "staging.json"
        if not meta.is_file():
            raise CADError(ErrorCode.NOT_FOUND, "The staging area does not exist.")
        return (
            doc_dir,
            stage_dir,
            StagingArea.model_validate_json(meta.read_text(encoding="utf-8")),
        )

    def advance_staging(self, staging: StagingArea, produced_file: Path) -> None:
        import os

        _doc_dir, stage_dir, _area = self._load_staging(staging)
        produced = ensure_inside(stage_dir, Path(produced_file), "produced file")
        if not produced.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The produced file does not exist."
            )
        working = stage_dir / WORKING_DIR / WORKING_NAME
        if produced != working.resolve():
            os.replace(produced, working)

    def discard(self, staging: StagingArea, *, force: bool = False) -> None:
        _doc_dir, stage_dir, area = self._load_staging(staging)
        working = stage_dir / WORKING_DIR / WORKING_NAME
        if not force and working.is_file() and sha256_of(working) != area.base_sha256:
            raise CADError(
                ErrorCode.CONFLICT,
                "The staging area has unsaved changes; pass force to discard them.",
                details={"staging_id": area.staging_id},
            )
        shutil.rmtree(stage_dir)

    def promote(
        self,
        staging: StagingArea,
        *,
        actor: str,
        validation_report: dict[str, Any] | None,
        override_reason: str | None = None,
        adapter_id: str | None = None,
        adapter_version: str | None = None,
        operation_ids: list[str] | None = None,
        change_request_id: str | None = None,
        drawing: DrawingSave | None = None,
    ) -> RevisionRecord:
        """As ``FilesystemRevisionStore.promote``; ``change_request_id`` (F21) is stored on the revision row.

        ``drawing`` is required for a document of type ``drawing``, and an override reason does not help there.
        """
        self._need_actor(actor)
        doc_dir, stage_dir, area = self._load_staging(staging)
        status = (validation_report or {}).get("status")
        override = (override_reason or "").strip() or None
        if status not in ("pass", "warn") and override is None:
            raise CADError(
                ErrorCode.VALIDATION_FAILED,
                "Validation did not pass; promotion needs an explicit override reason.",
                details={"validation_status": status},
            )
        working = stage_dir / WORKING_DIR / WORKING_NAME
        if not working.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The staged document is missing."
            )
        with self._factory() as session:
            scope = self._scope(session, area.project)
            with document_lock(doc_dir / ".lock", self.stale_lock_seconds):
                doc, manifest = self._manifest(
                    session, scope, area.project, area.document
                )
                if manifest.head_revision_id != area.base_revision_id:
                    raise CADError(
                        ErrorCode.CONFLICT,
                        "The document changed since this staging area was created.",
                        details={
                            "head": manifest.head_revision_id,
                            "base": area.base_revision_id,
                        },
                    )
                if sha256_of(working) == area.base_sha256:
                    raise CADError(
                        ErrorCode.INVALID_OPERATION,
                        "The staged document has no changes to promote.",
                    )
                record, target = self._append(
                    session,
                    scope,
                    doc,
                    doc_dir,
                    working,
                    kind="promote",
                    actor=actor,
                    validation_report=validation_report,
                    validation_status=status
                    if status in ("pass", "warn", "fail")
                    else "none",
                    override_reason=override
                    if status not in ("pass", "warn")
                    else None,
                    adapter_id=adapter_id,
                    adapter_version=adapter_version,
                    operation_ids=operation_ids,
                    change_request_id=change_request_id,
                    drawing=drawing,
                )
                self._commit(session, target)
        shutil.rmtree(stage_dir, ignore_errors=True)
        return record

    def rollback_to(
        self, project: str, document: str, revision_id: str, *, actor: str
    ) -> RevisionRecord:
        self._need_actor(actor)
        doc_dir = self._doc_dir(project, document)
        with self._factory() as session:
            scope = self._scope(session, project)
            with document_lock(doc_dir / ".lock", self.stale_lock_seconds):
                doc, manifest = self._manifest(session, scope, project, document)
                row = self._row(session, scope, doc, revision_id)
                drawing = self._saved_drawing(session, scope, doc, row)
                source = self._verified(row)
                record, target = self._append(
                    session,
                    scope,
                    doc,
                    doc_dir,
                    source,
                    kind="rollback",
                    actor=actor,
                    validation_report=row.validation_report if drawing else None,
                    validation_status=row.validation_status,
                    rolled_back_to=row.id,
                    drawing=drawing,
                )
                self._commit(session, target)
                return record


__all__ = ["DbRevisionStore", "MANIFEST_NAME"]
