"""Build the reference medallion slice: EVDS TP.KTF12 Bronze → Silver → Gold.

The first real source taken through all three layers, and the one later sources
copy. Every choice is a constant here, next to the reason it has:

* the Bronze is one completed ingestion, named by id (its manifest carries the
  raw payload's SHA-256), not a path;
* Silver keeps the weekly native frequency;
* Gold is `calendar_month_mean@1` over the D02 request window, two decimals,
  ROUND_HALF_UP -- the rule `evds.housing_loan_rate` is registered with.

Run again on the same Bronze and it reproduces the same bytes; run it on a
different Bronze and it writes a new Silver and a new Gold beside the old ones.
Afterwards run `scripts/build_catalog_bindings.py` if the Gold path changed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.contracts import Frequency  # noqa: E402
from peanottsmor.curation import curate_calendar_month_mean  # noqa: E402
from peanottsmor.normalization.materialize import materialize_evds_silver  # noqa: E402

#: The reviewed TP.KTF12 ingestion this Gold slice is rebuilt from; its raw
#: bytes and checksums live under `data/raw/evds/<this id>/`.
INGEST_ID = "20260915T130224Z_1d809b37"
SERIES_ID = "evds.housing_loan_rate"
SERIES_CODE = "TP.KTF12"
UNIT = "percent"
WINDOW = ("2021-01", "2026-06")
PLACES = "0.01"
VALUE_COLUMN = "housing_loan_rate_percent"
GOLD_DATASET_PATH = "evds/housing_loan_rate_monthly"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ingest-id", default=INGEST_ID)
    args = parser.parse_args(argv)

    silver = materialize_evds_silver(
        ROOT,
        args.ingest_id,
        series_id=SERIES_ID,
        series_code=SERIES_CODE,
        unit=UNIT,
        frequency=Frequency.WEEKLY,
    )
    gold = curate_calendar_month_mean(
        ROOT,
        silver.directory,
        window_start=WINDOW[0],
        window_end=WINDOW[1],
        places=PLACES,
        value_column=VALUE_COLUMN,
        dataset_path=GOLD_DATASET_PATH,
    )
    bronze = silver.manifest["bronze"]
    print(f"Bronze  {bronze['raw_sha256']}  {bronze['raw_path']}")
    print(f"Silver  {silver.observations_sha256}  {silver.row_count} haftalık gözlem")
    print(
        f"Gold    {gold.observations_sha256}  {len(gold.months)} ay "
        f"({gold.months[0]}..{gold.months[-1]})  {gold.observations_relative_path}"
    )
    excluded = gold.manifest["excluded_observations"]
    if excluded:
        print("Pencere dışı (Silver'da, Gold'da yok): " + ", ".join(
            item["period_end"] for item in excluded
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
