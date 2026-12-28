"""Every kill is refused, as AppArmor refuses it for the Snap FreeCAD, and the process outlives the last wait (D-088, 9a)."""

from __future__ import annotations

import os
import signal
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from cad_engine.executor import process


@contextmanager
def refused_kills() -> Iterator[set[int]]:
    """The process groups whose kill was refused. The waits are shorter; the processes are ended at the end."""
    refused: set[int] = set()
    killpg, kill = os.killpg, process.kill_process_tree

    def refuse(group: int, _signal: int) -> None:
        refused.add(group)
        raise PermissionError("refused")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(process.os, "killpg", refuse)
        patch.setattr(process, "kill_process_tree", lambda p: kill(p, attempts=2))
        patch.setattr(process, "_WAIT_SECONDS", 0.2)
        patch.setattr(process, "_READER_SECONDS", 0.1)
        try:
            yield refused
        finally:
            for group in refused:  # started by the test itself
                try:
                    killpg(group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
