"""Revision store: stage, operate on the copy, validate, then explicitly promote.

Layout (ADR D-016)::

    <workspace>/<project>/<document>/
        manifest.json             append-only revision list + head pointer
        revisions/r0001.FCStd     immutable revision files
        revisions/r0002.validation.json
        staging/<staging_id>/documents/working.FCStd + staging.json
        .lock                     per-document lock

Rules: a revision file is written once and never modified; the manifest is
replaced atomically and is the only source of truth (a revision file without a
manifest entry is an orphan from a crashed promote and is ignored). Every read
of a revision verifies its sha256. Methods raise ``CADError`` with C2 codes;
callers convert with ``ResultEnvelope.from_error``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import get_logger
from storage.revisions.lock import DEFAULT_STALE_SECONDS, document_lock
from storage.revisions.models import DocumentManifest, RevisionRecord, StagingArea
from storage.revisions.paths import check_name, ensure_inside

logger = get_logger(__name__)

SUFFIX = ".FCStd"
MANIFEST_NAME = "manifest.json"
WORKING_NAME = "working" + SUFFIX
WORKING_DIR = (
    "documents"  # so PrimitiveExecutor(workspace_root=<staging dir>) can use it
)
_CHUNK = 1024 * 1024


def _now() -> str:
    return datetime.now(UTC).isoformat()


def sha256_of(path: Path) -> str:
    """Return the lower-case hex sha256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    with tmp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)


def _atomic_copy(source: Path, target: Path) -> None:
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    with source.open("rb") as src, tmp.open("wb") as dst:
        shutil.copyfileobj(src, dst, _CHUNK)
        dst.flush()
        os.fsync(dst.fileno())
    os.replace(tmp, target)


class RevisionStore(Protocol):
    """Interface the database-backed store (F11) must also satisfy."""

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
    ) -> RevisionRecord: ...

    def get_manifest(self, project: str, document: str) -> DocumentManifest: ...

    def revision_path(
        self, project: str, document: str, revision_id: str | None = None
    ) -> Path: ...

    def stage(
        self, project: str, document: str, revision_id: str | None = None
    ) -> StagingArea: ...

    def advance_staging(self, staging: StagingArea, produced_file: Path) -> None: ...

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
    ) -> RevisionRecord: ...

    def discard(self, staging: StagingArea, *, force: bool = False) -> None: ...

    def rollback_to(
        self, project: str, document: str, revision_id: str, *, actor: str
    ) -> RevisionRecord: ...


class FilesystemRevisionStore:
    """``RevisionStore`` on a local directory tree."""

    def __init__(
        self,
        workspace_root: Path | str,
        stale_lock_seconds: float = DEFAULT_STALE_SECONDS,
    ) -> None:
        self.root = Path(workspace_root).resolve()
        self.stale_lock_seconds = stale_lock_seconds

    # ---- paths -------------------------------------------------------------
    def _doc_dir(self, project: str, document: str) -> Path:
        check_name(project, "project")
        check_name(document, "document")
        return ensure_inside(self.root, self.root / project / document, "document path")

    def _lock(self, doc_dir: Path):
        return document_lock(doc_dir / ".lock", self.stale_lock_seconds)

    # ---- manifest ----------------------------------------------------------
    def _read_manifest(
        self, project: str, document: str, doc_dir: Path
    ) -> DocumentManifest:
        path = doc_dir / MANIFEST_NAME
        if not path.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist in this project.",
                details={"project": project, "document": document},
            )
        try:
            return DocumentManifest.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except ValueError as exc:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "The document manifest is unreadable.",
                details={"reason": "MANIFEST_INVALID"},
            ) from exc

    def _write_manifest(self, doc_dir: Path, manifest: DocumentManifest) -> None:
        data = manifest.model_dump_json(indent=2).encode("utf-8")
        _atomic_write_bytes(doc_dir / MANIFEST_NAME, data)

    def get_manifest(self, project: str, document: str) -> DocumentManifest:
        doc_dir = self._doc_dir(project, document)
        return self._read_manifest(project, document, doc_dir)

    # ---- reading revisions (checksum verified) -------------------------------
    @staticmethod
    def _find(manifest: DocumentManifest, revision_id: str | None) -> RevisionRecord:
        wanted = revision_id or manifest.head_revision_id
        for record in manifest.revisions:
            if record.revision_id == wanted:
                return record
        raise CADError(
            ErrorCode.NOT_FOUND,
            "The revision does not exist.",
            details={"revision_id": revision_id},
        )

    def _verified(self, doc_dir: Path, record: RevisionRecord) -> Path:
        path = ensure_inside(doc_dir, doc_dir / record.file, "revision file")
        if not path.is_file():
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "A revision file is missing.",
                details={
                    "reason": "REVISION_FILE_MISSING",
                    "revision_id": record.revision_id,
                },
            )
        if sha256_of(path) != record.sha256:
            logger.error("revision checksum mismatch %s", record.revision_id)
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "A revision file failed its integrity check.",
                details={
                    "reason": "CHECKSUM_MISMATCH",
                    "revision_id": record.revision_id,
                },
            )
        return path

    def revision_path(
        self, project: str, document: str, revision_id: str | None = None
    ) -> Path:
        """Path of a revision file (head by default), after verifying its sha256."""
        doc_dir = self._doc_dir(project, document)
        manifest = self._read_manifest(project, document, doc_dir)
        return self._verified(doc_dir, self._find(manifest, revision_id))

    # ---- appending revisions -------------------------------------------------
    def _append(
        self,
        doc_dir: Path,
        manifest: DocumentManifest,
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
    ) -> RevisionRecord:
        """Write the next revision file, then the manifest. Caller holds the lock."""
        number = len(manifest.revisions) + 1
        rev_dir = doc_dir / "revisions"
        rev_dir.mkdir(parents=True, exist_ok=True)
        target = rev_dir / f"r{number:04d}{SUFFIX}"
        if target.exists():  # orphan of a crashed promote: never in the manifest
            target.unlink()
        _atomic_copy(source, target)
        report_ref: str | None = None
        if validation_report is not None:
            report_path = rev_dir / f"r{number:04d}.validation.json"
            _atomic_write_bytes(
                report_path,
                json.dumps(validation_report, indent=2, sort_keys=True).encode(),
            )
            report_ref = f"revisions/{report_path.name}"
        record = RevisionRecord(
            revision_id=new_id(IdPrefix.REVISION),
            number=number,
            parent_revision_id=manifest.head_revision_id,
            file=f"revisions/{target.name}",
            sha256=sha256_of(target),
            size_bytes=target.stat().st_size,
            kind=kind,  # type: ignore[arg-type]
            adapter_id=adapter_id,
            adapter_version=adapter_version,
            operation_ids=list(operation_ids or []),
            validation_status=validation_status,  # type: ignore[arg-type]
            validation_report_ref=report_ref,
            validation_override_reason=override_reason,
            rolled_back_to=rolled_back_to,
            created_at=_now(),
            actor=actor,
        )
        updated = manifest.model_copy(deep=True)
        updated.revisions.append(record)
        updated.head_revision_id = record.revision_id
        self._write_manifest(doc_dir, updated)  # the commit point
        return record

    @staticmethod
    def _need_actor(actor: str) -> None:
        if not isinstance(actor, str) or not actor.strip():
            raise CADError(ErrorCode.INVALID_PARAMETERS, "An actor is required.")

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
    ) -> RevisionRecord:
        """Import ``source_file`` (copied, never modified) as the first revision.

        An agent run that built the file passes its validation report, adapter and
        operation ids (F10); a plain import leaves them empty (``validation_status`` none).

        If the document already exists this fails with ``CONFLICT`` unless
        ``overwrite=True``, which appends a new ``overwrite`` revision on top of
        the history (history is never rewritten).
        """
        self._need_actor(actor)
        source = Path(source_file)
        if source.suffix.lower() != SUFFIX.lower() or not source.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The source must be an existing .FCStd file.",
            )
        doc_dir = self._doc_dir(project, document)
        doc_dir.mkdir(parents=True, exist_ok=True)
        with self._lock(doc_dir):
            exists = (doc_dir / MANIFEST_NAME).is_file()
            if exists and not overwrite:
                raise CADError(
                    ErrorCode.CONFLICT,
                    "The document already exists; pass overwrite to add a new revision.",
                    details={"project": project, "document": document},
                )
            manifest = (
                self._read_manifest(project, document, doc_dir)
                if exists
                else DocumentManifest(project=project, document=document)
            )
            return self._append(
                doc_dir,
                manifest,
                source,
                kind="overwrite" if exists else "initial",
                actor=actor,
                validation_report=validation_report,
                validation_status=(validation_report or {}).get("status", "none")
                if (validation_report or {}).get("status") in ("pass", "warn", "fail")
                else "none",
                adapter_id=adapter_id,
                adapter_version=adapter_version,
                operation_ids=operation_ids,
            )

    # ---- staging -------------------------------------------------------------
    def stage(
        self, project: str, document: str, revision_id: str | None = None
    ) -> StagingArea:
        """Copy a revision (head by default) into a private staging folder."""
        doc_dir = self._doc_dir(project, document)
        manifest = self._read_manifest(project, document, doc_dir)
        record = self._find(manifest, revision_id)
        source = self._verified(doc_dir, record)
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
            base_revision_id=record.revision_id,
            base_sha256=record.sha256,
            directory=str(stage_dir),
            working_path=str(working),
            created_at=_now(),
        )
        _atomic_write_bytes(
            stage_dir / "staging.json", area.model_dump_json(indent=2).encode()
        )
        return area

    def _load_staging(self, staging: StagingArea) -> tuple[Path, Path, StagingArea]:
        """Re-read the staging record from disk; never trust caller-supplied paths."""
        doc_dir = self._doc_dir(staging.project, staging.document)
        check_name(staging.staging_id, "staging_id")
        stage_dir = ensure_inside(
            doc_dir, doc_dir / "staging" / staging.staging_id, "staging"
        )
        meta = stage_dir / "staging.json"
        if not meta.is_file():
            raise CADError(ErrorCode.NOT_FOUND, "The staging area does not exist.")
        area = StagingArea.model_validate_json(meta.read_text(encoding="utf-8"))
        return doc_dir, stage_dir, area

    def advance_staging(self, staging: StagingArea, produced_file: Path) -> None:
        """Replace the working copy with a file an operation produced (inside staging)."""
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
        """Delete a staging area. Unsaved changes need ``force=True``."""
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
    ) -> RevisionRecord:
        """Make the staged copy the next revision. The only way to create one.

        Requires a C14 report with status ``pass`` or ``warn``. A failing or
        missing report needs a non-empty ``override_reason``, which is recorded.
        The staging folder is removed on success.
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
        with self._lock(doc_dir):
            manifest = self._read_manifest(area.project, area.document, doc_dir)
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
            record = self._append(
                doc_dir,
                manifest,
                working,
                kind="promote",
                actor=actor,
                validation_report=validation_report,
                validation_status=status
                if status in ("pass", "warn", "fail")
                else "none",
                override_reason=override if status not in ("pass", "warn") else None,
                adapter_id=adapter_id,
                adapter_version=adapter_version,
                operation_ids=operation_ids,
            )
        shutil.rmtree(stage_dir, ignore_errors=True)
        return record

    def rollback_to(
        self, project: str, document: str, revision_id: str, *, actor: str
    ) -> RevisionRecord:
        """Append a new revision whose content equals an older one. History stays intact."""
        self._need_actor(actor)
        doc_dir = self._doc_dir(project, document)
        with self._lock(doc_dir):
            manifest = self._read_manifest(project, document, doc_dir)
            target = self._find(manifest, revision_id)
            source = self._verified(doc_dir, target)
            return self._append(
                doc_dir,
                manifest,
                source,
                kind="rollback",
                actor=actor,
                validation_status=target.validation_status,
                rolled_back_to=target.revision_id,
            )
