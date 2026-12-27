"""D-077: a change shows on the same part in the same tab, and work done by hand is never touched.

First the rules of the add-on message by message, then the adapter against the add-on's real socket.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from live_addon_fake import Refusal
from test_live_adapter import adapter, home, pad, sketch, start  # noqa: F401 - fixtures
from test_live_addon_session import Window, code, step

from common.errors import CADError, ErrorCode

TOLERANCES = {"linear_mm": 0.01, "volume_relative": 1e-4}


@pytest.fixture
def window(tmp_path: Path) -> Window:
    """A plate drawn in document 1 and saved as rev_1."""
    w = Window(tmp_path)
    assert w.hello()["ok"] and w.ask("begin_run", run_id="run_a")["ok"]
    for n in range(2):
        assert w.ask("step", **step(n))["ok"]
    assert w.ask("end_run", run_id="run_a")["ok"]
    named = w.ask("name_tab", run_id="run_a", revision="rev_1", title="plate r0001")
    assert named["ok"], named
    return w


def saved(w: Window, name: str, content: bytes = b"a saved part") -> dict:
    Path(w.session.documents_dir, f"{name}.FCStd").write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    return {"name": name, "size_bytes": len(content), "sha256": digest}


def change(w: Window, base: str | None = "rev_1", new: str = "rev_2", **more) -> dict:
    fields = {
        "base": base,
        "revision": new,
        "title": f"plate r000{new[-1]}",
        "changes": [{"feature_id": "base_pad", "parameter": "length", "value": 12.0}],
        "tolerances": TOLERANCES,
        "expected": {"size_mm": [120.0, 80.0, 12.0], "volume_mm3": 115200.0},
        "file": saved(w, new),
    }
    return {**fields, **more}


def show(w: Window, *args, **more) -> dict:
    answer = w.ask("show_revision", **change(w, *args, **more))
    assert answer["ok"], answer
    return answer["data"]


DRAWN = ["create_sketch", "add_pad"]


def test_a_new_part_gets_its_name_and_version(window):
    assert window.drawer.titles == {1: "plate r0001"}


def test_a_change_shows_in_the_same_tab(window):
    assert show(window) == {"shown": "same_tab", "reason": None}
    assert window.drawer.documents == {1: [*DRAWN, "base_pad.length=12"]}
    assert window.drawer.titles == {1: "plate r0002"}
    # and the next one continues from there
    assert show(window, "rev_2", "rev_3")["shown"] == "same_tab"
    assert len(window.drawer.documents) == 1
    assert window.drawer.titles == {1: "plate r0003"}


def test_several_sizes_are_one_step_each(window):
    rows = [
        {"feature_id": "base_sketch", "parameter": "plate_length", "value": 120.0},
        {"feature_id": "base_pad", "parameter": "length", "value": 12.0},
    ]
    assert show(window, changes=rows)["shown"] == "same_tab"
    assert window.drawer.documents[1][2:] == [
        "base_sketch.plate_length=120",
        "base_pad.length=12",
    ]


def test_a_tab_changed_by_hand_stays_and_the_version_opens_beside_it(window):
    window.drawer.edit(1)
    assert show(window) == {"shown": "new_tab", "reason": "changed_by_hand"}
    assert window.drawer.documents == {1: [*DRAWN, "by hand"], 2: ["opened"]}
    assert window.drawer.titles == {1: "plate r0001", 2: "plate r0002"}


def test_a_hand_edit_before_the_name_arrives_is_noticed_too(tmp_path):
    w = Window(tmp_path)
    assert w.hello()["ok"] and w.ask("begin_run", run_id="run_a")["ok"]
    assert w.ask("step", **step(0))["ok"] and w.ask("end_run", run_id="run_a")["ok"]
    w.drawer.edit(1)
    assert w.ask("name_tab", run_id="run_a", revision="rev_1", title="plate r0001")["ok"]  # fmt: skip
    assert show(w)["reason"] == "changed_by_hand"


def test_a_tab_in_the_sketch_editor_is_left_alone(window):
    window.drawer.editing.add(1)
    assert show(window) == {"shown": "new_tab", "reason": "being_edited"}
    assert window.drawer.documents[1] == DRAWN


def test_a_closed_or_unknown_tab_opens_the_saved_version(window):
    window.drawer.close(1)
    assert show(window) == {"shown": "new_tab", "reason": "not_open"}
    # an opened version is a tab like any other: the next change shows there
    assert show(window, "rev_2", "rev_3") == {"shown": "same_tab", "reason": None}


def test_a_hand_edit_between_two_sizes_stops_and_is_kept(window):
    rows = [
        {"feature_id": "base_pad", "parameter": "length", "value": v} for v in (11, 12)
    ]
    answers = window.post("show_revision", **change(window, changes=rows))
    window.timers.pop(0)[1]()  # the first size is drawn
    window.drawer.edit(1)
    window.run_timers()
    assert answers[0][0]["data"] == {"shown": "new_tab", "reason": "changed_by_hand"}
    assert window.drawer.documents[1][-1] == "by hand"


@pytest.mark.parametrize("problem", ["fails", "crashes", "differs"])
def test_a_change_that_goes_wrong_is_undone_and_the_saved_version_opens(
    window, problem
):
    if problem == "differs":
        window.drawer.measured = ([120.0, 80.0, 11.0], 105600.0)
    else:
        window.drawer.fail_next = (
            Refusal("GEOMETRY_VALIDATION_FAILED", "no")
            if problem == "fails"
            else RuntimeError("secret path /x")
        )
    data = show(window)
    reason = "result_differs" if problem == "differs" else "change_failed"
    assert data == {"shown": "new_tab", "reason": reason}
    assert window.drawer.documents == {1: DRAWN, 2: ["opened"]}
    assert window.drawer.titles[1] == "plate r0001"
    # the old tab still shows version 1 and can be used again
    window.drawer.measured = ([120.0, 80.0, 12.0], 115200.0)
    assert show(window, "rev_1", "rev_3")["shown"] == "same_tab"


def test_the_same_message_twice_changes_once(window):
    show(window)
    assert show(window) == {"shown": "already_open", "reason": None}
    assert window.drawer.documents == {1: [*DRAWN, "base_pad.length=12"]}
    assert window.drawer.front == 1


def test_nothing_else_is_drawn_while_a_change_is_shown(window):
    answers = window.post("show_revision", **change(window))
    assert code(window.post("begin_run", run_id="run_b")[0][0]) == "RATE_LIMITED"
    again = window.post("show_revision", **change(window, new="rev_9"))
    assert code(again[0][0]) == "RATE_LIMITED"
    window.run_timers()
    assert answers[0][0]["ok"] and window.ask("begin_run", run_id="run_b")["ok"]


@pytest.mark.parametrize(
    "wrong",
    [
        {"file": {"name": "../x", "size_bytes": 1, "sha256": "a" * 64}},
        {"file": {"name": "rev_2", "size_bytes": 1, "sha256": "a" * 64}},
        {"file": {"name": "nobody", "size_bytes": 1, "sha256": "a" * 64}},
        {"file": {"name": "rev_2", "path": "/etc/passwd"}},
        {"title": "<b>x</b>"},
        {"title": "x" * 300},
        {"revision": "../rev"},
        {"changes": [{"feature_id": "a", "parameter": "b", "value": "12"}]},
        {"changes": [{"feature_id": "a", "parameter": "b", "value": float("nan")}]},
        {"changes": [{"feature_id": "a", "parameter": "b", "value": True}]},
        {"changes": [{"feature_id": "a", "parameter": "b"}]},
        {"changes": [{"feature_id": "a", "parameter": "b", "value": 1.0}] * 21},
        {"expected": {"size_mm": [1, 2], "volume_mm3": 1}},
        {"expected": None},
    ],
)
def test_a_wrong_message_is_refused_and_touches_nothing(window, wrong):
    answer = window.ask("show_revision", **change(window, **wrong))
    assert code(answer) in ("INVALID_PARAMETERS", "CONFLICT")
    assert window.drawer.documents == {1: DRAWN}


# ------------------------------------------------------------------ the adapter
def show_from_app(adapter, tmp_path: Path, base: str, new: str):  # noqa: ANN001, ANN201, F811
    file = tmp_path / f"{new}.FCStd"
    file.write_bytes(b"saved " + new.encode())
    return adapter.show_revision(
        file,
        base=base,
        revision=new,
        title="plate r0002",
        changes=[("base_pad", "length", 12.0)],
        size_mm=[120.0, 80.0, 12.0],
        volume_mm3=115200.0,
    )


def test_the_adapter_names_the_tab_and_shows_a_change(adapter, home, tmp_path):  # noqa: F811
    assert adapter.execute_operation(sketch()).ok
    assert adapter.execute_operation(pad()).ok
    adapter.document_saved("a_s1", "rev_1", "plate r0001")
    assert show_from_app(adapter, tmp_path, "rev_1", "rev_2") == ("same_tab", None)
    assert not list((home / "documents").glob("rev_2*"))  # not needed in this case
    # a version the window does not know opens from the copy, which stays
    assert show_from_app(adapter, tmp_path, "rev_7", "rev_8") == ("new_tab", "not_open")
    (copy,) = (home / "documents").glob("rev_8*.FCStd")
    assert copy.read_bytes() == b"saved rev_8"


def test_naming_a_part_that_was_not_drawn_here_does_nothing(adapter):  # noqa: F811
    adapter.document_saved("nobody", "rev_1", "plate r0001")


def test_an_older_add_on_is_told_to_install_again(adapter, tmp_path, monkeypatch):  # noqa: F811
    from cad_adapters.freecad_live import adapter as module

    monkeypatch.setattr(module, "SHOW_CHANGES_SINCE", (99, 0, 0))
    with pytest.raises(CADError) as caught:
        show_from_app(adapter, tmp_path, "rev_1", "rev_2")
    assert caught.value.code == ErrorCode.CAD_VERSION_UNSUPPORTED
    assert "install script" in caught.value.message


def test_a_window_that_has_gone_is_session_unavailable(adapter, home, tmp_path):  # noqa: F811
    session = json.loads((home / "session.json").read_text())
    (home / "session.json").write_text(json.dumps({**session, "port": 1}))
    with pytest.raises(CADError) as caught:
        show_from_app(adapter, tmp_path, "rev_1", "rev_2")
    assert caught.value.code == ErrorCode.SESSION_UNAVAILABLE
    assert not list((home / "documents").glob("rev_2*"))


# ------------------------------------------------- part (b): earlier versions
def open_version(w: Window, revision: str, name: str) -> dict:
    fields = change(w, None, revision, changes=[], file=saved(w, name))
    answer = w.ask("show_revision", **fields)
    assert answer["ok"], answer
    return answer["data"]


def test_an_earlier_version_opens_beside_the_present_one(window):
    show(window)
    assert open_version(window, "rev_1", "copy_a")["shown"] == "new_tab"
    assert window.drawer.titles == {1: "plate r0002", 2: "plate r0001"}
    # asked again it comes to the front, and the present one still follows changes
    assert open_version(window, "rev_1", "copy_b")["shown"] == "already_open"
    assert window.drawer.front == 2 and len(window.drawer.documents) == 2
    assert show(window, "rev_2", "rev_3")["shown"] == "same_tab"


def test_a_version_changed_by_hand_is_opened_again_as_it_was_saved(window):
    show(window)
    open_version(window, "rev_1", "copy_a")
    window.drawer.edit(2)
    assert open_version(window, "rev_1", "copy_b")["shown"] == "new_tab"
    assert window.drawer.documents[2] == ["opened", "by hand"]
    assert window.drawer.documents[3] == ["opened"]


def test_every_opened_copy_has_a_file_of_its_own(adapter, home, tmp_path):  # noqa: F811
    """FreeCAD answers a second open of the same file with the tab that is already there, edited or not."""
    file = tmp_path / "r1.FCStd"
    file.write_bytes(b"saved")
    copies = home / "documents"
    shown = adapter.show_revision(file, revision="rev_1", title="plate r0001")
    assert shown == ("new_tab", "not_open")
    (first,) = copies.glob("rev_1*.FCStd")
    first.write_bytes(b"saved by the person with Ctrl+S")
    again = adapter.show_revision(file, revision="rev_1", title="plate r0001")
    assert again[0] == "already_open"
    assert list(copies.glob("rev_1*.FCStd")) == [first]  # the unused copy is removed
    assert first.read_bytes() == b"saved by the person with Ctrl+S"
