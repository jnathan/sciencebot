"""Per-origin request pacing and a global concurrency bound."""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator

from .policy import origin_of


class RateLimiter:
    """Enforce a minimum interval between request starts to the same origin,
    and cap the number of requests in flight across all origins."""

    def __init__(
        self,
        min_interval: float = 1.0,
        per_origin_interval: dict[str, float] | None = None,
        max_concurrency: int = 4,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval < 0 or max_concurrency < 1:
            raise ValueError("invalid rate limit settings")
        self._default = min_interval
        self._intervals = {origin_of(k): v for k, v in (per_origin_interval or {}).items()}
        self._clock = clock
        self._sleep = sleep
        self._next_start: dict[str, float] = {}
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(max_concurrency)

    def _reserve(self, origin: str) -> float:
        """Reserve the next start time for an origin; return the wait needed."""
        interval = self._intervals.get(origin, self._default)
        with self._lock:
            now = self._clock()
            start = max(now, self._next_start.get(origin, now))
            self._next_start[origin] = start + interval
            return start - now

    @contextmanager
    def slot(self, url: str) -> Iterator[None]:
        with self._slots:
            wait = self._reserve(origin_of(url))
            if wait > 0:
                self._sleep(wait)
            yield
