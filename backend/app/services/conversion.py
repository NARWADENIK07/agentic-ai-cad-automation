"""Geometry import and conversion export (F22, ADR D-033).

Import: a STEP or IGES upload becomes a history-free document. The adapter reads it into a scratch
document, the document is inspected (provenance must say ``feature_history: none``, or nothing is
stored), exported as a native file and saved as revision 1 with the provenance and the recognized
features kept in the validation report. Any failure raises before a revision or document row exists.

Export: the head (or a named) revision is staged, loaded into the adapter, exported to STEP, IGES
or STL, and the round-trip verdict is **recomputed here** from the adapter's numbers. The file and
its report are kept under ``<workspace>/conversions`` and served by id after a checksum check.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import AuditRepository, DocumentRepository
from backend.app.services.projects import ProjectService
from cad_adapters.base import (
    DocumentImporter,
    DocumentRef,
    ExportRequest,
    GeometryImporter,
)
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import get_logger, redact
from engineering.conversion import (
    EXPORT_FORMATS,
    IMPORT_FORMATS,
    is_history_free,
    limits_for,
    normalize_format,
    report_from_runtime,
)
from storage.revisions.paths import check_name
from storage.revisions.store import sha256_of

log = get_logger(__name__)
EXPORT_ID = re.compile(r"^art_[0-9a-f]{32}$")
SUFFIX = {"STEP": ".step", "IGES": ".iges", "STL": ".stl"}


def _raise(result: Any, fallback: ErrorCode = ErrorCode.EXECUTION_FAILED) -> None:
    """Turn a failed adapter envelope into a ``CADError`` with the same code and details."""
    error = result.error
    code = fallback
    if error is not None:
        try:
            code = ErrorCode(error.code)
        except ValueError:
            code = fallback
    raise CADError(
        code,
        error.message if error else "The CAD adapter reported a failure.",
        details=dict(error.details) if error else {},
        retryable=error.retryable if error else None,
    )


class ConversionService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def _store(self) -> DbRevisionStore:
        return DbRevisionStore(
            self.runtime.session_factory, self.runtime.workspace / "store", self.actor
        )

    def _folder(self, project_id: str, name: str) -> Path:
        return (
            self.runtime.workspace
            / "conversions"
            / project_id
            / check_name(name, "document")
        )

    def _audit(self, scope: Scope, kind: str, **data: Any) -> None:
        with self.runtime.session_factory.begin() as session:
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT), "", kind, self.actor, redact(data), utc_now()
            )

    # ------------------------------------------------------------------ import
    def import_geometry(
        self,
        project_id: str,
        name: str,
        uploaded: Path,
        source_format: str,
        adapter_id: str | None,
    ) -> dict[str, Any]:
        """STEP or IGES upload -> revision 1 of a history-free document. The upload is always removed."""
        scratch: Path | None = None
        try:
            scope = self.projects.scope(project_id, Action.DOCUMENT_IMPORT)
            check_name(name, "document")
            fmt = normalize_format(source_format)
            if fmt not in IMPORT_FORMATS:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    f"Import of {source_format} is not supported.",
                    details={"supported": list(IMPORT_FORMATS)},
                )
            with self.runtime.session_factory() as session:
                if DocumentRepository(session, scope).find_by_name(name) is not None:
                    raise CADError(
                        ErrorCode.CONFLICT,
                        "A document with this name already exists in the project.",
                    )
            adapter = self.runtime.adapter(adapter_id or self.runtime.default_adapter)
            if not isinstance(adapter, GeometryImporter):
                raise CADError(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    "This CAD adapter cannot import STEP or IGES files.",
                )
            tag = f"imp_{uuid.uuid4().hex[:24]}"
            placed = adapter.import_geometry(tag, uploaded, fmt)
            if not placed.ok:
                _raise(placed, ErrorCode.IMPORT_FAILED)
            inspected = adapter.inspect_document(DocumentRef(name=tag))
            if not inspected.ok or inspected.data is None:
                _raise(inspected)
            data = inspected.data
            if not is_history_free(
                data
            ):  # never store something we cannot label honestly
                raise CADError(
                    ErrorCode.IMPORT_FAILED,
                    "The imported document could not be confirmed as geometry-only.",
                    details={"reason": "provenance_missing"},
                )
            exported = adapter.export_document(
                ExportRequest(document=DocumentRef(name=tag), target_format="FCStd")
            )
            produced = (exported.data or {}).get("file") if exported.ok else None
            if (
                not isinstance(produced, str)
                or "://" in produced
                or not Path(produced).is_file()
            ):
                raise CADError(
                    ErrorCode.IMPORT_FAILED,
                    "The adapter produced no native file, so no revision was saved.",
                    details={"reason": "no_native_file"},
                )
            scratch = self.runtime.workspace / "uploads" / f"{tag}.FCStd"
            scratch.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(produced, scratch)
            validation = dict(
                data.get("validation") or {"status": "pass", "checks": []}
            )
            validation["provenance"] = data["provenance"]
            validation["recognized"] = data.get("recognized")
            record = self._store().init_document(
                scope.project_id,
                name,
                scratch,
                actor=self.actor,
                validation_report=validation,
                adapter_id=adapter.adapter_id,
                adapter_version=adapter.adapter_version,
                operation_ids=[placed.diagnostics.operation_id]
                if placed.diagnostics and placed.diagnostics.operation_id
                else [],
            )
            self._audit(
                scope,
                "document.import_geometry",
                document=name,
                format=fmt,
                revision_id=record.revision_id,
                feature_history="none",
            )
        finally:
            uploaded.unlink(missing_ok=True)
            if scratch is not None:
                scratch.unlink(missing_ok=True)
        return {
            "document": name,
            "revision": record.model_dump(mode="json", exclude={"file"}),
            "provenance": data["provenance"],
            "recognized": data.get("recognized"),
            "limits": limits_for(fmt),
        }

    # ------------------------------------------------------------------ export
    def export(
        self, project_id: str, name: str, target_format: str, revision_id: str | None
    ) -> dict[str, Any]:
        fmt = normalize_format(target_format)
        if fmt not in EXPORT_FORMATS:
            raise CADError(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Export to {target_format} is not available.",
                details={"supported": ["FCStd", *EXPORT_FORMATS]},
            )
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        with self.runtime.session_factory() as session:
            doc = DocumentRepository(session, scope).find_by_name(
                check_name(name, "document")
            )
            if doc is None:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND,
                    "The document does not exist in this project.",
                )
            rid, adapter_id = (
                revision_id or doc.head_revision_id,
                doc.adapter_id or self.runtime.default_adapter,
            )
        if rid is None:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The document has no revision."
            )
        adapter = self.runtime.adapter(adapter_id)
        if not isinstance(adapter, DocumentImporter):
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                "This CAD adapter cannot load a stored document for export.",
            )
        store = self._store()
        staging = store.stage(scope.project_id, name, rid)
        try:
            tag = f"exp_{uuid.uuid4().hex[:24]}"
            placed = adapter.import_document(tag, Path(staging.working_path))
            if not placed.ok:
                _raise(placed)
            result = adapter.export_document(
                ExportRequest(document=DocumentRef(name=tag), target_format=fmt)
            )
            if not result.ok or result.data is None:
                _raise(result, ErrorCode.EXPORT_FAILED)
            produced = result.data.get("file")
            if (
                not isinstance(produced, str)
                or "://" in produced
                or not Path(produced).is_file()
            ):
                raise CADError(ErrorCode.EXPORT_FAILED, "The adapter produced no file.")
            raw = result.data.get("round_trip")
            if not isinstance(raw, dict):
                raise CADError(
                    ErrorCode.EXPORT_FAILED,
                    "The adapter gave no round-trip measurements, so the file is not trusted.",
                    details={"reason": "no_round_trip"},
                )
            tol = self.runtime.tolerances
            report = report_from_runtime(
                raw, linear_mm=tol.linear_mm, volume_relative=tol.volume_relative
            )
            if report.status != "pass":
                raise CADError(
                    ErrorCode.EXPORT_FAILED,
                    f"The exported {fmt} does not reproduce the model.",
                    details={
                        "reason": "round_trip_failed",
                        "round_trip": report.model_dump(mode="json"),
                    },
                )
            export_id = new_id(IdPrefix.ARTIFACT)
            folder = self._folder(scope.project_id, name)
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{export_id}{SUFFIX[fmt]}"
            shutil.copyfile(produced, target)
            meta = {
                "export_id": export_id,
                "document": name,
                "revision_id": rid,
                "format": fmt,
                "file": target.name,
                "sha256": sha256_of(target),
                "size_bytes": target.stat().st_size,
                "round_trip": report.model_dump(mode="json"),
                "limits": limits_for(fmt),
                "warnings": [
                    w.model_dump(mode="json") if hasattr(w, "model_dump") else w
                    for w in result.warnings
                ],
            }
            (folder / f"{export_id}.json").write_text(
                json.dumps(meta), encoding="utf-8"
            )
        finally:
            try:
                store.discard(staging, force=True)
            except CADError:
                pass
        self._audit(
            scope,
            "document.export",
            document=name,
            format=fmt,
            revision_id=rid,
            export_id=export_id,
        )
        return {
            **{k: v for k, v in meta.items() if k != "file"},
            "download_url": f"/api/v1/projects/{scope.project_id}/documents/{name}/exports/{export_id}/download",
        }

    def export_file(
        self, project_id: str, name: str, export_id: str
    ) -> tuple[Path, dict[str, Any]]:
        """Verified path of a stored conversion export. The id is validated before any path is built."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        if not EXPORT_ID.fullmatch(export_id):
            raise CADError(ErrorCode.NOT_FOUND, "The export does not exist.")
        folder = self._folder(scope.project_id, name)
        try:
            meta = json.loads(
                (folder / f"{export_id}.json").read_text(encoding="utf-8")
            )
            path = (folder / meta["file"]).resolve()
        except (OSError, ValueError, KeyError) as exc:
            raise CADError(ErrorCode.NOT_FOUND, "The export does not exist.") from exc
        if (
            not path.is_relative_to(folder.resolve())
            or not path.is_file()
            or sha256_of(path) != meta.get("sha256")
        ):
            raise CADError(
                ErrorCode.NOT_FOUND,
                "The export is missing or failed its integrity check.",
            )
        return path, meta
