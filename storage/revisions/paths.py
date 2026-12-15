"""Safe workspace paths. Names are validated, never sanitised silently."""

from __future__ import annotations

import re
from pathlib import Path

from common.errors import CADError, ErrorCode
from common.names import RESERVED_NAMES

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")


def check_name(value: str, what: str) -> str:
    """Return ``value`` if it is a plain folder-safe name, else ``INVALID_PARAMETERS``."""
    if (
        not isinstance(value, str)
        or not NAME_RE.fullmatch(value)
        or value.lower() in RESERVED_NAMES
    ):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"Invalid {what}: use letters, digits, '_' or '-' (max 80 characters, not a reserved device name).",
            details={"field": what},
        )
    return value


def ensure_inside(root: Path, candidate: Path, what: str = "path") -> Path:
    """Resolve ``candidate`` (following links) and require it to be inside ``root``."""
    resolved = candidate.resolve()
    root = root.resolve()
    if resolved != root and root not in resolved.parents:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"The {what} is outside the workspace.",
            details={"field": what},
        )
    return resolved
