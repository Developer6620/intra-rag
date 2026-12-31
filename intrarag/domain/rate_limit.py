import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowLimit:
    """Allows `limit` events per key within the last `seconds`."""

    def __init__(self, limit: int, seconds: float, clock: Callable[[], float] = time.monotonic):
        self._limit = limit
        self._seconds = seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def is_reached(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self._limit

    def record(self, key: str) -> None:
        with self._lock:
            self._recent(key)
            self._events.setdefault(key, deque()).append(self._clock())

    def try_acquire(self, key: str) -> bool:
        """Record an event if there is room for it."""
        with self._lock:
            if len(self._recent(key)) >= self._limit:
                return False
            self._events.setdefault(key, deque()).append(self._clock())
            return True

    def _recent(self, key: str) -> deque[float]:
        # Every key is trimmed, so keys that stop calling do not pile up. There
        # is one key per client or per address, which keeps this short.
        oldest = self._clock() - self._seconds
        for known in list(self._events):
            events = self._events[known]
            while events and events[0] < oldest:
                events.popleft()
            if not events:
                del self._events[known]
        return self._events.get(key, deque())
