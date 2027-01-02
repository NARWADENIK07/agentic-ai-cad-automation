"""F39 step 5a: the helper that starts one real FreeCAD run refuses everything it has to. No FreeCAD is started here."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import f39_step5a as helper

ROOT = Path(__file__).resolve().parents[2]


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=root, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.strip()


class World:
    """A small project with the recorded files, a commit, and a machine that is quiet."""

    def __init__(self, folder: Path) -> None:
        self.root, self.out = folder / "project", folder / "results"
        for name in helper.FILES:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)
        (self.root / ".gitignore").write_text("output/\n")
        (self.root / "output").mkdir()
        (self.root / helper.DATABASE).write_bytes(b"the database of the owner")
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "one")
        self.commit = git(self.root, "rev-parse", "HEAD")
        self.started: list[tuple[list[str], dict[str, str]]] = []
        self.loads, self.slept = [0.1], 0.0
        self.others: list[str] = []
        self.vscode = False
        self.writes_result, self.ok = True, True

    def machine(self) -> helper.Machine:
        def start(command: list[str], env: dict[str, str], log: Path) -> int:
            self.started.append((command, env))
            log.write_text("1 passed\n")
            if self.writes_result:
                part = {"part": command[-1].split("[")[1][:-1], "ok": self.ok, "problems": []}  # fmt: skip
                Path(env[helper.FOLDER], "result.json").write_text(json.dumps(part))
            return 0

        def sleep(seconds: float) -> None:
            self.slept += seconds

        return helper.Machine(
            in_vscode=lambda: self.vscode,
            load=lambda: self.loads.pop(0) if len(self.loads) > 1 else self.loads[0],
            freecad_running=lambda: self.others,
            sleep=sleep,
            start=start,
        )

    def call(self, *args: str) -> int:
        return helper.main(list(args), root=self.root, out=self.out, machine=self.machine())  # fmt: skip

    def record(self) -> None:
        assert self.call("record", "--commit", self.commit) == 0

    def run(self, part: str = "spacer", commit: str | None = None) -> int:
        return self.call("run", part, "--commit", commit or self.commit)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def test_a_run_after_the_record_starts_one_part_once(world, capsys):
    world.record()
    assert world.run("spacer") == 0
    ((command, env),) = world.started
    assert command[-1].endswith("test_step5a_freecad.py::test_a_reference_part_in_freecad[spacer]")  # fmt: skip
    assert sum("::" in word for word in command) == 1
    assert "PASSED" in capsys.readouterr().out


def test_the_database_is_a_scratch_file_outside_the_project(world):
    world.record()
    before = (world.root / helper.DATABASE).read_bytes()
    world.run()
    url = world.started[0][1]["CADSTUDIO_DATABASE_URL"]
    assert url.startswith("sqlite:///") and str(world.out) in url
    assert str(world.root) not in url
    assert (world.root / helper.DATABASE).read_bytes() == before


def test_nothing_is_written_into_the_project(world):
    world.record()
    world.run()
    assert git(world.root, "status", "--porcelain", "--ignored") == "!! output/"
    assert [p.name for p in (world.root / "output").iterdir()] == ["cadstudio.sqlite3"]


def test_the_record_holds_the_commit_and_every_checksum(world):
    world.record()
    (file,) = world.out.glob("*/record.json")
    data = json.loads(file.read_text())
    assert data["commit"] == world.commit
    assert set(data["files"]) == set(helper.FILES)
    assert set(data["parts"]) == set(helper.NAMES)
    assert data["drafts"] == "hand-written, not made by a model"


# ---- refused: nothing is started ------------------------------------------------------------------------
def refused(world: World, capsys: pytest.CaptureFixture[str], words: str, **kw: str) -> None:  # fmt: skip
    capsys.readouterr()
    assert world.run(**kw) == 2
    assert world.started == []
    said = capsys.readouterr().out
    assert words in said and "Nothing was started." in said


def test_without_a_record(world, capsys):
    refused(world, capsys, "no record")


def test_in_the_terminal_of_vs_code(world, capsys):
    world.record()
    world.vscode = True
    refused(world, capsys, "VS Code")


def test_on_another_commit(world, capsys):
    world.record()
    (world.root / "new.txt").write_text("x")
    git(world.root, "add", ".")
    git(world.root, "commit", "-q", "-m", "two")
    refused(world, capsys, "another commit")


@pytest.mark.parametrize(
    "commit, words", [("0" * 40, "another commit"), ("HEAD", "40 characters"), ("abc1234", "40 characters")]
)  # fmt: skip
def test_with_another_or_a_short_hash(world, capsys, commit, words):
    world.record()
    refused(world, capsys, words, commit=commit)


def test_with_a_changed_file(world, capsys):
    world.record()
    with (world.root / helper.FILES[0]).open("a") as file:
        file.write(" ")
    refused(world, capsys, "changed files")


def test_with_a_new_file(world, capsys):
    world.record()
    (world.root / "conftest.py").write_text("")
    refused(world, capsys, "changed files")


def test_with_a_file_that_git_is_told_to_overlook(world, capsys):
    """``git status`` can be told to say nothing about a file; the recorded checksum still finds it."""
    world.record()
    git(world.root, "update-index", "--assume-unchanged", helper.FILES[0])
    with (world.root / helper.FILES[0]).open("a") as file:
        file.write(" ")
    assert git(world.root, "status", "--porcelain") == ""
    refused(world, capsys, "not the recorded")


def test_while_another_run_is_on(world, capsys):
    world.record()
    with helper.one_at_a_time(world.out):
        refused(world, capsys, "Another run")


def test_when_the_database_of_the_owner_has_changed(world, capsys):
    world.record()
    (world.root / helper.DATABASE).write_bytes(b"other")
    refused(world, capsys, "database")


def test_an_unknown_part_and_several_parts(world):
    world.record()
    for args in (["gear"], ["flange", "spacer"], ["all"]):
        with pytest.raises(SystemExit):
            world.call("run", *args, "--commit", world.commit)
    assert world.started == []


def test_a_record_is_not_written_twice_and_not_for_changed_files(world, capsys):
    world.record()
    assert world.call("record", "--commit", world.commit) == 2
    shutil.rmtree(world.out)
    (world.root / "x.txt").write_text("")
    assert world.call("record", "--commit", world.commit) == 2
    assert not list(world.out.glob("*/record.json"))


# ---- a quiet machine ------------------------------------------------------------------------------------
def test_it_waits_until_the_machine_is_quiet(world):
    world.record()
    world.loads = [9.0, 9.0, 0.1]
    assert world.run() == 0
    assert world.slept == 2 * helper.PAUSE and len(world.started) == 1


@pytest.mark.parametrize("busy", ["load", "freecad"])
def test_it_gives_up_on_a_busy_machine_and_closes_nothing(world, capsys, busy):
    world.record()
    world.loads = [9.0] if busy == "load" else [0.1]
    world.others = ["FreeCAD (process 1)"] if busy == "freecad" else []
    refused(world, capsys, "not quiet")
    assert world.slept >= helper.PATIENCE


# ---- the result --------------------------------------------------------------------------------------------
def test_a_run_without_a_result_is_no_success(world, capsys):
    """A skipped test ends with 0 too."""
    world.record()
    world.writes_result = False
    assert world.run() == 1
    assert "NOT PASSED" in capsys.readouterr().out


def test_a_result_that_is_not_ok_is_no_success(world, capsys):
    """Also when pytest ends with 0."""
    world.record()
    world.ok = False
    assert world.run() == 1
    assert "NOT PASSED" in capsys.readouterr().out


def test_a_second_run_keeps_the_first_result(world):
    world.record()
    world.run()
    world.run()
    assert len(list(world.out.glob("*/spacer/*/result.json"))) == 2


def test_the_label_of_a_vs_code_process_is_recognized():
    assert helper.looks_like_vscode("vscode (unconfined)", {}, ["bash"])
    assert helper.looks_like_vscode("unconfined", {"TERM_PROGRAM": "vscode"}, ["bash"])
    assert helper.looks_like_vscode("unconfined", {}, ["bash", "code"])
    assert not helper.looks_like_vscode("unconfined", {}, ["bash", "gnome-terminal-"])


def test_the_script_has_no_way_to_close_a_program():
    text = (ROOT / "scripts" / "f39_step5a.py").read_text(encoding="utf-8")
    for word in ("kill", "terminate", "SIGTERM", "pkill"):
        assert word not in text
