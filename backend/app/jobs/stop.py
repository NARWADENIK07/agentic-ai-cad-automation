"""The exception that unwinds a job segment when it is cancelled or times out (F13, shared with F27 batches)."""

from __future__ import annotations

from common.cancellation import StopReason


class Stopped(Exception):
    def __init__(self, reason: StopReason) -> None:
        super().__init__(reason)
        self.reason = reason
