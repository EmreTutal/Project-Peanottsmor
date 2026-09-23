"""Write an auditable inventory of BDDK monthly Silver quality refusals.

The report is deliberately derived from Silver's own `quality.json` files:
these series must remain outside Gold and the catalog, but a refusal must be
visible rather than silently disappearing from coverage accounting.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SILVER_ROOT = Path("data") / "normalized" / "bddk" / "monthly_backfill"
OUTPUT_ROOT = Path("data") / "manifests" / "quality_refusals"


def _json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON okunamadı: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON nesnesi bekleniyordu: {path}")
    return value


def collect_quality_refusals(repo_root: Path) -> list[dict[str, object]]:
    """Return every non-passing monthly Silver quality report, deterministically."""

    root = repo_root / SILVER_ROOT
    if not root.is_dir():
        raise ValueError(f"Aylık Silver ağacı yok: {root}")
    refusals: list[dict[str, object]] = []
    for quality_path in sorted(root.glob("**/quality.json")):
        quality = _json(quality_path)
        status = str(quality.get("status") or "").strip()
        if status in {"pass", "ok"}:
            continue
        manifest_path = quality_path.with_name("normalization_manifest.json")
        manifest = _json(manifest_path)
        series_id = str(manifest.get("series_id") or "").strip()
        if not series_id:
            raise ValueError(f"series_id eksik: {manifest_path}")
        missing_periods = quality.get("missing_periods")
        if not isinstance(missing_periods, list):
            raise ValueError(f"missing_periods listesi eksik: {quality_path}")
        refusals.append(
            {
                "series_id": series_id,
                "quality_path": quality_path.relative_to(repo_root).as_posix(),
                "status": status,
                "first_period_end": str(quality.get("first_period_end") or ""),
                "missing_period_count": len(missing_periods),
            }
        )
    return refusals


def build_report(repo_root: Path, *, report_date: date | None = None) -> dict[str, object]:
    report_date = report_date or date.today()
    refusals = collect_quality_refusals(repo_root)
    return {
        "schema_version": "1.0",
        "generated_at": report_date.isoformat(),
        "source_id": "bddk",
        "family": "monthly",
        "quality_refused_series": len(refusals),
        "refusals": refusals,
    }


def _replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--verbose", action="store_true", help="Reddedilen seri satırlarını da yazdır")
    args = parser.parse_args(argv)
    try:
        repo_root = args.repo_root.resolve()
        report = build_report(repo_root, report_date=args.date)
        output = repo_root / OUTPUT_ROOT / f"{args.date.isoformat()}.json"
        _replace(output, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    except ValueError as exc:
        parser.error(str(exc))
    summary = {
        "output": output.relative_to(repo_root).as_posix(),
        "schema_version": report["schema_version"],
        "generated_at": report["generated_at"],
        "source_id": report["source_id"],
        "family": report["family"],
        "quality_refused_series": report["quality_refused_series"],
    }
    print(json.dumps(report if args.verbose else summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
