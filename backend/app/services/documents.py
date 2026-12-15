"""Document service (F12): list, import, inspect, revisions, export, download.

All reads and writes go through ``DbRevisionStore`` and the scoped repositories; files are
located by storage keys the store generated, never by client-supplied paths.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import DocumentRepository, RevisionRepository
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from backend.app.services.uploads import check_fcstd
from common.errors import CADError, ErrorCode
from storage.revisions.paths import check_name

EXPORT_FORMATS = ("FCStd",)


def revision_view(row: Any) -> dict[str, Any]:
    """A revision without storage keys or file paths."""
    return {"id": row.id, "number": row.number, "parent_revision_id": row.parent_revision_id, "sha256": row.sha256,
            "size_bytes": row.size_bytes, "kind": row.kind, "adapter_id": row.adapter_id,
            "adapter_version": row.adapter_version, "operation_ids": list(row.operation_ids or []),
            "validation_status": row.validation_status, "actor": row.actor, "created_at": row.created_at}


class DocumentService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def _store(self) -> DbRevisionStore:
        return DbRevisionStore(self.runtime.session_factory, self.runtime.workspace / "store", self.actor)

    def _doc(self, scope: Scope, name: str):  # noqa: ANN202
        with self.runtime.session_factory() as session:
            row = DocumentRepository(session, scope).find_by_name(check_name(name, "document"))
            if row is None:
                raise CADError(ErrorCode.DOCUMENT_NOT_FOUND, "The document does not exist in this project.")
            return row

    @staticmethod
    def _view(doc: Any, revisions: int) -> dict[str, Any]:
        return {"id": doc.id, "name": doc.name, "adapter_id": doc.adapter_id,
                "head_revision_id": doc.head_revision_id, "revision_count": revisions, "created_at": doc.created_at}

    def list(self, project_id: str, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        with self.runtime.session_factory() as session:
            revisions = RevisionRepository(session, scope)
            docs = sorted(DocumentRepository(session, scope).list(limit=500), key=lambda d: d.name)
            views = [self._view(d, len(revisions.for_document(d.id))) for d in docs]
        return paginate(views, lambda v: v["name"], limit, cursor)

    def import_file(self, project_id: str, name: str, uploaded: Path, adapter_id: str | None) -> dict[str, Any]:
        """Check the upload and store it as revision 1. The temp file is always removed."""
        try:
            scope = self.projects.scope(project_id, Action.DOCUMENT_IMPORT)
            check_name(name, "document")
            check_fcstd(uploaded, self.runtime.max_unpacked_bytes)
            record = self._store().init_document(scope.project_id, name, uploaded, actor=self.actor, adapter_id=adapter_id)
        finally:
            uploaded.unlink(missing_ok=True)
        return {"document": name, "revision": record.model_dump(mode="json", exclude={"file"})}

    def get(self, project_id: str, name: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            return self._view(doc, len(RevisionRepository(session, scope).for_document(doc.id)))

    def revisions(self, project_id: str, name: str, limit: int, cursor: str | None) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            views = [revision_view(r) for r in RevisionRepository(session, scope).for_document(doc.id)]
        return paginate(views, lambda v: f"{v['number']:08d}", limit, cursor)

    def inspect(self, project_id: str, name: str, revision_id: str | None) -> dict[str, Any]:
        """What is stored about a revision: metadata, checksum and the validation report saved with it.

        The file is re-verified against its checksum. A live re-inspection through a CAD
        adapter is not done here (see PROGRESS open issues).
        """
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            repo = RevisionRepository(session, scope)
            row = repo.get(revision_id or doc.head_revision_id or "")
            if row.document_id != doc.id:
                raise CADError(ErrorCode.NOT_FOUND, "The revision does not exist in this document.")
            view = revision_view(row)
            report = row.validation_report
        self._store().revision_path(scope.project_id, name, view["id"])  # raises on a tampered or missing file
        return {"document": name, "revision": view, "validation_report": report, "integrity": "verified",
                "source": "stored_revision"}

    def revision_file(self, project_id: str, name: str, revision_id: str) -> tuple[Path, dict[str, Any]]:
        """Verified path of a revision file plus its view (for an authorized download)."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            row = RevisionRepository(session, scope).get(revision_id)
            if row.document_id != doc.id:
                raise CADError(ErrorCode.NOT_FOUND, "The revision does not exist in this document.")
            view = revision_view(row)
        return self._store().revision_path(scope.project_id, name, revision_id), view

    def export(self, project_id: str, name: str, target_format: str, revision_id: str | None) -> dict[str, Any]:
        if target_format not in EXPORT_FORMATS:
            raise CADError(ErrorCode.EXPORT_UNSUPPORTED, f"Export to {target_format} is not available for stored documents yet.",
                           details={"supported": list(EXPORT_FORMATS)})
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        doc = self._doc(scope, name)
        rid = revision_id or doc.head_revision_id
        if rid is None:
            raise CADError(ErrorCode.DOCUMENT_NOT_FOUND, "The document has no revision.")
        _, view = self.revision_file(project_id, name, rid)
        return {"format": "FCStd", "revision_id": rid, "sha256": view["sha256"], "size_bytes": view["size_bytes"],
                "download_url": f"/api/v1/projects/{project_id}/documents/{name}/revisions/{rid}/download"}
