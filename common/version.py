"""Release version (F31). Single source: the ``VERSION`` file at the repository root.

The value is a SemVer string such as ``0.1.0-beta.1``. A packaged build carries ``VERSION`` next to the code
(``CADSTUDIO_VERSION_FILE`` overrides the location). When no file can be read the answer is ``"unknown"``,
never an invented number.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")
UNKNOWN = "unknown"


def version_file() -> Path:
    """Path of the ``VERSION`` file: the environment override, else the repository (or bundle) root."""
    override = os.environ.get("CADSTUDIO_VERSION_FILE")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / "VERSION"


@lru_cache(maxsize=1)
def app_version() -> str:
    """The release version, or ``"unknown"`` if the file is missing or not valid SemVer."""
    try:
        text = version_file().read_text(encoding="utf-8").strip()
    except OSError:
        return UNKNOWN
    return text if SEMVER_RE.match(text) else UNKNOWN
