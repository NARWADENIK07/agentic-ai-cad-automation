"""F10 flagship against real FreeCAD (marker ``freecad``): request -> clarify -> approve -> revision + STEP."""

from __future__ import annotations

import math
import shutil
import uuid
from pathlib import Path

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, flagship_script
from langgraph.checkpoint.memory import InMemorySaver

from agent_core.audit import FileAuditSink
from agent_core.execution import ExecutionDeps
from agent_core.graph import (
    AgentDeps,
    build_graph,
    resume_approval,
    resume_request,
    start_request,
)
from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from llm_gateway import FakeProvider, LLMGateway
from storage.revisions import FilesystemRevisionStore
from storage.revisions.store import sha256_of

pytestmark = pytest.mark.freecad


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def make(workspace: Path, script):
    adapter = FreeCADAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120)
    ).ok
    store = FilesystemRevisionStore(workspace / "store")
    audit = FileAuditSink(workspace / "audit.jsonl")
    execution = ExecutionDeps(
        adapter=adapter, store=store, audit=audit, artifacts_dir=workspace / "artifacts"
    )
    graph = build_graph(
        AgentDeps(gateway=LLMGateway(FakeProvider(script)), execution=execution),
        InMemorySaver(),
    )
    return graph, store, audit


def test_flagship_builds_validates_saves_a_revision_and_exports_step(workspace):
    graph, store, audit = make(workspace, flagship_script())
    first = start_request(graph, user_request=FLAGSHIP, **IDS)
    assert first.status == "needs_clarification"  # the offset is asked, never invented
    second = resume_request(graph, first.request_id, FLAGSHIP_ANSWERS)
    assert second.status == "awaiting_approval"
    done = resume_approval(graph, second.request_id, "approve")
    assert done.status == "completed", done.error

    # validation: adapter inspection and plan expectations both measured, none unmeasured
    sources = {v["source"]: v for v in done.report["validated"]}
    assert (
        sources["adapter_inspection"]["status"] == "pass"
        and sources["plan_expectations"]["status"] == "pass"
    )
    checks = {c["id"]: c for c in sources["plan_expectations"]["checks"]}
    assert checks["exp_bbox_x"]["measured"] == pytest.approx(120, abs=0.01)
    assert sum(1 for c in checks if c.endswith("_center")) == 4 and all(
        c["status"] == "pass" for c in checks.values()
    )

    # native revision, as a new document, verified by checksum
    assert done.revision["number"] == 1 and done.revision["validation_status"] == "pass"
    revision_file = store.revision_path("proj_test", "mounting_plate")
    assert sha256_of(revision_file) == done.revision["sha256"]

    # independent re-measurement of the saved revision in a fresh workspace
    check_ws = workspace / "check"
    (check_ws / "documents").mkdir(parents=True)
    shutil.copy(revision_file, check_ws / "documents" / "saved.FCStd")
    data = (
        PrimitiveExecutor(check_ws, timeout_seconds=120)
        .execute("inspect_document", {}, source_document="saved")
        .data
    )
    body = data["body"]
    assert body["solid_count"] == 1 and body["bounding_box_mm"][
        "size"
    ] == pytest.approx([120, 80, 10], abs=0.01)
    assert len(body["holes"]) == 4 and all(
        h["diameter_mm"] == pytest.approx(8, abs=0.01) for h in body["holes"]
    )
    centers = sorted(
        (round(h["center_mm"][0], 2), round(h["center_mm"][1], 2))
        for h in body["holes"]
    )
    assert centers == [(10.0, 10.0), (10.0, 70.0), (110.0, 10.0), (110.0, 70.0)]
    expected = 120 * 80 * 10 - 4 * math.pi * 16 * 10
    assert body["volume_mm3"] == pytest.approx(expected, rel=1e-4)

    # STEP exported, and the audit trail was recorded on disk
    step = next(a for a in done.artifacts if a["kind"] == "step")
    assert Path(step["path"]).read_bytes().lstrip().startswith(b"ISO-10303-21")
    kinds = [e.kind for e in audit.events(done.request_id)]
    for kind in (
        "plan_created",
        "approval_decided",
        "operation_attempt",
        "validation",
        "artifact",
        "revision_promoted",
        "run_finished",
    ):
        assert kind in kinds
    assert not done.report["limitations"] or all(
        "could not be measured" not in x for x in done.report["limitations"]
    )


def test_a_box_is_a_sketch_and_a_pad_and_is_reinspected_independently(
    workspace,
):
    script = [
        {"intent": "create_box", "confidence": 0.9, "reason": "t"},
        {
            "fields": [
                {
                    "field": "length",
                    "value": 30,
                    "unit": "mm",
                    "source_span": "30 mm long",
                },
                {
                    "field": "width",
                    "value": 20,
                    "unit": "mm",
                    "source_span": "20 mm wide",
                },
                {
                    "field": "height",
                    "value": 10,
                    "unit": "mm",
                    "source_span": "10 mm high",
                },
            ]
        },
    ]
    graph, store, _ = make(workspace, script)
    first = start_request(
        graph, user_request="Make a box 30 mm long, 20 mm wide and 10 mm high.", **IDS
    )
    assert first.status == "awaiting_approval"
    done = resume_approval(graph, first.request_id, "approve")
    assert done.status == "completed", done.error
    checks = {
        c["id"]: c
        for v in done.report["validated"]
        if v["source"] == "plan_expectations"
        for c in v["checks"]
    }
    assert (
        checks["exp_bbox_z"]["measured"] == pytest.approx(10, abs=0.01)
        and checks["exp_solid_count"]["status"] == "pass"
    )
    assert done.revision["number"] == 1
    assert not any(
        "could not be re-inspected independently" in x
        for x in done.report["limitations"]
    )
    sources = {v["source"]: v["status"] for v in done.report["validated"]}
    assert sources["adapter_inspection"] == "pass"


def test_flagship_with_database_store_persists_revision_plan_operations_and_audit(
    workspace,
):
    """F11: same run, DB-backed revision store and audit sink; the revision row matches the file on disk."""
    from exec_support import db_backends

    from backend.app.repositories import Scope
    from backend.app.repositories.runs import (
        AuditRepository,
        OperationRepository,
        PlanRepository,
        RevisionRepository,
    )

    store, audit, factory = db_backends(workspace)
    adapter = FreeCADAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120)
    ).ok
    execution = ExecutionDeps(
        adapter=adapter, store=store, audit=audit, artifacts_dir=workspace / "artifacts"
    )
    graph = build_graph(
        AgentDeps(
            gateway=LLMGateway(FakeProvider(flagship_script())), execution=execution
        ),
        InMemorySaver(),
    )
    first = start_request(graph, user_request=FLAGSHIP, **IDS)
    second = resume_request(graph, first.request_id, FLAGSHIP_ANSWERS)
    done = resume_approval(graph, second.request_id, "approve")
    assert done.status == "completed", done.error
    scope = Scope("agent", IDS["project_id"])
    with factory() as s:
        row = RevisionRepository(s, scope).get(done.revision["revision_id"])
        assert row.sha256 == sha256_of(
            store.revision_path(
                IDS["project_id"], row.storage_key.split("/")[1], row.id
            )
        )
        assert (
            row.validation_status in ("pass", "warn")
            and row.validation_report["checks"]
        )
        assert len(PlanRepository(s, scope).for_request(first.request_id)) == 1
        assert [
            o.operation
            for o in OperationRepository(s, scope).for_request(first.request_id)
        ] == ["create_sketch", "add_pad", "add_hole"]
        kinds = {
            a.kind for a in AuditRepository(s, scope).for_request(first.request_id)
        }
        assert {
            "plan_created",
            "approval_decided",
            "revision_promoted",
            "run_finished",
        } <= kinds
