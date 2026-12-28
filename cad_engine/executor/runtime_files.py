"""Where the files of the FreeCAD runtime are, and one digest over all of them (F37). Reads files only."""

from __future__ import annotations

import hashlib
from pathlib import Path

RUNTIME_SCRIPT = Path(__file__).resolve().parents[1] / "runtime" / "freecad_runtime.py"
PACKAGE_NAME = "cad_runtime"


def runtime_files(script: Path = RUNTIME_SCRIPT) -> list[Path]:
    """The entry script and every module of the package beside it, in a fixed order."""
    return [script, *sorted((script.parent / PACKAGE_NAME).glob("*.py"))]


def runtime_digest(script: Path = RUNTIME_SCRIPT) -> str:
    """SHA-256 over the names and the bytes of ``runtime_files``.

    The live add-on computes the same value over its own copy (``cadstudio_live/start.py``, C23).
    """
    digest = hashlib.sha256()
    for path in runtime_files(script):
        digest.update(path.name.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()
