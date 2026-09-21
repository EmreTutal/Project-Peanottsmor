"""Check one declared source route against the live source, and record what came back.

`verified: true` in `config/catalog/source_routing.v1.json` is a claim that a
person confirmed the route's institution codes really are the series its name
promises. This script produces the evidence for that claim; it deliberately does
not make the claim itself. Flipping the flag stays a human edit, because the
failure this guards against -- an authoritative fetch of the wrong series,
published under a name that reads correctly -- is invisible to any check that
only asks whether bytes arrived.

Usage:

    python scripts/validate_source_route.py evds_commercial_loan_rate

Requires the source's credential in the environment (EVDS_API_KEY for EVDS) and
network access. The raw response lands under the ignored `data/` tree; the
record written here carries hashes and aggregates only, never a credential.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.catalog import CatalogError, load_source_routes  # noqa: E402
from peanottsmor.config.settings import load_dotenv  # noqa: E402
from peanottsmor.curation import CALENDAR_MONTH_MEAN, curate_calendar_month_mean  # noqa: E402
from peanottsmor.lakehouse import (  # noqa: E402
    LakehouseError,
    SourceFetchRequest,
    acquire_series,
    fetch_date_format,
    format_fetch_window,
    load_source_config,
)
from peanottsmor.web.fetch import redact_url_for_storage  # noqa: E402

RECORD_DIR = ROOT / "config" / "acceptance"


def _coverage(repo_root: Path, directory_relative_path: str) -> tuple[str, str]:
    """First and last observed month, read off the Silver file itself."""

    path = repo_root / directory_relative_path / "observations.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        months = sorted(
            str(row["period_start"])[:7]
            for row in csv.DictReader(handle)
            if row.get("period_start")
        )
    if not months:
        raise LakehouseError("data_precondition_failed", "Silver dosyasında gözlem yok")
    return months[0], months[-1]


def validate(repo_root: Path, route_id: str) -> dict[str, object]:
    # The EVDS adapter takes its key from the environment (`ingestion/evds.py`),
    # and the rest of the product reads `.env` before looking there. Without
    # this line the script would refuse a key the app itself would have found.
    load_dotenv(repo_root)

    routes = {route.route_id: route for route in load_source_routes(repo_root)}
    route = routes.get(route_id)
    if route is None:
        raise CatalogError(f"Bilinmeyen rota: {route_id!r}")

    source_config = load_source_config(repo_root, route.source_id)
    start_date, end_date = format_fetch_window(
        route.fetch_start_month,
        route.fetch_end_month,
        fetch_date_format(source_config, route.source_id),
        route.source_id,
    )
    # `confirmed=True` is the operator running this script on purpose. It is
    # not the agent's approval path and grants nothing to any later run.
    acquisition = acquire_series(
        repo_root,
        SourceFetchRequest(
            source_id=route.source_id,
            dataset_id=route.dataset_id,
            series_id=route.target_series_id,
            series_codes=route.series_codes,
            start_date=start_date,
            end_date=end_date,
            unit=route.unit,
            # The source's own frequency, exactly as the ingest path sends it.
            # Asking the parser to read a weekly file as monthly is what this
            # script exists to catch, not something it should do itself.
            frequency=route.source_frequency,
            confirmed=True,
        ),
    )

    silver = acquisition.silver_ref
    quality = acquisition.quality_report

    # Where the route declares a curation, run it: the thing being validated is
    # the file the catalog would actually read, not the Silver behind it.
    curated_months: tuple[str, ...] = ()
    if route.needs_curation:
        gold = curate_calendar_month_mean(
            repo_root,
            repo_root / silver.directory_relative_path,
            window_start=route.fetch_start_month,
            window_end=route.fetch_end_month,
            places=route.decimal_places,
            value_column="value",
            dataset_path=f"{route.source_id}/{route.target_series_id.replace('.', '_')}",
        )
        curated_months = gold.months
        coverage_start, coverage_end = gold.months[0], gold.months[-1]
    else:
        coverage_start, coverage_end = _coverage(
            repo_root, silver.directory_relative_path
        )

    failures: list[str] = []
    if silver.frequency is not route.source_frequency:
        failures.append(
            f"kaynak frekansı uyuşmuyor: beklenen {route.source_frequency.value}, "
            f"gelen {silver.frequency.value}"
        )
    if silver.row_count <= 0:
        failures.append("gözlem yok")
    if coverage_start > route.fetch_start_month:
        failures.append(
            f"kapsam geç başlıyor: {coverage_start} > {route.fetch_start_month}"
        )
    if coverage_end < route.fetch_end_month:
        failures.append(f"kapsam erken bitiyor: {coverage_end} < {route.fetch_end_month}")
    if quality.status not in {"pass", "ok"}:
        failures.append(f"kalite kapısı: {quality.status}")

    return {
        "route_id": route.route_id,
        "source_id": route.source_id,
        "dataset_id": route.dataset_id,
        "series_codes": list(route.series_codes),
        "declared_series_name": route.series_name,
        "declared_unit": route.unit,
        "requested_window": {
            "start_month": route.fetch_start_month,
            "end_month": route.fetch_end_month,
        },
        "request_url": redact_url_for_storage(acquisition.bronze_ref.request_url),
        "raw_sha256": acquisition.bronze_ref.raw_sha256,
        "observations_sha256": silver.observations_sha256,
        # Where to look to check the numbers by eye. Both live under the
        # ignored `data/` tree; only these paths are recorded, not the values.
        "raw_path": acquisition.bronze_ref.raw_path,
        "silver_path": f"{silver.directory_relative_path}/observations.csv",
        "row_count": silver.row_count,
        "coverage": {"start": coverage_start, "end": coverage_end},
        "native_frequency": silver.frequency.value,
        "target_frequency": route.target_frequency.value,
        "aggregation_rule": route.aggregation_rule,
        "curation_rule": CALENDAR_MONTH_MEAN if route.needs_curation else "",
        "curated_month_count": len(curated_months),
        "quality": {
            "status": quality.status,
            "total_observations": quality.total_observations,
            "missing_count": quality.missing_count,
            "duplicate_count": quality.duplicate_count,
            "suspect_count": quality.suspect_count,
        },
        "checked_at": datetime.now(UTC).isoformat(),
        "verdict": "pass" if not failures else "fail",
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "route_id", help="config/catalog/source_routing.v1.json içindeki route_id"
    )
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument(
        "--record",
        type=Path,
        default=None,
        help="varsayılan: config/acceptance/ROUTE_<route_id>.json",
    )
    args = parser.parse_args()

    try:
        record = validate(args.repo_root.resolve(), args.route_id)
    except (CatalogError, LakehouseError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2

    destination = args.record or (RECORD_DIR / f"ROUTE_{args.route_id}.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True))
    print(f"\nKanıt yazıldı: {destination}")

    if record["verdict"] != "pass":
        print("\nSONUÇ: FAIL -- verified alanı false kalmalı.", file=sys.stderr)
        return 1

    print(
        "\nSONUÇ: PASS. Dönen serinin gerçekten "
        f"{record['declared_series_name']!r} olduğunu gözle doğruladıysan "
        "source_routing.v1.json içinde bu rotanın verified alanını true yap ve "
        "_verification_note alanını bu kanıt dosyasına işaret ettir."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
