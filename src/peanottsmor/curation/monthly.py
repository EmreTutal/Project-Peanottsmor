"""`calendar_month_mean@1`: weekly Silver observations → one Gold value per month.

The rule the day-1 registry already names for `evds.housing_loan_rate`
(`aggregation_rule = mean`, weekly → monthly), made into code with every choice
written down instead of implied:

* **The window is applied before grouping**, by observation date. EVDS returns a
  boundary week past the requested end (`2026-07-03` for a request ending
  `2026-06-30`); it stays traceable in Silver and is listed in the Gold manifest
  as excluded, but it never becomes a July value.
* **A week belongs to the month of its observation date** -- the date EVDS
  publishes, which the parser records as `period_end` with `week_anchor=end`.
* **No partial months.** Every month in the window needs at least one
  observation, and a month containing a missing value fails the whole Gold
  build: a mean over the weeks that happen to be present is a different number
  from the mean of the month, and publishing it would hide the gap.
* **Exact arithmetic.** Values are summed as `Decimal` and rounded once with
  `ROUND_HALF_UP` to the declared places -- never float, never banker's rounding.

Failure writes a quarantine record and no Gold directory, so nothing can bind to
a Gold that did not pass.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from ..normalization.materialize import (
    MedallionError,
    canonical_json,
    checksums_text,
    quarantine,
    sha256_bytes,
    write_immutable,
)
from ..normalization.silver_io import (
    TableReadError,
    silver_observation_file,
    silver_observation_rows,
)

CALENDAR_MONTH_MEAN = "calendar_month_mean@1"
GOLD_ROOT = Path("data") / "curated"


@dataclass(frozen=True)
class GoldSnapshot:
    directory: Path
    observations_relative_path: str
    observations_sha256: str
    months: tuple[str, ...]
    manifest: dict[str, object]


def _months(start: str, end: str) -> list[str]:
    year, month = (int(part) for part in start.split("-"))
    last = tuple(int(part) for part in end.split("-"))
    months: list[str] = []
    while (year, month) <= last:
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return months


def _read_silver(silver_dir: Path) -> tuple[dict[str, object], bytes, list[dict[str, str]]]:
    """Silver rows, refused unless their bytes are the ones Silver's manifest recorded."""

    manifest_path = silver_dir / "normalization_manifest.json"
    observations_name = silver_observation_file(silver_dir)
    if not manifest_path.is_file() or observations_name is None:
        raise MedallionError("gold", "silver_missing", f"{silver_dir.as_posix()} tam bir Silver değil")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    content = (silver_dir / observations_name).read_bytes()
    recorded = (manifest.get("outputs") or {}).get(observations_name) or {}
    if sha256_bytes(content) != recorded.get("sha256"):
        raise MedallionError("gold", "silver_hash_mismatch", "Silver gözlemleri manifestle uyuşmuyor")
    try:
        rows = silver_observation_rows(observations_name, content)
    except TableReadError as exc:
        raise MedallionError("gold", "silver_unreadable", str(exc)) from exc
    if len(rows) != recorded.get("row_count"):
        raise MedallionError("gold", "silver_row_count", "Silver satır sayısı manifestle uyuşmuyor")
    return manifest, content, rows


def _decimal(raw: str, where: str) -> Decimal:
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise MedallionError("gold", "non_numeric_value", f"{where}: sayı değil ({raw!r})") from exc


def curate_calendar_month_mean(
    repo_root: Path,
    silver_dir: Path,
    *,
    window_start: str,
    window_end: str,
    places: str,
    value_column: str,
    dataset_path: str,
) -> GoldSnapshot:
    """Build one monthly Gold snapshot from a weekly Silver, or quarantine the attempt.

    `dataset_path` is where Gold lives under `data/curated/`, e.g.
    `evds/housing_loan_rate_monthly`; the Bronze ingest id is appended, so a new
    fetch is a new Gold directory and an old one is never rewritten.
    """

    repo_root = repo_root.resolve()
    manifest: dict[str, object] = {}
    silver_bytes = b""
    rows: list[dict[str, str]] = []
    ingest_id = silver_dir.name
    try:
        manifest, silver_bytes, rows = _read_silver(silver_dir)
        ingest_id = str((manifest.get("bronze") or {}).get("ingest_id") or ingest_id)
        if manifest.get("native_frequency") != "weekly":
            raise MedallionError(
                "gold", "wrong_frequency", f"{CALENDAR_MONTH_MEAN} yalnız haftalık Silver alır"
            )
        months = _months(window_start, window_end)
        first_day, last_day = f"{months[0]}-01", f"{months[-1]}-31"
        grouped: dict[str, list[Decimal]] = {month: [] for month in months}
        excluded: list[dict[str, str]] = []
        for row in rows:
            observed = row["period_end"]
            if not first_day <= observed <= last_day:
                excluded.append({"period_end": observed, "source_ref": row["source_ref"]})
                continue
            if row["value"] == "" or row["quality_status"] != "ok":
                raise MedallionError(
                    "gold", "missing_value_in_month",
                    f"{observed[:7]} ayında değeri olmayan gözlem var ({row['source_ref']}); "
                    "kısmi ay ortalaması yayımlanmaz",
                )
            grouped[observed[:7]].append(_decimal(row["value"], row["source_ref"]))
        empty = [month for month, values in grouped.items() if not values]
        if empty:
            raise MedallionError(
                "gold", "month_without_observation",
                f"Gözlemi olmayan aylar: {', '.join(empty[:6])}",
            )
    except MedallionError as exc:
        quarantine(
            repo_root,
            source=str((manifest.get("bronze") or {}).get("source") or "unknown"),
            ingest_id=ingest_id,
            stage="gold",
            error=exc,
            evidence={"silver_observations_sha256": sha256_bytes(silver_bytes) if silver_bytes else None},
        )
        raise

    quantum = Decimal(places)
    means = {
        month: (sum(values, Decimal(0)) / len(values)).quantize(quantum, rounding=ROUND_HALF_UP)
        for month, values in grouped.items()
    }
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["month", value_column])
    for month in months:
        writer.writerow([month, str(means[month])])
    observations_bytes = buffer.getvalue().encode("utf-8")
    quality = {
        "layer": "gold",
        "status": "pass",
        "row_count": len(months),
        "window": {"start": window_start, "end": window_end},
        "observations_per_month": {
            "min": min(len(values) for values in grouped.values()),
            "max": max(len(values) for values in grouped.values()),
        },
        "excluded_outside_window": len(excluded),
        "checks": [
            "silver_hash_matches_manifest",
            "window_applied_before_grouping",
            "every_month_has_observations",
            "no_missing_value_in_any_month",
            "decimal_round_half_up",
        ],
    }
    quality_bytes = canonical_json(quality)
    directory = repo_root / GOLD_ROOT / dataset_path / ingest_id
    gold_manifest = {
        "layer": "gold",
        "transform": CALENDAR_MONTH_MEAN,
        "series_id": manifest.get("series_id"),
        "value_column": value_column,
        "unit": manifest.get("unit"),
        "window": {"start": window_start, "end": window_end},
        "rounding": {"places": places, "mode": "ROUND_HALF_UP", "arithmetic": "decimal"},
        "month_assignment": "observation date (period_end, week_anchor=end)",
        "bronze": manifest.get("bronze"),
        "silver": {
            "path": silver_dir.resolve().relative_to(repo_root).as_posix(),
            "parser": manifest.get("parser"),
            "observations_sha256": sha256_bytes(silver_bytes),
            "row_count": len(rows),
        },
        "gold": {
            "observations_sha256": sha256_bytes(observations_bytes),
            "row_count": len(months),
            "quality_sha256": sha256_bytes(quality_bytes),
        },
        "excluded_observations": excluded,
    }
    checked = {"observations.csv": observations_bytes, "quality.json": quality_bytes}
    write_immutable(
        directory,
        {
            **checked,
            "gold_manifest.json": canonical_json(gold_manifest),
            "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
        },
        stage="gold",
    )
    return GoldSnapshot(
        directory=directory,
        observations_relative_path=(directory / "observations.csv").relative_to(repo_root).as_posix(),
        observations_sha256=sha256_bytes(observations_bytes),
        months=tuple(months),
        manifest=gold_manifest,
    )
