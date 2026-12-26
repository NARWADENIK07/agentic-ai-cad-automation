"""Document service (F12): list, import, inspect, revisions, export, download.

All reads and writes go through ``DbRevisionStore`` and the scoped repositories; files are
located by storage keys the store generated, never by client-supplied paths.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action, AssistantGrant
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories import ProjectRepository
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import (
    AuditRepository,
    DocumentRepository,
    DrawingSpecRepository,
    OperationRepository,
    RevisionRepository,
)
from backend.app.services import idempotency
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from backend.app.services.uploads import check_fcstd
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import redact
from backend.app.database.base import utc_now
from storage.revisions.paths import check_name

EXPORT_FORMATS = (
    "FCStd",
)  # stored copies; STEP, IGES and STL go through ``ConversionService`` (F22)


def revision_view(row: Any) -> dict[str, Any]:
    """A revision without storage keys or file paths."""
    return {
        "id": row.id,
        "number": row.number,
        "parent_revision_id": row.parent_revision_id,
        "sha256": row.sha256,
        "size_bytes": row.size_bytes,
        "kind": row.kind,
        "adapter_id": row.adapter_id,
        "adapter_version": row.adapter_version,
        "operation_ids": list(row.operation_ids or []),
        "validation_status": row.validation_status,
        "change_request_id": row.change_request_id,
        "actor": row.actor,
        "created_at": row.created_at,
    }


class DocumentService:
    def __init__(
        self,
        runtime: ApiRuntime,
        actor: str,
        assistant: AssistantGrant | None = None,
    ) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor, assistant)

    def _store(self) -> DbRevisionStore:
        return DbRevisionStore(
            self.runtime.session_factory, self.runtime.workspace / "store", self.actor
        )

    def _doc(self, scope: Scope, name: str):  # noqa: ANN202
        with self.runtime.session_factory() as session:
            row = DocumentRepository(session, scope).find_by_name(
                check_name(name, "document")
            )
            if row is None:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND,
                    "The document does not exist in this project.",
                )
            return row

    @staticmethod
    def _view(
        doc: Any, revisions: list[Any], sources: dict[str, str]
    ) -> dict[str, Any]:
        head = next((r for r in revisions if r.id == doc.head_revision_id), None)
        return {
            "id": doc.id,
            "name": doc.name,
            "document_type": doc.document_type,
            # D-058: the part a drawing was made from; null for every other document.
            "source_document": sources.get(doc.head_revision_id or ""),
            "adapter_id": doc.adapter_id,
            "head_revision_id": doc.head_revision_id,
            "revision_count": len(revisions),
            "head_revision_number": head.number if head else None,
            "validation_status": head.validation_status if head else None,
            "created_at": doc.created_at,
        }

    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        with self.runtime.session_factory() as session:
            revisions = RevisionRepository(session, scope)
            docs = sorted(
                DocumentRepository(session, scope).list(limit=500), key=lambda d: d.name
            )
            role = self._role(project_id)
            sources = DrawingSpecRepository(session, scope).source_names(
                d.head_revision_id for d in docs if d.head_revision_id
            )
            views = [
                {
                    **self._view(d, revisions.for_document(d.id), sources),
                    "role": role,
                }
                for d in docs
            ]
        return paginate(views, lambda v: v["name"], limit, cursor)

    def import_file(
        self, project_id: str, name: str, uploaded: Path, adapter_id: str | None
    ) -> dict[str, Any]:
        """Check the upload and store it as revision 1. The temp file is always removed."""
        try:
            scope = self.projects.scope(project_id, Action.DOCUMENT_IMPORT)
            check_name(name, "document")
            check_fcstd(uploaded, self.runtime.max_unpacked_bytes)
            record = self._store().init_document(
                scope.project_id,
                name,
                uploaded,
                actor=self.actor,
                adapter_id=adapter_id,
            )
        finally:
            uploaded.unlink(missing_ok=True)
        return {
            "document": name,
            "revision": record.model_dump(mode="json", exclude={"file"}),
        }

    def _role(self, project_id: str) -> str:
        with self.runtime.session_factory() as session:
            return ProjectRepository(session, self.actor).role_in(project_id)

    def get(self, project_id: str, name: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            view = self._view(
                doc,
                RevisionRepository(session, scope).for_document(doc.id),
                DrawingSpecRepository(session, scope).source_names(
                    [doc.head_revision_id or ""]
                ),
            )
        return {**view, "role": self._role(project_id)}

    def revisions(
        self, project_id: str, name: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            views = [
                revision_view(r)
                for r in RevisionRepository(session, scope).for_document(doc.id)
            ]
        return paginate(views, lambda v: f"{v['number']:08d}", limit, cursor)

    def inspect(
        self, project_id: str, name: str, revision_id: str | None
    ) -> dict[str, Any]:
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
                raise CADError(
                    ErrorCode.NOT_FOUND, "The revision does not exist in this document."
                )
            view = revision_view(row)
            report = row.validation_report
            features = self._features(session, scope, repo.for_document(doc.id), row)
        self._store().revision_path(
            scope.project_id, name, view["id"]
        )  # raises on a tampered or missing file
        report = report or {}
        provenance = report.get("provenance") if isinstance(report, dict) else None
        out = {
            "document": name,
            "revision": view,
            "validation_report": report,
            "integrity": "verified",
            "source": "stored_revision",
            "features": features,
            # F22: only what was stored; a revision with no stored provenance is "unknown", never assumed native
            "provenance": provenance or {"feature_history": "unknown"},
        }
        if isinstance(report, dict) and report.get("recognized") is not None:
            out["recognized"] = report["recognized"]
        return out

    @staticmethod
    def _features(
        session: Any, scope: Scope, revisions: list[Any], row: Any
    ) -> list[dict[str, str]]:
        """Which feature the studio made with which operation, up to this revision, in order (F58). Names only: a size
        may have changed since, so sizes come from the measured checks. Empty for a document that was imported."""
        made = [i for r in revisions if r.number <= row.number for i in r.operation_ids or []]  # fmt: skip
        rows = {
            o.operation_id: o for o in OperationRepository(session, scope).done(made)
        }
        features: dict[str, str] = {}
        for operation in (rows[i] for i in made if i in rows):
            if operation.feature_id:
                features.setdefault(operation.feature_id, operation.operation)
        return [{"id": k, "operation": v} for k, v in features.items()]

    def _revision_row(
        self, session: Any, scope: Scope, doc: Any, revision_id: str
    ) -> Any:
        row = RevisionRepository(session, scope).get(revision_id)
        if row.document_id != doc.id:
            raise CADError(
                ErrorCode.NOT_FOUND, "The revision does not exist in this document."
            )
        return row

    def diff(
        self, project_id: str, name: str, from_id: str | None, to_id: str | None
    ) -> dict[str, Any]:
        """Compare two revisions from stored data only: metadata and the validation reports saved with them.

        No CAD call. Parameter values are not stored per revision, so ``parameters`` says so.
        """
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        doc = self._doc(scope, name)
        if (
            not from_id or not to_id
        ):  # checked after authorization so a non-member always sees NOT_FOUND
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "Give the revisions to compare as `from` and `to`.",
            )
        with self.runtime.session_factory() as session:
            a = self._revision_row(session, scope, doc, from_id)
            b = self._revision_row(session, scope, doc, to_id)
            va, vb = revision_view(a), revision_view(b)
            ra, rb = a.validation_report or {}, b.validation_report or {}
        checks_a = {c.get("id"): c for c in ra.get("checks", []) if isinstance(c, dict)}
        checks_b = {c.get("id"): c for c in rb.get("checks", []) if isinstance(c, dict)}
        checks = []
        for cid in sorted(set(checks_a) | set(checks_b), key=str):
            ca, cb = checks_a.get(cid), checks_b.get(cid)
            keys = ("expected", "measured", "status")
            changed = (
                ca is None or cb is None or any(ca.get(k) != cb.get(k) for k in keys)
            )
            checks.append(
                {
                    "id": cid,
                    "unit": (cb or ca or {}).get("unit"),
                    "changed": changed,
                    "from": None if ca is None else {k: ca.get(k) for k in keys},
                    "to": None if cb is None else {k: cb.get(k) for k in keys},
                }
            )
        ops_a, ops_b = set(va["operation_ids"]), set(vb["operation_ids"])
        return {
            "document": name,
            "from": va,
            "to": vb,
            "metadata": {
                "size_bytes": {"from": va["size_bytes"], "to": vb["size_bytes"]},
                "validation_status": {
                    "from": va["validation_status"],
                    "to": vb["validation_status"],
                },
                "operations_added": sorted(ops_b - ops_a),
                "operations_removed": sorted(ops_a - ops_b),
            },
            "checks": checks,
            "parameters": "not_recorded",
            "source": "stored_revisions",
        }

    def rollback(
        self,
        project_id: str,
        name: str,
        revision_id: str,
        confirm_name: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """New revision with the content of ``revision_id`` (history is never rewritten). The caller must
        type the document name. Audited in the same project."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_ROLLBACK)
        doc = self._doc(scope, name)
        if confirm_name != name:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "Type the document name to confirm the rollback.",
                details={"field": "confirm_name"},
            )

        def create() -> tuple[str, dict[str, Any]]:
            with self.runtime.session_factory() as session:
                row = self._revision_row(session, scope, doc, revision_id)
                if doc.head_revision_id == row.id:
                    raise CADError(
                        ErrorCode.INVALID_OPERATION,
                        "This is already the current revision.",
                    )
                target_number = row.number
            record = self._store().rollback_to(
                scope.project_id, name, revision_id, actor=self.actor
            )
            with self.runtime.session_factory.begin() as session:
                AuditRepository(session, scope).add(
                    new_id(IdPrefix.AUDIT),
                    "",
                    "document.rollback",
                    self.actor,
                    redact(
                        {
                            "document": name,
                            "rolled_back_to": revision_id,
                            "rolled_back_to_number": target_number,
                            "new_revision_id": record.revision_id,
                            "new_number": record.number,
                        }
                    ),
                    utc_now(),
                )
            view = {
                "document": name,
                "revision": record.model_dump(mode="json", exclude={"file"}),
            }
            return record.revision_id, view

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "rollback",
            idempotency_key,
            {"document": name, "revision_id": revision_id},
            create,
            old=idempotency.OldScope("rollback:", name, {"revision_id": revision_id}),
        )

    def revision_file(
        self, project_id: str, name: str, revision_id: str
    ) -> tuple[Path, dict[str, Any]]:
        """Verified path of a revision file plus its view (for an authorized download)."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        doc = self._doc(scope, name)
        with self.runtime.session_factory() as session:
            row = RevisionRepository(session, scope).get(revision_id)
            if row.document_id != doc.id:
                raise CADError(
                    ErrorCode.NOT_FOUND, "The revision does not exist in this document."
                )
            view = revision_view(row)
        return self._store().revision_path(scope.project_id, name, revision_id), view

    def export(
        self,
        project_id: str,
        name: str,
        target_format: str,
        revision_id: str | None,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """One export, by document type and format. A repeated ``Idempotency-Key`` returns the first answer."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        drawing = self._doc(scope, name).document_type == "drawing"

        def create() -> tuple[str, dict[str, Any]]:
            if drawing:
                from backend.app.services.drawing_export import export_drawing
                from backend.app.services.drawing_sheets import DrawingSheetService

                sheets = DrawingSheetService(self.runtime, self.actor)
                view = export_drawing(
                    sheets, project_id, name, target_format, revision_id
                )
            else:
                view = self._export_part(project_id, name, target_format, revision_id)
            return view.get("export_id") or view["revision_id"], view

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "export",
            idempotency_key,
            {"document": name, "format": target_format, "revision_id": revision_id},
            create,
        )

    def _export_part(
        self, project_id: str, name: str, target_format: str, revision_id: str | None
    ) -> dict[str, Any]:
        if target_format in ("PDF", "SVG", "DXF"):
            raise CADError(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Only a drawing can be exported to {target_format}. Make a drawing of this part first.",
                details={"supported": ["FCStd", "STEP", "IGES", "STL"]},
            )
        if target_format in ("STEP", "IGES", "STL"):
            from backend.app.services.conversion import ConversionService

            return ConversionService(self.runtime, self.actor).export(
                project_id, name, target_format, revision_id
            )
        if target_format not in EXPORT_FORMATS:
            raise CADError(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Export to {target_format} is not available for stored documents yet.",
                details={"supported": list(EXPORT_FORMATS)},
            )
        scope = self.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
        doc = self._doc(scope, name)
        rid = revision_id or doc.head_revision_id
        if rid is None:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The document has no revision."
            )
        _, view = self.revision_file(project_id, name, rid)
        return {
            "format": "FCStd",
            "revision_id": rid,
            "sha256": view["sha256"],
            "size_bytes": view["size_bytes"],
            "download_url": f"/api/v1/projects/{project_id}/documents/{name}/revisions/{rid}/download",
        }
