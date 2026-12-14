"""The CADAdapter protocol (C7). Every method returns a C1 envelope.

Adapters hold no agent logic. Agent code talks to this protocol only.
"""

from __future__ import annotations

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

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]: ...

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]: ...

    def validate_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]: ...

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]: ...
