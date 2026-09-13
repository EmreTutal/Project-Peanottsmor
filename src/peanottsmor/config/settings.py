"""Environment-backed settings for the MVP runtime."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MIA_BASE_URL = "https://mia.csp.kloudeks.com/v1"
DEFAULT_MIA_MODEL = "kkbhackathon2026/Qwen3.8-27B"

# The live selector was measured against MIA on 2026-09-13: response_format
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
        return cls(
            repo_root=root.resolve(),
            mia_api_key=os.getenv("MIA_API_KEY") or None,
            mia_base_url=os.getenv("MIA_BASE_URL", DEFAULT_MIA_BASE_URL),
            mia_model=os.getenv("MIA_MODEL", DEFAULT_MIA_MODEL),
            selection_mode=mode,
            enable_format_repair=os.getenv("MIA_ENABLE_FORMAT_REPAIR", "0") == "1",
        )

    def require_mia_key(self) -> str:
        if not self.mia_api_key:
            raise SettingsError(
                "MIA_API_KEY is missing; set it in the process environment before using the live selector"
            )
        return self.mia_api_key

