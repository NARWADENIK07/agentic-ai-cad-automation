"""CH-8-NOOP (D-074) on real FreeCAD: a request for sizes that are already there."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api
from changes_chat import PLATE, SENTENCE, Chat
from test_change_without_effect import TWELVE, problems
from test_changes_freecad import reinspect

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from tests.adapters.test_features_freecad import run

pytestmark = pytest.mark.freecad


@pytest.fixture
def world():  # noqa: ANN201
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    (root / "api").mkdir(parents=True)
    api = Api(root / "api", adapter=FreeCADAdapter(), default_adapter="freecad")
    yield Chat(api, api.project()), root
    api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def size_of(chat: Chat, root: Path, document: str) -> list[float]:
    """Outer size (mm) of the newest revision, measured on the file."""
    return reinspect(root, chat.file(document))["body"]["bounding_box_mm"]["size"]


def test_the_same_thickness_twice_saves_one_revision_on_freecad(world):
    chat, root = world
    plate = chat.make(PLATE)
    assert chat.approve(chat.say(TWELVE))["error"] is None
    before = chat.file(plate)
    assert problems(chat, chat.say(TWELVE), plate, 2) == []
    assert chat.file(plate) == before
    assert size_of(chat, root, plate) == pytest.approx([120, 80, 12], abs=0.01)


def test_three_sizes_of_a_box_that_are_all_present(world):
    chat, root = world
    box = chat.make()
    assert chat.approve(chat.say(SENTENCE))["error"] is None
    before = chat.file(box)
    assert problems(chat, chat.say(SENTENCE), box, 2) == []
    assert chat.file(box) == before
    assert size_of(chat, root, box) == pytest.approx([120, 80, 40], abs=0.01)


def test_some_present_and_some_new_sizes_are_one_change(world):
    """Length 120 is there, thickness 12 is new: one plan, one approval, one revision, and the plan says what stays."""
    chat, root = world
    plate = chat.make(PLATE)
    names = ("field", "value", "unit", "source_span")
    rows = [
        ("parameter_name", "length", None, "length"),
        ("new_value", 120, "mm", "120 mm"),
        ("parameter_name", "thickness", None, "thickness"),
        ("new_value", 12, "mm", "12 mm"),
    ]
    view = chat.say(
        "Set the length of the plate to 120 mm and the thickness to 12 mm.",
        {"fields": [dict(zip(names, r, strict=True)) for r in rows]},
    )
    assert view["awaiting"] == "approval", (view["questions"], view["error"])
    summary = view["plan"]["summary"]
    assert len(chat.changes()) == 1
    assert chat.approve(view)["error"] is None
    assert len(chat.revisions(plate)) == 2
    assert size_of(chat, root, plate) == pytest.approx([120, 80, 12], abs=0.01)
    assert "base_sketch.plate_length stays 120 mm." in summary
    assert "Change base_pad.length from 10 mm to 12 mm." in summary


def test_a_solid_that_does_not_show_its_setting_is_changed_as_before(world):
    """The pad is set to 12 mm, a cut over the whole top leaves 10 mm. Asking for 12 mm is not "nothing to change"."""
    chat, root = world
    maker = PrimitiveExecutor(root / "build", timeout_seconds=120)

    def rectangle(x: float, y: float, width: float, height: float) -> dict[str, Any]:
        origin = {"x": mm(x), "y": mm(y)}
        return {
            "type": "rectangle",
            "origin": origin,
            "width": mm(width),
            "height": mm(height),
        }

    base = {"sketch_id": "base_sketch", "geometry": [rectangle(0, 0, 120, 80)]}
    pad = {"feature_id": "base_pad", "sketch_id": "base_sketch", "length": mm(12)}
    top = {
        "sketch_id": "skim_sketch",
        "plane_offset": mm(12),
        "geometry": [rectangle(-5, -5, 130, 90)],
    }
    cut = {"feature_id": "skim_cut", "sketch_id": "skim_sketch", "length": mm(2)}
    run(maker, "create_sketch", base, None, "s1")
    run(maker, "add_pad", pad, "s1", "p1")
    run(maker, "create_sketch", top, "p1", "s2")
    run(maker, "add_pocket", cut, "s2", "skimmed")
    up = chat.api.client.post(
        f"{V1}/projects/{chat.project}/documents/skimmed/import?adapter_id=freecad",
        content=maker._document_path("skimmed").read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert up.status_code == 201, up.text
    assert size_of(chat, root, "skimmed") == pytest.approx([120, 80, 10], abs=0.01)
    body = {
        "document": "skimmed",
        "feature_id": "base_pad",
        "parameter": "length",
        "new_value": mm(12),
    }
    changes = f"{V1}/projects/{chat.project}/changes"
    view = chat.api.client.post(changes, json=body).json()
    assert view["status"] == "analyzed" and view["approvable"]
    assert "nothing to change" not in json.dumps(view).lower()
    done = chat.api.client.post(
        f"{changes}/{view['id']}/approve", json={"report_hash": view["report_hash"]}
    ).json()
    assert done["status"] == "applied" and len(chat.revisions("skimmed")) == 2
