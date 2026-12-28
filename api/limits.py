"""Limits for the public website, so that nobody can use up the model quota for everyone else.

The counts live in memory. That is enough for one small instance (see --max-instances in scripts/deploy.sh);
with several instances they would have to move to a shared store such as Redis.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict, defaultdict, deque

HOUR, DAY = 3600, 24 * 3600


class Limiter:
    """At most per_hour questions per visitor and per_day questions in total. 0 means no limit."""

    def __init__(self, per_hour: int = 0, per_day: int = 0, clock=time.monotonic):
        self.per_hour, self.per_day, self.clock = per_hour, per_day, clock
        self.visitors: dict[str, deque] = defaultdict(deque)
        self.total: deque = deque()
        self.lock = threading.Lock()  # FastAPI runs requests in several threads

    def refuse(self, visitor: str) -> str | None:
        """The reason to refuse this question, or None after counting it."""
        now = self.clock()
        with self.lock:
            self._forget(self.total, now - DAY)
            for name in [v for v, times in self.visitors.items() if times[-1] <= now - HOUR]:
                del self.visitors[name]
            recent = self.visitors.get(visitor, deque())
            self._forget(recent, now - HOUR)
            if self.per_hour and len(recent) >= self.per_hour:
                return f"This free demo answers {self.per_hour} questions per hour for each visitor. Try again later."
            if self.per_day and len(self.total) >= self.per_day:
                return "This free demo has answered all its questions for today. Try again tomorrow."
            self.visitors[visitor].append(now)
            self.total.append(now)
            return None

    @staticmethod
    def _forget(times: deque, before: float) -> None:
        while times and times[0] <= before:
            times.popleft()


class Cache:
    """Remembers answers. The data only changes with a new deployment, so an answer never goes stale."""

    def __init__(self, size: int = 500):
        self.size, self.items, self.lock = size, OrderedDict(), threading.Lock()

    @staticmethod
    def key(question: str) -> str:
        return " ".join(question.lower().split()).rstrip("?.! ")

    def get(self, question: str):
        with self.lock:
            return self.items.get(self.key(question))

    def put(self, question: str, answer) -> None:
        with self.lock:
            self.items[self.key(question)] = answer
            if len(self.items) > self.size:
                self.items.popitem(last=False)
