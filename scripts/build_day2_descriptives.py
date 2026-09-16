"""Materialize D2-003 descriptive evidence and pre-model diagnostics."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from peanottsmor.analytics.day2_descriptives import materialize_day2_descriptives


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    now = datetime.now().astimezone()
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=now.strftime("%Y%m%dT%H%M%S"))
    parser.add_argument("--created-at", default=now.isoformat())
    parser.add_argument("--parent-feature-run-id", default="20260916T173242")
    args = parser.parse_args()
    outputs = materialize_day2_descriptives(
        ROOT,
        run_id=args.run_id,
        created_at=args.created_at,
        parent_feature_run_id=args.parent_feature_run_id,
    )
    print("PASS: D2-003 descriptive evidence materialized")
    for name, path in outputs.items():
        print(f"- {name}: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
