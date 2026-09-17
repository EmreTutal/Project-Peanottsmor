"""Public ``web_search`` handler: candidate discovery, never evidence creation."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from ..contracts import ExecutionStatus, SearchCandidate, ToolResult, WebSearchArgs
from ..web.candidates import CandidateStore
from ..web.search import SearchBackend
from ..web.source_policy import apply_source_policy
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "web_search"


@dataclass(frozen=True)
class WebSearchCall:
    result: ToolResult
    candidates: tuple[SearchCandidate, ...] = ()


def _compact_candidate(candidate: SearchCandidate) -> dict[str, object]:
    return {
        "candidate_id": candidate.candidate_id[:16],
        "title": candidate.title[:48],
        "host": (urlsplit(str(candidate.url)).hostname or "")[:48],
        "published_at": (
            candidate.published_at.date().isoformat() if candidate.published_at else None
        ),
    }


def run_web_search(
    args: WebSearchArgs,
    *,
    backend: SearchBackend,
    store: CandidateStore | None = None,
    run_id: str | None = None,
) -> WebSearchCall:
    held: dict[str, tuple[SearchCandidate, ...]] = {}

    def handler() -> ToolOutcome:
        candidates = apply_source_policy(backend.search(args), args.source_policy)[
            : args.max_results
        ]
        if store is not None and run_id:
            store.put(run_id, candidates)
        held["candidates"] = candidates
        if not candidates:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                summary={"candidate_count": 0, "backend_id": backend.backend_id},
                error_code="search_no_results",
                warnings_tr=("Arama eşleşen kaynak adayı döndürmedi.",),
            )
        # URLs and provider payloads remain in the typed in-process return.
        # The model-facing digest contains only selection metadata and creates
        # no source/evidence binding.
        return ToolOutcome(
            summary={
                "candidate_count": len(candidates),
                "backend_id": backend.backend_id,
                "candidates": [_compact_candidate(item) for item in candidates],
                "evidence_created": False,
            }
        )

    result = call_tool(TOOL_NAME, handler)
    return WebSearchCall(
        result=result,
        candidates=held.get("candidates", ()) if result.status is ExecutionStatus.OK else (),
    )
