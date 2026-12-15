"""Dry run of one parameter change on a connected adapter (F21).

Works on a *copy* of the base revision file that the caller staged: the file is placed in the
adapter workspace under ``<tag>_base``; ``modify_parameter`` writes ``<tag>_chg``. The base
document and the revision file are never modified. The caller discards the staging.
Apply uses the same function, then exports ``DryRun.document`` and promotes it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cad_adapters.base import (
    CADAdapter,
    DocumentImporter,
    DocumentRef,
    OperationRequest,
)
from common.config import Tolerances
from common.errors import CADError, ErrorCode
from engineering.change_intelligence.compare import build_report
from engineering.change_intelligence.graph import owner_of
from engineering.change_intelligence.models import (
    ChangeRecord,
    ChangeSpec,
    ImpactReport,
)


@dataclass(frozen=True)
class DryRun:
    """``document`` is the changed document in the adapter workspace, or ``None`` when the run failed."""

    report: ImpactReport
    document: str | None
    operation_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


def _fail_report(
    spec: ChangeSpec, change: ChangeRecord, error: dict[str, Any], **kw: Any
) -> DryRun:
    report = ImpactReport(
        document=spec.document, change=change, outcome="failed", error=error, **kw
    ).with_hash()
    return DryRun(report, None, None, None, None)


def _error(code: ErrorCode, message: str, **details: Any) -> dict[str, Any]:
    return {
        "code": code.value,
        "message": message,
        "retryable": False,
        "details": details,
    }


def run_dry_run(
    adapter: CADAdapter,
    base_file: Path,
    spec: ChangeSpec,
    tag: str,
    *,
    operation_id: str | None = None,
    base_revision_id: str | None = None,
    change_request_id: str | None = None,
    tolerances: Tolerances | None = None,
) -> DryRun:
    """Place ``base_file``, inspect, apply the change on a new document, inspect again, build the report.

    Never raises for an expected failure: an adapter that cannot import, an unknown parameter or a
    failed operation all give a ``failed`` report that cannot be approved. ``tag`` must be unique per
    run (document names ``<tag>_base`` and ``<tag>_chg`` are never overwritten).
    """
    change = ChangeRecord(
        feature_id=spec.feature_id, parameter=spec.parameter, new_mm=spec.new_value_mm
    )
    common = {
        "base_revision_id": base_revision_id,
        "change_request_id": change_request_id,
    }
    if not isinstance(adapter, DocumentImporter):
        return _fail_report(
            spec,
            change,
            _error(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                "This adapter cannot load an existing document for a change.",
            ),
            **common,
        )
    base_name, target = f"{tag}_base", f"{tag}_chg"
    placed = adapter.import_document(base_name, base_file)
    if not placed.ok:
        return _fail_report(
            spec,
            change,
            placed.error.model_dump(mode="json")
            if placed.error
            else _error(
                ErrorCode.EXECUTION_FAILED, "The document could not be loaded."
            ),
            **common,
        )
    inspected = adapter.inspect_document(DocumentRef(name=base_name))
    if not inspected.ok or inspected.data is None:
        return _fail_report(
            spec,
            change,
            inspected.error.model_dump(mode="json")
            if inspected.error
            else _error(
                ErrorCode.EXECUTION_FAILED, "The document could not be inspected."
            ),
            **common,
        )
    before = inspected.data
    try:
        edited, old = owner_of(before, spec.feature_id, spec.parameter)
    except CADError as exc:
        return _fail_report(
            spec, change, _error(exc.code, exc.message, **exc.details), **common
        )
    change = change.model_copy(update={"old_mm": old})
    res = adapter.execute_operation(
        OperationRequest(
            operation="modify_parameter",
            params={
                "feature_id": spec.feature_id,
                "parameter": spec.parameter,
                "value": {"value": spec.new_value_mm, "unit": "mm"},
            },
            operation_id=operation_id,
            source=DocumentRef(name=base_name),
            target_name=target,
        )
    )
    warnings = [w.model_dump(mode="json") for w in res.warnings]
    if not res.ok:
        error = (
            res.error.model_dump(mode="json")
            if res.error
            else _error(ErrorCode.EXECUTION_FAILED, "The change failed.")
        )
        validation = (error.get("details") or {}).get("validation")
        report = build_report(
            document=spec.document,
            change=change,
            edited_feature=edited,
            before=before,
            after=None,
            validation=validation,
            warnings=warnings,
            error=error,
            tolerances=tolerances,
            **common,
        )
        return DryRun(report, None, operation_id, before, None)
    after_res = adapter.inspect_document(DocumentRef(name=target))
    if not after_res.ok or after_res.data is None:
        error = (
            after_res.error.model_dump(mode="json")
            if after_res.error
            else _error(
                ErrorCode.EXECUTION_FAILED,
                "The changed document could not be inspected.",
            )
        )
        report = build_report(
            document=spec.document,
            change=change,
            edited_feature=edited,
            before=before,
            after=None,
            warnings=warnings,
            error=error,
            tolerances=tolerances,
            **common,
        )
        return DryRun(report, None, operation_id, before, None)
    after = after_res.data
    report = build_report(
        document=spec.document,
        change=change,
        edited_feature=edited,
        before=before,
        after=after,
        validation=after.get("validation"),
        warnings=warnings,
        tolerances=tolerances,
        **common,
    )
    return DryRun(
        report, target if report.approvable else None, operation_id, before, after
    )
