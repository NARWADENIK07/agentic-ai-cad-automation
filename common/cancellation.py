"""Cooperative cancellation and deadlines for one unit of background work (F13).

A ``CancelToken`` is installed for the current thread with ``use_token``. Long waits (the CAD
process launcher) poll ``current_token()`` and stop early; the agent graph checks it between
nodes. Pure Python: no CAD, web or database imports.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

StopReason = Literal["cancelled", "timeout"]

# D-088, point 9a: what a person reads when the CAD process could not be ended. The texts are the owner's.
PROCESS_LEFT_AFTER_CANCEL = (
    "Stopped, but FreeCAD could not be closed and may still be running in the background. "
    "Nothing it still does will be used."
)
PROCESS_LEFT_AFTER_TIMEOUT = (
    "FreeCAD did not finish in time and could not be closed. It may still be running in the background. "
    "Nothing it still does will be used."
)


class CancelToken:
    """Set by ``cancel()`` or by passing its deadline (monotonic clock, seconds)."""

    def __init__(self, timeout_seconds: float | None = None) -> None:
        self._deadline = (
            None if timeout_seconds is None else time.monotonic() + timeout_seconds
        )
        self._cancelled = False
        # The CAD process that was stopped but is still alive (D-088, 9a). Here, because a job drops the result of a
        # step that was cancelled.
        self.process_left: int | None = None

    def cancel(self) -> None:
        self._cancelled = True

    def stop_reason(self) -> StopReason | None:
        """``cancelled`` wins over ``timeout``; ``None`` while the work may continue."""
        if self._cancelled:
            return "cancelled"
        if self._deadline is not None and time.monotonic() >= self._deadline:
            return "timeout"
        return None


_call_cap: ContextVar[float | None] = ContextVar(
    "cadstudio_call_timeout_cap", default=None
)


def call_timeout_cap() -> float | None:
    """Upper limit (seconds) for each single CAD process started in this context, or ``None``."""
    return _call_cap.get()


@contextmanager
def use_call_timeout(seconds: float) -> Iterator[float]:
    """Cap every CAD process started inside the block at ``seconds`` (never raises a longer limit).

    Unlike ``CancelToken`` this limits one call, not the whole block, and an expired call is reported
    as ``EXECUTION_TIMEOUT`` (retryable), not as a cancellation.
    """
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    outer = _call_cap.get()
    marker = _call_cap.set(seconds if outer is None else min(seconds, outer))
    try:
        yield seconds
    finally:
        _call_cap.reset(marker)


_current: ContextVar[CancelToken | None] = ContextVar(
    "cadstudio_cancel_token", default=None
)


def current_token() -> CancelToken | None:
    return _current.get()


@contextmanager
def use_token(token: CancelToken) -> Iterator[CancelToken]:
    marker = _current.set(token)
    try:
        yield token
    finally:
        _current.reset(marker)
