"""Measure core-data coverage from the currently published catalog.

Usage:
    .venv/bin/python scripts/measure_coverage.py          # inspect
    .venv/bin/python scripts/measure_coverage.py --apply  # update coverage config
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path("config") / "data" / "coverage.v1.json"
CORE_FAMILIES = {
    ("bddk", "monthly"),
    ("bddk", "weekly"),
    ("bddk", "finturk"),
    ("evds", "series"),
}


def _family(series_id: str, source: str) -> str | None:
    if source == "evds" and series_id.startswith("evds."):
        return "series"
    if source == "bddk":
        parts = series_id.split(".")
        if len(parts) > 1 and parts[0] == "bddk" and parts[1] in {
            "monthly", "weekly", "finturk",
        }:
            return parts[1]
    return None


def _is_non_null(value: object) -> bool:
    return value is not None and value != ""


def measure_coverage(repo_root: Path) -> dict[tuple[str, str], dict[str, object]]:
    """Return publishable counts and observation windows for every core family.

    Each physical Parquet is scanned at most once.  This matters because EVDS
    exposes many logical series through one datagroup file; iterating logical
    datasets would re-read the same bytes thousands of times.
    """

    from peanottsmor.catalog import load_catalog
    from peanottsmor.lakehouse import filter_rows, load_bindings, load_datasets, read_dataset

    repo_root = repo_root.resolve()
    catalog = load_catalog(repo_root)
    bindings = load_bindings(repo_root)
    datasets = load_datasets(repo_root)
    groups: dict[tuple[str, str], list[object]] = {key: [] for key in CORE_FAMILIES}
    for meta in catalog:
        family = _family(meta.series_id, meta.source)
        key = (meta.source, family) if family else None
        if key in groups:
            groups[key].append(meta)

    measurements: dict[tuple[str, str], dict[str, object]] = {}
    for key, series in groups.items():
        # A pre-existing blocked catalogue definition may intentionally have
        # no dataset yet.  It is discoverable metadata, not an admitted core
        # observation series, so it must not make this data measurement fail.
        # A ready series is different: that would violate the binding gate.
        for item in series:
            if item.status.value == "ready" and item.series_id not in bindings:
                raise ValueError(f"{item.series_id}: ready core series has no binding")
        admitted = [item for item in series if item.series_id in bindings]
        ready = [item for item in admitted if item.status.value == "ready"]
        needs_review = [item for item in admitted if item.status.value == "needs_definition_check"]
        selected = {item.series_id for item in (*ready, *needs_review)}
        parquet_to_series: dict[Path, set[str]] = {}
        csv_series: list[tuple[str, object, object]] = []
        for series_id in selected:
            binding = bindings.get(series_id)
            if binding is None:
                raise ValueError(f"{series_id}: published core series has no binding")
            dataset = datasets.get(binding.dataset_id)
            if dataset is None:
                raise ValueError(f"{series_id}: binding dataset is absent")
            path = repo_root / dataset.relative_path
            if path.suffix == ".parquet":
                parquet_to_series.setdefault(path, set()).add(binding.row_filter_value or series_id)
            else:
                csv_series.append((series_id, binding, dataset))

        non_null = 0
        first_period: str | None = None
        last_period: str | None = None
        for path, selection in sorted(parquet_to_series.items()):
            try:
                parquet = pq.ParquetFile(path)
            except (OSError, ValueError) as exc:
                raise ValueError(f"Parquet okunamadı: {path}") from exc
            columns = set(parquet.schema_arrow.names)
            requested = ["period_end", "value"]
            if "series_id" in columns:
                requested.insert(0, "series_id")
            elif len(selection) != 1:
                raise ValueError(f"Çok seri için series_id sütunu yok: {path}")
            for batch in parquet.iter_batches(columns=requested):
                rows = batch.to_pylist()
                for row in rows:
                    if (
                        "series_id" in columns
                        and row.get("series_id") not in selection
                    ) or not _is_non_null(row.get("value")):
                        continue
                    period = str(row.get("period_end") or "")
                    if not period:
                        raise ValueError(f"period_end boş: {path}")
                    non_null += 1
                    first_period = period if first_period is None or period < first_period else first_period
                    last_period = period if last_period is None or period > last_period else last_period
        for series_id, binding, dataset in csv_series:
            try:
                rows = filter_rows(
                    read_dataset(repo_root, dataset),
                    binding.row_filter_column,
                    binding.row_filter_value,
                )
            except Exception as exc:
                raise ValueError(f"{series_id}: kayıtlı CSV okunamadı") from exc
            for row, period in zip(rows.rows, rows.periods, strict=True):
                if not _is_non_null(row.get(binding.column)):
                    continue
                non_null += 1
                first_period = period if first_period is None or period < first_period else first_period
                last_period = period if last_period is None or period > last_period else last_period
        measurements[key] = {
            "catalog_ready_series": len(ready),
            "catalog_needs_review_series": len(needs_review),
            "catalog_eligible_series": len(selected),
            "non_null_observations": non_null,
            "real_published_window": (
                {"start": first_period, "end": last_period} if first_period is not None else None
            ),
        }
    return measurements


def update_coverage_config(
    repo_root: Path, measurements: dict[tuple[str, str], dict[str, object]], *, measured_at: date
) -> dict[str, object]:
    """Merge measured catalog fields into the checked-in coverage contract."""

    path = repo_root / CONFIG_PATH
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Kapsam yapılandırması okunamadı: {path}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("sources"), list):
        raise ValueError("Kapsam yapılandırmasında sources listesi yok")
    for source in document["sources"]:
        if not isinstance(source, dict):
            continue
        key = (str(source.get("source_id") or ""), str(source.get("family") or ""))
        measured = measurements.get(key)
        if measured is None:
            continue
        current = source.get("measured")
        if not isinstance(current, dict):
            current = {}
            source["measured"] = current
        current.update(measured)
        source["real_published_window"] = measured["real_published_window"]
        status = source.get("status")
        if not isinstance(status, dict):
            status = {}
            source["status"] = status
        eligible = int(measured["catalog_eligible_series"])
        ready = int(measured["catalog_ready_series"])
        status["analysis_ready"] = "live_complete" if eligible and ready == eligible else "live_partial"
        if key == ("bddk", "monthly"):
            quality_root = repo_root / "data" / "normalized" / "bddk" / "monthly_backfill"
            refused = 0
            silver_series = 0
            for quality_path in quality_root.glob("**/quality.json"):
                try:
                    quality = json.loads(quality_path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"Kalite raporu okunamadı: {quality_path}") from exc
                if isinstance(quality, dict):
                    silver_series += 1
                    if quality.get("status") not in {"pass", "ok"}:
                        refused += 1
            current["silver_series"] = silver_series
            current["quality_refused_series"] = refused
            current["measurement_status"] = "measured_from_silver_quality_reports"
    document["measured_at"] = measured_at.isoformat()
    return document


def _replace(path: Path, content: bytes) -> None:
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
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    try:
        repo_root = args.repo_root.resolve()
        measurements = measure_coverage(repo_root)
        output: dict[str, object] = {
            "mode": "apply" if args.apply else "dry_run",
            "measured_at": args.date.isoformat(),
            "families": {f"{source}.{family}": values for (source, family), values in sorted(measurements.items())},
        }
        if args.apply:
            document = update_coverage_config(repo_root, measurements, measured_at=args.date)
            _replace(
                repo_root / CONFIG_PATH,
                (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
