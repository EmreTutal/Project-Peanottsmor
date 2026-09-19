"""Independent Q17 checks on a published BDDK monthly web table.

These functions recompute from ``VerificationInput`` rows. They do not import
the recipe module or reuse its helpers.
"""

from __future__ import annotations

import re
from decimal import Decimal

from ....contracts.orchestration import VerificationCheck
from ....verification.base import VerificationInput, decimal_of, failed, month_range, passed

DOCUMENT_INTEGRITY_ID = "web_bddk.document_integrity"
PERIOD_CELLS_ID = "web_bddk.period_cells"
MEASURE_SEMANTICS_ID = "web_bddk.measure_semantics"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PERIOD_RE = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")
CELL_RE = re.compile(r"^[A-Z]+[1-9][0-9]*$")
ORIGINATION_TOKENS = (
    "kullandırım",
    "kullandirim",
    "origination",
    "originations",
    "yeni kullandir",
    "yeni kullandır",
    "flow_total",
    "new_lending",
)
SUM_TOKENS = ("toplam", "total", "sum", "yıllık", "yillik", "annual")


def verify_document_integrity(data: VerificationInput) -> VerificationCheck:
    """Document hash, https source, and a cell locator on every row."""

    rule = (
        "Belge sha256 kayıtlı olmalı, kaynak https olmalı ve her satırda "
        "çıkarım konumlayıcısı bulunmalı"
    )
    digest = data.evidence.get("document_sha256") or data.evidence.get("dataset_sha256")
    summary_digest = data.summary.get("sha256")
    if not isinstance(digest, str) or not SHA256_RE.match(digest):
        return failed(
            DOCUMENT_INTEGRITY_ID,
            rule,
            failure_code="document_integrity_failed",
            observed="document sha256 yok",
        )
    if isinstance(summary_digest, str) and summary_digest != digest:
        return failed(
            DOCUMENT_INTEGRITY_ID,
            rule,
            failure_code="document_integrity_failed",
            observed="özet ve kanıt hash'i uyuşmuyor",
        )
    if not data.sources:
        return failed(
            DOCUMENT_INTEGRITY_ID,
            rule,
            failure_code="document_integrity_failed",
            observed="https kaynak yok",
        )
    if any(not str(source).startswith("https://") for source in data.sources):
        return failed(
            DOCUMENT_INTEGRITY_ID,
            rule,
            failure_code="document_integrity_failed",
            observed="kaynak https değil",
        )

    missing_locators = 0
    for row in data.table_rows:
        locator = str(row.get("locator") or "")
        sheet, cell = _sheet_and_cell(row)
        if not locator or sheet is None or cell is None:
            missing_locators += 1
    if missing_locators:
        return failed(
            DOCUMENT_INTEGRITY_ID,
            rule,
            failure_code="document_integrity_failed",
            observed=f"{missing_locators} satırda konumlayıcı yok",
        )
    return passed(
        DOCUMENT_INTEGRITY_ID,
        rule,
        observed=f"{len(data.table_rows)} satır, https kaynak",
    )


def verify_period_cells(data: VerificationInput) -> VerificationCheck:
    """Twelve unique 2024 months, each with a sheet and cell."""

    rule = (
        "Tablo 2024 yılının on iki ayını tekrarsız taşımalı; her değerin "
        "sayfa ve hücre konumu olmalı"
    )
    expected = month_range("2024-01", "2024-12")
    periods: list[str] = []
    for index, row in enumerate(data.table_rows):
        period = _period_of(row)
        if period is None:
            return failed(
                PERIOD_CELLS_ID,
                rule,
                failure_code="extraction_schema_mismatch",
                observed=f"satır {index} dönemi okunamadı",
            )
        sheet, cell = _sheet_and_cell(row)
        if sheet is None or cell is None:
            return failed(
                PERIOD_CELLS_ID,
                rule,
                failure_code="extraction_schema_mismatch",
                observed=f"{period} için sayfa/hücre yok",
            )
        try:
            decimal_of(row.get("value"))
        except ValueError as exc:
            return failed(
                PERIOD_CELLS_ID,
                rule,
                failure_code="extraction_schema_mismatch",
                observed=str(exc),
            )
        periods.append(period)

    if len(periods) != len(set(periods)):
        repeated = next(period for period in periods if periods.count(period) > 1)
        return failed(
            PERIOD_CELLS_ID,
            rule,
            failure_code="extraction_schema_mismatch",
            observed=f"yinelenen dönem {repeated}",
        )
    if tuple(sorted(periods)) != expected:
        return failed(
            PERIOD_CELLS_ID,
            rule,
            failure_code="extraction_schema_mismatch",
            observed=f"{len(set(periods))} benzersiz ay, beklenen 12",
        )
    return passed(PERIOD_CELLS_ID, rule, observed="2024-01..2024-12")


def verify_measure_semantics(data: VerificationInput) -> VerificationCheck:
    """Stock source plus a flow request is a verified limitation, not an answer."""

    rule = (
        "Ay sonu stok bakiyesinden yeni kullandırım (akım) türetilmez; "
        "stoklar toplanmaz ve stok farkı origination diye sunulmaz"
    )
    source = str(data.summary.get("source_measure", "")).lower()
    requested = str(data.summary.get("requested_measure", "flow")).lower()
    row_measures = [str(row.get("measure_type", "")).lower() for row in data.table_rows]
    claims_flow = any(measure == "flow" for measure in row_measures)
    claims_originations = _claims_originations_or_sum(data)
    source_is_stock = source == "stock" or (
        row_measures and all(measure == "stock" for measure in row_measures)
    )

    if claims_originations or claims_flow or (source_is_stock and requested == "flow"):
        return failed(
            MEASURE_SEMANTICS_ID,
            rule,
            failure_code="data_limitation_stock_flow",
            observed="source=stock requested=flow",
        )
    if source == "flow" and requested == "flow":
        return failed(
            MEASURE_SEMANTICS_ID,
            rule,
            failure_code="data_limitation_stock_flow",
            observed="tablo akım/kullandırım iddia ediyor",
        )
    return passed(
        MEASURE_SEMANTICS_ID,
        rule,
        observed=f"source={source} requested={requested}",
    )


def _period_of(row: dict[str, object]) -> str | None:
    raw = row.get("period") or row.get("month_start")
    if not isinstance(raw, str) or not PERIOD_RE.match(raw[:7]):
        return None
    return raw[:7]


def _sheet_and_cell(row: dict[str, object]) -> tuple[str | None, str | None]:
    sheet = row.get("sheet")
    cell = row.get("cell")
    locator = str(row.get("locator") or "")
    if isinstance(sheet, str) and sheet and isinstance(cell, str) and CELL_RE.match(cell):
        return sheet, cell
    if "!" not in locator:
        return None, None
    located_sheet, located_cell = locator.split("!", 1)
    if CELL_RE.match(located_cell):
        return located_sheet or None, located_cell
    return None, None


def _claims_originations_or_sum(data: VerificationInput) -> bool:
    values: list[Decimal] = []
    for row in data.table_rows:
        blob = " ".join(f"{key} {value}" for key, value in row.items() if value is not None)
        lowered = blob.lower()
        if any(token in lowered for token in ORIGINATION_TOKENS):
            return True
        period = str(row.get("period") or "").lower()
        if any(token in period for token in SUM_TOKENS):
            return True
        try:
            values.append(decimal_of(row.get("value")))
        except ValueError:
            continue
    if len(values) >= 2:
        for index, value in enumerate(values):
            others = values[:index] + values[index + 1 :]
            if others and value == sum(others, Decimal("0")):
                return True
    return False

