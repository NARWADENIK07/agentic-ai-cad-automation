"""Helpers for the F10 execution tests: scripted model, mock adapter, temp store, audit."""

from __future__ import annotations

import os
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
        {
            "fields": [
                _field("plate_length", 120, "mm", "120 × 80 × 10 mm"),
                _field("plate_width", 80, "mm", "80 × 10 mm"),
                _field("plate_thickness", 10, "mm", "10 mm"),
                _field("hole_count", 4, None, "four"),
                _field("hole_diameter", 8, "mm", "8 mm holes"),
            ]
        },
    ]


FLAGSHIP_ANSWERS = {"hole_edge_offset": "10 mm", "hole_reference": "corner"}


def db_backends(tmp_path: Path, project_id: str = IDS["project_id"]):
    """F11: a migrated SQLite database with one project, and the DB revision store + audit sink on it."""
    from backend.app.database import make_engine, make_session_factory
    from backend.app.database.migrate import upgrade
    from backend.app.database.models import Organization, Project, User
    from backend.app.repositories import Scope
    from backend.app.repositories.audit_sink import DbAuditSink
    from backend.app.repositories.revision_store import DbRevisionStore

    url = f"sqlite:///{(tmp_path / 'app.sqlite3').as_posix()}"
    upgrade(url)
    factory = make_session_factory(make_engine(url))
    with factory.begin() as session:
        session.add_all(
            [
                User(id="usr_test", email="t@example.test"),
                Organization(id="org_test", name="t"),
            ]
        )
        session.flush()
        session.add(
            Project(
                id=project_id,
                organization_id="org_test",
                name="t",
                created_by="usr_test",
            )
        )
    store = DbRevisionStore(factory, tmp_path / "store", actor="agent")
    return store, DbAuditSink(factory, Scope("agent", project_id)), factory


class Env:
    """One graph wired to a mock adapter, a temp revision store and an in-memory audit sink.

    With ``CADSTUDIO_TEST_DB=1`` the same tests run against the F11 database-backed store and audit sink.
    """

    def __init__(
        self,
        tmp_path: Path,
        *,
        adapter: MockAdapter | None = None,
        script: list[Any] | None = None,
        auto_run: bool = False,
        knowledge: Any = None,
        hint_floor: float = 0.2,
        **exec_kwargs: Any,
    ) -> None:
        self.adapter = adapter or MockAdapter()
        assert self.adapter.connect(
            AdapterConfig(workspace_root=str(tmp_path / "ws"))
        ).ok
        self.factory = None
        if os.environ.get("CADSTUDIO_TEST_DB") == "1":
            self.store, self.audit, self.factory = db_backends(tmp_path)
        else:
            self.store = FilesystemRevisionStore(tmp_path / "store")
            self.audit = InMemoryAuditSink()
        self.execution = ExecutionDeps(
            adapter=self.adapter,
            store=self.store,
            audit=self.audit,
            artifacts_dir=tmp_path / "artifacts",
            auto_run_low_risk=auto_run,
            **exec_kwargs,
        )
        self.provider = FakeProvider(
            script if script is not None else flagship_script()
        )
        self.deps = AgentDeps(
            gateway=LLMGateway(self.provider),
            execution=self.execution,
            knowledge=knowledge,
            hint_floor=hint_floor,
        )
        self.graph = build_graph(self.deps, InMemorySaver())

    def kinds(self, request_id: str) -> list[str]:
        return [e.kind for e in self.audit.events(request_id)]
