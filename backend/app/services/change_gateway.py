"""The agent's ``ChangeGateway`` backed by the change service (F21). One instance per project and actor."""

from __future__ import annotations

from typing import Any, Literal

from backend.app.core.runtime import ApiRuntime
from backend.app.services.changes import ChangeService


class ServiceChangeGateway:
    """Calls ``ChangeService`` as the request's actor, so role checks and audit rows apply as for the API."""

    def __init__(self, runtime: ApiRuntime, actor: str, project_id: str) -> None:
        self._service = ChangeService(runtime, actor)
        self._project = project_id

    def resolve(self, document: str, parameter_name: str) -> dict[str, Any]:
        return self._service.resolve(self._project, document, parameter_name)

    def analyze(
        self, document: str, feature_id: str, parameter: str, new_value_mm: float
    ) -> dict[str, Any]:
        view, _ = self._service.create(
            self._project,
            {
                "document": document,
                "feature_id": feature_id,
                "parameter": parameter,
                "new_value": {"value": new_value_mm, "unit": "mm"},
            },
        )
        return view

    def decide(
        self,
        change_id: str,
        decision: Literal["approve", "reject"],
        report_hash: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        if decision == "approve":
            return self._service.approve(self._project, change_id, report_hash)
        return self._service.reject(self._project, change_id, reason)
