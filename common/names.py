"""Names every platform can use for a folder or file (F30-07).

Windows reserves these device names in any case, with or without an extension: they cannot be files or folders there.
"""

from __future__ import annotations

from typing import Final

RESERVED_NAMES: Final[frozenset[str]] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)
