"""Check that the `web_search` tool has a working backend, before a demo.

Reads the same settings the app reads (`.env`), then sends one query through
the production adapter (`web/search_searxng.py`) to the configured local
SearXNG. Prints a JSON report; exits non-zero when search would be
unavailable to the agent, with the step that fixes it.

    python scripts/check_web_search.py
    python scripts/check_web_search.py --query "TCMB politika faizi kararı"
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.config import Settings, SettingsError  # noqa: E402
from peanottsmor.contracts import WebSearchArgs  # noqa: E402
from peanottsmor.web.errors import WebError  # noqa: E402
from peanottsmor.web.search import search_backend_from_settings  # noqa: E402

_FIX_CONFIG = (
    "docker compose -f deploy/searxng/compose.yaml up -d; then in .env set "
    "WEB_SEARCH_BACKEND=searxng and SEARXNG_BASE_URL=http://127.0.0.1:8888"
)


def _instance_version(base_url: str) -> str | None:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/config", timeout=5) as response:
            return str(json.loads(response.read(262_144)).get("version") or "") or None
    except Exception:  # noqa: BLE001 - version is informational only
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default="Borsa İstanbul BIST 100 endeksi")
    args = parser.parse_args(argv)

    try:
        settings = Settings.from_env(repo_root=ROOT)
    except SettingsError as exc:
        print(json.dumps({"ok": False, "error": str(exc), "fix": _FIX_CONFIG}, ensure_ascii=False))
        return 2
    report: dict[str, object] = {
        "web_search_enabled": settings.web_search_enabled,
        "backend": settings.web_search_backend,
        "searxng_base_url": settings.searxng_base_url,
    }
    if (
        not settings.web_search_enabled
        or settings.web_search_backend != "searxng"
        or not settings.searxng_base_url
    ):
        report.update({"ok": False, "error": "search backend not configured", "fix": _FIX_CONFIG})
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    report["searxng_version"] = _instance_version(settings.searxng_base_url)
    backend = search_backend_from_settings(settings, run_id="check_web_search")
    try:
        candidates = backend.search(WebSearchArgs(query=args.query, source_policy="open_web"))
    except WebError as exc:
        report.update(
            {
                "ok": False,
                "error_code": exc.error_code,
                "error": str(exc),
                "fix": "Is the container running (docker ps) and is format=json enabled "
                "in deploy/searxng/settings.yml?",
            }
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    report.update(
        {
            "ok": bool(candidates),
            "result_count": len(candidates),
            "hosts": sorted({str(candidate.url.host) for candidate in candidates}),
        }
    )
    if not candidates:
        report["fix"] = "The instance answered with no results; check its engines are reachable."
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if candidates else 1


if __name__ == "__main__":
    raise SystemExit(main())
