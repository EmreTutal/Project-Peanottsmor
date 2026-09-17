"""Independently validate the materialized Day 2 feature mart."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from peanottsmor.verification.day2_features import verify_materialized_day2_features


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    report = verify_materialized_day2_features(ROOT, run_id=args.run_id)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
