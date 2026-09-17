"""Q19 extractor: two total-credit stock values from OCR, by registered patterns.

The OCR payload is data. Imperative sentences in the text are not actions, and
unbound numbers are not values. Percent change is never read from the model.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal

from ...contracts import (
    ArtifactRef,
    ExtractedValue,
    MeasureType,
    ScriptRef,
    SourceLocation,
    WebDataset,
)
from ..errors import WebError
from ..ocr import (
    hash_normalized_ocr_text,
    hash_ocr_payload,
    regions_from_ocr_layout,
    strip_ocr_layout_tokens,
)
from ..parsers import ParsedDocument
from .base import Extractor, ExtractorSpec

SCRIPT_REF = ScriptRef(script_id="ocr_credit", version="1.0.0")
SCHEMA_ID = "web.ocr_credit.v1"
FIELD_ID = "total_credit"
LABEL = "Toplam kredi"
UNIT_RAW = "milyon TL"
UNIT_NORMALIZED = "TRY_million"
REQUIRED_PERIODS = ("2025-12", "2026-06")

_LABEL_RE = re.compile(r"toplam\s+kredi", re.IGNORECASE)
_UNIT_RE = re.compile(r"milyon\s+tl", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d{6,})")
_PERIOD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "2025-12",
        re.compile(r"2025\s*-\s*12|2025\s+Aral[iıIİ]k", re.IGNORECASE),
    ),
    (
        "2026-06",
        re.compile(r"2026\s*-\s*0?6|2026\s+Haziran", re.IGNORECASE),
    ),
)


def normalize_ocr_text(text: str) -> str:
    return " ".join(text.split())


def fingerprint_ocr(
    parsed: ParsedDocument,
) -> dict[str, str]:
    """Raw OCR payload hash and normalized-text hash, kept as distinct fields."""

    layout = parsed.metadata.get("ocr_layout")
    if isinstance(layout, Mapping):
        raw_hash = hash_ocr_payload(layout)
    else:
        raw_hash = hash_ocr_payload(parsed.text)
    return {
        "ocr_raw_sha256": raw_hash,
        "ocr_normalized_sha256": hash_normalized_ocr_text(normalize_ocr_text(parsed.text)),
    }


def parse_tr_grouped_int(raw: str) -> Decimal:
    digits = raw.replace(".", "")
    if not digits.isdigit():
        raise WebError("value_invalid", "Çıkarılan değer sayısal değil")
    return Decimal(digits)


class OcrCreditExtractor(Extractor):
    spec = ExtractorSpec(
        script_ref=SCRIPT_REF,
        accepted_kinds=frozenset({"image", "text"}),
        accepted_media_types=frozenset(
            {
                "image/png",
                "image/jpeg",
                "image/gif",
                "image/webp",
                "image/tiff",
                "text/plain",
            }
        ),
        schema_id=SCHEMA_ID,
        expected_fields=(),
        source_policy_id=None,
        min_rows=2,
        max_rows=2,
        verifier_ids=(
            "web_ocr.document_integrity",
            "web_ocr.labels_periods_units",
            "web_ocr.lakehouse_reconciliation",
            "web_ocr.percent_change_recomputed",
        ),
    )

    def _extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        fingerprint_ocr(parsed)
        text = strip_ocr_layout_tokens(parsed.text)
        if not _LABEL_RE.search(text):
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen etiketler bulunamadı",
            )
        if not _UNIT_RE.search(text):
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen birim bulunamadı",
            )

        layout = parsed.metadata.get("ocr_layout")
        regions = ()
        if isinstance(layout, Mapping):
            regions = regions_from_ocr_layout(layout)
        elif isinstance(parsed.metadata.get("tokens"), list) or isinstance(
            parsed.metadata.get("blocks"), list
        ):
            regions = regions_from_ocr_layout(parsed.metadata)

        values: list[ExtractedValue] = []
        seen_spans: list[tuple[int, int]] = []
        for period, pattern in _PERIOD_PATTERNS:
            match = pattern.search(text)
            if match is None:
                raise WebError(
                    "extraction_schema_mismatch",
                    f"Belgede beklenen dönem bulunamadı: {period}",
                )
            number_match = _NUMBER_RE.search(text, match.end(), match.end() + 400)
            if number_match is None:
                raise WebError(
                    "extraction_schema_mismatch",
                    f"Döneme bağlı sayı bulunamadı: {period}",
                )
            span = number_match.span()
            if any(span[0] < end and start < span[1] for start, end in seen_spans):
                raise WebError(
                    "extraction_schema_mismatch",
                    "Dönemlere bağlı sayılar çakışıyor",
                )
            seen_spans.append(span)
            raw_text = number_match.group(1)
            normalized = parse_tr_grouped_int(raw_text)
            region = _region_for(period, raw_text, regions)
            values.append(
                ExtractedValue(
                    value_id=f"total_credit_{period.replace('-', '_')}",
                    field_id=FIELD_ID,
                    raw_text=raw_text,
                    normalized_value=normalized,
                    period=period,
                    unit=UNIT_NORMALIZED,
                    currency="TRY",
                    measure_type=MeasureType.STOCK,
                    source=SourceLocation(
                        url=source.url,
                        sha256=source.sha256,
                        fetched_at=source.fetched_at,
                        region=region,
                        locator=region,
                        extraction_method=SCRIPT_REF.script_id,
                    ),
                    extractor_ref=SCRIPT_REF,
                )
            )

        observed = tuple(value.period for value in values)
        if observed != REQUIRED_PERIODS:
            raise WebError(
                "extraction_schema_mismatch",
                "Extractor beklenen dönem çiftini üretmedi",
            )
        return WebDataset(
            document_artifact=document_artifact,
            schema_id=SCHEMA_ID,
            values=tuple(values),
        )


def _region_for(
    period: str, raw_text: str, regions: tuple[dict[str, str], ...]
) -> str:
    needle = raw_text.replace(".", "")
    for region in regions:
        token = region["text"].replace(".", "")
        if token == needle or raw_text in region["text"] or period in region["text"]:
            locator = region["locator"]
            if locator.startswith("region["):
                return locator[:200]
    return f"label:{LABEL};period:{period};unit:{UNIT_RAW}"
