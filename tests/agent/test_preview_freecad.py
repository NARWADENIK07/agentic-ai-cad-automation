"""F17 against real FreeCAD (marker ``freecad``): the flagship plate gets a preview mesh whose vertices match the model."""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, flagship_script
from langgraph.checkpoint.memory import InMemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from glb_support import read_glb, vertex_bounds  # noqa: E402

from agent_core.audit import InMemoryAuditSink  # noqa: E402
from agent_core.execution import ExecutionDeps  # noqa: E402
from agent_core.graph import (
    AgentDeps,
    build_graph,
    resume_approval,
    resume_request,
    start_request,
)  # noqa: E402
from backend.app.core.environment_check import OUTPUT_DIR  # noqa: E402
from cad_adapters.base import AdapterConfig, DocumentRef, ExportRequest  # noqa: E402
from cad_adapters.freecad import FreeCADAdapter  # noqa: E402
from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402
from llm_gateway import FakeProvider, LLMGateway  # noqa: E402
from storage.revisions import FilesystemRevisionStore  # noqa: E402
from storage.revisions.store import sha256_of  # noqa: E402

pytestmark = pytest.mark.freecad


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def run_flagship(workspace: Path):
    adapter = FreeCADAdapter()
    assert adapter.connect(
        AdapterConfig(workspace_root=str(workspace / "cad"), timeout_seconds=120)
    ).ok
    execution = ExecutionDeps(
        adapter=adapter,
        store=FilesystemRevisionStore(workspace / "store"),
        audit=InMemoryAuditSink(),
        artifacts_dir=workspace / "artifacts",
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
    return adapter, done


def test_flagship_preview_mesh_matches_the_bounding_box_and_is_recorded_with_a_checksum(
    workspace,
):
    adapter, done = run_flagship(workspace)
    assert adapter.get_capabilities().data.features["preview_mesh"] is True
    preview = next(a for a in done.artifacts if a["kind"] == "preview_mesh")
    native = next(a for a in done.artifacts if a["kind"] == "native_revision")
    assert (
        preview["source_artifact_id"] == native["artifact_id"]
        and preview["revision_id"] == native["revision_id"]
    )
    path = Path(preview["path"])
    assert (
        sha256_of(path) == preview["sha256"]
        and preview["size_bytes"] == path.stat().st_size
    )

    glb = read_glb(path.read_bytes())
    low, high = vertex_bounds(glb["positions"])
    assert low == pytest.approx([0, 0, 0], abs=0.01) and high == pytest.approx(
        [120, 80, 10], abs=0.01
    )
    assert (
        len(glb["positions"]) == preview["triangle_count"] * 3
        and preview["triangle_count"] > 100
    )  # 4 round holes
    assert preview["bounds_mm"]["max"] == pytest.approx([120, 80, 10], abs=0.01)
    # the report carries the feature tree the panel shows, and the native file was not touched by the export
    assert [f["id"] for f in done.report["inspection"]["features"]][:2] == [
        "base_sketch",
        "base_pad",
    ]
    assert sha256_of(Path(native["path"])) == native["sha256"]


def test_a_model_over_the_triangle_limit_fails_clearly_and_writes_nothing(workspace):
    adapter, done = run_flagship(workspace)
    document = max(
        (workspace / "cad" / "documents").glob("*.FCStd"),
        key=lambda p: p.stat().st_mtime,
    ).stem  # the last step
    guarded = PrimitiveExecutor(workspace / "cad", timeout_seconds=120).export_preview(
        document, "too_big", max_triangles=20
    )
    assert not guarded.ok and guarded.error.code.value == "EXPORT_FAILED"
    assert (
        guarded.error.details["reason"] == "preview_too_large"
        and guarded.error.details["limit"] == 20
    )
    assert guarded.error.details["triangles"] > 20
    assert not (workspace / "cad" / "previews" / "too_big.glb").exists()
    # the adapter reports a missing document and a repeated export distinctly
    missing = adapter.export_document(
        ExportRequest(document=DocumentRef(name="nope"), target_format="GLB")
    )
    assert not missing.ok and missing.error.code.value == "DOCUMENT_NOT_FOUND"
