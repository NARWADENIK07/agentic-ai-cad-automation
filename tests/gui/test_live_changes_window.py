"""D-077 against a real FreeCAD window: a change shows on the same part in the same tab.

    python -m pytest -m freecad_gui tests/gui/test_live_changes_window.py

Opens a FreeCAD window of its own, like ``test_live_view.py``; the person's FreeCAD is not changed.
"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

import pytest
from test_live_view import PLATE_VOLUME, window  # noqa: F401 - the window fixture

from backend.app.core.environment_check import OUTPUT_DIR
from cad_adapters.freecad import FreeCADAdapter
from cad_adapters.freecad_live import FreeCADLiveAdapter, LiveWindow

sys.path.append(str(Path(__file__).resolve().parents[1] / "api"))
from api_support import V1, Api  # noqa: E402
from changes_chat import PLATE, SENTENCE, Chat  # noqa: E402

pytestmark = pytest.mark.freecad_gui

TWELVE = "Make the plate 12 mm thick."


@pytest.fixture
def chat(window):  # noqa: ANN001, ANN201, F811
    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    (root / "api").mkdir(parents=True)
    api = Api(
        root / "api",
        adapter=FreeCADLiveAdapter(window=LiveWindow(window.home)),
        default_adapter="freecad_live",
    )
    api.runtime.adapters.register_instance(FreeCADAdapter())
    yield Chat(api, api.project())
    api.runtime.close()
    shutil.rmtree(root, ignore_errors=True)


def test_the_plate_gets_thicker_in_its_own_tab(window, chat):  # noqa: F811
    before = window.hand("state")["documents"]
    plate = chat.make(PLATE)
    drawn = window.hand("state")
    assert drawn["documents"] == before + 1
    assert drawn["tabs"][f"{plate} r0001"] == 10
    done = chat.approve(chat.say(TWELVE))
    assert done["error"] is None
    now = window.hand("state")
    assert now["documents"] == before + 1  # the same tab
    assert now["tabs"][f"{plate} r0002"] == 12 and f"{plate} r0001" not in now["tabs"]
    assert now["volume"] == pytest.approx(PLATE_VOLUME * 1.2, rel=1e-4)
    assert now["undo"][0] == "AI: base_pad.length" and len(now["undo"]) == 4
    assert "FreeCAD" not in " ".join(done["report"]["limitations"])


def test_a_part_changed_by_hand_stays_and_the_new_one_opens_beside_it(window, chat):  # noqa: F811
    plate = chat.make(PLATE)
    window.hand("edit")
    done = chat.approve(chat.say(TWELVE))
    now = window.hand("state")
    assert now["tabs"][f"{plate} r0001"] == 10 and now["tabs"][f"{plate} r0002"] == 12
    assert any("changed by hand" in x for x in done["report"]["limitations"])
    # the opened copy is the active tab: the solid is visible, the sketches are not
    assert "Body" in now["visible"]
    assert not [n for n in now["visible"] if "ketch" in n]
    # the next change continues in the opened copy
    done = chat.approve(chat.say("Make the plate 12 mm thick.".replace("12", "14"), {
        "fields": [
            {"field": "document_name", "value": "plate", "unit": None, "source_span": "plate"},
            {"field": "parameter_name", "value": "14", "unit": "mm", "source_span": "14 mm"},
        ]
    }))  # fmt: skip
    assert done["error"] is None
    assert window.hand("state")["tabs"][f"{plate} r0003"] == 14


def test_a_closed_tab_opens_the_saved_version(window, chat):  # noqa: F811
    plate = chat.make(PLATE)
    window.hand("close")
    assert chat.approve(chat.say(TWELVE))["error"] is None
    assert window.hand("state")["tabs"][f"{plate} r0002"] == 12


def test_three_sizes_of_a_box_change_in_one_tab(window, chat):  # noqa: F811
    box = chat.make()
    before = window.hand("state")["documents"]
    assert chat.approve(chat.say(SENTENCE))["error"] is None
    now = window.hand("state")
    assert now["documents"] == before and now["tabs"][f"{box} r0002"] == 40
    assert now["volume"] == pytest.approx(120 * 80 * 40, rel=1e-6)
    assert len(now["undo"]) == 5


def test_an_earlier_version_opens_beside_the_present_one(window, chat):  # noqa: F811
    plate = chat.make(PLATE)
    assert chat.approve(chat.say(TWELVE))["error"] is None
    before = window.hand("state")["documents"]
    first = min(chat.revisions(plate), key=lambda r: r["number"])

    def show() -> str:
        answer = chat.api.client.post(
            f"{V1}/projects/{chat.project}/documents/{plate}/revisions/{first['id']}/show"
        )
        assert answer.status_code == 200, answer.text
        return answer.json()["shown"]

    assert show() == "new_tab"
    now = window.hand("state")
    assert now["documents"] == before + 1 and now["active"] == f"{plate} r0001"
    assert now["tabs"][f"{plate} r0001"] == 10 and now["tabs"][f"{plate} r0002"] == 12
    assert show() == "already_open"
    # changed by hand: a clean copy opens, the edited one stays
    window.hand("edit")
    assert show() == "new_tab"
    again = window.hand("state")
    assert again["documents"] == before + 2 and "ByHand" not in again["names"]
    # the present part still follows the next change in its own tab
    fields = [
        {"field": "document_name", "value": "plate", "unit": None, "source_span": "plate"},
        {"field": "parameter_name", "value": "14", "unit": "mm", "source_span": "14 mm"},
    ]  # fmt: skip
    assert chat.approve(chat.say("Make the plate 14 mm thick.", {"fields": fields}))["error"] is None  # fmt: skip
    last = window.hand("state")
    assert last["documents"] == before + 2 and last["active"] == f"{plate} r0003"
    assert last["tabs"][f"{plate} r0003"] == 14
