"""Command-line entry points for the first BDDK/EVDS raw data slice."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from calendar import monthrange
from pathlib import Path

from .bddk import fetch_monthly_raw
from .evds import fetch_series_raw


def _month(value: str) -> tuple[int, int]:
    try:
        year_text, month_text = value.split("-", 1)
        year, month = int(year_text), int(month_text)
        monthrange(year, month)
        return year, month
    except (ValueError, TypeError) as exc:
        raise argparse.ArgumentTypeError("Ay YYYY-AA biçiminde olmalıdır") from exc


def _repo_root(value: str) -> Path:
    root = Path(value).resolve()
    if not (root / "config" / "sources").is_dir() or not (root / "data").is_dir():
        raise argparse.ArgumentTypeError("Repo kökü config/sources ve data içermelidir")
    return root


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="BDDK ve EVDS yanıtlarını değiştirmeden raw katmanına arşivle"
    )
    result.add_argument("--repo-root", type=_repo_root, default=Path.cwd())
    commands = result.add_subparsers(dest="command", required=True)

    bddk = commands.add_parser("bddk-monthly", help="BDDK aylık rapor JSON'unu çek")
    bddk.add_argument("--dataset-id", default="housing_credit_monthly")
    bddk.add_argument("--start", type=_month, default=(2021, 8), metavar="YYYY-AA")
    bddk.add_argument("--end", type=_month, default=(2026, 7), metavar="YYYY-AA")
    bddk.add_argument("--item-column", default="1534")
    bddk.add_argument("--party", default="10001")
    bddk.add_argument("--period", default="1")
    bddk.add_argument("--currency", default="TL", choices=["TL", "USD"])

    evds = commands.add_parser("evds", help="EVDS3 serisini ham JSON olarak çek")
    evds.add_argument("--dataset-id", required=True)
    evds.add_argument("--series", action="append", required=True)
    evds.add_argument("--start", required=True, metavar="GG-AA-YYYY")
    evds.add_argument("--end", required=True, metavar="GG-AA-YYYY")

    first = commands.add_parser(
        "first-slice", help="İlk konut örneği için BDDK bakiye + EVDS faiz verisini çek"
    )
    first.add_argument("--start", type=_month, default=(2021, 8), metavar="YYYY-AA")
    first.add_argument("--end", type=_month, default=(2026, 7), metavar="YYYY-AA")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    root = Path(args.repo_root).resolve()
    try:
        if args.command == "bddk-monthly":
            stored = fetch_monthly_raw(
                repo_root=root,
                dataset_id=args.dataset_id,
                start_year=args.start[0],
                start_month=args.start[1],
                end_year=args.end[0],
                end_month=args.end[1],
                item_column=args.item_column,
                party=args.party,
                period=args.period,
                currency=args.currency,
            )
            _print_result(stored)
            return 0

        if args.command == "evds":
            api_key = _resolve_api_key()
            stored = fetch_series_raw(
                repo_root=root,
                dataset_id=args.dataset_id,
                series=args.series,
                start_date=args.start,
                end_date=args.end,
                api_key=api_key,
            )
            _print_result(stored)
            return 0

        api_key = _resolve_api_key()
        config = json.loads(
            (root / "config" / "metrics" / "housing_first_slice.json").read_text(
                encoding="utf-8"
            )
        )
        bddk = config["bddk"]
        stored = fetch_monthly_raw(
            repo_root=root,
            dataset_id=bddk["dataset_id"],
            start_year=args.start[0],
            start_month=args.start[1],
            end_year=args.end[0],
            end_month=args.end[1],
            item_column=bddk["column_selector"],
            party=bddk["party"],
            period=bddk["period"],
            currency=bddk["currency"],
        )
        _print_result(stored)
        start_date = f"01-{args.start[1]:02d}-{args.start[0]}"
        end_day = monthrange(args.end[0], args.end[1])[1]
        end_date = f"{end_day:02d}-{args.end[1]:02d}-{args.end[0]}"
        for metric in config["evds"]:
            if not metric.get("ingest_in_first_slice", False):
                continue
            stored = fetch_series_raw(
                repo_root=root,
                dataset_id=metric["dataset_id"],
                series=[metric["series_code"]],
                start_date=start_date,
                end_date=end_date,
                api_key=api_key,
            )
            _print_result(stored)
        return 0
    except Exception as exc:  # CLI boundary: return a concise, non-secret error.
        print(f"HATA: {exc}", file=sys.stderr)
        return 1


def _print_result(stored) -> None:
    print(
        json.dumps(
            {
                "ingest_id": stored.ingest_id,
                "raw_path": str(stored.raw_path),
                "manifest_path": str(stored.manifest_path),
                "sha256": stored.sha256,
                "size_bytes": stored.size_bytes,
            },
            ensure_ascii=False,
        )
    )


def _resolve_api_key() -> str:
    api_key = os.environ.get("EVDS_API_KEY")
    if api_key:
        return api_key
    if not sys.stdin.isatty():
        raise RuntimeError(
            "EVDS_API_KEY tanımlı değil. Etkileşimsiz çalıştırmada ortam değişkeni gerekir."
        )
    api_key = getpass.getpass("EVDS API anahtarı (ekranda görünmez): ").strip()
    if not api_key:
        raise RuntimeError("EVDS API anahtarı boş olamaz")
    return api_key


if __name__ == "__main__":
    raise SystemExit(main())
