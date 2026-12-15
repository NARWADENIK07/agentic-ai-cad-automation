"""Sliding-window rate limiter for the auth routes (in-process; one server process, see ADR D-025)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic) -> None:  # noqa: ANN001
        self.limit, self.window, self._clock = limit, window_seconds, clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> float | None:
        """Record one attempt. ``None`` = allowed; else seconds until the next attempt would be allowed."""
        now = self._clock()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(self.window - (now - hits[0]), 0.0)
            hits.append(now)
            if len(self._hits) > 10_000:  # bound memory: drop idle keys
                for k in [
                    k
                    for k, v in self._hits.items()
                    if not v or now - v[-1] >= self.window
                ]:
                    del self._hits[k]
            return None
