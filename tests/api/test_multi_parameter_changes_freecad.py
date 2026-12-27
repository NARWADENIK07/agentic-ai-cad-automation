"""CH-8 on real FreeCAD: a box and a plate made in a chat, several dimensions changed in one request."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
from api_support import Api
from changes_chat import PLATE, SENTENCE, Chat
from test_changes_freecad import reinspect

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad


@pytest.fixture
def world():  # noqa: ANN201
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    (root / "api").mkdir(parents=True)
    api = Api(root / "api", adapter=FreeCADAdapter(), default_adapter="freecad")
    yield Chat(api, api.project()), root
    api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def measured(root: Path, content: bytes) -> list[float]:
    return reinspect(root, content)["body"]["bounding_box_mm"]["size"]


def test_three_dimensions_of_a_real_box_in_one_revision(world):
    chat, root = world
    box = chat.make()
    assert measured(root, chat.file(box)) == pytest.approx([100, 60, 30], abs=0.01)
    done = chat.approve(chat.say(SENTENCE))
    assert done["error"] is None and len(chat.revisions(box)) == 2
    assert measured(root, chat.file(box)) == pytest.approx([120, 80, 40], abs=0.01)
    assert measured(root, chat.file(box, 0)) == pytest.approx([100, 60, 30], abs=0.01)


def test_a_real_plate_keeps_its_file_when_one_of_two_changes_breaks_it(world):
    chat, _ = world
    plate = chat.make(PLATE)
    before = chat.file(plate)
    names = ("field", "value", "unit", "source_span")
    rows = [
        ("parameter_name", "thickness", None, "thickness"),
        ("new_value", 12, "mm", "12 mm"),
        ("parameter_name", "hole diameter", None, "hole diameter"),
        ("new_value", 200, "mm", "200 mm"),
    ]
    failed = chat.say(
        "Set the thickness to 12 mm and the hole diameter to 200 mm.",
        {"fields": [dict(zip(names, r, strict=True)) for r in rows]},
    )
    assert failed["error"] is not None, failed["questions"]
    assert failed["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert len(chat.revisions(plate)) == 1 and chat.file(plate) == before


def test_a_plain_change_is_measured_against_the_request_and_saved(world):
    """One dimension, the right result: the plan carries the measured size and the warning about the holes."""
    chat, root = world
    plate = chat.make(PLATE)
    view = chat.say("Make the plate 12 mm thick.")
    assert view["awaiting"] == "approval", (view["questions"], view["error"])
    plan = view["approval"]["plan"]
    checks = plan["change"]["report"]["validation"]["checks"]
    (check,) = [c for c in checks if c["id"].startswith("requested_")]
    assert check["status"] == "pass" and check["expected"] == 12
    assert check["measured"] == pytest.approx(12, abs=0.01)
    # CH-8-HOLES-FIXED: the holes follow the thickness (D-073), so the plan does not warn about them
    assert not any("mount_holes_sketch" in line for line in plan["limitations"])
    done = chat.approve(view)
    assert done["error"] is None
    assert measured(root, chat.file(plate)) == pytest.approx([120, 80, 12], abs=0.01)


def test_a_plain_change_whose_result_is_not_what_was_asked_is_refused(world):
    """30 mm holes 10 mm from the edges become open notches: FreeCAD calls it valid, but no hole is 30 mm."""
    chat, _ = world
    plate = chat.make(PLATE)
    before = chat.file(plate)
    failed = chat.say("Set the hole diameter to 30 mm.", {"fields": []})
    assert failed["error"] is not None, failed["approval"]["plan"]["summary"]
    assert failed["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert "30 mm" in failed["error"]["message"]
    assert len(chat.revisions(plate)) == 1 and chat.file(plate) == before
