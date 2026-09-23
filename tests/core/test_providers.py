"""T04.5a: model roles come from `config/agent/providers.v1.json`, never secrets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.config import settings as settings_module
from peanottsmor.config.providers import (
    PROVIDERS_RELATIVE,
    ProvidersDocument,
    load_providers,
    resolve_embedding,
    resolve_role,
)
from peanottsmor.config.settings import Settings

ROOT = Path(__file__).resolve().parents[2]

#: Every variable `Settings.from_env` could read for a model role.
_ROLE_ENV = (
    "MIA_API_KEY",
    "MIA_BASE_URL",
    "MIA_MODEL",
    "MIA_OCR_MODEL",
    "MIA_EMBEDDING_MODEL",
    "MIA_SELECTION_MODE",
    "MIA_ENABLE_FORMAT_REPAIR",
    "MIA_AGENT_PLANNER_MAX_TOKENS",
    "MIA_AGENT_PLANNER_TIMEOUT_SECONDS",
    "MIA_AGENT_NARRATOR_MAX_TOKENS",
    "MIA_AGENT_NARRATOR_TIMEOUT_SECONDS",
)


def _document() -> dict[str, object]:
    return json.loads((ROOT / PROVIDERS_RELATIVE).read_text(encoding="utf-8"))


def _root_with(tmp_path: Path, document: dict[str, object]) -> Path:
    path = tmp_path / PROVIDERS_RELATIVE
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return tmp_path


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in _ROLE_ENV:
        monkeypatch.delenv(name, raising=False)
    # `.env` must not refill what the test just cleared.
    monkeypatch.setattr(settings_module, "load_dotenv", lambda _root: None)
    return monkeypatch


def test_the_repo_definition_loads_with_all_three_roles() -> None:
    document = load_providers(ROOT)

    assert document.roles.chat.model == settings_module.DEFAULT_MIA_MODEL
    assert document.roles.ocr.model == settings_module.DEFAULT_MIA_OCR_MODEL
    assert document.roles.embedding is not None
    assert document.roles.embedding.capabilities.dimensions == 1024


def test_the_chat_role_holds_the_measured_settings_defaults() -> None:
    # `Settings(...)` built directly uses the module constants; `from_env`
    # uses the file. The two must not drift apart.
    chat = load_providers(ROOT).roles.chat
    caps = chat.capabilities

    assert chat.base_url == settings_module.DEFAULT_MIA_BASE_URL
    assert caps.selection_mode == settings_module.DEFAULT_SELECTION_MODE
    assert caps.planner_max_tokens == settings_module.DEFAULT_AGENT_PLANNER_MAX_TOKENS
    assert caps.planner_timeout_seconds == settings_module.DEFAULT_AGENT_PLANNER_TIMEOUT_SECONDS
    assert caps.narrator_max_tokens == settings_module.DEFAULT_AGENT_NARRATOR_MAX_TOKENS
    assert caps.narrator_timeout_seconds == settings_module.DEFAULT_AGENT_NARRATOR_TIMEOUT_SECONDS


def test_settings_read_models_from_the_file(tmp_path: Path, clean_env: pytest.MonkeyPatch) -> None:
    document = _document()
    document["roles"]["chat"]["model"] = "vendor/other-chat"  # type: ignore[index]
    document["roles"]["chat"]["capabilities"]["planner_max_tokens"] = 999  # type: ignore[index]
    clean_env.setenv("MIA_API_KEY", "test-key")

    settings = Settings.from_env(repo_root=_root_with(tmp_path, document))

    assert settings.mia_model == "vendor/other-chat"
    assert settings.agent_planner_max_tokens == 999
    assert settings.mia_api_key == "test-key"
    assert settings.embedding is not None
    assert settings.embedding.api_key == "test-key"


def test_mia_variables_still_override_the_file(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("MIA_MODEL", "vendor/env-chat")
    clean_env.setenv("MIA_OCR_MODEL", "vendor/env-ocr")
    clean_env.setenv("MIA_EMBEDDING_MODEL", "vendor/env-embedding")
    clean_env.setenv("MIA_BASE_URL", "https://example.test/v1")

    settings = Settings.from_env(repo_root=ROOT)

    assert settings.mia_model == "vendor/env-chat"
    assert settings.mia_ocr_model == "vendor/env-ocr"
    assert settings.mia_base_url == "https://example.test/v1"
    assert settings.embedding is not None
    assert settings.embedding.model == "vendor/env-embedding"


def test_a_missing_embedding_role_is_reduced_coverage_not_an_error(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    document = _document()
    del document["roles"]["embedding"]  # type: ignore[attr-defined]

    settings = Settings.from_env(repo_root=_root_with(tmp_path, document))

    assert settings.embedding is None
    assert resolve_embedding(ProvidersDocument.model_validate(document)) is None


def test_a_missing_definition_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_providers(tmp_path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("api_key", "sk-live-0123456789"),
        ("api_key_env", "sk-live-0123456789"),
        ("base_url", "https://user:secret@mia.example/v1"),
        ("base_url", "https://mia.example/v1?api_key=secret"),
    ],
)
def test_a_secret_cannot_be_written_into_the_file(field: str, value: str) -> None:
    document = _document()
    document["roles"]["chat"][field] = value  # type: ignore[index]

    with pytest.raises(ValidationError):
        ProvidersDocument.model_validate(document)


def test_kept_dimensions_cannot_exceed_the_model_s() -> None:
    document = _document()
    document["roles"]["embedding"]["capabilities"]["dimensions"] = 8192  # type: ignore[index]

    with pytest.raises(ValidationError):
        ProvidersDocument.model_validate(document)


def test_an_empty_override_falls_back_to_the_file() -> None:
    chat = load_providers(ROOT).roles.chat

    resolved = resolve_role(chat, {"MIA_MODEL": "  ", "MIA_API_KEY": ""})

    assert resolved.model == chat.model
    assert resolved.api_key is None
