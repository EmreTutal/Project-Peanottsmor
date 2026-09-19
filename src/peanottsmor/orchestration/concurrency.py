"""Per-identity rate limiting and a global concurrency cap for new runs.

`GUVENLIK_GUARDRAIL_PLANI.md` section 8: "Kimlik başına yeni çalışma:
10/dakika, burst 3... Eşzamanlı çalışma: Principal başına 1, global 4."

Both are P0 in the plan's own tiering, but its stated rationale is a
multi-user or internet-facing deployment -- something a specific identity
or a flood of concurrent requests could actually abuse. This product runs
as one local Streamlit process for one operator (T13-D005), so neither
condition exists today; these are built anyway as defense in depth and to
close the plan's own gate, not because a live exploit path was found.

Single process, in-memory, thread-safe with a plain lock -- the plan's own
"İlk seçenek" for one process is exactly this; a shared store (SQLite,
Redis) is only needed for a restart-persistent quota or multiple worker
processes, neither of which apply here.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Callable


class RateLimitExceeded(RuntimeError):
    """This identity has started too many runs in the current window."""


class ConcurrencyLimitExceeded(RuntimeError):
    """Too many runs are already executing at once, process-wide."""


@dataclass
class IdentityRateLimiter:
    """Sliding-window cap on new runs started by one identity (session)."""

    max_per_window: int = 10
    window_seconds: float = 60.0
    clock: Callable[[], float] = time.monotonic

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _history: dict[str, deque[float]] = field(
        default_factory=lambda: defaultdict(deque), init=False, repr=False
    )

    def check_and_record(self, identity: str) -> None:
        """Raise if `identity` is over budget; otherwise record this attempt.

        Recording happens even for a call that will go on to fail for other
        reasons -- the budget is about how often an identity *tries*, not
        how often it succeeds.
        """

        now = self.clock()
        with self._lock:
            history = self._history[identity]
            while history and now - history[0] > self.window_seconds:
                history.popleft()
            if len(history) >= self.max_per_window:
                raise RateLimitExceeded(
                    f"{identity!r} kimliği dakikada izin verilen yeni çalışma sayısını aştı"
                )
            history.append(now)


@dataclass
class GlobalConcurrencyGuard:
    """Caps how many runs may be executing at the same time, process-wide."""

    max_concurrent: int = 4

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _in_flight: int = field(default=0, init=False, repr=False)

    def acquire(self) -> None:
        with self._lock:
            if self._in_flight >= self.max_concurrent:
                raise ConcurrencyLimitExceeded(
                    "Eşzamanlı çalışan analiz sayısı sınırına ulaşıldı"
                )
            self._in_flight += 1

    def release(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
