"""The startup warm-up runs once, off-thread, offline, and never breaks the app."""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.agent import executor, runtime
from peanottsmor.config import Settings


@pytest.fixture(autouse=True)
def _fresh_guard(monkeypatch):
    monkeypatch.setattr(runtime, "_WARM_UP_STARTED", set())


def test_the_warm_up_starts_once_per_root(tmp_path: Path, monkeypatch) -> None:
    calls: list[Path] = []
    monkeypatch.setattr(runtime, "warm_up_tool_caches", lambda s: calls.append(s.repo_root))
    settings = Settings(repo_root=tmp_path, mia_api_key="k")

    first = runtime.start_tool_warm_up(settings)
    second = runtime.start_tool_warm_up(settings)

    assert first is not None and second is None
    first.join(timeout=5.0)
    assert calls == [tmp_path]


def test_a_failing_warm_up_is_swallowed(tmp_path: Path, monkeypatch) -> None:
    def boom(_settings):
        raise RuntimeError("cold cache")

    raised: list[BaseException] = []
    monkeypatch.setattr(runtime, "warm_up_tool_caches", boom)
    monkeypatch.setattr(
        runtime.threading, "excepthook", lambda args: raised.append(args.exc_value)
    )

    thread = runtime.start_tool_warm_up(Settings(repo_root=tmp_path, mia_api_key="k"))
    thread.join(timeout=5.0)

    assert raised == []


def _record_warm_up(monkeypatch, *, semantic_enabled: bool, key: str | None):
    seen: dict[str, object] = {"semantic_index": 0}
    monkeypatch.setattr(executor, "prime_analytics_standby", lambda: seen.setdefault("primed", True))
    monkeypatch.setattr(runtime, "load_catalog", lambda root: ("catalog",))

    def semantic_index(root, embedding_settings):
        seen["semantic_index"] = int(seen["semantic_index"]) + 1

    def discover(root, query, **kwargs):
        seen["discover_kwargs"] = kwargs

    monkeypatch.setattr(runtime, "_semantic_index", semantic_index)
    monkeypatch.setattr(runtime, "load_embedding_settings", lambda root: object())
    monkeypatch.setattr("peanottsmor.lakehouse.discovery.discover_series", discover)
    settings = Settings(
        repo_root=Path("."), mia_api_key=key, semantic_search_enabled=semantic_enabled
    )
    runtime.warm_up_tool_caches(settings)
    return seen


def test_the_warm_up_searches_without_the_embedder(monkeypatch) -> None:
    seen = _record_warm_up(monkeypatch, semantic_enabled=True, key="k")

    assert seen["primed"] is True
    assert seen["semantic_index"] == 1
    # No `semantic=` argument: the warm-up search never calls the embedding API.
    assert "semantic" not in seen["discover_kwargs"]
    assert seen["discover_kwargs"]["catalog"] == ("catalog",)


def test_the_warm_up_skips_the_semantic_index_when_search_is_off(monkeypatch) -> None:
    seen = _record_warm_up(monkeypatch, semantic_enabled=False, key="k")

    assert seen["semantic_index"] == 0
