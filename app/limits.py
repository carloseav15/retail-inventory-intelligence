"""A simple usage limit, so one visitor cannot spend the whole model quota.

Counts are kept in memory: they reset on restart and are not shared between server instances.
"""

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

HOUR = 60 * 60
DAY = 24 * HOUR


class LimitReached(Exception):
    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class UsageLimiter:
    def __init__(
        self,
        per_visitor_hour: int,
        per_day: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_visitor_hour = per_visitor_hour
        self._per_day = per_day
        self._clock = clock
        self._questions: deque[tuple[float, str]] = (
            deque()
        )  # (time, visitor), oldest first
        self._lock = Lock()

    def count(self, visitor: str) -> None:
        """Record one question, or raise LimitReached without recording it."""
        with self._lock:
            now = self._clock()
            while self._questions and self._questions[0][0] <= now - DAY:
                self._questions.popleft()

            if len(self._questions) >= self._per_day:
                raise LimitReached(
                    "The demo has reached its daily limit. Please try again tomorrow.",
                    retry_after=int(self._questions[0][0] + DAY - now) + 1,
                )
            recent = [
                t for t, who in self._questions if who == visitor and t > now - HOUR
            ]
            if len(recent) >= self._per_visitor_hour:
                raise LimitReached(
                    "You have reached the hourly limit for this demo. Please try again later.",
                    retry_after=int(recent[0] + HOUR - now) + 1,
                )
            self._questions.append((now, visitor))
