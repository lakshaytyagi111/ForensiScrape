import threading
import time
from collections import deque


class FailureLimiter:
    """
    Blocks a key after too many failures within a time window.

    Kept in memory, which is right for the single web process we run. With several
    processes each would count separately; move this to MySQL or Redis then.
    """

    def __init__(self, max_failures, window_seconds, max_keys=10000):
        self._max_failures = max_failures
        self._window = window_seconds
        self._max_keys = max_keys
        self._failures = {}
        self._lock = threading.Lock()

    def _recent(self, key):
        failures = self._failures.get(key)
        while failures and failures[0] <= time.monotonic() - self._window:
            failures.popleft()
        if failures is not None and not failures:
            del self._failures[key]
        return failures or ()

    def is_blocked(self, key):
        with self._lock:
            return len(self._recent(key)) >= self._max_failures

    def add_failure(self, key):
        with self._lock:
            self._add(key)

    def _add(self, key):
        self._recent(key)
        if key not in self._failures and len(self._failures) >= self._max_keys:
            self._failures.pop(next(iter(self._failures)))  # oldest key, so memory stays bounded
        self._failures.setdefault(key, deque(maxlen=self._max_failures)).append(time.monotonic())

    def take(self, key):
        """Count one if the key is not blocked, in one step. For limits on something that is not a failure"""
        with self._lock:
            if len(self._recent(key)) >= self._max_failures:
                return False
            self._add(key)
            return True

    def give_back(self, key):
        """What take() counted did not happen"""
        with self._lock:
            if self._recent(key):
                self._failures[key].pop()

    def reset(self, key):
        with self._lock:
            self._failures.pop(key, None)
