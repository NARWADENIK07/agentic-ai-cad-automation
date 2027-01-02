"""F39 step 5a: start one reference part on real FreeCAD. Linux, from a normal terminal, one part at a time.

    .venv/bin/python scripts/f39_step5a.py record --commit <full hash>      # once, before the first run
    .venv/bin/python scripts/f39_step5a.py run spacer --commit <full hash>  # then part by part

The drafts of the five parts were hand-written, not made by a model. ``record`` writes the commit and the SHA-256 of the
parts and of the files of the run. ``run`` compares them first and refuses when anything differs. Results go to
``~/cadstudio_evals/F39-step5a``, outside the project. No program is ever closed by this script.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = (
    Path.home() / "cadstudio_evals" / "F39-step5a"
)  # the Snap of FreeCAD cannot read /tmp
NAMES = ("flange", "enclosure", "shaft", "bracket", "spacer")
PARTS_FILE = "tests/fixtures/reference_parts/parts.json"
FILES = (
    PARTS_FILE,
    "tests/fixtures/reference_parts/checksums.json",
    "tests/agent/step5a_support.py",
    "tests/agent/test_step5a_freecad.py",
    "tests/e2e/measure_revision.py",
    "scripts/f39_step5a.py",
)
DATABASE = "output/cadstudio.sqlite3"
FOLDER = "F39_STEP5A_FOLDER"
TEST = "tests/agent/test_step5a_freecad.py::test_a_reference_part_in_freecad"
DRAFTS = "hand-written, not made by a model"
PAUSE, PATIENCE = 10.0, 900.0  # seconds
QUIET = 0.15  # load of the last minute per processor


class Refused(Exception):
    """A reason not to start."""


@dataclass(frozen=True)
class Machine:
    """What the script needs of the computer, replaced in the tests."""

    in_vscode: Callable[[], bool]
    load: Callable[[], float]  # of the last minute, per processor
    freecad_running: Callable[[], list[str]]
    sleep: Callable[[float], None]
    start: Callable[[list[str], dict[str, str], Path], int]


# ---- the computer -----------------------------------------------------------------------------------------
def looks_like_vscode(label: str, env: Mapping[str, str], parents: list[str]) -> bool:
    return (
        "vscode" in label.lower()
        or env.get("TERM_PROGRAM", "").lower() == "vscode"
        or any(p == "code" or p.startswith("code-") for p in parents)
    )


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip("\0\n ")
    except OSError:
        return ""


def _parents() -> list[str]:
    names, pid = [], os.getpid()
    while pid > 1:
        names.append(_read(Path(f"/proc/{pid}/comm")))
        stat = _read(Path(f"/proc/{pid}/stat"))
        if not stat:
            break
        pid = int(stat.rpartition(")")[2].split()[1])
    return names


def _freecad_running() -> list[str]:
    found = []
    for folder in Path("/proc").iterdir():
        if folder.name.isdigit() and "freecad" in _read(folder / "comm").lower():
            found.append(f"{_read(folder / 'comm')} (process {folder.name})")
    return found


def _start(command: list[str], env: dict[str, str], log: Path) -> int:
    with log.open("w", encoding="utf-8") as file:
        return subprocess.run(command, cwd=ROOT, env=env, stdout=file, stderr=subprocess.STDOUT, check=False).returncode  # fmt: skip


THIS = Machine(
    in_vscode=lambda: looks_like_vscode(_read(Path("/proc/self/attr/current")), os.environ, _parents()),
    load=lambda: os.getloadavg()[0] / (os.cpu_count() or 1),
    freecad_running=_freecad_running,
    sleep=time.sleep,
    start=_start,
)  # fmt: skip


# ---- the record --------------------------------------------------------------------------------------------
def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _part_sums(root: Path) -> dict[str, str]:
    parts = json.loads((root / PARTS_FILE).read_text(encoding="utf-8"))["parts"]
    return {
        name: hashlib.sha256(
            json.dumps(part, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        ).hexdigest()
        for name, part in parts.items()
    }  # fmt: skip


def _state(root: Path) -> dict[str, object]:
    return {
        "commit": _git(root, "rev-parse", "HEAD"),
        "files": {name: _sha(root / name) for name in FILES},
        "parts": _part_sums(root),
        "database": _sha(root / DATABASE),
    }


def _clean_at(root: Path, commit: str) -> None:
    if len(commit) != 40:
        raise Refused("Give the full commit hash, 40 characters.")
    head = _git(root, "rev-parse", "HEAD")
    if head != commit:
        raise Refused(f"The project is on another commit: {head}.")
    if changed := _git(root, "status", "--porcelain"):
        raise Refused(f"The project has changed files:\n{changed}")


def _home(out: Path, commit: str) -> Path:
    return out / commit[:12]


def not_as_recorded(root: Path, home: Path) -> list[str]:
    """What differs from the record: the commit, a file, a part, the database. Empty: nothing."""
    file = home / "record.json"
    if not file.is_file():
        return ["there is no record for this commit"]
    record, now = json.loads(file.read_text(encoding="utf-8")), _state(root)
    out = [f"{key} is not the recorded one" for key in ("commit", "database") if record[key] != now[key]]  # fmt: skip
    for key in ("files", "parts"):
        names = {*record[key], *now[key]}
        out += [f"{n} is not the recorded one" for n in sorted(names) if record[key].get(n) != now[key].get(n)]  # fmt: skip
    return out


def _write(path: Path, data: object) -> None:
    """On the disk before the next step: the power can fail here."""
    with path.open("x", encoding="utf-8") as file:
        file.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def record(root: Path, out: Path, commit: str) -> None:
    _clean_at(root, commit)
    home = _home(out, commit)
    if (home / "record.json").exists():
        raise Refused(f"There is a record already: {home / 'record.json'}")
    home.mkdir(parents=True, exist_ok=True)
    _write(home / "record.json", {"recorded": _now(), "drafts": DRAFTS, **_state(root)})
    print(f"Recorded for commit {commit}: {home / 'record.json'}\nNo FreeCAD was started.")  # fmt: skip


# ---- a run ------------------------------------------------------------------------------------------------------
@contextmanager
def one_at_a_time(out: Path) -> Iterator[None]:
    out.mkdir(parents=True, exist_ok=True)
    with (out / "run.lock").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("Another run is on. Wait until it has ended.") from None
        yield


def _wait_for_quiet(machine: Machine) -> None:
    waited = 0.0
    while True:
        load, others = machine.load(), machine.freecad_running()
        if load <= QUIET and not others:
            return
        why = f"running: {', '.join(others)}" if others else f"load {load:.0%} per processor, at most {QUIET:.0%}"  # fmt: skip
        if waited >= PATIENCE:
            raise Refused(f"The machine is not quiet after {PATIENCE / 60:.0f} minutes ({why}). Nothing was closed.")  # fmt: skip
        print(f"Waiting for a quiet machine ({why})", flush=True)
        machine.sleep(PAUSE)
        waited += PAUSE


def _check(root: Path, out: Path, commit: str) -> None:
    _clean_at(root, commit)
    if problems := not_as_recorded(root, _home(out, commit)):
        raise Refused("; ".join(problems))


def run(root: Path, out: Path, part: str, commit: str, machine: Machine) -> int:
    if machine.in_vscode():
        raise Refused("This is a VS Code terminal. Use a normal terminal: FreeCAD cannot be stopped from here.")  # fmt: skip
    with one_at_a_time(out):
        _check(root, out, commit)
        _wait_for_quiet(machine)
        _check(root, out, commit)  # again: waiting can take minutes
        base = _home(out, commit) / part
        number = len(list(base.glob("run_*"))) + 1
        folder = base / f"run_{number:02d}"
        folder.mkdir(parents=True)
        _write(folder / "started.json", {"part": part, "commit": commit, "started": _now(), "drafts": DRAFTS})  # fmt: skip
        env = {
            **os.environ,
            "CADSTUDIO_DATABASE_URL": f"sqlite:///{folder / 'scratch.sqlite3'}",
            "PYTHONDONTWRITEBYTECODE": "1",
            FOLDER: str(folder),
        }
        command = [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-m", "freecad", f"{TEST}[{part}]"]  # fmt: skip
        print(f"Running {part}. The draft is {DRAFTS}. Log: {folder / 'log.txt'}", flush=True)  # fmt: skip
        code = machine.start(command, env, folder / "log.txt")
        after = not_as_recorded(root, _home(out, commit))
    result = folder / "result.json"
    found = json.loads(result.read_text(encoding="utf-8")) if result.is_file() else {}
    passed = code == 0 and found.get("ok") is True and found.get("part") == part and not after  # fmt: skip
    _write(folder / "finished.json", {"passed": passed, "pytest": code, "finished": _now(), "changed_during_the_run": after})  # fmt: skip
    for line in [*found.get("problems", []), *after]:
        print(f"- {line}")
    print(f"{part}: {'PASSED' if passed else 'NOT PASSED'} (the draft was {DRAFTS}). Results: {folder}")  # fmt: skip
    return 0 if passed else 1


def main(argv: list[str] | None = None, *, root: Path = ROOT, out: Path = OUT, machine: Machine = THIS) -> int:  # fmt: skip
    parser = argparse.ArgumentParser(prog="scripts/f39_step5a.py")
    todo = parser.add_subparsers(dest="todo", required=True)
    for name in ("record", "run"):
        sub = todo.add_parser(name)
        if name == "run":
            sub.add_argument("part", choices=NAMES)
        sub.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        if args.todo == "record":
            record(root, out, args.commit)
            return 0
        return run(root, out, args.part, args.commit, machine)
    except Refused as why:
        print(f"{why}\nNothing was started.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
