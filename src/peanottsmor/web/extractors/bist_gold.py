"""Label-anchor extractor for Borsa İstanbul Altın İşlemleri PDFs."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from ...contracts import (
    ArtifactRef,
    ExtractedValue,
    MeasureType,
    ScriptRef,
    SourceLocation,
    WebDataset,
)
from ..errors import WebError
from ..parsers import ParsedDocument
from .base import Extractor, ExtractorSpec

SCRIPT_REF = ScriptRef(script_id="bist_gold_transactions", version="1.0.0")

REPORT_PERIOD_LABELS = ("Rapor dönemi", "Rapor Dönemi", "RAPOR DÖNEMİ")
PERIOD_LABELS = ("Dönem:", "Dönem :", "DÖNEM:")
QUANTITY_LABELS = ("İşlem miktarı", "İŞLEM MİKTARI", "İşlem Miktarı")
VOLUME_TL_LABELS = ("İşlem hacmi TL", "İşlem Hacmi (TL)", "İŞLEM HACMİ (TL)", "İŞLEM HACMİ TL")
VOLUME_USD_LABELS = ("İşlem hacmi USD", "İşlem Hacmi (USD)", "İŞLEM HACMİ (USD)", "İŞLEM HACMİ USD")
VOLUME_EUR_LABELS = ("İşlem hacmi EUR", "İşlem Hacmi (EUR)", "İŞLEM HACMİ (EUR)", "İŞLEM HACMİ EUR")
OFFICIAL_TITLE_LABELS = (
    "KIYMETLİ MADENLER PİYASASI ALTIN İŞLEM VERİLERİ",
    "Kiymetli Madenler Piyasası Altın İşlem Verileri",
)
OFFICIAL_REQUIRED_LABELS = (
    "KIYMETLİ MADENLER PİYASASI ALTIN İŞLEM VERİLERİ",
    "AY/MONTH",
    "Hacim/Volume (TL)",
    "Hacim/Volume (USD)",
    "Hacim/Volume (EUR)",
    "(KG)",
)
# Official KMP table columns are bound by header-label x positions, not
# by a hardcoded 0/3/6/9 index into a 10-number row.
_OFFICIAL_ROW_WIDTH = 10
_OFFICIAL_HEADER_ROLES = {
    "(TL)": "volume_tl",
    "(USD)": "volume_usd",
    "(EUR)": "volume_eur",
}
_HEADER_UNBOUND = "Resmi tablo sütunları etiket konumuna bağlanamadı"

_REQUIRED_LABEL_GROUPS = (
    REPORT_PERIOD_LABELS,
    ("Dönem", "DÖNEM"),
    QUANTITY_LABELS,
    VOLUME_TL_LABELS,
    VOLUME_USD_LABELS,
    VOLUME_EUR_LABELS,
)

_ISO_MONTH = re.compile(r"(20\d{2})-(0[1-9]|1[0-2])")
_YEAR = re.compile(r"(20\d{2})")
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
_MONTH_TR: dict[str, int] = {
    "ocak": 1,
    "şubat": 2,
    "subat": 2,
    "mart": 3,
    "nisan": 4,
    "mayıs": 5,
    "mayis": 5,
    "haziran": 6,
    "temmuz": 7,
    "ağustos": 8,
    "agustos": 8,
    "eylül": 9,
    "eylul": 9,
    "ekim": 10,
    "kasım": 11,
    "kasim": 11,
    "aralık": 12,
    "aralik": 12,
}


class BistGoldTransactionsExtractor(Extractor):
    spec = ExtractorSpec(
        script_ref=SCRIPT_REF,
        accepted_kinds=frozenset({"pdf"}),
        accepted_media_types=frozenset({"application/pdf"}),
        schema_id="web.bist_gold_transactions.v1",
        expected_fields=(),
        source_policy_id="reviewed_official.borsa_istanbul.kmp",
        min_rows=5,
        max_rows=500,
        verifier_ids=(
            "web_bist.document_period",
            "web_bist.fields_and_units",
            "web_bist.evds_alignment",
            "web_bist.direction_recomputed",
            "web_bist.extraction_recomputed",
        ),
    )

    def _extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        text = unicodedata.normalize("NFC", parsed.text)
        blocks = _text_blocks(parsed)
        if not blocks:
            raise WebError(
                "extraction_schema_mismatch",
                "PDF metin anchörleri bulunamadı",
            )
        if any(alias in text for alias in REPORT_PERIOD_LABELS):
            self._require_label_groups(text)
        elif _collapsed(OFFICIAL_TITLE_LABELS[0]) in _collapsed(text):
            return self._extract_official_table(
                parsed,
                text,
                blocks,
                document_artifact=document_artifact,
                source=source,
            )
        else:
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen etiketler bulunamadı",
            )

        report_period_text: str | None = None
        report_locator: str | None = None
        report_page: int | None = None
        rows: list[_MonthRow] = []
        current: _MonthRow | None = None

        for block in blocks:
            block_text = unicodedata.normalize("NFC", block.text)
            if _first_alias(block_text, REPORT_PERIOD_LABELS):
                if current is not None:
                    rows.append(_finish_row(current))
                    current = None
                report_period_text = _remainder_after_alias(block_text, REPORT_PERIOD_LABELS)
                report_locator = block.locator
                report_page = block.page
                continue
            if _first_alias(block_text, PERIOD_LABELS) or _period_line(block_text):
                if current is not None:
                    rows.append(_finish_row(current))
                current = _MonthRow(
                    raw_period=_remainder_after_alias(block_text, PERIOD_LABELS)
                    or _remainder_after_alias(block_text, ("Dönem", "DÖNEM")),
                    period_locator=block.locator,
                    period_page=block.page,
                )
                months = _parse_period_token(current.raw_period)
                if len(months) != 1:
                    raise WebError(
                        "extraction_schema_mismatch",
                        "Aylık dönem etiketi tek bir aya bağlanamadı",
                    )
                current.period = months[0]
                continue
            if current is None:
                continue
            if _first_alias(block_text, QUANTITY_LABELS):
                current.quantity = _labeled_number(
                    block_text, QUANTITY_LABELS, field="işlem miktarı"
                )
                current.quantity_unit = _quantity_unit(block_text)
                current.quantity_locator = block.locator
                current.quantity_page = block.page
                current.quantity_raw = block_text
                continue
            if _first_alias(block_text, VOLUME_TL_LABELS):
                current.volume_tl = _labeled_number(
                    block_text, VOLUME_TL_LABELS, field="işlem hacmi TL"
                )
                current.volume_tl_locator = block.locator
                current.volume_tl_page = block.page
                current.volume_tl_raw = block_text
                continue
            if _first_alias(block_text, VOLUME_USD_LABELS):
                current.volume_usd = _labeled_number(
                    block_text, VOLUME_USD_LABELS, field="işlem hacmi USD"
                )
                current.volume_usd_locator = block.locator
                current.volume_usd_page = block.page
                current.volume_usd_raw = block_text
                continue
            if _first_alias(block_text, VOLUME_EUR_LABELS):
                current.volume_eur = _labeled_number(
                    block_text, VOLUME_EUR_LABELS, field="işlem hacmi EUR"
                )
                current.volume_eur_locator = block.locator
                current.volume_eur_page = block.page
                current.volume_eur_raw = block_text
                continue

        if current is not None:
            rows.append(_finish_row(current))
        if report_period_text is None or report_locator is None:
            raise WebError(
                "extraction_schema_mismatch",
                "Rapor dönemi etiketi bulundu ama değer bağlanamadı",
            )
        if not rows:
            raise WebError(
                "extraction_schema_mismatch",
                "Etiketli aylık işlem satırı bulunamadı",
            )

        report_months = _parse_period_token(report_period_text)
        report_span = _period_span(report_months)
        values: list[ExtractedValue] = [
            _value(
                value_id="v_report_period",
                field_id="report_period",
                raw_text=report_period_text,
                normalized=report_span,
                period=report_span,
                source=source,
                page=report_page or _page_from_locator(report_locator),
                locator=report_locator,
            )
        ]
        for row in rows:
            if row.period < report_months[0] or row.period > report_months[-1]:
                raise WebError(
                    "extraction_schema_mismatch",
                    "Aylık dönem rapor dönemi aralığının dışında",
                )
            values.extend(_row_values(row, source=source, start=len(values) + 1))
        return WebDataset(
            document_artifact=document_artifact,
            schema_id=self.spec.schema_id,
            values=tuple(values),
        )

    def _require_label_groups(self, text: str) -> None:
        missing = [
            group[0]
            for group in _REQUIRED_LABEL_GROUPS
            if not any(alias in text for alias in group)
        ]
        if missing:
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen etiketler bulunamadı",
            )

    def _extract_official_table(
        self,
        parsed: ParsedDocument,
        text: str,
        blocks: tuple[_TextBlock, ...],
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        collapsed = _collapsed(text)
        missing = [
            label for label in OFFICIAL_REQUIRED_LABELS if _collapsed(label) not in collapsed
        ]
        if missing:
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede beklenen etiketler bulunamadı",
            )
        title_block = next(
            (
                block
                for block in blocks
                if _first_alias(
                    unicodedata.normalize("NFC", block.text), OFFICIAL_TITLE_LABELS
                )
            ),
            None,
        )
        if title_block is None:
            raise WebError(
                "extraction_schema_mismatch",
                "Rapor dönemi etiketi bulundu ama değer bağlanamadı",
            )
        years = _YEAR.findall(unicodedata.normalize("NFC", title_block.text))
        if len(years) != 1:
            raise WebError("extraction_schema_mismatch", "Rapor dönemi yılı okunamadı")
        year = years[0]
        words = _pdf_words(parsed)
        page = title_block.page or 1
        if not words:
            raise WebError("extraction_schema_mismatch", _HEADER_UNBOUND)
        first_month_y = _first_month_y(words, page)
        columns = _official_header_columns(words, page, header_y_max=first_month_y)
        rows: list[_MonthRow] = []
        seen_periods: set[str] = set()
        for block in blocks:
            month = _official_month_name(block.text)
            if month is None:
                continue
            numbers = _month_numbers_from_words(words, page, month)
            text_nums = [
                _parse_tr_number(match.group(0)) for match in _NUMBER.finditer(block.text)
            ]
            if numbers is None:
                if len(text_nums) == 1 and text_nums[0] == 0:
                    continue
                raise WebError(
                    "extraction_schema_mismatch",
                    "Etiketli aylık işlem satırı bulunamadı",
                )
            bound = _bind_official_row(columns, numbers)
            period = f"{year}-{month:02d}"
            if period in seen_periods:
                raise WebError(
                    "extraction_schema_mismatch",
                    f"Yinelenen aylık işlem satırı: {period}",
                )
            seen_periods.add(period)
            row = _MonthRow(
                raw_period=period,
                period_locator=block.locator,
                period_page=block.page,
            )
            row.period = period
            row.quantity = bound["quantity"]
            row.quantity_unit = "kg"
            row.quantity_locator = block.locator
            row.quantity_page = block.page
            row.quantity_raw = block.text
            row.volume_tl = bound["volume_tl"]
            row.volume_tl_locator = block.locator
            row.volume_tl_page = block.page
            row.volume_tl_raw = block.text
            row.volume_usd = bound["volume_usd"]
            row.volume_usd_locator = block.locator
            row.volume_usd_page = block.page
            row.volume_usd_raw = block.text
            row.volume_eur = bound["volume_eur"]
            row.volume_eur_locator = block.locator
            row.volume_eur_page = block.page
            row.volume_eur_raw = block.text
            rows.append(_finish_row(row))
        if not rows:
            raise WebError(
                "extraction_schema_mismatch",
                "Etiketli aylık işlem satırı bulunamadı",
            )
        report_months = tuple(row.period for row in rows)
        report_span = _period_span(report_months)
        values: list[ExtractedValue] = [
            _value(
                value_id="v_report_period",
                field_id="report_period",
                raw_text=title_block.text,
                normalized=report_span,
                period=report_span,
                source=source,
                page=title_block.page or _page_from_locator(title_block.locator),
                locator=title_block.locator,
            )
        ]
        for row in rows:
            values.extend(_row_values(row, source=source, start=len(values) + 1))
        return WebDataset(
            document_artifact=document_artifact,
            schema_id=self.spec.schema_id,
            values=tuple(values),
        )


class _TextBlock:
    __slots__ = ("text", "locator", "page")

    def __init__(self, text: str, locator: str, page: int | None) -> None:
        self.text = text
        self.locator = locator
        self.page = page


class _MonthRow:
    def __init__(
        self,
        *,
        raw_period: str,
        period_locator: str,
        period_page: int | None,
    ) -> None:
        self.raw_period = raw_period
        self.period_locator = period_locator
        self.period_page = period_page
        self.period: str = ""
        self.quantity: Decimal | None = None
        self.quantity_unit: str | None = None
        self.quantity_locator: str | None = None
        self.quantity_page: int | None = None
        self.quantity_raw: str = ""
        self.volume_tl: Decimal | None = None
        self.volume_tl_locator: str | None = None
        self.volume_tl_page: int | None = None
        self.volume_tl_raw: str = ""
        self.volume_usd: Decimal | None = None
        self.volume_usd_locator: str | None = None
        self.volume_usd_page: int | None = None
        self.volume_usd_raw: str = ""
        self.volume_eur: Decimal | None = None
        self.volume_eur_locator: str | None = None
        self.volume_eur_page: int | None = None
        self.volume_eur_raw: str = ""


def _text_blocks(parsed: ParsedDocument) -> tuple[_TextBlock, ...]:
    raw = parsed.metadata.get("text_blocks")
    if not isinstance(raw, list) or not raw:
        return ()
    blocks: list[_TextBlock] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        locator = str(item.get("locator", "")).strip()
        if not text or not locator:
            continue
        page_raw = item.get("page")
        page = int(page_raw) if isinstance(page_raw, int) and page_raw >= 1 else _page_from_locator(locator)
        blocks.append(_TextBlock(text=text, locator=locator, page=page))
    return tuple(blocks)


def _pdf_words(parsed: ParsedDocument) -> tuple[dict[str, object], ...]:
    raw = parsed.metadata.get("words")
    if not isinstance(raw, (list, tuple)) or not raw:
        return ()
    words: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            page = int(item["page"])
            text = str(item["text"]).strip()
            x0 = float(item["x0"])
            y0 = float(item["y0"])
            x1 = float(item["x1"])
            y1 = float(item["y1"])
        except (KeyError, TypeError, ValueError):
            continue
        if not text or page < 1:
            continue
        words.append(
            {
                "page": page,
                "text": text,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
            }
        )
    return tuple(words)


def _word_mid(word: dict[str, object]) -> float:
    return (float(word["x0"]) + float(word["x1"])) / 2


def _first_month_y(words: tuple[dict[str, object], ...], page: int) -> float:
    ys = [
        float(word["y0"])
        for word in words
        if int(word["page"]) == page and _official_month_name(str(word["text"])) is not None
    ]
    if not ys:
        raise WebError("extraction_schema_mismatch", _HEADER_UNBOUND)
    return min(ys)


def _official_header_columns(
    words: tuple[dict[str, object], ...],
    page: int,
    *,
    header_y_max: float,
) -> tuple[tuple[float, str], ...]:
    header = [
        word
        for word in words
        if int(word["page"]) == page and float(word["y0"]) < header_y_max - 1.0
    ]
    roles: list[tuple[float, str]] = []
    for word in header:
        text = str(word["text"]).strip()
        mid = _word_mid(word)
        if text in _OFFICIAL_HEADER_ROLES:
            roles.append((mid, _OFFICIAL_HEADER_ROLES[text]))
        elif text == "(KG)":
            roles.append((mid, "amount_kg"))
        elif text in {"Trans.", "Trans"}:
            roles.append((mid, "n_trans"))
    roles.sort(key=lambda item: item[0])
    kinds = [role for _, role in roles]
    if (
        kinds.count("volume_tl") != 1
        or kinds.count("volume_usd") != 1
        or kinds.count("volume_eur") != 1
        or kinds.count("amount_kg") < 1
    ):
        raise WebError("extraction_schema_mismatch", _HEADER_UNBOUND)
    last_kg = max(index for index, role in enumerate(kinds) if role == "amount_kg")
    roles[last_kg] = (roles[last_kg][0], "quantity")
    if len(roles) != _OFFICIAL_ROW_WIDTH:
        raise WebError("extraction_schema_mismatch", _HEADER_UNBOUND)
    return tuple(roles)


def _month_numbers_from_words(
    words: tuple[dict[str, object], ...],
    page: int,
    month_index: int,
) -> list[tuple[float, Decimal]] | None:
    page_words = [word for word in words if int(word["page"]) == page]
    anchors = [
        word
        for word in page_words
        if _official_month_name(str(word["text"])) == month_index
    ]
    if not anchors:
        return None
    anchor = min(anchors, key=lambda word: float(word["x0"]))
    y = float(anchor["y0"])
    line = sorted(
        (word for word in page_words if abs(float(word["y0"]) - y) <= 8.0),
        key=lambda word: float(word["x0"]),
    )
    numbers: list[tuple[float, Decimal]] = []
    for word in line:
        text = str(word["text"]).strip()
        if _NUMBER.fullmatch(text) is None:
            continue
        try:
            numbers.append((_word_mid(word), _parse_tr_number(text)))
        except InvalidOperation:
            continue
    if len(numbers) == 1 and numbers[0][1] == 0:
        return None
    return numbers or None


def _bind_official_row(
    columns: tuple[tuple[float, str], ...],
    numbers: list[tuple[float, Decimal]],
) -> dict[str, Decimal]:
    if len(numbers) != len(columns):
        raise WebError(
            "extraction_schema_mismatch",
            "Etiketli aylık işlem satırı bulunamadı",
        )
    bound: dict[str, Decimal] = {}
    for (_, role), (_, value) in zip(
        sorted(columns, key=lambda item: item[0]),
        sorted(numbers, key=lambda item: item[0]),
        strict=True,
    ):
        bound[role] = value
    missing = [
        name
        for name in ("volume_tl", "volume_usd", "volume_eur", "quantity")
        if name not in bound
    ]
    if missing:
        raise WebError("extraction_schema_mismatch", _HEADER_UNBOUND)
    return bound


def _page_from_locator(locator: str) -> int | None:
    if locator.startswith("page[") and "]" in locator:
        inner = locator[5 : locator.index("]")]
        if inner.isdigit() and int(inner) >= 1:
            return int(inner)
    return None


def _first_alias(text: str, aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        if alias in text:
            return alias
    return None


def _period_line(text: str) -> bool:
    stripped = text.strip()
    return stripped.startswith("Dönem") or stripped.startswith("DÖNEM")


def _remainder_after_alias(text: str, aliases: tuple[str, ...]) -> str:
    alias = _first_alias(text, aliases)
    if alias is None:
        return text.strip()
    remainder = text[text.index(alias) + len(alias) :]
    return remainder.lstrip(" :").strip()


def _labeled_number(text: str, aliases: tuple[str, ...], *, field: str) -> Decimal:
    remainder = _remainder_after_alias(text, aliases)
    match = _NUMBER.search(remainder)
    if match is None:
        raise WebError(
            "extraction_schema_mismatch",
            f"{field} etiketinin yanında sayı yok",
        )
    try:
        return _parse_tr_number(match.group(0))
    except InvalidOperation as exc:
        raise WebError(
            "extraction_schema_mismatch",
            f"{field} sayısı okunamadı",
        ) from exc


def _parse_tr_number(raw: str) -> Decimal:
    text = raw.strip()
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    elif "." in text:
        # The accepted pattern only allows dot-separated groups of three,
        # which are thousands separators in these Turkish reports.
        text = text.replace(".", "")
    value = Decimal(text)
    if not value.is_finite():
        raise InvalidOperation
    return value


def _quantity_unit(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    if re.search(r"\bkg\b", folded) or "kilogram" in folded:
        return "kg"
    raise WebError(
        "extraction_schema_mismatch",
        "İşlem miktarı birimi (kg) görünmüyor",
    )


def _parse_period_token(raw: str) -> tuple[str, ...]:
    text = unicodedata.normalize("NFC", raw).strip()
    iso = [f"{year}-{month}" for year, month in _ISO_MONTH.findall(text)]
    if iso:
        return tuple(dict.fromkeys(iso))
    years = _YEAR.findall(text)
    if not years:
        raise WebError("extraction_schema_mismatch", "Rapor dönemi yılı okunamadı")
    year = years[0]
    haystack = _fold_tr(text)
    found: list[int] = []
    for name, index in sorted(_MONTH_TR.items(), key=lambda item: len(item[0]), reverse=True):
        if name in haystack:
            found.append(index)
            haystack = haystack.replace(name, " ", 1)
    months = sorted(set(found))
    if not months:
        raise WebError("extraction_schema_mismatch", "Rapor dönemi ayı okunamadı")
    return tuple(f"{year}-{index:02d}" for index in months)


def _fold_tr(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    return normalized.replace("İ", "i").replace("I", "ı").casefold()


def _collapsed(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def _official_month_name(text: str) -> int | None:
    folded = _fold_tr(text).strip()
    if folded.startswith("toplam"):
        return None
    for name, index in sorted(_MONTH_TR.items(), key=lambda item: len(item[0]), reverse=True):
        if folded.startswith(name) and (
            len(folded) == len(name) or folded[len(name)] in " /-\t"
        ):
            return index
    return None


def _period_span(months: tuple[str, ...]) -> str:
    if not months:
        raise WebError("extraction_schema_mismatch", "Rapor dönemi boş")
    if len(months) == 1:
        return months[0]
    return f"{months[0]}/{months[-1]}"


def _finish_row(row: _MonthRow) -> _MonthRow:
    missing = [
        name
        for name, value in (
            ("dönem", row.period),
            ("işlem miktarı", row.quantity),
            ("miktar birimi", row.quantity_unit),
            ("işlem hacmi TL", row.volume_tl),
            ("işlem hacmi USD", row.volume_usd),
            ("işlem hacmi EUR", row.volume_eur),
        )
        if value is None or value == ""
    ]
    if missing:
        raise WebError(
            "extraction_schema_mismatch",
            "Etiketli alanların tümü bağlanamadı",
        )
    return row


def _value(
    *,
    value_id: str,
    field_id: str,
    raw_text: str,
    normalized: Decimal | str,
    period: str | None,
    source: SourceLocation,
    page: int | None,
    locator: str | None,
    unit: str | None = None,
    currency: str | None = None,
    measure_type: MeasureType | None = None,
) -> ExtractedValue:
    return ExtractedValue(
        value_id=value_id,
        field_id=field_id,
        raw_text=raw_text,
        normalized_value=normalized,
        period=period,
        unit=unit,
        currency=currency,
        measure_type=measure_type,
        source=SourceLocation(
            url=source.url,
            sha256=source.sha256,
            fetched_at=source.fetched_at,
            page=page,
            locator=locator,
            extraction_method=SCRIPT_REF.script_id,
        ),
        extractor_ref=SCRIPT_REF,
    )


def _row_values(row: _MonthRow, *, source: SourceLocation, start: int) -> tuple[ExtractedValue, ...]:
    assert row.quantity is not None
    assert row.volume_tl is not None
    assert row.volume_usd is not None
    assert row.volume_eur is not None
    specs = (
        (
            "quantity",
            row.quantity_raw,
            row.quantity,
            row.quantity_unit,
            None,
            MeasureType.FLOW,
            row.quantity_page,
            row.quantity_locator,
        ),
        (
            "volume_tl",
            row.volume_tl_raw,
            row.volume_tl,
            "TL",
            "TRY",
            MeasureType.FLOW,
            row.volume_tl_page,
            row.volume_tl_locator,
        ),
        (
            "volume_usd",
            row.volume_usd_raw,
            row.volume_usd,
            "USD",
            "USD",
            MeasureType.FLOW,
            row.volume_usd_page,
            row.volume_usd_locator,
        ),
        (
            "volume_eur",
            row.volume_eur_raw,
            row.volume_eur,
            "EUR",
            "EUR",
            MeasureType.FLOW,
            row.volume_eur_page,
            row.volume_eur_locator,
        ),
    )
    values: list[ExtractedValue] = []
    for offset, spec in enumerate(specs):
        field_id, raw, number, unit, currency, measure, page, locator = spec
        values.append(
            _value(
                value_id=f"v_{start + offset}",
                field_id=field_id,
                raw_text=raw,
                normalized=number,
                period=row.period,
                source=source,
                page=page or row.period_page,
                locator=locator,
                unit=unit,
                currency=currency,
                measure_type=measure,
            )
        )
    return tuple(values)
