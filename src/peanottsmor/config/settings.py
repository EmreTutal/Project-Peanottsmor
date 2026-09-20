"""Environment-backed settings for the MVP runtime."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


DEFAULT_MIA_BASE_URL = "https://mia.csp.kloudeks.com/v1"
DEFAULT_MIA_MODEL = "kkbhackathon2026/Qwen3.8-27B"
DEFAULT_MIA_OCR_MODEL = "kkbhackathon2026/Unlimited-OCR"
DEFAULT_WEB_SEARCH_BACKEND = "unavailable"
DEFAULT_WEB_SOURCE_POLICY_PATH = "config/web/source_policy.v1.json"
_ALLOWED_WEB_SEARCH_BACKENDS = frozenset({"searxng", "unavailable"})

# The live selector was measured against MIA on 2026-09-13: response_format
# json_schema returns an empty choices list and tool calling returns no call, so
# prompt-only JSON is the only mode this endpoint actually serves.
DEFAULT_SELECTION_MODE = "json_prompt"
DEFAULT_SELECTOR_KIND = "single_stage"
_ALLOWED_SELECTOR_KINDS = frozenset({"single_stage", "two_stage"})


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
    selector_kind: str = DEFAULT_SELECTOR_KIND

    @classmethod
    def from_env(cls, *, repo_root: Path | None = None) -> "Settings":
        root = repo_root or Path(__file__).resolve().parents[3]
        load_dotenv(root)
        mode = os.getenv("MIA_SELECTION_MODE", DEFAULT_SELECTION_MODE)
        allowed_modes = {"json_schema", "tools", "guided_json", "json_prompt"}
        if mode not in allowed_modes:
            raise SettingsError(
                f"MIA_SELECTION_MODE must be one of {sorted(allowed_modes)}, got {mode!r}"
            )
        selector_kind = os.getenv("MIA_SELECTOR_KIND", DEFAULT_SELECTOR_KIND)
        if selector_kind not in _ALLOWED_SELECTOR_KINDS:
            raise SettingsError(
                f"MIA_SELECTOR_KIND must be one of {sorted(_ALLOWED_SELECTOR_KINDS)}, got {selector_kind!r}"
            )
        search_backend, searxng_base_url = _web_search_from_env()
        return cls(
            repo_root=root.resolve(),
            mia_api_key=os.getenv("MIA_API_KEY") or None,
            mia_base_url=os.getenv("MIA_BASE_URL", DEFAULT_MIA_BASE_URL),
            mia_model=os.getenv("MIA_MODEL", DEFAULT_MIA_MODEL),
            selection_mode=mode,
            enable_format_repair=os.getenv("MIA_ENABLE_FORMAT_REPAIR", "0") == "1",
            web_search_backend=search_backend,
            searxng_base_url=searxng_base_url,
            web_source_policy_path=(
                os.getenv("WEB_SOURCE_POLICY_PATH", DEFAULT_WEB_SOURCE_POLICY_PATH).strip()
                or DEFAULT_WEB_SOURCE_POLICY_PATH
            ),
            web_search_enabled=os.getenv("WEB_SEARCH_ENABLED", "1") == "1",
            web_url_enabled=os.getenv("WEB_URL_ENABLED", "1") == "1",
            mia_ocr_model=_mia_ocr_model_from_env(),
            web_ca_bundle=_web_ca_bundle_from_env(),
            selector_kind=selector_kind,
        )

    def require_mia_key(self) -> str:
        if not self.mia_api_key:
            raise SettingsError(
                "MIA_API_KEY is missing; set it in the process environment before using the live selector"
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


def _mia_ocr_model_from_env() -> str:
    raw = os.getenv("MIA_OCR_MODEL", DEFAULT_MIA_OCR_MODEL).strip()
    return raw or DEFAULT_MIA_OCR_MODEL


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
