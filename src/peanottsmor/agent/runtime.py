"""What the agent's tool actions need to actually run, built once per run.

Today each domain recipe that touches the web builds its own `SafeFetcher` /
`MiaOcrEngine` behind a `ContextVar` (e.g.
`domains/finance/extract_bddk_monthly_web.py:63`). This is the first caller
that owns one shared stack and hands it to every step of a run, the way the
brief describes a single agentic engine reaching for tools rather than each
recipe wiring its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..catalog import load_catalog
from ..config import Settings
from ..contracts import SeriesMeta
from ..evidence import ArtifactStore
from ..scripts.registry import ScriptRegistry, build_registry
from ..web.candidates import CandidateStore, candidate_store_at
from ..web.fetch import SafeFetcher
from ..web.ocr import MiaOcrEngine
from ..web.search import SearchBackend, search_backend_from_settings


@dataclass(frozen=True)
class ToolRuntime:
    """Everything `executor.py` needs to run a real tool call."""

    repo_root: Path
    artifact_store: ArtifactStore
    registry: ScriptRegistry
    catalog: tuple[SeriesMeta, ...]
    fetcher: SafeFetcher
    search_backend: SearchBackend
    ocr_engine: MiaOcrEngine | None
    candidate_store: CandidateStore | None


def _ocr_engine_from_settings(settings: Settings) -> MiaOcrEngine | None:
    """No OCR without a key. `web_url`'s own boundary already returns
    `ocr_required` when a page needs it and none is configured, so refusing to
    build one here is not a new failure mode -- it just moves where the same
    honest refusal starts."""

    if not settings.mia_api_key:
        return None
    return MiaOcrEngine(
        api_key=settings.mia_api_key,
        base_url=settings.mia_base_url,
        model=settings.mia_ocr_model,
    )


def build_tool_runtime(
    settings: Settings,
    *,
    run_id: str,
    artifact_store: ArtifactStore | None = None,
    registry: ScriptRegistry | None = None,
) -> ToolRuntime:
    """Build the one tool stack a run's every step shares.

    `search_backend_from_settings` is fail-closed by construction: a missing or
    invalid SearXNG configuration yields `UnavailableSearchBackend`, not an
    exception, so a run with web disabled still starts and simply sees
    `search_backend_unavailable` the first time it reaches for `web_search`.
    """

    repo_root = settings.repo_root
    store = artifact_store or ArtifactStore(repo_root)
    candidate_store = candidate_store_at(repo_root / "runtime" / "state")
    search_backend = search_backend_from_settings(
        settings, run_id=run_id, store=candidate_store
    )
    return ToolRuntime(
        repo_root=repo_root,
        artifact_store=store,
        registry=registry or build_registry(),
        catalog=load_catalog(repo_root),
        fetcher=SafeFetcher(enabled=settings.web_url_enabled),
        search_backend=search_backend,
        ocr_engine=_ocr_engine_from_settings(settings),
        candidate_store=candidate_store,
    )
