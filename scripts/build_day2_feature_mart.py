"""Materialize the locked Day 2 plan's leakage-safe feature mart."""

from __future__ import annotations

import argparse
from pathlib import Path

from peanottsmor.analytics.day2_features import default_run_identity, materialize_day2_features


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    default_run_id, default_created_at = default_run_identity()
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=default_run_id)
    parser.add_argument("--created-at", default=default_created_at)
    args = parser.parse_args()
    outputs = materialize_day2_features(
        ROOT,
        run_id=args.run_id,
        created_at=args.created_at,
    )
    print("PASS: Day 2 feature mart materialized")
    for name, path in outputs.items():
        print(f"- {name}: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
