"""CH-8-HOLES-FIXED on real FreeCAD: through holes stay open when the thickness of a plate changes.

A plate of 120 x 80 mm with four 8 mm through holes is 10 mm thick and becomes 12 or 8 mm. Everything is measured
on a file that was opened again, not taken from the answer of the change.
"""

from __future__ import annotations

import math
import shutil
import uuid
from pathlib import Path

import pytest
from api_support import Api
from changes_chat import PLATE, Chat
from test_changes_freecad import reinspect

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.base import AdapterConfig, DocumentRef
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.change_intelligence import ChangeSpec, run_dry_run
from tests.adapters.test_features_freecad import build_plate, hole_params, run

pytestmark = pytest.mark.freecad

LENGTH, WIDTH, DIAMETER, HOLES = 120.0, 80.0, 8.0, 4
CORNERS = [(10.0, 10.0), (10.0, 70.0), (110.0, 10.0), (110.0, 70.0)]
THICKNESS = pytest.mark.parametrize(
    "thickness", [12.0, 8.0], ids=["10-to-12", "10-to-8"]
)


@pytest.fixture
def folder():  # noqa: ANN201
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def problems(inspection: dict, thickness: float) -> list[str]:
    """Everything that is wrong with the plate, so that a red test shows all of it at once."""
    body, found = inspection["body"], []
    size = body["bounding_box_mm"]["size"]
    if size != pytest.approx([LENGTH, WIDTH, thickness], abs=0.01):
        found.append(f"size {size}, expected thickness {thickness}")
    holes = body["holes"]
    centers = sorted((h["center_mm"][0], h["center_mm"][1]) for h in holes)
    if len(holes) != HOLES or any(
        c != pytest.approx(want, abs=0.01)
        for c, want in zip(centers, CORNERS, strict=False)
    ):
        found.append(f"holes at {centers}")
    if any(abs(h["diameter_mm"] - DIAMETER) > 0.01 for h in holes):
        found.append(f"diameters {[h['diameter_mm'] for h in holes]}")
    # a hole that goes through is as deep as the plate is thick
    if any(abs(h["depth_mm"] - thickness) > 0.01 for h in holes):
        found.append(
            f"holes are {[h['depth_mm'] for h in holes]} mm deep in a {thickness} mm plate"
        )
    # material that covers a hole shows in the volume, whatever the hole says about itself
    area = LENGTH * WIDTH - HOLES * math.pi * (DIAMETER / 2) ** 2
    if body["volume_mm3"] != pytest.approx(area * thickness, rel=1e-4):
        extra = body["volume_mm3"] - area * thickness
        found.append(
            f"volume {body['volume_mm3']:.1f} mm3, expected {area * thickness:.1f} ({extra:+.1f})"
        )
    return found


@THICKNESS
def test_through_holes_stay_open_in_the_trial_run(folder: Path, thickness: float):
    ex = PrimitiveExecutor(folder, timeout_seconds=120)
    run(ex, "add_hole", hole_params(), build_plate(ex), "holed")
    adapter = FreeCADAdapter(executor=ex)
    assert adapter.connect(AdapterConfig(workspace_root=folder.as_posix())).ok
    spec = ChangeSpec(
        document="plate",
        feature_id="base_pad",
        parameter="length",
        new_value_mm=thickness,
    )
    dry = run_dry_run(adapter, ex._document_path("holed"), spec, "t1")
    assert dry.report.outcome == "ok", dry.report.error
    after = adapter.inspect_document(DocumentRef(name=dry.document))
    assert problems(after.data, thickness) == []


@THICKNESS
def test_through_holes_stay_open_in_the_saved_revision(folder: Path, thickness: float):
    (folder / "api").mkdir()
    api = Api(folder / "api", adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        chat = Chat(api, api.project())
        plate = chat.make(PLATE)
        assert problems(reinspect(folder, chat.file(plate)), 10.0) == []
        done = chat.approve(
            chat.say(f"Make the plate {thickness:g} mm thick.", {"fields": []})
        )
        assert done["error"] is None, done["error"]
        assert problems(reinspect(folder, chat.file(plate)), thickness) == []
        assert problems(reinspect(folder, chat.file(plate, 0)), 10.0) == []
    finally:
        api.runtime.close()
