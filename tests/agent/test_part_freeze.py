"""F39 step 2: the freeze and its gate (section C7). Made-up files; the held-out requests are not opened here."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_core.eval import part_freeze as fr
from agent_core.eval.part_runner import Refused, Settings
from common.config import PROJECT_ROOT

SETTINGS = Settings(prompt_version=1, think=False)
MODELS = {
    "m:1": ("digest-1", SETTINGS),
    "n:1": ("digest-2", Settings(prompt_version=1)),
}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A prompt, one code file, a held-out file and a freeze of them."""
    folder = tmp_path / "prompts"
    folder.mkdir()
    (folder / "draft_part.v1.md").write_text("Copy. {{features}}", encoding="utf-8")
    monkeypatch.setattr("agent_core.prompts.PROMPT_DIR", folder)
    code, held = tmp_path / "check.py", tmp_path / "held.yaml"
    code.write_text("x = 1")
    held.write_text("cases: []")
    root = tmp_path / "evals"
    root.mkdir()

    def now(models=MODELS):
        return fr.current_items(1, models, files=[code])

    items = {**now(), fr.HELD_OUT_ITEM: fr.git_blob(held.read_bytes())}
    fr.write_freeze(root, fr.Freeze(created="t", commit="c", server_version="v", items=items))  # fmt: skip
    return {"root": root, "code": code, "held": held, "prompt": folder / "draft_part.v1.md", "now": now}  # fmt: skip


def gate(world, model="m:1", folder="one", models=None):
    models = models or {model: MODELS[model]}
    where = world["root"] / folder
    check = fr.held_out_gate(world["root"], model, where, lambda: world["now"](models), world["held"])  # fmt: skip
    check(1)
    where.mkdir(exist_ok=True)
    return check


def test_the_gate_opens_when_nothing_has_changed(world):
    check = gate(world)
    check(2)
    check(3)


def test_without_a_freeze_the_gate_stays_closed(world):
    (world["root"] / fr.FREEZE_FILE).unlink()
    world["held"].unlink()  # it is not even opened
    with pytest.raises(Refused, match="after the freeze"):
        gate(world)


def test_the_first_look_before_the_model_is_loaded_opens_no_sitting(world):
    where = world["root"] / "one"
    check = fr.held_out_gate(world["root"], "m:1", where, lambda: world["now"]({"m:1": MODELS["m:1"]}), world["held"])  # fmt: skip
    check(0)
    assert not (world["root"] / fr.SITTINGS_FILE).exists()


@pytest.mark.parametrize(("what", "name"), [("prompt", "prompt file"), ("code", "check.py"), ("held", "parts_held_out")])  # fmt: skip
def test_a_changed_file_closes_the_gate_also_between_two_runs(world, what, name):
    check = gate(world)
    world[what].write_text(world[what].read_text() + " ")
    with pytest.raises(Refused, match=name):
        check(2)


@pytest.mark.parametrize(
    "change",
    [{"temperature": 0.1}, {"seed": 1}, {"context_tokens": 8192}, {"output_tokens": 1}, {"request_seconds": 1.0},
     {"run_minutes": 1.0}, {"think": True}],
)  # fmt: skip
def test_every_setting_belongs_to_the_freeze(world, change):
    settings = SETTINGS.model_copy(update=change)
    with pytest.raises(Refused, match=next(iter(change))):
        gate(world, models={"m:1": ("digest-1", settings)})


def test_another_digest_closes_the_gate(world):
    with pytest.raises(Refused, match="digest of m:1"):
        gate(world, models={"m:1": ("digest-9", SETTINGS)})


def test_the_placeholders_belong_to_the_freeze(world, monkeypatch):
    monkeypatch.setattr("agent_core.drafting.ask_model._features", lambda: "other")
    with pytest.raises(Refused, match="finished prompt text"):
        gate(world)


def test_a_model_that_is_not_in_the_freeze(world):
    with pytest.raises(Refused, match="does not hold"):
        gate(world, "other:1", models={"other:1": ("d", SETTINGS)})


def test_a_second_sitting_is_refused_and_each_model_has_its_own(world):
    gate(world)
    gate(world)  # the same folder: it goes on after a power cut
    with pytest.raises(Refused, match="has had its sitting"):
        gate(world, folder="two")
    gate(world, "n:1", folder="three")
    (world["root"] / "one").rmdir()
    with pytest.raises(Refused, match="has had its sitting"):
        gate(world)


def test_no_new_freeze_after_a_sitting(world):
    gate(world)
    freeze = fr.Freeze(created="t", commit="c", server_version="v", items={})
    with pytest.raises(Refused, match="stays as it is"):
        fr.write_freeze(world["root"], freeze)


def test_the_freeze_covers_every_file_of_the_plan():
    names = {p.relative_to(PROJECT_ROOT).as_posix() for p in fr.frozen_files()}
    drafting = {p.relative_to(PROJECT_ROOT).as_posix() for p in (PROJECT_ROOT / "agent_core/drafting").glob("*.py")}  # fmt: skip
    assert {"agent_core/drafting/check.py", "agent_core/drafting/ask_model.py"} <= drafting <= names  # fmt: skip
    evals = {f"agent_core/eval/{n}.py" for n in ("part_cases", "part_scores", "part_runner", "part_freeze")}  # fmt: skip
    assert evals | {"agent_core/requirements/numbers.py", "agent_core/eval/suites/parts_practice.yaml"} == names - drafting  # fmt: skip


def test_the_checksum_of_git_is_calculated_as_git_does_it(tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes(b"cases: []\n")
    said = subprocess.run(["git", "hash-object", str(path)], capture_output=True, text=True, cwd=PROJECT_ROOT, check=True)  # fmt: skip
    assert fr.git_blob(path.read_bytes()) == said.stdout.strip()


# ---- the file of the owner, with a made-up one -------------------------------------------------------------
def test_the_owner_file_is_read_only_with_its_checksum(tmp_path):
    path = tmp_path / "mine.yaml"
    path.write_text("cases: [Zebra]")
    good = fr.sha256(path.read_bytes())
    assert fr.owner_file(path, good.upper()) == b"cases: [Zebra]"
    path.write_text("cases: [Zebra] ")
    with pytest.raises(Refused) as said:
        fr.owner_file(path, good)
    assert "Zebra" not in str(said.value) and str(path) not in str(said.value)


def test_the_freeze_is_written_whole(world):
    path: Path = world["root"] / fr.FREEZE_FILE
    assert json.loads(path.read_text())["items"][fr.HELD_OUT_ITEM]
    assert not list(world["root"].glob("*.new"))
