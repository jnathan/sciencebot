"""Per-origin request pacing and a global concurrency bound."""

from __future__ import annotations

import math
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from .errors import DeadlineExceeded
from .policy import origin_of


@dataclass
class _OriginState:
    # Serializes pacing decisions for one origin.
    lock: threading.Lock = field(default_factory=threading.Lock)
    # Threads that hold or wait for `lock`. Guarded by the registry lock.
    users: int = 0
    # Earliest permitted start of the next request; None before the first.
    next_start: float | None = None


class RateLimiter:
    """Enforce a minimum interval between request starts to the same origin,
    and cap the number of requests in flight across all origins.

    Spacing is measured between actual admissions, not reservations: a
    per-origin lock is held from the pacing check through the wait, and the
    next permitted start is computed from the clock after the wait. A sleep
    that overruns therefore delays later requests instead of letting two
    start together. If the deadline has passed when the wait ends, the
    request is refused and the turn is not consumed.

    A request holds its concurrency slot while it waits for its origin's
    interval or for another request to the same origin. That keeps the
    design simple at the cost of slots idling during long waits, which can
    delay requests to other origins.

    Per-origin state is evicted when no thread holds or waits for it and its
    interval has expired, so long-running workers do not accumulate state for
    every origin they have contacted. Eviction runs when more than
    SWEEP_ABOVE origins are tracked.
    """

    SWEEP_ABOVE = 64

    def __init__(
        self,
        min_interval: float = 1.0,
        per_origin_interval: dict[str, float] | None = None,
        max_concurrency: int = 4,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        intervals = [min_interval, *(per_origin_interval or {}).values()]
        if any(not math.isfinite(v) or v < 0 for v in intervals) or max_concurrency < 1:
            raise ValueError("invalid rate limit settings")
        self._default = min_interval
        self._intervals = {origin_of(k): v for k, v in (per_origin_interval or {}).items()}
        self._clock = clock
        self._sleep = sleep
        self._origins: dict[str, _OriginState] = {}
        # Registry lock: guards _origins and each state's `users`. It is held
        # only for dictionary bookkeeping, never while waiting or sleeping.
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(max_concurrency)

    @property
    def clock(self) -> Callable[[], float]:
        """The clock deadlines passed to slot() are measured on."""
        return self._clock

    def tracked_origins(self) -> int:
        with self._lock:
            return len(self._origins)

    def _join(self, origin: str) -> _OriginState:
        with self._lock:
            state = self._origins.get(origin)
            if state is None:
                if len(self._origins) >= self.SWEEP_ABOVE:
                    self._sweep()
                state = self._origins[origin] = _OriginState()
            state.users += 1
            return state

    def _leave(self, state: _OriginState) -> None:
        with self._lock:
            state.users -= 1

    def _sweep(self) -> None:
        """Drop idle origins whose interval has expired. Registry lock held."""
        now = self._clock()
        for origin, state in list(self._origins.items()):
            if state.users == 0 and (state.next_start is None or state.next_start <= now):
                del self._origins[origin]

    def _acquire(self, lock, deadline: float | None, what: str) -> None:
        if deadline is None:
            acquired = lock.acquire()
        else:
            remaining = deadline - self._clock()
            acquired = remaining > 0 and lock.acquire(timeout=remaining)
        if not acquired:
            raise DeadlineExceeded(f"deadline passed while waiting for {what}")

    def _admit(self, origin: str, state: _OriginState, deadline: float | None) -> None:
        """Wait for the origin's interval, then record the actual start.

        Called with the origin lock held. Records nothing if the request is
        refused, before or after the wait.
        """
        interval = self._intervals.get(origin, self._default)
        now = self._clock()
        start = now if state.next_start is None else max(now, state.next_start)
        if deadline is not None and start >= deadline:
            raise DeadlineExceeded("deadline would pass while waiting for rate limit")
        if start > now:
            self._sleep(start - now)
        admitted = self._clock()
        if deadline is not None and admitted >= deadline:
            raise DeadlineExceeded("deadline passed while waiting for rate limit")
        state.next_start = admitted + interval

    @contextmanager
    def slot(self, url: str, deadline: float | None = None) -> Iterator[None]:
        """Wait for a concurrency slot and the origin's pacing interval.

        `deadline` is an absolute time on this limiter's clock (time.monotonic
        by default). Raises DeadlineExceeded (nothing sent) if it cannot be met.
        """
        origin = origin_of(url)
        self._acquire(self._slots, deadline, "a request slot")
        try:
            state = self._join(origin)
            try:
                self._acquire(state.lock, deadline, "the origin's pacing turn")
                try:
                    self._admit(origin, state, deadline)
                finally:
                    state.lock.release()
            finally:
                self._leave(state)
            yield
        finally:
            self._slots.release()
