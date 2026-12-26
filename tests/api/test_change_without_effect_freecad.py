"""CH-8-NOOP on real FreeCAD: the owner's case, the same thickness asked twice."""

from __future__ import annotations

import shutil
import uuid

import pytest
from api_support import Api
from changes_chat import PLATE, Chat
from test_change_without_effect import TWELVE, problems

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter

pytestmark = pytest.mark.freecad


def test_the_same_thickness_twice_saves_one_revision_on_freecad():
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex  # Snap cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    try:
        chat = Chat(api, api.project())
        plate = chat.make(PLATE)
        assert chat.approve(chat.say(TWELVE))["error"] is None
        before = chat.file(plate)
        assert problems(chat, chat.say(TWELVE), plate, 2) == []
        assert chat.file(plate) == before
    finally:
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
