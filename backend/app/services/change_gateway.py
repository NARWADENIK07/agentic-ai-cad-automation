"""The agent's ``ChangeGateway`` backed by the change service (F21). One instance per project and actor."""

from __future__ import annotations

from typing import Any, Literal

from backend.app.core.runtime import ApiRuntime
from backend.app.services.changes import ChangeService
from engineering.change_intelligence import (
    addressable_parameters,
    find_dimension,
    find_parameter,
    studio_part,
)


class ServiceChangeGateway:
    """Calls ``ChangeService`` as the request's actor, so role checks and audit rows apply as for the API."""

    def __init__(
        self,
        runtime: ApiRuntime,
        actor: str,
        project_id: str,
        adapter: Any = None,
    ) -> None:
        # The adapter of the request, when it has a window in which a saved change can be shown (D-077).
        self._window = adapter if hasattr(adapter, "show_revision") else None
        self._service = ChangeService(runtime, actor)
        self._project = project_id
        self._seen: dict[
            str, dict[str, Any]
        ] = {}  # inspections of this run, by document

    def resolve(self, document: str, parameter_name: str) -> dict[str, Any]:
        """A plain size word means the part's dimension (``find_dimension``), any other name ``find_parameter``.

        A document is opened once per run; the dry run checks every parameter again on its own copy.
        """
        if document not in self._seen:
            self._seen[document] = self._service.inspect_head(self._project, document)
        data = self._seen[document]
        every = addressable_parameters(data)
        found = find_dimension(data, parameter_name)
        if found is None:
            found = find_parameter(data, parameter_name)
        return {
            "matches": found,
            "available": [p["label"] for p in every],
            "values": {p["label"]: p["value_mm"] for p in every},
            "feature_history": (data.get("provenance") or {}).get("feature_history"),
            "part": studio_part(data),
        }

    def documents(self, conversation_id: str | None) -> dict[str, list[str]]:
        return self._service.documents(self._project, conversation_id)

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

    def analyze_many(
        self, document: str, changes: list[dict[str, Any]]
    ) -> dict[str, Any]:
        items = [
            {
                "feature_id": c["feature_id"],
                "parameter": c["parameter"],
                "new_value": {"value": c["new_value_mm"], "unit": "mm"},
            }
            for c in changes
        ]
        view, _ = self._service.create(
            self._project, {"document": document, "changes": items}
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
            view, artifacts, notes = self._service.approve_with_files(
                self._project, change_id, report_hash, self._window
            )
            return {**view, "artifacts": artifacts, "artifact_notes": notes}
        return self._service.reject(self._project, change_id, reason)
