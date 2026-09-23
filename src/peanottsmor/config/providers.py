"""Model provider roles read from `config/agent/providers.v1.json` (T04.5a).

Which model plays which role -- `chat` plans, `ocr` reads images, `embedding`
places a question near catalog series -- is configuration, not code, so a
model can be swapped without an edit here. Secrets never enter the file: a
role names the environment variable its key is read from, and a field that
could hold a key is refused on load. A role's `*_env` variables, when set,
override the file; that keeps every existing `MIA_*` variable working.

`embedding` is optional. Without it series discovery runs on words and stems
alone: reduced coverage, not an error.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "PROVIDERS_RELATIVE",
    "ChatRole",
    "EmbeddingProvider",
    "EmbeddingRole",
    "ProviderRole",
    "ProvidersDocument",
    "ResolvedRole",
    "load_providers",
    "resolve_embedding",
    "resolve_role",
]

PROVIDERS_RELATIVE = Path("config") / "agent" / "providers.v1.json"

#: An environment variable's name. A key pasted here fails this pattern.
EnvName = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=64)]


class ProviderRole(BaseModel):
    """Where one role's model is served and how its key is found."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str = Field(min_length=1)
    model_env: EnvName | None = None
    base_url: str
    base_url_env: EnvName | None = None
    api_key_env: EnvName

    @field_validator("base_url")
    @classmethod
    def _plain_https_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("base_url bir https adresi olmali")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("base_url kullanici bilgisi, sorgu ya da parca tasiyamaz")
        return value


class ChatCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    selection_mode: Literal["json_schema", "tools", "guided_json", "json_prompt"]
    format_repair: bool
    planner_max_tokens: int = Field(gt=0)
    planner_timeout_seconds: float = Field(gt=0)
    narrator_max_tokens: int = Field(gt=0)
    narrator_timeout_seconds: float = Field(gt=0)


class ChatRole(ProviderRole):
    capabilities: ChatCapabilities


class EmbeddingCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    native_dimensions: int = Field(gt=0)
    #: Kept dimensions; the client truncates (Matryoshka) and renormalises.
    dimensions: int = Field(gt=0)
    dtype: Literal["float16", "float32"]
    query_instruction: str = Field(min_length=1)
    instruction_version: str = Field(min_length=1)
    batch_size: int = Field(gt=0)
    concurrency: int = Field(gt=0)
    timeout_seconds: float = Field(gt=0)

    @model_validator(mode="after")
    def _dimensions_fit(self) -> "EmbeddingCapabilities":
        if self.dimensions > self.native_dimensions:
            raise ValueError("dimensions native_dimensions'tan buyuk olamaz")
        return self


class EmbeddingRole(ProviderRole):
    capabilities: EmbeddingCapabilities


class ProviderRoles(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    chat: ChatRole
    ocr: ProviderRole
    embedding: EmbeddingRole | None = None


class ProvidersDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: Literal["1.0"]
    comment: str = Field(default="", alias="_comment")
    roles: ProviderRoles


def load_providers(repo_root: Path) -> ProvidersDocument:
    """The reviewed roles. A missing file is an error, not built-in defaults."""

    path = repo_root / PROVIDERS_RELATIVE
    if not path.is_file():
        raise FileNotFoundError(f"Saglayici tanimi bulunamadi: {path}")
    return ProvidersDocument.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class ResolvedRole:
    model: str
    base_url: str
    api_key: str | None


def resolve_role(role: ProviderRole, environ: Mapping[str, str] | None = None) -> ResolvedRole:
    """The role with its `*_env` overrides applied and its key read."""

    env = os.environ if environ is None else environ

    def override(name: str | None, value: str) -> str:
        raw = env.get(name, "").strip() if name else ""
        return raw or value

    return ResolvedRole(
        model=override(role.model_env, role.model),
        base_url=override(role.base_url_env, role.base_url),
        api_key=env.get(role.api_key_env, "").strip() or None,
    )


@dataclass(frozen=True)
class EmbeddingProvider:
    """Everything an embedder and the index script need (T04.3)."""

    model: str
    base_url: str
    api_key: str | None
    native_dimensions: int
    dimensions: int
    dtype: str
    query_instruction: str
    instruction_version: str
    batch_size: int
    concurrency: int
    timeout_seconds: float


def resolve_embedding(
    document: ProvidersDocument, environ: Mapping[str, str] | None = None
) -> EmbeddingProvider | None:
    """The embedding role, or `None` when the file defines none."""

    role = document.roles.embedding
    if role is None:
        return None
    resolved = resolve_role(role, environ)
    caps = role.capabilities
    return EmbeddingProvider(
        model=resolved.model,
        base_url=resolved.base_url,
        api_key=resolved.api_key,
        native_dimensions=caps.native_dimensions,
        dimensions=caps.dimensions,
        dtype=caps.dtype,
        query_instruction=caps.query_instruction,
        instruction_version=caps.instruction_version,
        batch_size=caps.batch_size,
        concurrency=caps.concurrency,
        timeout_seconds=caps.timeout_seconds,
    )
