"""The freeze before the held-out requests are run (F39 step 2, section C7 of ``F39_text-to-cad-v2.md``).

One file outside the project records what the measurement depends on. The runner compares all of it before each run of
the held-out set and refuses when one thing differs. Each model gets one sitting.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from agent_core import prompts
from agent_core.drafting.ask_model import PROMPT, instructions
from agent_core.eval.part_runner import Refused, Settings, write_whole
from agent_core.eval.suites import SUITE_DIR
from common.config import PROJECT_ROOT

PRACTICE = SUITE_DIR / "parts_practice.yaml"
HELD_OUT = SUITE_DIR / "parts_held_out.yaml"
HELD_OUT_ITEM = f"git blob: {HELD_OUT.relative_to(PROJECT_ROOT).as_posix()}"
FREEZE_FILE = "freeze.json"
SITTINGS_FILE = "sittings.json"
SCORING = ("part_cases.py", "part_scores.py", "part_runner.py", "part_freeze.py")


class Freeze(BaseModel):
    """``items``: name of a thing and its SHA-256 or value. The commit and the server version are for information."""

    model_config = ConfigDict(extra="forbid")

    created: str
    commit: str
    server_version: str
    items: dict[str, str]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob(data: bytes) -> str:
    """The checksum under which git keeps a file with this content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()  # fmt: skip


def committed_blob(path: Path) -> str:
    """The same checksum from git, without opening the file. Refused when the file differs from the commit."""
    name = path.relative_to(PROJECT_ROOT).as_posix()

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)  # fmt: skip

    found = git("rev-parse", f"HEAD:{name}")
    if found.returncode or git("diff", "--quiet", "HEAD", "--", name).returncode:
        raise Refused("The held-out requests are not the committed ones.")
    return found.stdout.strip()


def frozen_files() -> list[Path]:
    """Points 2 to 5 of C7, without the held-out requests."""
    return [
        *sorted((PROJECT_ROOT / "agent_core" / "drafting").glob("*.py")),
        PROJECT_ROOT / "agent_core" / "requirements" / "numbers.py",
        *(PROJECT_ROOT / "agent_core" / "eval" / name for name in SCORING),
        PRACTICE,
    ]


def current_items(
    version: int, models: dict[str, tuple[str, Settings]], *, files: list[Path] | None = None
) -> dict[str, str]:  # fmt: skip
    """Everything of C7 as it is now, without the held-out requests. ``models``: name: (digest, settings)."""
    prompt, text = instructions(version)
    path = prompts.PROMPT_DIR / f"{PROMPT}.v{version}.md"
    out = {
        f"prompt file {prompt.ref}": sha256(path.read_bytes()),
        "finished prompt text": sha256(text.encode("utf-8")),
    }
    for file in files if files is not None else frozen_files():
        name = file.relative_to(PROJECT_ROOT) if file.is_relative_to(PROJECT_ROOT) else Path(file.name)  # fmt: skip
        out[name.as_posix()] = sha256(file.read_bytes())
    for model, (digest, settings) in models.items():
        out[f"digest of {model}"] = digest
        for key, value in settings.model_dump().items():
            out[f"{key} of {model}"] = json.dumps(value)
    return out


def write_freeze(root: Path, freeze: Freeze) -> Path:
    path = root / FREEZE_FILE
    if (root / SITTINGS_FILE).exists():
        raise Refused("The held-out requests have been run. This freeze stays as it is.")  # fmt: skip
    write_whole(path, freeze.model_dump_json(indent=1))
    return path


def differences(freeze: Freeze, now: dict[str, str], model: str) -> list[str]:
    """The names of the things that differ, are new or are gone. Things of other models do not count."""
    named = {k for k in freeze.items if k.startswith("digest of ")}
    others = {f" of {k.removeprefix('digest of ')}" for k in named} - {f" of {model}"}
    old = {k: v for k, v in freeze.items.items() if not k.endswith(tuple(others) or "\0")}  # fmt: skip
    return sorted(k for k in old.keys() | now.keys() if old.get(k) != now.get(k))


def check_freeze(root: Path, now: dict[str, str], model: str) -> Freeze:
    path = root / FREEZE_FILE
    if not path.exists():
        raise Refused("The held-out requests are run only after the freeze.")
    freeze = Freeze.model_validate_json(path.read_text(encoding="utf-8"))
    if f"digest of {model}" not in freeze.items:
        raise Refused(f"The freeze does not hold the model {model}.")
    if other := differences(freeze, now, model):
        raise Refused(f"This differs from the freeze: {', '.join(other)}.")
    return freeze


def open_sitting(root: Path, model: str, folder: Path) -> None:
    """One sitting for each model. Going on with the same folder after a power cut is not a second one."""
    path = root / SITTINGS_FILE
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if model in known:
        if known[model] != folder.name or not folder.exists():
            raise Refused(f"{model} has had its sitting with the held-out requests.")
        return
    write_whole(path, json.dumps({**known, model: folder.name}, indent=1))


def held_out_gate(
    root: Path, model: str, folder: Path, now: Callable[[], dict[str, str]], held_out: Path = HELD_OUT
) -> Callable[[int], None]:  # fmt: skip
    """The check before each run of the held-out set. Run 0: before the model is loaded, it opens no sitting."""

    def check(run: int) -> None:
        if not (root / FREEZE_FILE).exists():  # then the requests are not even opened
            raise Refused("The held-out requests are run only after the freeze.")
        data = held_out.read_bytes()
        check_freeze(root, {**now(), HELD_OUT_ITEM: git_blob(data)}, model)
        if run:
            open_sitting(root, model, folder)

    return check


def owner_file(path: Path, checksum: str) -> bytes:
    """The bytes of the owner's file, only when it is the recorded one (step 5). The message tells nothing of it."""
    data = path.read_bytes()
    if sha256(data) != checksum.strip().lower():
        raise Refused("The file of the owner is not the recorded one. Nothing was run.")
    return data
