"""The examples under ``examples/`` run and match their ``expected.json`` (F31).

* no marker: the example files are consistent (workflow parses, expected numbers follow from ``input.json`` by formula)
  and the example flow completes on the MockAdapter (flow only: the mock does not measure geometry);
* marker ``freecad``: each example runs on real FreeCAD and its independent measurements match within tolerance.
"""

from __future__ import annotations

import importlib.util
import math
import shutil
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "api"))
sys.path.insert(0, str(ROOT))

from api_support import Api  # noqa: E402

from automation_engine.workflows.models import WorkflowDefinition  # noqa: E402
from examples.common import Studio, load_json  # noqa: E402


def _load(name: str):
    path = ROOT / "examples" / name / "run.py"
    spec = importlib.util.spec_from_file_location(f"example_{name}", path)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


# ---- mounting_plate ------------------------------------------------------------------------------------------


def test_mounting_plate_files_are_consistent() -> None:
    folder = ROOT / "examples" / "mounting_plate"
    workflow = WorkflowDefinition.model_validate(load_json(folder / "workflow.json"))
    assert [s.operation for s in workflow.steps] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]
    spec, expected = (
        load_json(folder / "input.json"),
        load_json(folder / "expected.json"),
    )
    for run in spec["runs"]:
        v, want = run["values"], expected["runs"][run["name"]]
        assert set(v) == {p.id for p in workflow.parameters}
        assert want["bbox_mm"] == [
            v["plate_length"],
            v["plate_width"],
            v["plate_thickness"],
        ]
        volume = v["plate_length"] * v["plate_width"] * v["plate_thickness"]
        volume -= 4 * math.pi * (v["hole_diameter"] / 2) ** 2 * v["plate_thickness"]
        assert want["volume_mm3"] == pytest.approx(volume, abs=0.001)
        o = v["edge_offset"]
        corners = sorted(
            [
                [o, o],
                [v["plate_length"] - o, o],
                [o, v["plate_width"] - o],
                [v["plate_length"] - o, v["plate_width"] - o],
            ]
        )
        assert want["hole_centers_mm"] == corners


def test_mounting_plate_flow_completes_on_the_mock_adapter(tmp_path: Path) -> None:
    api = Api(tmp_path)
    try:
        studio = Studio(api.anonymous())
        spec = load_json(ROOT / "examples" / "mounting_plate" / "input.json")
        studio.sign_in(spec["email"], spec["password"])
        project = studio.project(spec["project"])
        workflow = studio.workflow(
            project, load_json(ROOT / "examples" / "mounting_plate" / "workflow.json")
        )
        done = studio.run_workflow(
            project, workflow, spec["runs"][0]["values"], "mock_plate", adapter="mock"
        )
        assert done["status"] == "completed"
    finally:
        api.runtime.close()


@pytest.fixture
def freecad_api():
    from backend.app.core.environment_check import OUTPUT_DIR
    from cad_adapters.freecad import FreeCADAdapter

    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        yield api
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)


@pytest.mark.freecad
def test_mounting_plate_on_freecad(freecad_api: Api) -> None:
    module = _load("mounting_plate")
    measured = module.run_example(Studio(freecad_api.anonymous()))
    assert (
        module.compare(
            measured, load_json(ROOT / "examples" / "mounting_plate" / "expected.json")
        )
        == []
    )
    assert set(measured) == {"original", "larger"}
