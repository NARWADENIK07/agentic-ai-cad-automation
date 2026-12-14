"""Helpers for the F10 execution tests: scripted model, mock adapter, temp store, audit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from agent_core.audit import InMemoryAuditSink
from agent_core.execution import ExecutionDeps
from agent_core.graph import AgentDeps, build_graph
from cad_adapters.base import AdapterConfig
from cad_adapters.mock import MockAdapter
from llm_gateway import FakeProvider, LLMGateway
from storage.revisions import FilesystemRevisionStore

IDS = {"user_id": "usr_test", "project_id": "proj_test", "conversation_id": "conv_test"}
FLAGSHIP = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges."


def _field(field: str, value: Any, unit: str | None, span: str) -> dict[str, Any]:
    return {"field": field, "value": value, "unit": unit, "source_span": span}


def flagship_script(intent: str = "create_mounting_plate") -> list[dict[str, Any]]:
    """What a model would answer for ``FLAGSHIP``. Spans are verbatim; the offset is NOT stated."""
    return [
        {"intent": intent, "confidence": 0.9, "reason": "test"},
        {"fields": [
            _field("plate_length", 120, "mm", "120 × 80 × 10 mm"),
            _field("plate_width", 80, "mm", "80 × 10 mm"),
            _field("plate_thickness", 10, "mm", "10 mm"),
            _field("hole_count", 4, None, "four"),
            _field("hole_diameter", 8, "mm", "8 mm holes"),
        ]},
    ]


FLAGSHIP_ANSWERS = {"hole_edge_offset": "10 mm", "hole_reference": "corner"}


class Env:
    """One graph wired to a mock adapter, a temp revision store and an in-memory audit sink."""

    def __init__(self, tmp_path: Path, *, adapter: MockAdapter | None = None, script: list[Any] | None = None,
                 auto_run: bool = False, **exec_kwargs: Any) -> None:
        self.adapter = adapter or MockAdapter()
        assert self.adapter.connect(AdapterConfig(workspace_root=str(tmp_path / "ws"))).ok
        self.store = FilesystemRevisionStore(tmp_path / "store")
        self.audit = InMemoryAuditSink()
        self.execution = ExecutionDeps(
            adapter=self.adapter, store=self.store, audit=self.audit, artifacts_dir=tmp_path / "artifacts",
            auto_run_low_risk=auto_run, **exec_kwargs,
        )
        self.provider = FakeProvider(script if script is not None else flagship_script())
        self.deps = AgentDeps(gateway=LLMGateway(self.provider), execution=self.execution)
        self.graph = build_graph(self.deps, InMemorySaver())

    def kinds(self, request_id: str) -> list[str]:
        return [e.kind for e in self.audit.events(request_id)]
