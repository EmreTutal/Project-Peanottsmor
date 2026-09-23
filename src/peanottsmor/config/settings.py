"""Environment-backed settings for the MVP runtime."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .providers import EmbeddingProvider, load_providers, resolve_embedding, resolve_role

#: The `Settings` defaults below serve code that builds `Settings` directly
#: (tests); `from_env` reads `config/agent/providers.v1.json`, whose chat role
#: must hold the same values (`tests/core/test_providers.py` checks it).

DEFAULT_MIA_BASE_URL = "https://mia.csp.kloudeks.com/v1"
DEFAULT_MIA_MODEL = "kkbhackathon2026/Qwen3.8-27B"
DEFAULT_MIA_OCR_MODEL = "kkbhackathon2026/Unlimited-OCR"
DEFAULT_WEB_SEARCH_BACKEND = "unavailable"
DEFAULT_WEB_SOURCE_POLICY_PATH = "config/web/source_policy.v1.json"
_ALLOWED_WEB_SEARCH_BACKENDS = frozenset({"searxng", "unavailable"})

# Measured against MIA on 2026-09-20: this endpoint decodes at ~11 tokens per
# second regardless of prompt length (128 tokens in 12.1 s, 512 in 46.2 s). The
# agent planner's first turn is an `action="plan"` object -- a whole analysis
# plan, ~900 tokens for a five-step question -- so it needs both a token budget
# that fits a plan and a wall clock that fits the time to decode one. The old
# pair (768 tokens, 30 s) was sized for the single tool action the planner used
# to emit: it truncated every plan and timed out before any of them arrived.
# A cap is not a cost: a short tool action still stops at its own EOS, so the
# high ceiling is only paid by the turns that genuinely need it.
DEFAULT_AGENT_PLANNER_MAX_TOKENS = 2048
DEFAULT_AGENT_PLANNER_TIMEOUT_SECONDS = 300.0

# TICKET-PERF-002. Turns after the first emit one tool action, `answer`,
# `stop` or a `revise_plan`; none of them is a whole first plan, so they can
# stop earlier than the plan cap. Measured live on 2026-09-23 (G01-G03,
# 20 planner replies): tool/answer replies peak at 220 tokens, plan-shaped
# replies at 567. Twice the longest plan-shaped reply is 1,134, so the
# derived ceiling is 1200: a runaway is cut at 1200 instead of 2048 tokens
# (about 75 s saved at ~11 tokens/s) with two-fold headroom for a
# `revise_plan`. It stays `None` (off) until the before/after live
# validation in TICKET-PERF-002 has run; enable with the env below.
# Env: MIA_AGENT_PLANNER_STEP_MAX_TOKENS (0 = same as the plan cap).
DEFAULT_AGENT_PLANNER_STEP_MAX_TOKENS: int | None = None
# "sorted": the planner's user message is one json.dumps(sort_keys=True)
# blob. "stable": the blocks that never change between turns (persona,
# action menu, catalogue policy, output schema) are written first so a
# server-side prefix cache can reuse them; the parsed JSON is identical.
# Env: MIA_PLANNER_PROMPT_ORDER.
DEFAULT_AGENT_PLANNER_PROMPT_ORDER = "sorted"
_ALLOWED_PROMPT_ORDERS = frozenset({"sorted", "stable"})

# The narration turn rewrites a handful of already-verified sentences, so it is
# sized for a paragraph rather than a plan: at the same ~11 tokens/second, 320
# tokens decode in ~30 s. Its failure is never fatal (`narration.py` falls back
# to the deterministic text), so the wall clock stays short enough that a slow
# endpoint costs a plainer answer instead of a stalled run.
DEFAULT_AGENT_NARRATOR_MAX_TOKENS = 320
DEFAULT_AGENT_NARRATOR_TIMEOUT_SECONDS = 60.0

# The live model endpoint was measured on 2026-09-13: response_format
# json_schema returns an empty choices list and tool calling returns no call, so
# prompt-only JSON is the only mode this endpoint actually serves.
DEFAULT_SELECTION_MODE = "json_prompt"


def load_dotenv(repo_root: Path) -> None:
    """Load repo-root .env into the environment without overriding real variables."""

    env_path = repo_root / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#") or "=" not in entry:
            continue
        name, _, value = entry.partition("=")
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and name not in os.environ:
            os.environ[name] = value


class SettingsError(RuntimeError):
    """Raised when a required runtime setting is absent or invalid."""


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    mia_api_key: str | None
    mia_base_url: str = DEFAULT_MIA_BASE_URL
    mia_model: str = DEFAULT_MIA_MODEL
    selection_mode: str = DEFAULT_SELECTION_MODE
    enable_format_repair: bool = False
    web_search_backend: str = DEFAULT_WEB_SEARCH_BACKEND
    searxng_base_url: str | None = None
    web_source_policy_path: str = DEFAULT_WEB_SOURCE_POLICY_PATH
    web_search_enabled: bool = True
    web_url_enabled: bool = True
    mia_ocr_model: str = DEFAULT_MIA_OCR_MODEL
    web_ca_bundle: str | None = None
    agent_planner_max_tokens: int = DEFAULT_AGENT_PLANNER_MAX_TOKENS
    agent_planner_timeout_seconds: float = DEFAULT_AGENT_PLANNER_TIMEOUT_SECONDS
    agent_planner_step_max_tokens: int | None = DEFAULT_AGENT_PLANNER_STEP_MAX_TOKENS
    agent_planner_prompt_order: str = DEFAULT_AGENT_PLANNER_PROMPT_ORDER
    #: A reply cut at `max_tokens` is refused instead of bracket-balanced into
    #: a shorter plan. Env: MIA_PLANNER_TRUNCATION_GUARD=0 restores the old path.
    agent_planner_truncation_guard: bool = True
    answer_narration_enabled: bool = True
    agent_narrator_max_tokens: int = DEFAULT_AGENT_NARRATOR_MAX_TOKENS
    agent_narrator_timeout_seconds: float = DEFAULT_AGENT_NARRATOR_TIMEOUT_SECONDS
    #: T04.5a: `None` when `config/agent/providers.v1.json` defines no
    #: embedding role; discovery then runs on words and stems alone.
    embedding: EmbeddingProvider | None = None
    #: T04.3 semantic series matching. The model name defaults to
    #: `config/catalog/embedding.v1.json`; `0` turns the semantic layer off
    #: (lexical + stem matching still runs -- reduced recall, not an error).
    mia_embedding_model: str | None = None
    semantic_search_enabled: bool = True

    @classmethod
    def from_env(cls, *, repo_root: Path | None = None) -> "Settings":
        """Models, addresses and chat limits from `config/agent/providers.v1.json`;
        every `MIA_*` variable that is set still overrides its value there."""

        root = repo_root or Path(__file__).resolve().parents[3]
        load_dotenv(root)
        providers = load_providers(root)
        chat = providers.roles.chat
        caps = chat.capabilities
        chat_role = resolve_role(chat)
        mode = os.getenv("MIA_SELECTION_MODE", "").strip() or caps.selection_mode
        allowed_modes = {"json_schema", "tools", "guided_json", "json_prompt"}
        if mode not in allowed_modes:
            raise SettingsError(
                f"MIA_SELECTION_MODE must be one of {sorted(allowed_modes)}, got {mode!r}"
            )
        search_backend, searxng_base_url = _web_search_from_env()
        repair = os.getenv("MIA_ENABLE_FORMAT_REPAIR", "").strip()
        return cls(
            repo_root=root.resolve(),
            mia_api_key=chat_role.api_key,
            mia_base_url=chat_role.base_url,
            mia_model=chat_role.model,
            selection_mode=mode,
            enable_format_repair=repair == "1" if repair else caps.format_repair,
            web_search_backend=search_backend,
            searxng_base_url=searxng_base_url,
            web_source_policy_path=(
                os.getenv("WEB_SOURCE_POLICY_PATH", DEFAULT_WEB_SOURCE_POLICY_PATH).strip()
                or DEFAULT_WEB_SOURCE_POLICY_PATH
            ),
            web_search_enabled=os.getenv("WEB_SEARCH_ENABLED", "1") == "1",
            web_url_enabled=os.getenv("WEB_URL_ENABLED", "1") == "1",
            mia_ocr_model=resolve_role(providers.roles.ocr).model,
            web_ca_bundle=_web_ca_bundle_from_env(),
            agent_planner_max_tokens=_positive_int_from_env(
                "MIA_AGENT_PLANNER_MAX_TOKENS", caps.planner_max_tokens
            ),
            agent_planner_timeout_seconds=_positive_float_from_env(
                "MIA_AGENT_PLANNER_TIMEOUT_SECONDS", caps.planner_timeout_seconds
            ),
            agent_planner_step_max_tokens=_optional_positive_int_from_env(
                "MIA_AGENT_PLANNER_STEP_MAX_TOKENS", DEFAULT_AGENT_PLANNER_STEP_MAX_TOKENS
            ),
            agent_planner_prompt_order=_prompt_order_from_env(),
            agent_planner_truncation_guard=(
                os.getenv("MIA_PLANNER_TRUNCATION_GUARD", "1").strip() != "0"
            ),
            answer_narration_enabled=os.getenv("MIA_ANSWER_NARRATION", "1") != "0",
            agent_narrator_max_tokens=_positive_int_from_env(
                "MIA_AGENT_NARRATOR_MAX_TOKENS", caps.narrator_max_tokens
            ),
            agent_narrator_timeout_seconds=_positive_float_from_env(
                "MIA_AGENT_NARRATOR_TIMEOUT_SECONDS", caps.narrator_timeout_seconds
            ),
            embedding=resolve_embedding(providers),
            mia_embedding_model=os.getenv("MIA_EMBEDDING_MODEL", "").strip() or None,
            semantic_search_enabled=os.getenv("SEMANTIC_SEARCH_ENABLED", "1") != "0",
        )

    def require_mia_key(self) -> str:
        if not self.mia_api_key:
            raise SettingsError(
                "MIA_API_KEY is missing; set it before running the agentic planner"
            )
        return self.mia_api_key


def _web_search_from_env() -> tuple[str, str | None]:
    raw_backend = os.getenv("WEB_SEARCH_BACKEND", DEFAULT_WEB_SEARCH_BACKEND).strip().casefold()
    backend = raw_backend or DEFAULT_WEB_SEARCH_BACKEND
    if backend not in _ALLOWED_WEB_SEARCH_BACKENDS:
        raise SettingsError(
            "WEB_SEARCH_BACKEND must be 'searxng' or 'unavailable', "
            f"got {raw_backend!r}"
        )
    raw_base = os.getenv("SEARXNG_BASE_URL", "").strip() or None
    if backend != "searxng":
        return backend, None
    if not raw_base:
        # Fail closed without taking down URL-only workflows.
        return DEFAULT_WEB_SEARCH_BACKEND, None
    return backend, _parse_searxng_base_url(raw_base)


def _positive_int_from_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be a positive integer, got {raw!r}") from exc
    if value <= 0:
        raise SettingsError(f"{name} must be a positive integer, got {raw!r}")
    return value


def _optional_positive_int_from_env(name: str, default: int | None) -> int | None:
    """`0` (or an unset default) means "no separate cap"; anything else must be > 0."""

    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    if raw == "0":
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be a positive integer or 0, got {raw!r}") from exc
    if value <= 0:
        raise SettingsError(f"{name} must be a positive integer or 0, got {raw!r}")
    return value


def _prompt_order_from_env() -> str:
    raw = os.getenv("MIA_PLANNER_PROMPT_ORDER", "").strip().casefold()
    if not raw:
        return DEFAULT_AGENT_PLANNER_PROMPT_ORDER
    if raw not in _ALLOWED_PROMPT_ORDERS:
        raise SettingsError(
            f"MIA_PLANNER_PROMPT_ORDER must be one of {sorted(_ALLOWED_PROMPT_ORDERS)}, got {raw!r}"
        )
    return raw


def _positive_float_from_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be a positive number of seconds, got {raw!r}") from exc
    if value <= 0:
        raise SettingsError(f"{name} must be a positive number of seconds, got {raw!r}")
    return value


def _web_ca_bundle_from_env() -> str | None:
    """Optional reviewed trust bundle. Verification is never turned off."""

    raw = os.getenv("WEB_CA_BUNDLE", "").strip()
    if not raw:
        return None
    bundle = Path(raw)
    if not bundle.is_file():
        raise SettingsError(
            "WEB_CA_BUNDLE must be an existing CA bundle file; "
            "TLS verification is never disabled"
        )
    return str(bundle)


def _parse_searxng_base_url(value: str) -> str:
    """Admin endpoint only: http(s) + host, no userinfo. Localhost is allowed."""

    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise SettingsError(
            "SEARXNG_BASE_URL must be an http(s) URL with a host "
            "(localhost/private is allowed; this is not SafeFetcher)"
        )
    if parsed.username is not None or parsed.password is not None or "@" in (parsed.netloc or ""):
        raise SettingsError("SEARXNG_BASE_URL must not include userinfo")
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
