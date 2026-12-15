"""Translator output runs through the real executor for the flagship plate (F06). Marked ``freecad``."""

import json
import math
import shutil
import uuid
from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_ir import loads
from cad_ir.translators.to_operations import translate_to_operations

pytestmark = pytest.mark.freecad
FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir" / "mounting_plate.json"
)


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_translated_plate_executes_and_measures_as_designed(workspace):
    ir = loads(FIXTURE.read_text(encoding="utf-8"))
    report = translate_to_operations(ir)
    executor = PrimitiveExecutor(workspace, timeout_seconds=120)

    source = None
    for step in report.operations:
        name = f"step{step.step}"
        result = executor.execute(
            step.operation, step.params, document_name=name, source_document=source
        )
        assert result.ok, (step.feature_id, result.error)
        source = name

    inspected = executor.execute("inspect_document", {}, source_document=source)
    assert inspected.ok, inspected.error
    body = inspected.data["body"]
    expected = 120 * 80 * 10 - 4 * math.pi * 4**2 * 10
    assert body["volume_mm3"] == pytest.approx(expected, rel=1e-4)
    assert body["bounding_box_mm"]["size"] == pytest.approx([120, 80, 10], abs=0.01)
    assert sorted(h["diameter_mm"] for h in body["holes"]) == pytest.approx(
        [8] * 4, abs=0.01
    )
    ids = [f["id"] for f in inspected.data["features"]]
    assert ids[:3] == ["base_sketch", "base_pad", "mount_holes_sketch"]
    json.dumps(inspected.data)
