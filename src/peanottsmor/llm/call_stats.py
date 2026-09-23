"""What one model call cost: tokens, wall clock, how it ended.

Recorded by `agent/planner.py` and `agent/narration.py` on every call they
make and read back by `scripts/evaluate_agent_live.py`, so a live run's
records say where its seconds went (TICKET-PERF-002). Nothing here changes
what is sent or returned; a response without `usage` simply records `None`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class LlmCallStats:
    #: "planner", "planner_repair" or "narrator".
    kind: str
    duration_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None
    #: `usage.prompt_tokens_details.cached_tokens` when the endpoint reports
    #: it (vLLM with prefix caching does); `None` when it does not, which is
    #: what MIA returned on 2026-09-23.
    cached_tokens: int | None
    #: "stop" for a clean end, "length" for a reply cut at `max_tokens`.
    finish_reason: str | None
    response_chars: int
    max_tokens: int | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def stats_from_response(
    response: object,
    *,
    kind: str,
    duration_ms: float,
    max_tokens: int | None,
    content: str,
) -> LlmCallStats:
    """Read the numbers off an OpenAI-style response, tolerating their absence."""

    usage = getattr(response, "usage", None)
    details = getattr(usage, "prompt_tokens_details", None) if usage is not None else None
    choices = getattr(response, "choices", None) or []
    finish_reason = getattr(choices[0], "finish_reason", None) if choices else None
    return LlmCallStats(
        kind=kind,
        duration_ms=round(float(duration_ms), 3),
        prompt_tokens=_int_or_none(getattr(usage, "prompt_tokens", None)),
        completion_tokens=_int_or_none(getattr(usage, "completion_tokens", None)),
        cached_tokens=_int_or_none(getattr(details, "cached_tokens", None)),
        finish_reason=str(finish_reason) if finish_reason is not None else None,
        response_chars=len(content),
        max_tokens=max_tokens,
    )
