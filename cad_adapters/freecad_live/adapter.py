"""``freecad_live``: an approved plan drawn step by step in an open FreeCAD window (F57, ADR D-068, D-070).

Only ``execute_operation`` goes to the window. The add-on saves a copy after each step; this adapter checks the copy
and moves it into its workspace, where the headless ``FreeCADAdapter`` inspects, validates and exports it in a
process of its own. So the window draws, and something else decides whether the result is right (CLAUDE.md rule 6).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import zipfile
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    Support,
)
from cad_adapters.freecad.adapter import (
    ADAPTER_ID as HEADLESS_ID,
    ADAPTER_VERSION as HEADLESS_VERSION,
    FreeCADAdapter,
)
from cad_adapters.freecad_live.client import (
    LiveFile,
    LiveWindow,
    ShownData,
    StepData,
    check_stop,
)
from cad_engine.executor.primitives import (
    SUPPORTED_OPERATIONS,
    PrimitiveExecutor,
    _fingerprint,
    validate_params,
)
from common.config import Tolerances
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from common.logging import get_logger, log_context
from common.results import Diagnostics, ResultEnvelope

ADAPTER_ID = "freecad_live"
ADAPTER_VERSION = "0.1.0"
LIVE_OPERATIONS = (
    "create_sketch",
    "add_pad",
    "add_pocket",
    "add_hole",
    "create_fillet",
    "create_chamfer",
)
# Read from the saved copy, without the window.
HEADLESS_OPERATIONS = ("inspect_document", "validate_document", "export_document")
NOT_LIVE = "The live FreeCAD window draws new parts from sketches, pads, pockets, holes, fillets and chamfers only."
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_RUNS_KEPT = 200
SHOW_CHANGES_SINCE = (
    0,
    2,
    0,
)  # the add-on version that can show saved revisions (D-077)
SHOW_SECONDS = 60.0  # and SHOW_STEP_SECONDS for each size, because the person may choose long pauses
SHOW_STEP_SECONDS = 8.0

logger = get_logger(__name__)


def build_live_capabilities(headless: CapabilityReport) -> CapabilityReport:
    """What the window can draw, plus what the headless adapter does with the saved copy (C8)."""
    operations: dict[str, Support] = {}
    reasons: dict[str, str] = {}
    for name, level in headless.operations.items():
        if name in LIVE_OPERATIONS or name in HEADLESS_OPERATIONS:
            operations[name] = level
            if name in headless.reasons:
                reasons[name] = headless.reasons[name]
        else:
            operations[name] = "unsupported"
            reasons[name] = NOT_LIVE
    return CapabilityReport(
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        cad_version=headless.cad_version,
        operations=operations,
        features={
            "sketch_constraints": headless.features.get("sketch_constraints", False),
            "assembly": False,
            "drawing": False,
            "preview_mesh": headless.features.get("preview_mesh", False),
            "live_window": True,
            "batched_runtime": False,
        },
        formats={"export": list(headless.formats["export"]), "import": []},
        reasons=reasons,
    )


class _LiveRun:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.ended = False


class FreeCADLiveAdapter:
    """CADAdapter for an open FreeCAD window. ``executor`` and ``window`` are injectable for tests."""

    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    # A finished part is an ordinary FreeCAD document: later changes, exports and drawings of it run headless.
    document_adapter_id = HEADLESS_ID
    document_adapter_version = HEADLESS_VERSION

    def __init__(
        self,
        executor: PrimitiveExecutor | None = None,
        window: LiveWindow | None = None,
    ) -> None:
        self._executor = executor
        self._window = window or LiveWindow()
        self._headless: FreeCADAdapter | None = None
        self._capabilities: CapabilityReport | None = None
        self._runs: OrderedDict[str, _LiveRun] = OrderedDict()  # document -> its run

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _diag(start: float, operation_id: str | None = None) -> Diagnostics:
        return Diagnostics(
            operation_id=operation_id,
            adapter_id=ADAPTER_ID,
            duration_ms=int((time.perf_counter() - start) * 1000),
        )

    def _not_connected(self, start: float) -> ResultEnvelope[Any]:
        return ResultEnvelope.fail(
            ErrorCode.SESSION_UNAVAILABLE,
            "The adapter is not connected. Call connect first.",
            diagnostics=self._diag(start),
        )

    def _greet(self, start: float) -> ResultEnvelope[Any] | None:
        """``None`` when the window answers, otherwise the failure to return."""
        try:
            self._window.hello()
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=self._diag(start))
        return None

    # --------------------------------------------------------- contract
    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        refused = self._greet(start)  # first: it is quick and starts no process
        if refused is not None:
            return refused
        if self._executor is None:
            self._executor = PrimitiveExecutor(
                workspace_root=config.workspace_root,
                freecad_cmd=config.cad_executable,
                timeout_seconds=config.timeout_seconds,
            )
        headless = FreeCADAdapter(executor=self._executor)
        opened = headless.connect(config)
        if not opened.ok:
            return opened
        report = headless.get_capabilities().data
        assert report is not None
        self._headless = headless
        self._capabilities = build_live_capabilities(report)
        return ResultEnvelope.ok_result(
            {"connected": True, "cad_version": report.cad_version},
            diagnostics=self._diag(start),
        )

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._headless is not None:
            self._headless.disconnect()
        self._headless = self._capabilities = None
        return ResultEnvelope.ok_result(
            {"connected": False}, diagnostics=self._diag(start)
        )

    def health_check(self) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._headless is None:
            return self._not_connected(start)
        return self._greet(start) or self._headless.health_check()

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]:
        """Fails when the window has gone, so that a plan is refused before anyone approves it."""
        start = time.perf_counter()
        if self._capabilities is None:
            return self._not_connected(start)
        return self._greet(start) or ResultEnvelope.ok_result(
            self._capabilities, diagnostics=self._diag(start)
        )

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]:
        if self._headless is None:
            return self._not_connected(time.perf_counter())
        self._end_run(document.name)
        return self._headless.inspect_document(document)

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]:
        if self._headless is None:
            return self._not_connected(time.perf_counter())
        self._end_run(document.name)
        return self._headless.validate_document(document)

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        if self._headless is None:
            return self._not_connected(time.perf_counter())
        self._end_run(request.document.name)
        return self._headless.export_document(request)

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._headless is None or self._capabilities is None:
            return self._not_connected(start)
        name = operation.operation
        if name == "inspect_document" and operation.source is not None:
            return self.inspect_document(operation.source)
        op_id = operation.operation_id or new_id(IdPrefix.OPERATION)
        with log_context(operation_id=op_id):
            try:
                if name not in LIVE_OPERATIONS:
                    known = name in SUPPORTED_OPERATIONS
                    raise CADError(
                        ErrorCode.CAPABILITY_UNSUPPORTED
                        if known
                        else ErrorCode.UNKNOWN_OPERATION,
                        NOT_LIVE if known else "Operation is not registered.",
                    )
                if not self._capabilities.supports(name):
                    raise CADError(
                        ErrorCode.CAPABILITY_UNSUPPORTED,
                        f"This FreeCAD installation does not support '{name}'.",
                        details={"reason": self._capabilities.reasons.get(name, "")},
                    )
                data, warnings = self._draw(op_id, operation)
            except CADError as exc:
                return ResultEnvelope.from_error(
                    exc, diagnostics=self._diag(start, op_id)
                )
            return ResultEnvelope.ok_result(
                data, warnings=warnings, diagnostics=self._diag(start, op_id)
            )

    # ------------------------------------------------------------ steps
    def _draw(
        self, op_id: str, operation: OperationRequest
    ) -> tuple[dict[str, Any], list[Any]]:
        executor = self._executor
        assert executor is not None
        parse_id(op_id, IdPrefix.OPERATION)
        params = validate_params(operation.operation, operation.params)
        source = operation.source.name if operation.source else None
        source_path = executor._source_path(operation.operation, source)
        target = operation.target_name or op_id
        target_path = executor._document_path(target)

        fingerprint = _fingerprint(
            operation.operation, params, target_path, source_path
        )
        record = executor.workspace_root / "idempotency" / f"{op_id}.json"
        stored = executor._replay(record, fingerprint, target_path)
        if stored is not None:
            replay = executor._finish_replay(stored, Diagnostics())
            return stored, replay.warnings
        if target_path.exists():
            raise CADError(
                ErrorCode.CONFLICT, "Document already exists; it is never overwritten."
            )
        if source is None:
            run = _LiveRun(op_id)
        else:
            found = self._runs.get(source)
            if found is None:
                raise CADError(ErrorCode.INVALID_OPERATION, NOT_LIVE)
            run = found

        step = {
            "type": "step",
            "run_id": run.run_id,
            "operation_id": op_id,
            "operation": operation.operation,
            "params": params,
            "source": source,
            "target": target,
            "tolerances": {
                "linear_mm": executor.tolerances.linear_mm,
                "volume_relative": executor.tolerances.volume_relative,
            },
        }
        with self._window.link() as link:
            if source is None:
                self._window.begin(link, run.run_id)
            try:
                answer = link.call(step, executor._effective_timeout())
            except CADError as exc:
                if exc.details.get("reason") == "cancelled":
                    self._window.cancel(link, run.run_id)
                raise
        data = self._accept(answer.data, target, target_path)
        self._runs[target] = run
        while len(self._runs) > MAX_RUNS_KEPT:
            self._runs.popitem(last=False)
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps({"fingerprint": fingerprint, "data": data}), encoding="utf-8"
        )
        return data, answer.warnings

    def _accept(
        self, raw: dict[str, Any] | None, target: str, target_path: Path
    ) -> dict[str, Any]:
        """Check the answer of a drawn step and take over its copy. The same rules as a headless run (C13, C14)."""
        try:
            step = StepData.model_validate(raw)
        except ValidationError as exc:
            raise CADError(
                ErrorCode.CAD_PROCESS_FAILED, "FreeCAD did not return a valid answer."
            ) from exc
        report = step.result.get("validation") or {}
        checks = report.get("checks") or []
        if (
            report.get("status") != "pass"
            or not checks
            or any(c.get("status") != "pass" for c in checks)
        ):
            raise CADError(
                ErrorCode.GEOMETRY_VALIDATION_FAILED,
                "The geometry did not pass validation.",
                details={"validation": report},
            )
        self._take_file(step.file, target, target_path)
        return {
            **step.result,
            "file": target_path.as_posix(),
            "object_count": step.object_count,
        }

    def _take_file(self, file: LiveFile, target: str, target_path: Path) -> None:
        """Copy the saved document into the workspace, only when name, size and SHA-256 are as reported."""
        problem = CADError(
            ErrorCode.CAD_PROCESS_FAILED,
            "The file that FreeCAD saved is not the one it reported.",
            details={"reason": "file_mismatch"},
        )
        if file.name != target or file.size_bytes > MAX_FILE_BYTES:
            raise problem
        target_path.parent.mkdir(parents=True, exist_ok=True)
        part = target_path.with_name(f".{target}.{os.urandom(4).hex()}.part")
        digest, size = hashlib.sha256(), 0
        try:
            try:
                with (
                    (self._window.documents / f"{target}.FCStd").open("rb") as saved,
                    part.open("xb") as copy,
                ):
                    while block := saved.read(1024 * 1024):
                        size += len(block)
                        if size > file.size_bytes:
                            raise problem
                        digest.update(block)
                        copy.write(block)
            except OSError as exc:
                raise problem from exc
            if (
                size != file.size_bytes
                or digest.hexdigest() != file.sha256
                or not zipfile.is_zipfile(part)
            ):
                raise problem
            check_stop()
            os.replace(part, target_path)
        finally:
            part.unlink(missing_ok=True)

    # ---------------------------------------------- saved revisions (D-077)
    def document_saved(self, document: str, revision: str, title: str) -> None:
        """Name the tab in which ``document`` was drawn after its saved revision. Never raises: it is only a name."""
        run = self._runs.get(document)
        if run is None:
            return
        try:
            with self._window.link() as link:
                self._can_show(link.hello.data if link.hello else None)
                link.call(
                    {
                        "type": "name_tab",
                        "run_id": run.run_id,
                        "revision": revision,
                        "title": title,
                    },
                    5.0,
                )
        except CADError as exc:
            logger.info("the live tab was not named: %s", exc.code.value)

    @staticmethod
    def _can_show(hello: dict[str, Any] | None) -> None:
        parts = str((hello or {}).get("addon_version", "")).split(".")
        version = tuple(int(p) for p in parts) if all(map(str.isdigit, parts)) else ()
        if version < SHOW_CHANGES_SINCE:
            raise CADError(
                ErrorCode.CAD_VERSION_UNSUPPORTED,
                "The FreeCAD add-on is too old to show changes. Run the install script again and restart FreeCAD.",
            )

    def show_revision(
        self,
        file: Path,
        *,
        revision: str,
        title: str,
        base: str | None = None,
        changes: Sequence[tuple[str, str, float]] = (),
        size_mm: Sequence[float] = (0.0, 0.0, 0.0),
        volume_mm3: float = 0.0,
    ) -> tuple[str, str | None]:
        """Show a saved revision in the window: ``(shown, reason)`` as in C23. Raises ``CADError`` when it cannot.

        ``changes`` are ``(feature, parameter, mm)`` that lead from ``base`` to ``revision``. They are applied in the
        tab that shows ``base``; when that is not possible, a copy of ``file`` opens in a new tab. Without changes the
        revision just opens, and size and volume are not used. Every copy has a file name of its own: FreeCAD answers
        a second open of the same file with the tab that is already there, also when the person changed it.
        """
        tolerances = self._executor.tolerances if self._executor else Tolerances()
        rows = [
            validate_params(
                "modify_parameter",
                {
                    "feature_id": feature,
                    "parameter": parameter,
                    "value": {"value": value, "unit": "mm"},
                },
            )
            for feature, parameter, value in changes
        ]
        copy: Path | None = None
        needed = False
        try:
            with self._window.link() as link:
                self._can_show(link.hello.data if link.hello else None)
                name = f"{revision}_{os.urandom(4).hex()}"
                copy = self._window.documents / f"{name}.FCStd"
                shutil.copyfile(file, copy)
                message = {
                    "type": "show_revision",
                    "base": base,
                    "revision": revision,
                    "title": title,
                    "changes": rows,
                    "tolerances": {
                        "linear_mm": tolerances.linear_mm,
                        "volume_relative": tolerances.volume_relative,
                    },
                    "expected": {"size_mm": list(size_mm), "volume_mm3": volume_mm3},
                    "file": {
                        "name": name,
                        "size_bytes": copy.stat().st_size,
                        "sha256": hashlib.sha256(copy.read_bytes()).hexdigest(),
                    },
                }
                answer = self._window.when_free(
                    link, message, SHOW_SECONDS + SHOW_STEP_SECONDS * len(rows)
                )
            try:
                shown = ShownData.model_validate(answer.data)
            except ValidationError as exc:
                raise CADError(
                    ErrorCode.CAD_PROCESS_FAILED,
                    "FreeCAD did not return a valid answer.",
                ) from exc
            needed = shown.shown == "new_tab"
            return shown.shown, shown.reason
        except OSError as exc:
            raise CADError(
                ErrorCode.EXECUTION_FAILED,
                "The part could not be copied for the window.",
            ) from exc
        except CADError as exc:
            needed = exc.code == ErrorCode.EXECUTION_TIMEOUT  # it may still open it
            raise
        finally:
            if copy is not None and not needed:
                copy.unlink(missing_ok=True)

    def _end_run(self, document: str) -> None:
        """The first look at a finished part ends its run. A window that has gone does not matter any more."""
        run = self._runs.get(document)
        if run is None or run.ended:
            return
        run.ended = True
        try:
            with self._window.link() as link:
                link.call({"type": "end_run", "run_id": run.run_id}, 5.0)
        except CADError as exc:
            logger.info("live run was not ended in the window: %s", exc.code.value)
