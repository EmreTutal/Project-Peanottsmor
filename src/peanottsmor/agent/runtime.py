"""What the agent's tool actions need to actually run, built once per run.

One shared `SafeFetcher` / `MiaOcrEngine` stack, owned here and handed to
every step of a run. The alternative the brief rules out is each step wiring
its own: a single agentic engine reaches for tools, rather than every tool
carrying a private copy of the machinery that reaches the outside world.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..catalog import load_catalog
from ..config import Settings
from ..contracts import SeriesMeta
from ..evidence import ArtifactStore
from ..web.candidates import CandidateStore, candidate_store_at
from ..web.fetch import SafeFetcher
from ..web.ocr import MiaDocumentExtractor, MiaOcrEngine
from ..web.search import SearchBackend, search_backend_from_settings
from .contracts import AgentBudget

AGENT_RUNTIME_CONFIG_PATH = "config/agent/runtime.v1.json"

#: Fields of `config/agent/runtime.v1.json` that map straight onto
#: `AgentBudget` field names of the same meaning.
_BUDGET_FIELDS = (
    "max_planner_turns",
    "max_tool_calls",
    "max_plan_revisions",
    "max_runtime_seconds",
    "max_consecutive_unproductive",
    "max_search_calls",
    "max_document_fetches",
    "max_ocr_pages",
)


def load_agent_budget(repo_root: Path) -> AgentBudget:
    """Build a fresh `AgentBudget` from `config/agent/runtime.v1.json`.

    Adjustable starting limits, not a claim about model capability
    (Goal_Uygulama_Plani.md P01 item 9). Falls back to `AgentBudget`'s own
    defaults, which already mirror the same file, when it is missing --
    tests build a runtime without touching disk.
    """

    path = repo_root / AGENT_RUNTIME_CONFIG_PATH
    if not path.is_file():
        return AgentBudget()
    raw = json.loads(path.read_text(encoding="utf-8"))
    kwargs = {name: raw[name] for name in _BUDGET_FIELDS if name in raw}
    # `loop.py` increments `agent_steps` and `planner_turns` together on every
    # turn (there is no step the loop takes without a planning call), so the
    # same limit governs both.
    if "max_planner_turns" in raw:
        kwargs["max_agent_steps"] = raw["max_planner_turns"]
    return AgentBudget(**kwargs)


@dataclass(frozen=True)
class ToolRuntime:
    """Everything `executor.py` needs to run a real tool call."""

    repo_root: Path
    artifact_store: ArtifactStore
    catalog: tuple[SeriesMeta, ...]
    fetcher: SafeFetcher
    search_backend: SearchBackend
    ocr_engine: MiaOcrEngine | None
    candidate_store: CandidateStore | None
    #: Text-only structured extraction is optional; without it document.extract
    #: still deterministically handles parser tables and honestly reports that
    #: unstructured OCR text cannot be made into cells.
    document_extractor: object | None = None

    def load_catalog(self) -> tuple[SeriesMeta, ...]:
        """Read the current catalog so this run can see its own ingestion."""

        return load_catalog(self.repo_root)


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
        catalog=load_catalog(repo_root),
        fetcher=SafeFetcher(enabled=settings.web_url_enabled),
        search_backend=search_backend,
        ocr_engine=_ocr_engine_from_settings(settings),
        candidate_store=candidate_store,
        document_extractor=(
            MiaDocumentExtractor(
                api_key=settings.mia_api_key,
                base_url=settings.mia_base_url,
                model=settings.mia_model,
            )
            if settings.mia_api_key
            else None
        ),
    )
