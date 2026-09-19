"""A small, single-process circuit breaker for the MIA selector call.

`GUVENLIK_GUARDRAIL_PLANI.md` section 8, point 7: "Provider hata eşiğinde
circuit breaker açılır. İlk öneri 60 sn içinde 5 transient başarısızlık,
30 sn bekleme ve tek half-open deneme." This is a single Streamlit process
talking to one provider, so a process-local sliding window is the whole
requirement -- no shared store, no multi-host coordination.

Only genuine provider/network failures trip it. A deterministic content
rejection (bad JSON, wrong schema, more than one tool call) means the
provider *did* respond -- that is reachability, not an outage -- so it
resets the breaker rather than counting toward it, matching the plan's
"4xx, validasyon ve güvenlik reddi retry edilmez" principle applied to
breaker accounting instead of retries.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable


class CircuitOpenError(RuntimeError):
    """The breaker is open; the caller must not attempt the call."""


@dataclass
class CircuitBreaker:
    failure_threshold: int = 5
    window_seconds: float = 60.0
    cooldown_seconds: float = 30.0
    clock: Callable[[], float] = time.monotonic

    _failures: deque[float] = field(default_factory=deque, init=False, repr=False)
    _open_until: float | None = field(default=None, init=False, repr=False)
    _half_open_in_flight: bool = field(default=False, init=False, repr=False)

    def before_call(self) -> None:
        """Raise `CircuitOpenError` if this call must not be attempted."""

        now = self.clock()
        if self._open_until is None:
            return
        if now < self._open_until:
            raise CircuitOpenError(
                "MIA circuit breaker is open; the provider looked down recently"
            )
        if self._half_open_in_flight:
            raise CircuitOpenError(
                "MIA circuit breaker is half-open; a trial call is already in flight"
            )
        self._half_open_in_flight = True

    def record_success(self) -> None:
        """The provider was reachable -- close the breaker and clear history."""

        self._failures.clear()
        self._open_until = None
        self._half_open_in_flight = False

    def record_failure(self) -> None:
        """A genuine provider/network failure -- may open or reopen the breaker."""

        now = self.clock()
        if self._half_open_in_flight:
            # The single half-open trial failed: reopen immediately for
            # another full cooldown rather than waiting to reaccumulate
            # `failure_threshold` failures from zero.
            self._half_open_in_flight = False
            self._failures.clear()
            self._open_until = now + self.cooldown_seconds
            return
        self._failures.append(now)
        while self._failures and now - self._failures[0] > self.window_seconds:
            self._failures.popleft()
        if len(self._failures) >= self.failure_threshold:
            self._open_until = now + self.cooldown_seconds
            self._failures.clear()
