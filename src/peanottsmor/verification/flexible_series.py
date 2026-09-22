"""Independent checks for the bounded C+ table builders."""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..catalog import load_catalog
from ..catalog.repo_resolve import resolve_for_repo
from ..lakehouse import build_series_table, load_datasets
from .base import VerificationInput, failed, not_testable, passed


REGISTERED_ID = "flexible_series.registered_table"
EXTERNAL_ID = "flexible_series.external_table"
FAILURE_CODE = "flexible_series_verification_failed"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _decimal(value: object) -> Decimal:
    return Decimal(str(value))


def verify_registered_table(data: VerificationInput):
    rule = "Sorgu ifadeleri katalogda tekil çözülmeli ve yayımlanan tablo lakehouse ile aynı olmalı"
    raw_queries = data.arguments.get("series_queries")
    start = data.arguments.get("start_month")
    end = data.arguments.get("end_month")
    if not isinstance(raw_queries, (list, tuple)) or not isinstance(start, str) or not isinstance(end, str):
        return not_testable(
            REGISTERED_ID, rule, failure_code=FAILURE_CODE, observed="argümanlar okunamadı"
        )
    catalog = load_catalog((data.repo_root or _REPO_ROOT))
    resolutions = [
        resolve_for_repo(
            str(query),
            catalog=catalog,
            period=(start, end),
            repo_root=data.repo_root or _REPO_ROOT,
        )
        for query in raw_queries
    ]
    if any(item.verdict != "exact" for item in resolutions):
        return failed(
            REGISTERED_ID, rule, failure_code=FAILURE_CODE, observed="tekil katalog eşleşmesi yok"
        )
    series_ids = tuple(dict.fromkeys(str(item.series_id) for item in resolutions))
    expected = build_series_table(
        series_ids,
        catalog=catalog,
        repo_root=(data.repo_root or _REPO_ROOT),
        start_period=start,
        end_period=end,
    )
    columns = [column.name for column in expected.columns]
    expected_rows = [
        {"month_start": str(row[expected.period_column])[:7], **{
            column: row.get(column) for column in columns
        }}
        for row in expected.rows
    ]
    try:
        same = len(expected_rows) == len(data.table_rows) and all(
            left["month_start"] == right.get("month_start")
            and all(_decimal(left[column]) == _decimal(right.get(column)) for column in columns)
            for left, right in zip(expected_rows, data.table_rows, strict=True)
        )
    except (InvalidOperation, TypeError, ValueError):
        same = False
    snapshots = load_datasets((data.repo_root or _REPO_ROOT))
    bound = sorted(
        {
            f"{column.dataset_id}:{snapshots[column.dataset_id].sha256}"
            for column in expected.columns
        }
    )
    expected_hash = hashlib.sha256(
        json.dumps(bound, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    if not same or data.evidence.get("dataset_sha256") != expected_hash:
        return failed(
            REGISTERED_ID, rule, failure_code=FAILURE_CODE, observed="tablo veya kaynak hash'i uyuşmuyor"
        )
    return passed(REGISTERED_ID, rule, observed=f"{len(expected_rows)} satır, {len(columns)} seri")


def verify_external_table(data: VerificationInput):
    rule = "Dış seri tablosu onaylı semantik, kaynak hash'i ve konumlu gözlemlerle birebir bağlı olmalı"
    observations = data.evidence.get("extracted_observations")
    runtime_series = data.evidence.get("runtime_series")
    runtime_columns = data.evidence.get("runtime_column_semantics")
    if not isinstance(observations, (list, tuple)) or not isinstance(runtime_series, (list, tuple)):
        return not_testable(
            EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="çıkartım kanıtı okunamadı"
        )
    if len(runtime_series) != 1 or not isinstance(runtime_series[0], dict):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="tek runtime seri yok")
    record = runtime_series[0]
    if (
        record.get("confirmed") is not True
        or record.get("status") != "ready"
        or not str(record.get("source_url", "")).startswith("https://")
        or not _SHA256.fullmatch(str(record.get("source_sha256", "")))
    ):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="runtime kaynak bağı geçersiz")
    if not isinstance(runtime_columns, dict) or len(runtime_columns) != 1:
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="kolon semantiği yok")
    column, semantics = next(iter(runtime_columns.items()))
    if not isinstance(semantics, dict) or semantics.get("series_id") != record.get("series_id"):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="seri/kolon bağı uyuşmuyor")
    labels = data.evidence.get("extraction_labels")
    if (
        data.arguments.get("confirmed") is not True
        or semantics.get("unit") != data.arguments.get("unit")
        or semantics.get("stock_or_flow") != data.arguments.get("measure_type")
        or record.get("source_url") not in data.sources
        or not isinstance(labels, dict)
        or labels.get("period") != data.arguments.get("period_label")
        or labels.get("value") != data.arguments.get("value_label")
    ):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="onaylı semantik/etiket bağı uyuşmuyor")
    expected = []
    try:
        for item in observations:
            if not isinstance(item, dict) or not str(item.get("locator", "")).strip():
                raise ValueError
            expected.append((str(item["period"]), _decimal(item["value"])))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="gözlemler okunamadı")
    if not expected or expected != sorted(expected):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="tablo çıkartım kanıtıyla uyuşmuyor")
    if record.get("coverage_start") != expected[0][0] or record.get("coverage_end") != expected[-1][0]:
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="kapsam uyuşmuyor")

    external_by_month = dict(expected)
    raw_queries = data.arguments.get("comparison_series_queries", ())
    if not isinstance(raw_queries, (list, tuple)):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="karşılaştırma sorguları okunamadı")
    comparison_ids: tuple[str, ...] = ()
    comparison_columns: list[str] = []
    comparison_by_month: dict[str, dict[str, object]] = {}
    dataset_hash = str(record["source_sha256"])
    if raw_queries:
        catalog = load_catalog((data.repo_root or _REPO_ROOT))
        resolutions = [
            resolve_for_repo(
                str(query),
                catalog=catalog,
                period=(expected[0][0], expected[-1][0]),
                repo_root=data.repo_root or _REPO_ROOT,
            )
            for query in raw_queries
        ]
        if any(item.verdict != "exact" for item in resolutions):
            return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="karşılaştırma serisi tekil değil")
        comparison_ids = tuple(dict.fromkeys(str(item.series_id) for item in resolutions))
        table = build_series_table(
            comparison_ids,
            catalog=catalog,
            repo_root=(data.repo_root or _REPO_ROOT),
            start_period=expected[0][0],
            end_period=expected[-1][0],
        )
        comparison_columns = [item.name for item in table.columns]
        comparison_by_month = {
            str(row[table.period_column])[:7]: {
                name: row.get(name) for name in comparison_columns
            }
            for row in table.rows
        }
        snapshots = load_datasets((data.repo_root or _REPO_ROOT))
        tokens = sorted(
            {
                f"external:{record['source_sha256']}",
                *(
                    f"{item.dataset_id}:{snapshots[item.dataset_id].sha256}"
                    for item in table.columns
                ),
            }
        )
        dataset_hash = hashlib.sha256(
            json.dumps(tokens, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        ).hexdigest()
    if data.evidence.get("dataset_sha256") != dataset_hash:
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="birleşik veri hash'i uyuşmuyor")
    if data.evidence.get("series_ids") != [record.get("series_id"), *comparison_ids]:
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="seri listesi uyuşmuyor")

    months = sorted(set(external_by_month) | set(comparison_by_month))
    if len(months) != len(data.table_rows):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="tablo ay sayısı uyuşmuyor")
    try:
        for month, row in zip(months, data.table_rows, strict=True):
            if row.get("month_start") != month:
                raise ValueError
            external = row.get(str(column))
            expected_external = external_by_month.get(month)
            if (external is None) != (expected_external is None):
                raise ValueError
            if external is not None and _decimal(external) != expected_external:
                raise ValueError
            for name in comparison_columns:
                actual = row.get(name)
                wanted = comparison_by_month.get(month, {}).get(name)
                if (actual is None) != (wanted is None):
                    raise ValueError
                if actual is not None and _decimal(actual) != _decimal(wanted):
                    raise ValueError
    except (InvalidOperation, TypeError, ValueError):
        return failed(EXTERNAL_ID, rule, failure_code=FAILURE_CODE, observed="birleşik tablo yeniden üretilemedi")
    return passed(
        EXTERNAL_ID,
        rule,
        observed=f"{len(expected)} dış gözlem, {len(comparison_columns)} katalog serisi",
    )
