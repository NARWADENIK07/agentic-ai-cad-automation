"""Dry run of one or several parameter changes on a connected adapter (F21).

Works on a *copy* of the base revision file that the caller staged: the file is placed in the
adapter workspace under ``<tag>_base``; ``modify_parameter`` writes ``<tag>_chg``. The base
document and the revision file are never modified. The caller discards the staging.
Apply uses the same function, then exports ``DryRun.document`` and promotes it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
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
from common.ids import IdPrefix, new_id
from common.results import ResultEnvelope
from engineering.change_intelligence.compare import build_report
from engineering.change_intelligence.graph import owner_of
from engineering.change_intelligence.models import (
    ChangeRecord,
    ChangeSpec,
    ImpactReport,
)

from engineering.change_intelligence.requested import (
    mismatch_message,
    requested_checks,
    with_checks,
)


NOTHING_TO_CHANGE = "NOTHING_TO_CHANGE"


@dataclass(frozen=True)
class DryRun:
    """``document`` is the changed document in the adapter workspace, or ``None`` when the run failed."""

    report: ImpactReport
    document: str | None
    operation_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    operation_ids: tuple[str, ...] = ()  # one per change that ran


def _fail_report(
    specs: Sequence[ChangeSpec], error: dict[str, Any], **kw: Any
) -> DryRun:
    changes = [
        ChangeRecord(
            feature_id=s.feature_id, parameter=s.parameter, new_mm=s.new_value_mm
        )
        for s in specs
    ]
    report = ImpactReport(
        document=specs[0].document,
        change=changes[0],
        changes=changes,
        outcome="failed",
        error=error,
        **kw,
    ).with_hash()
    return DryRun(report, None, None, None, None)


def _error(code: ErrorCode, message: str, **details: Any) -> dict[str, Any]:
    return {
        "code": code.value,
        "message": message,
        "retryable": False,
        "details": details,
    }


def _result_error(res: ResultEnvelope[Any], fallback: str) -> dict[str, Any]:
    if res.error is None:
        return _error(ErrorCode.EXECUTION_FAILED, fallback)
    return res.error.model_dump(mode="json")


def run_dry_run(
    adapter: CADAdapter,
    base_file: Path,
    spec: ChangeSpec | Sequence[ChangeSpec],
    tag: str,
    *,
    operation_id: str | None = None,
    base_revision_id: str | None = None,
    change_request_id: str | None = None,
    tolerances: Tolerances | None = None,
    skip: Callable[[dict[str, Any], list[ChangeRecord]], str | None] | None = None,
) -> DryRun:
    """Place ``base_file``, inspect, apply every change on new documents, inspect again, build one report.

    Several changes run one after the other, in the order given, each on the result of the one before; the
    first failure fails all of them (CH-8, D-072). Never raises for an expected failure: an adapter that
    cannot import, an unknown parameter or a failed operation all give a ``failed`` report that cannot be
    approved. ``tag`` must be unique per run (document names ``<tag>_base``, ``<tag>_chg`` and, between
    several changes, ``<tag>_c<n>`` are never overwritten).

    ``skip`` gets the present inspection and the changes before anything runs. When it returns a text, no change
    runs and the report has the outcome ``unchanged`` with that text (D-074). The caller decides; without it every
    change runs.
    """
    specs = [spec] if isinstance(spec, ChangeSpec) else list(spec)
    common = {
        "base_revision_id": base_revision_id,
        "change_request_id": change_request_id,
    }
    if not isinstance(adapter, DocumentImporter):
        return _fail_report(
            specs,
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
            specs, _result_error(placed, "The document could not be loaded."), **common
        )
    inspected = adapter.inspect_document(DocumentRef(name=base_name))
    if not inspected.ok or inspected.data is None:
        return _fail_report(
            specs,
            _result_error(inspected, "The document could not be inspected."),
            **common,
        )
    before = inspected.data
    changes: list[ChangeRecord] = []
    owners: list[tuple[str, str]] = []
    for one in specs:
        try:
            edited, old = owner_of(before, one.feature_id, one.parameter)
        except CADError as exc:
            return _fail_report(
                specs, _error(exc.code, exc.message, **exc.details), **common
            )
        if (edited, one.parameter) in owners:  # e.g. on the pad and on its sketch
            return _fail_report(
                specs,
                _error(
                    ErrorCode.INVALID_PARAMETERS,
                    f"The request changes {edited}.{one.parameter} twice.",
                ),
                **common,
            )
        owners.append((edited, one.parameter))
        changes.append(
            ChangeRecord(
                feature_id=one.feature_id,
                parameter=one.parameter,
                old_mm=old,
                new_mm=one.new_value_mm,
            )
        )

    reason = skip(before, changes) if skip is not None else None
    if reason is not None:
        tol = (tolerances or Tolerances()).linear_mm
        same = build_report(
            document=specs[0].document,
            change=changes,
            edited_feature=list(dict.fromkeys(fid for fid, _ in owners)),
            before=before,
            after=before,
            validation=with_checks(
                before.get("validation"), requested_checks(before, before, changes, tol)
            ),
            warnings=[{"code": NOTHING_TO_CHANGE, "message": reason}],
            tolerances=tolerances,
            **common,
        )
        return DryRun(
            same.model_copy(update={"outcome": "unchanged"}).with_hash(),
            None,
            None,
            before,
            before,
        )

    warnings: list[dict[str, Any]] = []
    operation_ids: list[str] = []
    after: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    validation = None
    source = base_name
    for number, one in enumerate(specs, 1):
        name = target if number == len(specs) else f"{tag}_c{number}"
        step_id = operation_id if number == 1 else new_id(IdPrefix.OPERATION)
        res = adapter.execute_operation(
            OperationRequest(
                operation="modify_parameter",
                params={
                    "feature_id": one.feature_id,
                    "parameter": one.parameter,
                    "value": {"value": one.new_value_mm, "unit": "mm"},
                },
                operation_id=step_id,
                source=DocumentRef(name=source),
                target_name=name,
            )
        )
        warnings += [
            w
            for w in (x.model_dump(mode="json") for x in res.warnings)
            if w not in warnings
        ]
        if step_id:
            operation_ids.append(step_id)
        if not res.ok:
            error = _result_error(res, "The change failed.")
            validation = (error.get("details") or {}).get("validation")
            if len(specs) > 1:
                where = f"{one.feature_id}.{one.parameter}"
                error["message"] = (
                    f"Change {number} of {len(specs)} ({where}) failed: {error['message']}"
                )
                error["details"] = {
                    **(error.get("details") or {}),
                    "failed_change": number,
                }
            break
        source = name
    if error is None:
        after_res = adapter.inspect_document(DocumentRef(name=target))
        if not after_res.ok or after_res.data is None:
            error = _result_error(
                after_res, "The changed document could not be inspected."
            )
        else:
            after = after_res.data
            tol = (tolerances or Tolerances()).linear_mm
            checks = requested_checks(before, after, changes, tol)
            validation = with_checks(after.get("validation"), checks)
            wrong = mismatch_message(checks, changes)
            if wrong:
                error = _error(
                    ErrorCode.GEOMETRY_VALIDATION_FAILED,
                    wrong,
                    failed_checks=[c["id"] for c in checks if c["status"] == "fail"],
                )
    report = build_report(
        document=specs[0].document,
        change=changes,
        edited_feature=list(dict.fromkeys(fid for fid, _ in owners)),
        before=before,
        after=after,
        validation=validation,
        warnings=warnings,
        error=error,
        tolerances=tolerances,
        **common,
    )
    return DryRun(
        report,
        target if after is not None and report.approvable else None,
        operation_id,
        before,
        after,
        tuple(operation_ids),
    )
