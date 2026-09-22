"""Command-line entry points for archiving BDDK/EVDS responses unchanged."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from calendar import monthrange
from datetime import datetime
from pathlib import Path

from .bddk import fetch_finturk_raw, fetch_monthly_raw, fetch_weekly_raw
from .evds import fetch_series_raw, sync_full_inventory
from .sync import completed_chunk_keys, iter_date_chunks, iter_month_chunks, pending_chunks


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
    if not (root / "config").is_dir() or not (root / "data").is_dir():
        raise argparse.ArgumentTypeError("Repo kökü config ve data içermelidir")
    return root


def _iso_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Tarih YYYY-MM-DD biçiminde olmalıdır") from exc


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="BDDK ve EVDS yanıtlarını değiştirmeden raw katmanına arşivle"
    )
    result.add_argument(
        "--repo-root", type=_repo_root, default=Path(__file__).resolve().parents[3]
    )
    commands = result.add_subparsers(dest="command", required=True)

    bddk = commands.add_parser("bddk-monthly", help="BDDK aylık rapor JSON'unu çek")
    bddk.add_argument("--dataset-id", default="housing_credit_monthly")
    bddk.add_argument("--start", type=_month, default=(2021, 1), metavar="YYYY-AA")
    bddk.add_argument("--end", type=_month, default=(2026, 6), metavar="YYYY-AA")
    bddk.add_argument("--item-column", default="1534")
    bddk.add_argument("--party", default="10001")
    bddk.add_argument("--period", default="1")
    bddk.add_argument("--currency", default="TL", choices=["TL", "USD"])
    bddk.add_argument("--chunk-months", type=int, default=0)
    bddk.add_argument("--resume", action="store_true")

    weekly = commands.add_parser("bddk-weekly", help="BDDK haftalık rapor HTML'ini çek")
    weekly.add_argument("--dataset-id", default="housing_credit_weekly")
    weekly.add_argument("--start", type=_iso_date, required=True, metavar="YYYY-MM-DD")
    weekly.add_argument("--end", type=_iso_date, required=True, metavar="YYYY-MM-DD")
    weekly.add_argument("--item-column", default="5687")
    weekly.add_argument("--party", default="10001")
    weekly.add_argument("--currency", default="TL", choices=["TL", "USD"])
    weekly.add_argument("--chunk-days", type=int, default=0)
    weekly.add_argument("--resume", action="store_true")

    finturk = commands.add_parser("bddk-finturk", help="FinTürk panel JSON'unu çek")
    finturk.add_argument("--dataset-id", required=True)
    finturk.add_argument("--table-id", required=True)
    finturk.add_argument("--period", required=True, metavar="YYYY-MM")
    finturk.add_argument("--party", default="10001")
    finturk.add_argument("--city", default="HEPSİ")

    evds = commands.add_parser("evds", help="EVDS3 serisini ham JSON olarak çek")
    evds.add_argument("--dataset-id", required=True)
    evds.add_argument("--series", action="append", required=True)
    evds.add_argument("--start", required=True, metavar="GG-AA-YYYY")
    evds.add_argument("--end", required=True, metavar="GG-AA-YYYY")
    evds.add_argument("--chunk-days", type=int, default=0)
    evds.add_argument("--resume", action="store_true")

    inventory = commands.add_parser("evds-inventory", help="EVDS tüm veri grubu/seri envanterini eşitle")
    inventory.add_argument("--dataset-id", default="evds_series_inventory")
    inventory.add_argument("--page-size", type=int, default=1000)
    inventory.add_argument("--no-resume", action="store_true")
    inventory.add_argument("--show-series", action="store_true")

    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    root = Path(args.repo_root).resolve()
    try:
        if args.command == "bddk-monthly":
            stored = _sync_bddk_monthly(root, args)
            _print_results(stored)
            return 0

        if args.command == "bddk-weekly":
            stored = _sync_bddk_weekly(root, args)
            _print_results(stored)
            return 0

        if args.command == "bddk-finturk":
            stored = fetch_finturk_raw(
                repo_root=root,
                dataset_id=args.dataset_id,
                table_id=args.table_id,
                period=args.period,
                party=args.party,
                city=args.city,
            )
            _print_result(stored)
            return 0

        if args.command == "evds-inventory":
            result = sync_full_inventory(
                repo_root=root,
                dataset_id=args.dataset_id,
                api_key=_resolve_api_key(),
                page_size=args.page_size,
                resume=not args.no_resume,
            )
            print(
                json.dumps(
                    {
                        "data_group_count": len(result.data_group_codes),
                        "series_count": len(result.series),
                        "new_page_count": len(result.pages),
                        "ingest_ids": [page.ingest_id for page in result.pages],
                        **(
                            {
                                "series": [
                                    {
                                        "code": series.code,
                                        "title": series.title,
                                        "data_group_code": series.data_group_code,
                                    }
                                    for series in result.series
                                ]
                            }
                            if args.show_series
                            else {}
                        ),
                    },
                    ensure_ascii=False,
                )
            )
            return 0

        stored = _sync_evds_series(root, args, _resolve_api_key())
        _print_results(stored)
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


def _print_results(stored: list) -> None:
    for item in stored:
        _print_result(item)


def _sync_bddk_monthly(root: Path, args) -> list:
    if args.chunk_months == 0:
        return [
            fetch_monthly_raw(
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
        ]
    chunks = list(
        iter_month_chunks(
            args.start[0], args.start[1], args.end[0], args.end[1], months_per_chunk=args.chunk_months
        )
    )
    completed = (
        completed_chunk_keys(root, source="bddk", family="monthly", dataset_id=args.dataset_id)
        if args.resume
        else set()
    )
    return [
        fetch_monthly_raw(
            repo_root=root,
            dataset_id=args.dataset_id,
            start_year=chunk.start_year,
            start_month=chunk.start_month,
            end_year=chunk.end_year,
            end_month=chunk.end_month,
            item_column=args.item_column,
            party=args.party,
            period=args.period,
            currency=args.currency,
            chunk_key=chunk.key,
        )
        for chunk in pending_chunks(chunks, completed)
    ]


def _sync_bddk_weekly(root: Path, args) -> list:
    if args.chunk_days == 0:
        return [
            fetch_weekly_raw(
                repo_root=root,
                dataset_id=args.dataset_id,
                start_date=args.start.date().isoformat(),
                end_date=args.end.date().isoformat(),
                item_column=args.item_column,
                party=args.party,
                currency=args.currency,
            )
        ]
    completed = (
        completed_chunk_keys(root, source="bddk", family="weekly", dataset_id=args.dataset_id)
        if args.resume
        else set()
    )
    return [
        fetch_weekly_raw(
            repo_root=root,
            dataset_id=args.dataset_id,
            start_date=chunk.start.isoformat(),
            end_date=chunk.end.isoformat(),
            item_column=args.item_column,
            party=args.party,
            currency=args.currency,
            chunk_key=chunk.key,
        )
        for chunk in pending_chunks(
            iter_date_chunks(args.start.date(), args.end.date(), days_per_chunk=args.chunk_days), completed
        )
    ]


def _sync_evds_series(root: Path, args, api_key: str) -> list:
    start = datetime.strptime(args.start, "%d-%m-%Y").date()
    end = datetime.strptime(args.end, "%d-%m-%Y").date()
    if args.chunk_days == 0:
        return [
            fetch_series_raw(
                repo_root=root,
                dataset_id=args.dataset_id,
                series=args.series,
                start_date=args.start,
                end_date=args.end,
                api_key=api_key,
            )
        ]
    completed = (
        completed_chunk_keys(root, source="evds", family=None, dataset_id=args.dataset_id)
        if args.resume
        else set()
    )
    return [
        fetch_series_raw(
            repo_root=root,
            dataset_id=args.dataset_id,
            series=args.series,
            start_date=chunk.start.strftime("%d-%m-%Y"),
            end_date=chunk.end.strftime("%d-%m-%Y"),
            api_key=api_key,
            chunk_key=chunk.key,
        )
        for chunk in pending_chunks(iter_date_chunks(start, end, days_per_chunk=args.chunk_days), completed)
    ]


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
