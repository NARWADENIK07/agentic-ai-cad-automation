"""Per-document lock file with stale-lock recovery.

The lock is a file created with ``O_CREAT | O_EXCL`` holding the owner's pid,
host, token and creation time. A lock is stale when its owner pid is gone (same
host, POSIX) or it is older than ``stale_after_seconds``. Contention raises
``DOCUMENT_LOCKED``.
"""

from __future__ import annotations

import json
import os
import socket
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from common.errors import CADError, ErrorCode

DEFAULT_STALE_SECONDS = 600.0


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":  # no cheap, safe probe; rely on age instead
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read(lock_path: Path) -> dict | None:
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _is_stale(info: dict | None, lock_path: Path, stale_after: float) -> bool:
    if info is None:  # unreadable or half-written: judge by age only
        try:
            return time.time() - lock_path.stat().st_mtime > min(stale_after, 5.0)
        except OSError:
            return True
    if time.time() - float(info.get("created", 0)) > stale_after:
        return True
    if info.get("host") == socket.gethostname() and not _pid_alive(
        int(info.get("pid", -1))
    ):
        return True
    return False


@contextmanager
def document_lock(
    lock_path: Path, stale_after_seconds: float = DEFAULT_STALE_SECONDS
) -> Iterator[None]:
    """Hold the document lock for the ``with`` body or raise ``DOCUMENT_LOCKED``."""
    token = uuid.uuid4().hex
    payload = json.dumps(
        {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "token": token,
            "created": time.time(),
        }
    )
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    for _attempt in range(2):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            info = _read(lock_path)
            if _is_stale(info, lock_path, stale_after_seconds):
                try:  # recover: remove the stale lock and retry once
                    lock_path.unlink()
                except FileNotFoundError:
                    pass
                continue
            raise CADError(
                ErrorCode.DOCUMENT_LOCKED,
                "The document is locked by another operation.",
                details={"owner_pid": (info or {}).get("pid")},
            ) from None
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        break
    else:
        raise CADError(
            ErrorCode.DOCUMENT_LOCKED, "The document is locked by another operation."
        )
    try:
        yield
    finally:
        info = _read(lock_path)
        if info is not None and info.get("token") == token:
            try:
                lock_path.unlink()
            except FileNotFoundError:
                pass
