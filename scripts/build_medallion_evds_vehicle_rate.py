"""Build the EVDS vehicle loan rate slice: TP.KTF11 Bronze → weekly Silver → monthly Gold.

A copy of `build_medallion_evds_rate.py` (the TP.KTF12 reference slice) with
only the identity constants changed, so `evds.vehicle_loan_rate` is produced by
exactly the rule `evds.housing_loan_rate` is registered with:
`calendar_month_mean@1` over the request window, two decimals, ROUND_HALF_UP.

Run after the Bronze pull:
    python -m peanottsmor.ingestion.cli evds --dataset-id evds_vehicle_loan_rate \\
        --series TP.KTF11 --start 01-01-2021 --end 30-06-2026
    python scripts/build_medallion_evds_vehicle_rate.py --ingest-id <id printed above>
    python scripts/build_catalog_bindings.py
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

SERIES_ID = "evds.vehicle_loan_rate"
SERIES_CODE = "TP.KTF11"
UNIT = "percent"
WINDOW = ("2021-01", "2026-06")
PLACES = "0.01"
VALUE_COLUMN = "vehicle_loan_rate_percent"
GOLD_DATASET_PATH = "evds/vehicle_loan_rate_monthly"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ingest-id", required=True)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
