"""The CADAdapter protocol (C7). Every method returns a C1 envelope.

Adapters hold no agent logic. Agent code talks to this protocol only.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from common.results import ResultEnvelope


@runtime_checkable
class CADAdapter(Protocol):
    adapter_id: str
    adapter_version: str

    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]: ...

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]: ...

    def health_check(self) -> ResultEnvelope[dict[str, Any]]: ...

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]: ...

    def inspect_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]: ...

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]: ...

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]: ...

    def export_document(
        self, request: ExportRequest
    ) -> ResultEnvelope[dict[str, Any]]: ...


@runtime_checkable
class DocumentImporter(Protocol):
    """Optional capability (F21, ADR D-032): place an existing document file in the adapter's workspace.

    ``import_document`` copies ``file`` to the document ``name`` (never overwrites; a name that
    exists is ``CONFLICT``). Operations can then use ``DocumentRef(name=name)`` as their source.
    Adapters that cannot do this (the bridge) simply do not implement it.
    """

    def import_document(
        self, name: str, file: Path
    ) -> ResultEnvelope[dict[str, Any]]: ...


@runtime_checkable
class GeometryImporter(Protocol):
    """Optional capability (F22, ADR D-033): read a STEP or IGES file into a history-free document.

    ``import_geometry`` creates the document ``name`` (never overwrites; an existing name is
    ``CONFLICT``) from the geometry in ``file``. The result has no feature history: inspecting
    it reports ``provenance.feature_history == "none"``. Failures are ``IMPORT_FAILED`` with
    ``details.reason`` and leave no document behind. Adapters that cannot do this (the bridge)
    do not implement it.
    """

    def import_geometry(
        self, name: str, file: Path, source_format: str
    ) -> ResultEnvelope[dict[str, Any]]: ...


@runtime_checkable
class BatchExecutor(Protocol):
    """Optional capability (F37, ADR D-088): run operations in order, chains of them in one CAD process.

    Returns one envelope for each operation that ran, the same as ``execute_operation`` gives, and stops at the first
    failure. ``on_result(index, envelope)`` is called when a result is accepted or has failed; if it raises, the CAD
    process is killed, accepted steps stay, the others leave no files, and the exception goes to the caller.
    """

    def execute_batch(
        self,
        operations: Sequence[OperationRequest],
        on_result: Callable[[int, ResultEnvelope[dict[str, Any]]], None] | None = None,
    ) -> list[ResultEnvelope[dict[str, Any]]]: ...


def batch_executor(adapter: CADAdapter) -> BatchExecutor | None:
    """``adapter`` when it has the protocol and reports ``batched_runtime``; otherwise None: run step by step."""
    if not isinstance(adapter, BatchExecutor):
        return None
    report = adapter.get_capabilities()
    if not report.ok or report.data is None:
        return None
    return adapter if report.data.features.get("batched_runtime") is True else None
