"""Change requests and impact reports (F21, ADR D-032).

Flow: ``create`` stages the head revision, runs the change on a copy through the adapter (dry run),
stores the impact report and leaves the request ``analyzed`` (or ``failed``, or ``unchanged`` when the document
already has every requested size and nothing was run, D-074). ``approve`` records the
decision, runs the change again on a fresh staged copy, refuses to promote unless the new result agrees
with the approved report, then promotes a new revision linked to the request. The base revision file and
every earlier revision are never modified. ``reject`` changes nothing in the document.

The dry run is synchronous inside the HTTP call (a few CAD calls); a job form is future work.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, NamedTuple

from agent_core.execution.artifacts import (
    native_artifact,
    preview_artifact,
    revision_title,
)
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import (
    AuditRepository,
    ChangeRequestRepository,
    DocumentRepository,
    ImpactReportRepository,
    RevisionRepository,
)
from backend.app.services import idempotency
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from cad_adapters.base import CADAdapter, DocumentImporter, DocumentRef, ExportRequest
from common.cancellation import use_call_timeout
from common.config import Tolerances
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import get_logger, redact
from common.units import parse_quantity
from engineering.change_intelligence import (
    ChangeRecord,
    ChangeSpec,
    DryRun,
    addressable_parameters,
    already_there,
    find_parameter,
    nothing_to_change,
    ImpactReport,
    check_transition,
    reports_agree,
    run_dry_run,
)
from storage.revisions.paths import check_name

log = get_logger(__name__)
_IDENT = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def _tag(change_id: str, suffix: str) -> str:
    """Adapter-workspace document tag, unique per change request and phase (``a`` analysis, ``b`` apply)."""
    return change_id.removeprefix(IdPrefix.CHANGE.value)[:12] + suffix


def _error_dict(exc: CADError) -> dict[str, Any]:
    return {
        "code": exc.code.value,
        "message": exc.message,
        "retryable": bool(exc.retryable),
        "details": exc.details,
    }


MAX_CHANGES = 20


def _specs(document: str, body: dict[str, Any]) -> list[ChangeSpec]:
    """The changes of a request body: ``changes[]``, or the three single fields (CH-8, D-072)."""
    several = body.get("changes")
    single = [body.get(k) for k in ("feature_id", "parameter", "new_value")]
    if several is not None and any(v is not None for v in single):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "Send either changes, or feature_id, parameter and new_value.",
            details={"field": "changes"},
        )
    items = [body] if several is None else list(several)
    if not 1 <= len(items) <= MAX_CHANGES:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"A request holds 1 to {MAX_CHANGES} changes.",
            details={"field": "changes"},
        )
    specs: list[ChangeSpec] = []
    for item in items:
        feature_id = str(item.get("feature_id") or "")
        parameter = str(item.get("parameter") or "")
        if not _IDENT.match(feature_id) or not _IDENT.match(parameter):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "feature_id and parameter must be plain names.",
                details={"field": "feature_id"},
            )
        if any((s.feature_id, s.parameter) == (feature_id, parameter) for s in specs):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"The request changes {feature_id}.{parameter} twice.",
                details={"field": "changes"},
            )
        value = parse_quantity(item.get("new_value"), name="new_value")
        specs.append(
            ChangeSpec(
                document=document,
                feature_id=feature_id,
                parameter=parameter,
                new_value_mm=value.to_mm(allow_negative=True),
            )
        )
    return specs


def _request_row(document: str, specs: list[ChangeSpec]) -> dict[str, Any]:
    """What ``change_requests.request`` stores. One change keeps the shape it always had."""
    rows = [
        {
            "feature_id": s.feature_id,
            "parameter": s.parameter,
            "new_value_mm": s.new_value_mm,
        }
        for s in specs
    ]
    return {"document": document, **(rows[0] if len(rows) == 1 else {"changes": rows})}


def _idempotency_body(asked: dict[str, Any]) -> dict[str, Any]:
    body = dict(asked)
    if "new_value_mm" in body:  # the key of a stored single change stays valid
        body["value"] = body.pop("new_value_mm")
    return body


def change_view(
    row: Any, report_row: Any | None, document_name: str | None
) -> dict[str, Any]:
    """A change request with its latest impact report. No paths, no storage keys."""
    report = None if report_row is None else report_row.report
    return {
        "id": row.id,
        "project_id": row.project_id,
        "document": document_name,
        "status": row.status,
        "request": row.request,
        "base_revision_id": row.base_revision_id,
        "result_revision_id": row.result_revision_id,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at,
        "error": row.error,
        "report": report,
        "report_hash": None if report_row is None else report_row.report_hash,
        "approvable": bool(report)
        and report.get("outcome") == "ok"
        and (report.get("validation") or {}).get("status") != "fail",
    }


def _nothing_new(
    document: str, inspection: dict[str, Any], changes: list[ChangeRecord]
) -> str | None:
    """The answer when the document already has every requested size, else ``None`` (D-074)."""
    if (inspection.get("validation") or {}).get("status") == "fail" or not (
        already_there(inspection, changes, Tolerances().linear_mm)
    ):
        return None
    return nothing_to_change(
        document,
        [(f"{c.feature_id}.{c.parameter}", float(c.old_mm or 0)) for c in changes],
    )


# Why a change is not in the old tab, when the user should know (C23 ``reason``)
_NEW_TAB = {
    "being_edited": "the part is being edited there",
    "changed_by_hand": "the part was changed by hand there",
    "change_failed": "the change could not be drawn in the old one",
    "result_differs": "the change could not be drawn in the old one",
}


class _Saved(NamedTuple):
    """What an applied change left behind: the stored revision, and the document in the adapter's workspace."""

    name: str
    revision_id: str
    adapter: CADAdapter
    document: str
    number: int
    base_revision_id: str
    changes: list[tuple[str, str, float]]
    body: dict[str, Any]  # the measured body of the saved part (C15)


class ChangeService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    # ---- helpers --------------------------------------------------------------------
    def _store(self) -> DbRevisionStore:
        return DbRevisionStore(
            self.runtime.session_factory, self.runtime.workspace / "store", self.actor
        )

    def _audit(self, scope: Scope, kind: str, **data: Any) -> None:
        with self.runtime.session_factory.begin() as session:
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT), "", kind, self.actor, redact(data), utc_now()
            )

    def _document_name(self, scope: Scope, document_id: str | None) -> str | None:
        if document_id is None:
            return None
        with self.runtime.session_factory() as session:
            return DocumentRepository(session, scope).get(document_id).name

    def _view(self, scope: Scope, change_id: str) -> dict[str, Any]:
        with self.runtime.session_factory() as session:
            row = ChangeRequestRepository(session, scope).get(change_id)
            report = ImpactReportRepository(session, scope).latest_for(change_id)
            name = (
                DocumentRepository(session, scope).get(row.document_id).name
                if row.document_id
                else None
            )
            view = change_view(row, report, name)
            if (
                row.result_revision_id
            ):  # the agent report and the UI show which revision this change made
                rev = RevisionRepository(session, scope).get(row.result_revision_id)
                view["result_revision"] = {
                    "revision_id": rev.id,
                    "number": rev.number,
                    "sha256": rev.sha256,
                    "size_bytes": rev.size_bytes,
                    "validation_status": rev.validation_status,
                }
            return view

    def _set(
        self, scope: Scope, change_id: str, new_status: str, **fields: Any
    ) -> None:
        """Move a request to ``new_status`` (checked against the state machine) in one transaction."""
        with self.runtime.session_factory.begin() as session:
            row = ChangeRequestRepository(session, scope).get(change_id)
            check_transition(row.status, new_status)
            row.status = new_status
            for key, value in fields.items():
                setattr(row, key, value)

    def _run(
        self,
        scope: Scope,
        document: str,
        base_revision_id: str,
        adapter_id: str,
        specs: list[ChangeSpec],
        tag: str,
        change_id: str,
        may_be_unchanged: bool = False,
    ) -> tuple[DryRun, Any]:
        """Stage the base revision and run the change on it. Returns the dry run and the (still open) staging.

        Adapter problems become a failed report, never an exception, so the user always gets a report.
        """
        store = self._store()
        staging = store.stage(scope.project_id, document, base_revision_id)
        try:
            adapter = self.runtime.adapter(adapter_id)
        except CADError as exc:
            changes = [
                ChangeRecord(
                    feature_id=s.feature_id,
                    parameter=s.parameter,
                    new_mm=s.new_value_mm,
                )
                for s in specs
            ]
            report = ImpactReport(
                document=document,
                base_revision_id=base_revision_id,
                change_request_id=change_id,
                outcome="failed",
                change=changes[0],
                changes=changes,
                error=_error_dict(exc),
            ).with_hash()
            return DryRun(report, None, None, None, None), staging
        with use_call_timeout(
            self.runtime.change_call_timeout_seconds
        ):  # each CAD process, not the whole run
            dry = run_dry_run(
                adapter,
                Path(staging.working_path),
                specs,
                tag,
                operation_id=new_id(IdPrefix.OPERATION),
                base_revision_id=base_revision_id,
                change_request_id=change_id,
                skip=(lambda now, changes: _nothing_new(document, now, changes))
                if may_be_unchanged
                else None,
            )
        return dry, staging

    def _discard(self, staging: Any) -> None:
        try:
            self._store().discard(staging, force=True)
        except CADError:  # already promoted or removed
            pass

    # ---- use cases ------------------------------------------------------------------
    def create(
        self, project_id: str, body: dict[str, Any], idempotency_key: str | None = None
    ) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id, Action.CHANGE_CREATE)
        name = check_name(str(body.get("document", "")), "document")
        specs = _specs(name, body)
        with self.runtime.session_factory() as session:
            doc = DocumentRepository(session, scope).find_by_name(name)
            if doc is None:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND,
                    "The document does not exist in this project.",
                )
            if doc.head_revision_id is None:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND, "The document has no revision."
                )
            doc_id, base, adapter_id = (
                doc.id,
                doc.head_revision_id,
                doc.adapter_id or self.runtime.default_adapter,
            )
        asked = _request_row(name, specs)

        def create() -> tuple[str, dict[str, Any]]:
            change_id = new_id(IdPrefix.CHANGE)
            with self.runtime.session_factory.begin() as session:
                ChangeRequestRepository(session, scope)._add(
                    id=change_id,
                    document_id=doc_id,
                    status="draft",
                    base_revision_id=base,
                    created_by=self.actor,
                    request=asked,
                )
            dry, staging = self._run(
                scope,
                name,
                base,
                adapter_id,
                specs,
                _tag(change_id, "a"),
                change_id,
                may_be_unchanged=True,
            )
            self._discard(staging)
            report = dry.report
            with self.runtime.session_factory.begin() as session:
                ImpactReportRepository(session, scope)._add(
                    id=new_id(IdPrefix.IMPACT),
                    change_request_id=change_id,
                    report=report.model_dump(mode="json"),
                    report_hash=report.report_hash,
                )
            if report.outcome == "unchanged":
                self._set(scope, change_id, "unchanged")
            elif report.approvable:
                self._set(scope, change_id, "analyzed")
            else:
                self._set(
                    scope,
                    change_id,
                    "failed",
                    error=report.error
                    or {
                        "code": "VALIDATION_FAILED",
                        "message": "The dry run failed validation.",
                    },
                )
            self._audit(
                scope,
                "change.create",
                change_id=change_id,
                **asked,
                outcome=report.outcome,
                base_revision_id=base,
            )
            return change_id, self._view(scope, change_id)

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "change.create",
            idempotency_key,
            _idempotency_body(asked),
            create,
        )

    def resolve(
        self, project_id: str, document: str, parameter_name: str
    ) -> dict[str, Any]:
        """Which parameters of the head revision match the user's wording (read-only; one inspection).

        Returns ``{"matches": [...], "available": [labels]}``. Zero or several matches are the caller's cue to ask.
        """
        data = self.inspect_head(project_id, document)
        return {
            "matches": find_parameter(data, parameter_name),
            "available": [p["label"] for p in addressable_parameters(data)],
            # F22: a document imported from STEP or IGES has no parameters to change; the caller says so
            "feature_history": (data.get("provenance") or {}).get("feature_history"),
        }

    def documents(
        self, project_id: str, conversation_id: str | None
    ) -> dict[str, list[str]]:
        """Document names of the project, and those a request of this conversation saved, newest first (CH-8)."""
        scope = self.projects.scope(project_id, Action.CHANGE_CREATE)
        with self.runtime.session_factory() as session:
            repo = DocumentRepository(session, scope)
            chat = (
                repo.saved_in_conversation(conversation_id) if conversation_id else []
            )
            return {"chat": chat, "all": repo.names()}

    def inspect_head(self, project_id: str, document: str) -> dict[str, Any]:
        """The C15 inspection of the head revision, made on a staged copy (read-only)."""
        scope = self.projects.scope(project_id, Action.CHANGE_CREATE)
        name = check_name(document, "document")
        with self.runtime.session_factory() as session:
            doc = DocumentRepository(session, scope).find_by_name(name)
            if doc is None or doc.head_revision_id is None:
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND,
                    f"There is no document named '{name}' in this project.",
                )
            base, adapter_id = (
                doc.head_revision_id,
                doc.adapter_id or self.runtime.default_adapter,
            )
        store = self._store()
        staging = store.stage(scope.project_id, name, base)
        try:
            adapter = self.runtime.adapter(adapter_id)
            if not isinstance(adapter, DocumentImporter):
                raise CADError(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    "This adapter cannot load an existing document.",
                )
            tag = new_id(IdPrefix.CHANGE).removeprefix(IdPrefix.CHANGE.value)[:12] + "r"
            with use_call_timeout(self.runtime.change_call_timeout_seconds):
                placed = adapter.import_document(tag, Path(staging.working_path))
                inspected = (
                    adapter.inspect_document(DocumentRef(name=tag))
                    if placed.ok
                    else placed
                )
            if not inspected.ok or inspected.data is None:
                err = inspected.error
                raise CADError(
                    ErrorCode(err.code) if err else ErrorCode.EXECUTION_FAILED,
                    err.message if err else "The document could not be inspected.",
                    retryable=bool(err and err.retryable),
                )
        finally:
            self._discard(staging)
        return inspected.data

    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.CHANGE_READ)
        with self.runtime.session_factory() as session:
            names = {
                d.id: d.name for d in DocumentRepository(session, scope).list(limit=500)
            }
            reports = ImpactReportRepository(session, scope)
            views = [
                change_view(r, reports.latest_for(r.id), names.get(r.document_id or ""))
                for r in ChangeRequestRepository(session, scope).for_project()
            ]
        for (
            view
        ) in views:  # the list stays small: the full report is on the detail route
            view.pop("report", None)
        return paginate(views, lambda v: v["id"], limit, cursor)

    def get(self, project_id: str, change_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.CHANGE_READ)
        return self._view(scope, change_id)

    def reject(
        self, project_id: str, change_id: str, reason: str | None = None
    ) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.CHANGE_DECIDE)
        self._set(
            scope, change_id, "rejected", decided_by=self.actor, decided_at=utc_now()
        )
        self._audit(
            scope, "change.reject", change_id=change_id, reason=(reason or "")[:500]
        )
        return self._view(scope, change_id)

    def approve(
        self, project_id: str, change_id: str, report_hash: str | None
    ) -> dict[str, Any]:
        """Approve the reviewed report and apply it as a new revision, or refuse and say why."""
        return self._apply(project_id, change_id, report_hash)[0]

    def approve_with_files(
        self,
        project_id: str,
        change_id: str,
        report_hash: str | None,
        window: Any = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
        """``approve`` for the agent: ``(view, artifacts, notes)``, the saved file and its 3D preview (D-075).

        The artifacts hold paths, so they stay out of the view. A preview that fails is a note, never an error:
        the revision is saved by then. ``window`` is an adapter with ``show_revision``: it shows the change too (D-077).
        """
        view, saved = self._apply(project_id, change_id, report_hash)
        scope = self.projects.scope(project_id, Action.CHANGE_DECIDE)
        folder = self.runtime.workspace / "artifacts" / scope.project_id / saved.name
        native = native_artifact(
            self._store().revision_path(
                scope.project_id, saved.name, saved.revision_id
            ),
            saved.revision_id,
        )
        try:
            with use_call_timeout(self.runtime.change_call_timeout_seconds):
                capabilities = saved.adapter.get_capabilities()
                if capabilities.data is None:
                    raise CADError(
                        ErrorCode.EXPORT_FAILED, "the adapter did not answer."
                    )
                preview, note = preview_artifact(
                    saved.adapter,
                    capabilities.data,
                    DocumentRef(name=saved.document),
                    folder / f"{saved.revision_id}.glb",
                    native,
                )
        except Exception as exc:  # noqa: BLE001 - the change is saved; only its picture is missing
            log.error(
                "preview after a change failed",
                extra={"change_id": change_id, "error_type": type(exc).__name__},
            )
            preview = None
            reason = exc.message if isinstance(exc, CADError) else "the export failed."
            note = f"No 3D preview: {reason}"
        notes = [note] if note else []
        if window is not None:
            shown = self._show(scope, window, saved, Path(native["path"]))
            notes += [shown] if shown else []
        return view, [native] + ([preview] if preview else []), notes

    def _made_here(self, scope: Scope, document: str, revision_id: str) -> bool:
        """Did the studio make every revision up to this one? An upload or an imported geometry file is not."""
        with self.runtime.session_factory() as session:
            doc = DocumentRepository(session, scope).find_by_name(document)
            rows = (
                []
                if doc is None
                else RevisionRepository(session, scope).for_document(doc.id)
            )
            for row in rows:
                came_in = (
                    not row.operation_ids
                    or "provenance" in (row.validation_report or {})
                ) and row.kind != "rollback"
                if came_in:
                    return False
                if row.id == revision_id:
                    return True
        return False

    def _show(self, scope: Scope, window: Any, saved: _Saved, file: Path) -> str | None:
        """Show the saved change in the person's FreeCAD window. Returns a note for the user, never an error."""
        if not self._made_here(scope, saved.name, saved.revision_id):
            return (
                "Not shown in FreeCAD: only parts made by the studio are opened there."
            )
        try:
            _, reason = window.show_revision(
                file,
                base=saved.base_revision_id,
                revision=saved.revision_id,
                title=revision_title(saved.name, saved.number),
                changes=saved.changes,
                size_mm=list(saved.body["bounding_box_mm"]["size"]),
                volume_mm3=saved.body["volume_mm3"],
            )
        except CADError as exc:
            log.info(
                "change not shown in the window", extra={"error_code": exc.code.value}
            )
            return f"Not shown in FreeCAD: {exc.message}"
        except Exception as exc:  # noqa: BLE001 - the change is saved; only the window is behind
            log.error(
                "showing a change failed", extra={"error_type": type(exc).__name__}
            )
            return "Not shown in FreeCAD: the window did not answer as expected."
        why = _NEW_TAB.get(reason or "")
        return f"Shown in a new tab in FreeCAD, because {why}." if why else None

    def _apply(
        self, project_id: str, change_id: str, report_hash: str | None
    ) -> tuple[dict[str, Any], _Saved]:
        scope = self.projects.scope(project_id, Action.CHANGE_DECIDE)
        with self.runtime.session_factory() as session:
            row = ChangeRequestRepository(session, scope).get(change_id)
            report_row = ImpactReportRepository(session, scope).latest_for(change_id)
            status, base, document_id, request = (
                row.status,
                row.base_revision_id,
                row.document_id,
                dict(row.request),
            )
            stored_hash, stored = (
                (report_row.report_hash, report_row.report)
                if report_row
                else (None, None)
            )
            doc = (
                DocumentRepository(session, scope).get(document_id)
                if document_id
                else None
            )
            head, adapter_id, name = (
                (doc.head_revision_id, doc.adapter_id, doc.name)
                if doc
                else (None, None, "")
            )
        check_transition(status, "approved")  # only an analyzed request can be approved
        if report_hash is None or report_hash != stored_hash or stored is None:
            raise CADError(
                ErrorCode.APPROVAL_REQUIRED,
                "Approve the impact report you reviewed: send its report_hash.",
                details={"expected": stored_hash},
            )
        if head != base:
            self._set(scope, change_id, "stale")
            self._audit(
                scope, "change.stale", change_id=change_id, base=base, head=head
            )
            raise CADError(
                ErrorCode.CONFLICT,
                "The document changed after this report was made. Analyze the change again.",
                details={"base_revision_id": base, "head_revision_id": head},
            )
        self._set(
            scope, change_id, "approved", decided_by=self.actor, decided_at=utc_now()
        )
        self._audit(
            scope, "change.approve", change_id=change_id, report_hash=stored_hash
        )
        specs = [
            ChangeSpec(
                document=name,
                feature_id=item["feature_id"],
                parameter=item["parameter"],
                new_value_mm=item["new_value_mm"],
            )
            for item in request.get("changes") or [request]
        ]
        staging = None
        try:
            dry, staging = self._run(
                scope,
                name,
                base,
                adapter_id or self.runtime.default_adapter,
                specs,
                _tag(change_id, "b"),
                change_id,
            )
            if dry.document is None or not reports_agree(
                ImpactReport.model_validate(stored), dry.report
            ):
                self._set(scope, change_id, "stale")
                self._audit(
                    scope,
                    "change.stale",
                    change_id=change_id,
                    reason="result_differs_from_report",
                )
                raise CADError(
                    ErrorCode.CONFLICT,
                    "Running the change again did not give the reviewed result. Nothing was saved; analyze it again.",
                    details={"outcome": dry.report.outcome},
                )
            adapter = self.runtime.adapter(adapter_id or self.runtime.default_adapter)
            with use_call_timeout(self.runtime.change_call_timeout_seconds):
                exported = adapter.export_document(
                    ExportRequest(
                        document=DocumentRef(name=dry.document), target_format="FCStd"
                    )
                )
            produced = (exported.data or {}).get("file") if exported.ok else None
            if (
                not isinstance(produced, str)
                or "://" in produced
                or not Path(produced).is_file()
            ):
                raise CADError(
                    ErrorCode.EXPORT_FAILED,
                    "The adapter produced no native file, so no revision was saved.",
                )
            target = Path(staging.directory) / "produced.FCStd"
            shutil.copyfile(produced, target)
            store = self._store()
            store.advance_staging(staging, target)
            record = store.promote(
                staging,
                actor=self.actor,
                validation_report=dry.report.validation
                or dry.after
                and dry.after.get("validation"),
                adapter_id=adapter.adapter_id,
                adapter_version=adapter.adapter_version,
                operation_ids=list(dry.operation_ids),
                change_request_id=change_id,
            )
        except Exception as exc:  # noqa: BLE001 - the request must never stay "approved" after a failed apply
            if staging is not None:
                self._discard(staging)
            error = (
                exc
                if isinstance(exc, CADError)
                else CADError(
                    ErrorCode.INTERNAL_ERROR, "The change could not be applied."
                )
            )
            with self.runtime.session_factory() as session:
                current = ChangeRequestRepository(session, scope).get(change_id).status
            if current == "approved":
                self._set(scope, change_id, "failed", error=_error_dict(error))
                self._audit(
                    scope, "change.failed", change_id=change_id, code=error.code.value
                )
            if error is not exc:
                log.error(
                    "change apply crashed",
                    extra={"change_id": change_id, "error_type": type(exc).__name__},
                )
                raise error from exc
            raise
        self._set(scope, change_id, "applied", result_revision_id=record.revision_id)
        self._audit(
            scope,
            "change.apply",
            change_id=change_id,
            revision_id=record.revision_id,
            number=record.number,
        )
        return self._view(scope, change_id), _Saved(
            name,
            record.revision_id,
            adapter,
            dry.document,
            record.number,
            base,
            [(s.feature_id, s.parameter, float(s.new_value_mm)) for s in specs],
            dict((dry.after or {}).get("body") or {}),
        )
