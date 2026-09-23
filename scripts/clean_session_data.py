"""Remove expired conversation sessions and, on request, legacy run artifacts.

Every conversation's external data and artifacts live under
`runtime/sessions/<session_id>/` (`src/peanottsmor/catalog/session.py`) and
are deleted by "Yeni analiz". A browser tab that is simply closed never says
so; the UI sweeps expired sessions once per process, and this command does
the same from the shell (for example before packing a data bundle).

Before sessions existed every run wrote its tables to `data/artifacts/`.
`--legacy-artifacts` lists those directories; with `--apply` it deletes them.

    .venv/bin/python scripts/clean_session_data.py                    # expired sessions
    .venv/bin/python scripts/clean_session_data.py --max-age-hours 1
    .venv/bin/python scripts/clean_session_data.py --legacy-artifacts           # list only
    .venv/bin/python scripts/clean_session_data.py --legacy-artifacts --apply   # delete
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.catalog.session import (  # noqa: E402
    DEFAULT_SESSION_TTL_SECONDS,
    sweep_expired_sessions,
)

_LEGACY_ARTIFACT = re.compile(r"^artifact_[0-9a-f]{32}$")


def legacy_artifact_dirs(repo_root: Path) -> list[Path]:
    root = repo_root / "data" / "artifacts"
    if not root.is_dir():
        return []
    return sorted(
        path for path in root.iterdir() if path.is_dir() and _LEGACY_ARTIFACT.fullmatch(path.name)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument(
        "--max-age-hours",
        type=float,
        default=DEFAULT_SESSION_TTL_SECONDS / 3600,
        help="Sessions unused for longer than this are removed.",
    )
    parser.add_argument("--legacy-artifacts", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Delete legacy artifacts listed.")
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()
    removed = sweep_expired_sessions(repo_root, max_age_seconds=args.max_age_hours * 3600)
    report: dict[str, object] = {"expired_sessions_removed": list(removed)}
    if args.legacy_artifacts:
        legacy = legacy_artifact_dirs(repo_root)
        report["legacy_artifacts"] = [path.relative_to(repo_root).as_posix() for path in legacy]
        if args.apply:
            for path in legacy:
                shutil.rmtree(path)
            report["legacy_artifacts_removed"] = len(legacy)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
