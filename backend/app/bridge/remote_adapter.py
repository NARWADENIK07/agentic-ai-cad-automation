"""``RemoteBridgeAdapter``: the C7 adapter whose CAD runs on the user's own computer (F19, ADR D-030).

It holds no agent logic and no CAD code: every method sends one allowlisted command to the user's bridge and
returns the bridge's C1 envelope. It is built for one user, one project and one device, so every command is
granted for exactly that scope.
"""

from __future__ import annotations

from typing import Any

from backend.app.bridge.hub import BridgeHub
from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope

ADAPTER_ID = "bridge"
ADAPTER_VERSION = "0.1.0"
DEFAULT_TIMEOUT_SECONDS = 300.0


class RemoteBridgeAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def __init__(
        self,
        hub: BridgeHub,
        *,
        user_id: str,
        project_id: str,
        device_id: str | None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.hub, self.user_id, self.project_id, self.device_id = (
            hub,
            user_id,
            project_id,
            device_id,
        )
        self.timeout_seconds = timeout_seconds

    def _call(
        self, command: str, body: dict[str, Any]
    ) -> ResultEnvelope[dict[str, Any]]:
        try:
            if self.device_id is None:
                raise CADError(
                    ErrorCode.SESSION_UNAVAILABLE,
                    "Your CAD bridge is offline. Start it on your computer and try again.",
                    retryable=True,
                    details={"reason": "bridge_offline"},
                )
            raw = self.hub.call(
                self.device_id,
                self.user_id,
                self.project_id,
                command,
                body,
                self.timeout_seconds,
            )
        except CADError as exc:
            return ResultEnvelope[dict[str, Any]].from_error(exc)
        return ResultEnvelope[dict[str, Any]].model_validate(raw)

    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]:
        return self._call(
            "connect", {}
        )  # the bridge picks its own workspace; the server's path means nothing there

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]:
        return ResultEnvelope[dict[str, Any]].ok_result(
            {"connected": False}
        )  # the bridge stays up for the user

    def health_check(self) -> ResultEnvelope[dict[str, Any]]:
        return self._call("health_check", {})

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]:
        result = self._call("get_capabilities", {})
        if not result.ok or result.data is None:
            return ResultEnvelope[CapabilityReport].model_validate(
                result.model_dump(mode="json")
            )
        report = CapabilityReport.model_validate(result.data)
        # One command for each operation: the FreeCAD behind the bridge can batch, the bridge cannot (D-088).
        report.features = {
            **report.features,
            "via_bridge": True,
            "batched_runtime": False,
        }
        return ResultEnvelope[CapabilityReport].ok_result(
            report, warnings=result.warnings, diagnostics=result.diagnostics
        )

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]:
        return self._call("inspect_document", document.model_dump(mode="json"))

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        return self._call("execute_operation", operation.model_dump(mode="json"))

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]:
        return self._call("validate_document", document.model_dump(mode="json"))

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        return self._call("export_document", request.model_dump(mode="json"))
