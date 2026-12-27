"""F58-PART-NAME on real FreeCAD: the saved document has the stated name and the right geometry."""

from __future__ import annotations

import math
import shutil
import uuid

import pytest
from api_support import Api
from changes_chat import Chat
from name_support import KINDS, OWNER, ask, box, documents, name_question, planned

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor

pytestmark = pytest.mark.freecad

SIZES = {"box": [40, 30, 20], "cylinder": [30, 30, 50], "plate": [120, 80, 10]}
VOLUMES = {
    "box": 40 * 30 * 20,
    "cylinder": math.pi * 15**2 * 50,
    "plate": 120 * 80 * 10 - 4 * math.pi * 4**2 * 10,
}


@pytest.fixture
def world():  # noqa: ANN201
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    (root / "api").mkdir(parents=True)
    api = Api(root / "api", adapter=FreeCADAdapter(), default_adapter="freecad")
    yield Chat(api, api.project()), root
    api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def check_saved(root, content: bytes, kind: str) -> None:
    """Size and volume of the saved file, opened in a fresh workspace. ``inspect_shape`` also reads a plain solid:
    a cylinder has no sketch and pad, so ``inspect_document`` refuses it."""
    ex = PrimitiveExecutor(root / f"check_{uuid.uuid4().hex[:8]}", timeout_seconds=120)
    target = ex._document_path("rev")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    result = ex.execute("inspect_shape", {}, source_document="rev")
    assert result.ok, result.error
    assert result.data["validation"]["status"] == "pass"
    body = result.data["body"]
    assert body["solid_count"] == 1
    assert body["bounding_box_mm"]["size"] == pytest.approx(SIZES[kind], abs=0.01)
    assert body["volume_mm3"] == pytest.approx(VOLUMES[kind], rel=1e-4)


@pytest.mark.parametrize("kind", KINDS)
def test_a_real_part_is_saved_under_the_stated_name(world, kind):
    chat, root = world
    intent, words = KINDS[kind]
    view = ask(chat, f"Create {words.format(name='test_part')}.", intent)
    if view["awaiting"] == "clarification":
        view = chat.answer(view, hole_reference="edges")
    done = chat.approve(view)
    assert done["error"] is None and done["plan"]["document_name"] == "test_part"
    assert documents(chat) == ["test_part"]
    check_saved(root, chat.file("test_part"), kind)


def test_the_owners_block_and_a_second_one_with_the_same_name(world):
    chat, root = world
    first = chat.approve(ask(chat, OWNER))
    assert first["error"] is None and documents(chat) == ["security_test_block"]
    before = chat.file("security_test_block")
    check_saved(root, before, "box")
    view = ask(chat, box("security_test_block"))
    name_question(view)
    second = chat.answer(view, document_name="security_test_block_2")
    assert planned(second) == "security_test_block_2"
    assert chat.approve(second)["error"] is None
    assert documents(chat) == ["security_test_block", "security_test_block_2"]
    assert chat.file("security_test_block") == before
