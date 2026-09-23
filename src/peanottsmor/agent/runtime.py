"""What the agent's tool actions need to actually run, built once per run.

One shared `SafeFetcher` / `MiaOcrEngine` stack, owned here and handed to
every step of a run. The alternative the brief rules out is each step wiring
its own: a single agentic engine reaches for tools, rather than every tool
carrying a private copy of the machinery that reaches the outside world.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

from ..catalog import load_catalog
from ..catalog.embedding import (
    EmbeddingIndex,
    MiaEmbedder,
    SemanticSearch,
    indexable_series,
    load_embedding_settings,
    load_index,
)
from ..catalog.session import active_session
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
    #: The conversation's temporary data area (`catalog/session.py`), if any.
    #: Tools that run in a spawned worker re-enter it there.
    session_id: str | None = None
    #: T04.3 embedding search over the core catalog, when an index built for
    #: exactly this catalog is present and the embedding model is reachable.
    semantic_search: SemanticSearch | None = None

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
    # Inside a session every artifact (tables, documents, charts) is written to
    # the session's own area and is removed with it (Goal.md §3).
    scope = active_session(repo_root)
    store = artifact_store or ArtifactStore(
        repo_root, artifact_root=scope.artifact_root if scope is not None else None
    )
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
        session_id=scope.session_id if scope is not None else None,
        semantic_search=semantic_search_from_settings(settings),
    )


def semantic_search_from_settings(settings: Settings) -> SemanticSearch | None:
    """Embedding search, or None when disabled, keyless or without a matching index.

    Its absence is reduced recall, not a failure: every search still runs
    the lexical and stem resolver (Goal_Uygulama_Plani.md T04.5).
    """

    if not settings.semantic_search_enabled or not settings.mia_api_key:
        return None
    try:
        embedding_settings = load_embedding_settings(settings.repo_root)
    except (FileNotFoundError, ValueError):
        return None
    index = _semantic_index(settings.repo_root, embedding_settings)
    if index is None:
        return None
    model = settings.mia_embedding_model or embedding_settings.model
    if model != index.model_id:
        return None
    embedder = MiaEmbedder(
        api_key=settings.mia_api_key, base_url=settings.mia_base_url, model=model
    )
    return SemanticSearch(index, embedder, embedding_settings)


def _semantic_index(repo_root: Path, embedding_settings) -> EmbeddingIndex | None:
    from ..catalog.bddk_structure import load_bddk_structure
    from ..catalog.loader import load_core_catalog
    from ..lakehouse.discovery import semantic_representatives

    core = load_core_catalog(repo_root)
    key = (str(repo_root.resolve()), core[0].catalog_revision if core else "", embedding_settings)
    if key in _INDEX_CACHE:
        return _INDEX_CACHE[key]
    representatives = semantic_representatives(core, load_bddk_structure(repo_root))
    series = indexable_series(core, lambda item: item.series_id in representatives)
    index = load_index(repo_root, series, embedding_settings)
    _INDEX_CACHE[key] = index
    return index


#: (root, core catalog revision, settings) -> index. Digesting the indexed
#: text costs a pass over the catalog; a UI question should not pay it.
_INDEX_CACHE: dict[tuple[object, ...], EmbeddingIndex | None] = {}


#: Any phrase works: the first search over a catalog tokenises and stems every
#: series name to build the lexical postings, whatever it asks for.
_WARM_UP_QUERY = "konut kredisi faiz oranı"


def warm_up_tool_caches(settings: Settings) -> None:
    """Fill the process-lifetime caches the first question would otherwise pay for.

    Measured cold: `load_catalog` 8 s, the semantic index 1-2 s, the first
    `discover_series` 7-17 s live, and the first analytics worker's imports
    8-10 s; warm, all of these are well under a second. Everything here only
    reads local files: the search runs without the embedder, so no request
    leaves the machine, and nothing is written.
    """

    from ..lakehouse.discovery import discover_series
    from .executor import prime_analytics_standby

    prime_analytics_standby()
    repo_root = settings.repo_root
    catalog = load_catalog(repo_root)
    if settings.semantic_search_enabled and settings.mia_api_key:
        try:
            _semantic_index(repo_root, load_embedding_settings(repo_root))
        except (FileNotFoundError, ValueError):
            pass
    discover_series(repo_root, _WARM_UP_QUERY, top_k=1, catalog=catalog)


_WARM_UP_STARTED: set[str] = set()
_WARM_UP_LOCK = threading.Lock()


def start_tool_warm_up(settings: Settings) -> threading.Thread | None:
    """Run `warm_up_tool_caches` once per process and root, off the caller's thread.

    Streamlit re-executes the app script on every rerun, so the once-guard
    lives here, in an imported module. A failure is swallowed: the warm-up
    is an optimisation, and the first question simply pays the cold cost.
    """

    root = str(settings.repo_root.resolve())
    with _WARM_UP_LOCK:
        if root in _WARM_UP_STARTED:
            return None
        _WARM_UP_STARTED.add(root)

    def run() -> None:
        try:
            warm_up_tool_caches(settings)
        except Exception:  # noqa: BLE001 - never let a warm-up break the app
            pass

    thread = threading.Thread(target=run, name="peanottsmor-warm-up", daemon=True)
    thread.start()
    return thread
