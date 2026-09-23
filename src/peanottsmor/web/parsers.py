"""Deterministic document parsers; document content is always treated as data."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any, Protocol
from urllib.parse import urljoin
from xml.etree import ElementTree

from .errors import WebError

MAX_ARCHIVE_ENTRIES = 2_000
MAX_ARCHIVE_EXPANDED_BYTES = 25 * 1024 * 1024
MAX_ARCHIVE_RATIO = 1_000
MAX_PDF_PAGES = 200
MAX_IMAGE_PIXELS = 40_000_000
MAX_EXTRACTED_TEXT = 2_000_000
MAX_CSV_ROWS = 10_000
MAX_CSV_COLUMNS = 256
MAX_TEXT_BLOCKS = 2_000
MAX_PDF_WORDS = 10_000
_CSV_DELIMITERS = ",;\t"
_HTML_BLOCK_TAGS = frozenset(
    {
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "div",
        "blockquote",
        "pre",
        "article",
        "section",
        "header",
        "footer",
        "dt",
        "dd",
        "figcaption",
        "caption",
    }
)
_BUILTIN_DATE_NUMFMT = frozenset(
    {14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 30, 36, 45, 46, 47, 50, 57, 58}
)
_DATE_FORMAT_TOKEN = re.compile(r"(yy|dd|hh|ss|mm)")


@dataclass(frozen=True)
class ExtractedCell:
    value: str | int | float | bool | None
    locator: str


@dataclass(frozen=True)
class ExtractedTable:
    name: str
    rows: tuple[tuple[ExtractedCell, ...], ...]


@dataclass(frozen=True)
class ParsedDocument:
    kind: str
    text: str = ""
    links: tuple[str, ...] = ()
    tables: tuple[ExtractedTable, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ParsedDocument":
        return cls(
            kind=str(value["kind"]),
            text=str(value.get("text", "")),
            links=tuple(str(item) for item in value.get("links", ())),
            tables=tuple(
                ExtractedTable(
                    name=str(table["name"]),
                    rows=tuple(
                        tuple(ExtractedCell(**cell) for cell in row)
                        for row in table.get("rows", ())
                    ),
                )
                for table in value.get("tables", ())
            ),
            metadata=dict(value.get("metadata", {})),
            warnings=tuple(str(item) for item in value.get("warnings", ())),
        )


class OcrEngine(Protocol):
    name: str

    def extract(self, image_bytes: bytes, *, media_type: str) -> str: ...


def decode_registered_text(content: bytes) -> tuple[str, str]:
    """Decode with the small registered set only: UTF-8 with or without BOM."""

    if content.startswith(b"\xef\xbb\xbf"):
        try:
            return content.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError as exc:
            raise WebError(
                "malformed_document", "Metin kayıtlı UTF-8 kodlamasıyla okunamadı"
            ) from exc
    try:
        return content.decode("utf-8"), "utf-8"
    except UnicodeDecodeError as exc:
        raise WebError(
            "malformed_document", "Metin kayıtlı UTF-8 kodlamasıyla okunamadı"
        ) from exc


def bound_text_blocks(
    blocks: list[dict[str, object]], *, limit: int = MAX_EXTRACTED_TEXT
) -> list[dict[str, object]]:
    """Cap a `text_blocks` list at `MAX_TEXT_BLOCKS` items and `limit` total
    characters, truncating (never dropping) the block that crosses the
    limit. Public so a caller that builds `text_blocks` outside this
    module's own parse functions -- `tools/web_url.py`, merging OCR-derived
    blocks into a PDF's text-layer blocks after the fact -- can apply the
    exact same bound a parse-time call already would have."""

    out: list[dict[str, object]] = []
    used = 0
    for block in blocks[:MAX_TEXT_BLOCKS]:
        remaining = limit - used
        if remaining <= 0:
            break
        text = str(block.get("text", ""))[:remaining]
        item = dict(block)
        item["text"] = text
        out.append(item)
        used += len(text)
    return out


MAX_LINK_LABEL_CHARS = 120


class _VisibleHTMLParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.hidden_depth = 0
        self.text_parts: list[str] = []
        self.links: list[str] = []
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._tag_counts: dict[str, int] = {}
        self._open_blocks: list[tuple[str, int]] = []
        self._loose_text = 0
        self.text_blocks: list[dict[str, object]] = []
        # Visible anchor text per link: a landing page usually names a
        # report only in the link text ("Altın İşlemleri"), while the URL is
        # an opaque file name, so the URL alone cannot be chosen by meaning.
        self.link_labels: dict[str, str] = {}
        self._anchor: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered in {"script", "style", "noscript", "template"}:
            self.hidden_depth += 1
        attr_map = dict(attrs)
        if lowered in {"a", "link"} and attr_map.get("href"):
            self.links.append(urljoin(self.base_url, attr_map["href"] or ""))
            if lowered == "a":
                self._anchor = (self.links[-1], [])
        if lowered in {"iframe", "img", "source"} and attr_map.get("src"):
            self.links.append(urljoin(self.base_url, attr_map["src"] or ""))
        if lowered in _HTML_BLOCK_TAGS and self.hidden_depth == 0:
            self._tag_counts[lowered] = self._tag_counts.get(lowered, 0) + 1
            self._open_blocks.append((lowered, self._tag_counts[lowered]))
        if lowered == "table":
            self._table = []
        elif lowered == "tr" and self._table is not None:
            self._row = []
        elif lowered in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "a" and self._anchor is not None:
            url, parts = self._anchor
            label = " ".join(parts)[:MAX_LINK_LABEL_CHARS]
            if label and url not in self.link_labels:
                self.link_labels[url] = label
            self._anchor = None
        if lowered in {"script", "style", "noscript", "template"}:
            self.hidden_depth = max(0, self.hidden_depth - 1)
        if (
            lowered in _HTML_BLOCK_TAGS
            and self._open_blocks
            and self._open_blocks[-1][0] == lowered
        ):
            self._open_blocks.pop()
        if lowered in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(" ".join(self._cell).strip())
            self._cell = None
        elif lowered == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif lowered == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None

    def _locator_for_text(self) -> str:
        if self._open_blocks:
            tag, ordinal = self._open_blocks[-1]
            return f"html/{tag}[{ordinal}]"
        self._loose_text += 1
        return f"html/text[{self._loose_text}]"

    def handle_data(self, data: str) -> None:
        if self.hidden_depth:
            return
        stripped = " ".join(data.split())
        if stripped:
            self.text_parts.append(stripped)
            if self._anchor is not None:
                self._anchor[1].append(stripped)
            if self._cell is not None:
                self._cell.append(stripped)
            else:
                locator = self._locator_for_text()
                if self.text_blocks and self.text_blocks[-1]["locator"] == locator:
                    previous = str(self.text_blocks[-1]["text"])
                    self.text_blocks[-1]["text"] = f"{previous} {stripped}"
                else:
                    self.text_blocks.append({"locator": locator, "text": stripped})


_STATIC_DOCUMENT_URL = re.compile(
    r"https?://[^\s\"'<>]+\.(?:pdf|xlsx?|csv|png|jpe?g|webp)(?:\?[^\s\"'<>]*)?",
    re.IGNORECASE,
)


def parse_html(content: bytes, *, source_url: str) -> ParsedDocument:
    text = content.decode("utf-8", errors="replace")
    parser = _VisibleHTMLParser(source_url)
    try:
        parser.feed(text)
    except Exception as exc:  # HTMLParser should tolerate malformed markup
        raise WebError("malformed_document", "HTML ayrıştırılamadı") from exc
    links = [*parser.links, *(_STATIC_DOCUMENT_URL.findall(text))]
    unique_links = tuple(dict.fromkeys(links))
    tables = tuple(
        ExtractedTable(
            name=f"html_table_{index}",
            rows=tuple(
                tuple(
                    ExtractedCell(value=value, locator=f"table[{index}]/r{row_no}c{col_no}")
                    for col_no, value in enumerate(row, start=1)
                )
                for row_no, row in enumerate(rows, start=1)
            ),
        )
        for index, rows in enumerate(parser.tables, start=1)
    )
    return ParsedDocument(
        kind="html",
        text="\n".join(parser.text_parts)[:MAX_EXTRACTED_TEXT],
        links=unique_links,
        tables=tables,
        metadata={
            "link_labels": {
                link: parser.link_labels[link] for link in unique_links if link in parser.link_labels
            },
            "javascript_executed": False,
            "text_blocks": bound_text_blocks(parser.text_blocks),
        },
    )


def parse_text(content: bytes) -> ParsedDocument:
    text, encoding = decode_registered_text(content)
    return ParsedDocument(
        kind="text",
        text=text[:MAX_EXTRACTED_TEXT],
        metadata={"encoding": encoding, "flatten": False},
    )


def parse_csv(content: bytes) -> ParsedDocument:
    text, encoding = decode_registered_text(content)
    sample = text[:4096]
    delimiter = ","
    header_row = False
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=_CSV_DELIMITERS)
        delimiter = dialect.delimiter
        header_row = csv.Sniffer().has_header(sample)
    except csv.Error:
        pass
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows: list[tuple[ExtractedCell, ...]] = []
        for row_number, row in enumerate(reader, start=1):
            if row_number > MAX_CSV_ROWS:
                raise WebError("content_too_large", "CSV satır sınırını aşıyor")
            if len(row) > MAX_CSV_COLUMNS:
                raise WebError("content_too_large", "CSV sütun sınırını aşıyor")
            rows.append(
                tuple(
                    ExtractedCell(value=cell, locator=f"csv/r{row_number}c{column}")
                    for column, cell in enumerate(row, start=1)
                )
            )
    except csv.Error as exc:
        raise WebError("malformed_document", "CSV ayrıştırılamadı") from exc
    return ParsedDocument(
        kind="csv",
        text=text[:MAX_EXTRACTED_TEXT],
        tables=(ExtractedTable(name="csv_table", rows=tuple(rows)),) if rows else (),
        metadata={
            "encoding": encoding,
            "delimiter": delimiter,
            "header_row": header_row,
            "registered_locale": None,
        },
    )


def _safe_zip(content: bytes) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, OSError) as exc:
        raise WebError("malformed_document", "Excel arşivi bozuk") from exc
    members = archive.infolist()
    if len(members) > MAX_ARCHIVE_ENTRIES:
        archive.close()
        raise WebError("content_too_large", "Excel çok fazla arşiv girdisi içeriyor")
    expanded = sum(member.file_size for member in members)
    compressed = max(1, sum(member.compress_size for member in members))
    if expanded > MAX_ARCHIVE_EXPANDED_BYTES or expanded / compressed > MAX_ARCHIVE_RATIO:
        archive.close()
        raise WebError("content_too_large", "Excel açılmış içerik sınırını aşıyor")
    for member in members:
        path = PurePosixPath(member.filename)
        if path.is_absolute() or ".." in path.parts:
            archive.close()
            raise WebError("malformed_document", "Excel arşiv yolu güvenli değil")
    return archive


def _archive_member(archive: zipfile.ZipFile, name: str) -> str:
    wanted = name.lstrip("/")
    names = archive.namelist()
    if name in names:
        return name
    if wanted in names:
        return wanted
    for item in names:
        if item.lstrip("/") == wanted:
            return item
    raise KeyError(name)


def _xml(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    try:
        raw = archive.read(_archive_member(archive, name))
    except KeyError as exc:
        raise WebError("malformed_document", f"Excel XML parçası okunamadı: {name}") from exc
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise WebError("malformed_document", f"Excel XML parçası okunamadı: {name}") from exc


def _opc_part_path(target: str, *, relative_to: str = "xl") -> str:
    posix = target.replace("\\", "/")
    if posix.startswith("/"):
        return posix.lstrip("/")
    return str(PurePosixPath(relative_to) / posix).replace(f"{relative_to}/../", "")


def _xlsx_value(cell: ElementTree.Element, shared: list[str], ns: dict[str, str]) -> object:
    if cell.find("main:f", ns) is not None:
        return None
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        parts = [node.text or "" for node in cell.findall(".//main:t", ns)]
        return "".join(parts)
    value_node = cell.find("main:v", ns)
    if value_node is None or value_node.text is None:
        return None
    raw = value_node.text
    if cell_type == "s":
        try:
            return shared[int(raw)]
        except (ValueError, IndexError) as exc:
            raise WebError("malformed_document", "Excel shared string indeksi geçersiz") from exc
    if cell_type in {"str", "e", "d"}:
        return raw
    if cell_type == "b":
        return raw == "1"
    try:
        number = float(raw)
        return int(number) if number.is_integer() else number
    except ValueError:
        return raw


def _custom_format_is_date(code: str) -> bool:
    stripped = re.sub(r'"[^"]*"', "", code).lower()
    stripped = re.sub(r"\[.*?\]", "", stripped)
    if any(token in stripped for token in ("general", "0.00", "#,##")):
        if not _DATE_FORMAT_TOKEN.search(stripped):
            return False
    return bool(_DATE_FORMAT_TOKEN.search(stripped))


def _xlsx_date_style_indexes(archive: zipfile.ZipFile, ns: dict[str, str]) -> dict[int, bool]:
    names = set(archive.namelist())
    if "xl/styles.xml" not in names:
        return {}
    root = _xml(archive, "xl/styles.xml")
    custom = {
        int(node.attrib["numFmtId"]): node.attrib.get("formatCode", "")
        for node in root.findall("main:numFmts/main:numFmt", ns)
        if node.attrib.get("numFmtId", "").isdigit()
    }
    indexes: dict[int, bool] = {}
    for index, xf in enumerate(root.findall("main:cellXfs/main:xf", ns)):
        raw_id = xf.attrib.get("numFmtId", "0")
        if not raw_id.isdigit():
            indexes[index] = False
            continue
        num_fmt_id = int(raw_id)
        if num_fmt_id in _BUILTIN_DATE_NUMFMT:
            indexes[index] = True
        elif num_fmt_id in custom:
            indexes[index] = _custom_format_is_date(custom[num_fmt_id])
        else:
            indexes[index] = False
    return indexes


def _excel_serial_to_iso(serial: float, *, date1904: bool) -> str | None:
    if serial < 0:
        return None
    if not date1904 and serial < 61:
        return None
    origin = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    try:
        days = int(serial)
        fraction = float(serial) - days
        moment = origin + timedelta(days=days, seconds=round(fraction * 86400))
    except (OverflowError, OSError, ValueError):
        return None
    if abs(fraction) < 1e-12:
        return moment.date().isoformat()
    return moment.replace(microsecond=0).isoformat(timespec="seconds")


def parse_xlsx(content: bytes) -> ParsedDocument:
    ns = {
        "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "pkg": "http://schemas.openxmlformats.org/package/2006/relationships",
    }
    archive = _safe_zip(content)
    try:
        names = set(archive.namelist())
        if any(name.lower().endswith("vbaproject.bin") for name in names):
            raise WebError("unsupported_active_content", "Makrolu Excel kabul edilmez")
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = _xml(archive, "xl/sharedStrings.xml")
            shared = [
                "".join(node.text or "" for node in item.findall(".//main:t", ns))
                for item in root.findall("main:si", ns)
            ]
        workbook = _xml(archive, "xl/workbook.xml")
        date1904 = False
        workbook_pr = workbook.find("main:workbookPr", ns)
        if workbook_pr is not None and workbook_pr.attrib.get("date1904") in {"1", "true"}:
            date1904 = True
        date_styles = _xlsx_date_style_indexes(archive, ns)
        relationships = _xml(archive, "xl/_rels/workbook.xml.rels")
        rel_targets = {
            relation.attrib["Id"]: relation.attrib["Target"]
            for relation in relationships.findall("pkg:Relationship", ns)
            if relation.attrib.get("TargetMode") != "External"
        }
        tables: list[ExtractedTable] = []
        formula_count = 0
        merged_ranges: list[str] = []
        date_serial_cells: list[dict[str, object]] = []
        warnings: list[str] = []
        for sheet in workbook.findall(".//main:sheet", ns):
            name = sheet.attrib.get("name", "sheet")
            relation_id = sheet.attrib.get(f"{{{ns['rel']}}}id")
            if relation_id not in rel_targets:
                continue
            target = rel_targets[relation_id]
            sheet_path = _opc_part_path(target)
            sheet_root = _xml(archive, sheet_path)
            for merge in sheet_root.findall(".//main:mergeCell", ns):
                ref = merge.attrib.get("ref")
                if ref:
                    merged_ranges.append(f"{name}!{ref}")
            rows: list[tuple[ExtractedCell, ...]] = []
            for row in sheet_root.findall(".//main:row", ns):
                cells: list[ExtractedCell] = []
                for cell in row.findall("main:c", ns):
                    coordinate = cell.attrib.get("r", "A1")
                    if cell.find("main:f", ns) is not None:
                        formula_count += 1
                    value = _xlsx_value(cell, shared, ns)
                    style_index = cell.attrib.get("s")
                    if (
                        isinstance(value, (int, float))
                        and style_index is not None
                        and style_index.isdigit()
                        and date_styles.get(int(style_index))
                    ):
                        iso_date = _excel_serial_to_iso(float(value), date1904=date1904)
                        record: dict[str, object] = {
                            "locator": f"{name}!{coordinate}",
                            "date_serial": True,
                            "serial": value,
                        }
                        if iso_date is not None:
                            record["iso_date"] = iso_date
                        else:
                            warnings.append(
                                f"{name}!{coordinate} tarih stili taşıyor; seri dönüştürülmedi."
                            )
                        date_serial_cells.append(record)
                    cells.append(
                        ExtractedCell(
                            value=value,
                            locator=f"{name}!{coordinate}",
                        )
                    )
                if cells:
                    rows.append(tuple(cells))
            tables.append(ExtractedTable(name=name, rows=tuple(rows)))
        if formula_count:
            warnings.append(
                f"{formula_count} formül hücresi çalıştırılmadı ve değeri boş bırakıldı."
            )
        return ParsedDocument(
            kind="excel",
            tables=tuple(tables),
            metadata={
                "format": "xlsx",
                "formula_cells_ignored": formula_count,
                "formula_cached_values_used": False,
                "external_links_followed": False,
                "macros_executed": False,
                "merged_ranges": merged_ranges,
                "merged_cells_filled": False,
                "date_serial_cells": date_serial_cells,
                "date1904": date1904,
                "registered_locale": None,
            },
            warnings=tuple(warnings),
        )
    finally:
        archive.close()


def parse_xls(content: bytes) -> ParsedDocument:
    try:
        import xlrd  # type: ignore[import-not-found]
    except ImportError as exc:
        raise WebError("parser_unavailable", "Eski .xls okuyucusu kurulu değil") from exc
    try:
        workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
        tables = tuple(
            ExtractedTable(
                name=sheet.name,
                rows=tuple(
                    tuple(
                        ExtractedCell(
                            value=sheet.cell_value(row, column),
                            locator=f"{sheet.name}!{xlrd.formula.cellname(row, column)}",
                        )
                        for column in range(sheet.ncols)
                    )
                    for row in range(sheet.nrows)
                ),
            )
            for sheet in (workbook.sheet_by_index(i) for i in range(workbook.nsheets))
        )
        return ParsedDocument(
            kind="excel",
            tables=tables,
            metadata={
                "format": "xls",
                "macros_executed": False,
                "formula_cached_values_used": False,
                "registered_locale": None,
            },
        )
    except Exception as exc:
        if isinstance(exc, WebError):
            raise
        raise WebError("malformed_document", "XLS ayrıştırılamadı") from exc


_NUMERIC_CELL = re.compile(r"^[-+(]?[0-9][0-9.,\s]*%?\)?$")
#: A layout-only table must look like one: enough columns, and several rows
#: carrying more than one number -- not a column of "Label: value" lines.
_MIN_ALIGNED_COLUMNS = 3
_MIN_ALIGNED_DATA_ROWS = 2


def _is_numeric_cell(value: object) -> bool:
    return bool(value) and bool(_NUMERIC_CELL.match(str(value).strip()))


def _text_aligned_tables(page, page_number: int, finder) -> list[ExtractedTable]:
    """Tables PyMuPDF finds by text alignment, with a header rebuilt from words.

    Alignment detection splits a multi-line header across columns ("H" |
    "acim/Volume (TL)"). Data cells are reliable, so the columns' horizontal
    extents are measured from the data words and each header word is placed
    in the column whose extent its centre falls between. Every data cell
    keeps its source locator; the header row is labelled as rebuilt.
    """

    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            found = finder(strategy="text").tables
    except Exception:  # noqa: BLE001 - an optional second pass never fails the parse
        return []
    try:
        page_words = page.get_text("words") or []
    except Exception:  # noqa: BLE001
        page_words = []
    output: list[ExtractedTable] = []
    for table_number, table in enumerate(found, start=1):
        raw_rows = table.extract()
        if not raw_rows or table.col_count < _MIN_ALIGNED_COLUMNS:
            continue

        def data_row(row: list[object]) -> bool:
            return sum(_is_numeric_cell(cell) for cell in row) >= 2

        data_indexes = [index for index, row in enumerate(raw_rows) if data_row(row)]
        if len(data_indexes) < _MIN_ALIGNED_DATA_ROWS:
            continue
        first_data = data_indexes[0]
        header = _aligned_header(table, first_data, page_words)
        if header is None:
            header = [
                " ".join(
                    str(row[column]).replace("\n", " ").strip()
                    for row in raw_rows[:first_data]
                    if column < len(row) and row[column] and str(row[column]).strip()
                )
                for column in range(table.col_count)
            ]
        prefix = f"page[{page_number}]/aligned_table[{table_number}]"
        rows: list[tuple[ExtractedCell, ...]] = [
            tuple(
                ExtractedCell(value=name or None, locator=f"{prefix}/header/c{column}")
                for column, name in enumerate(header, start=1)
            )
        ]
        for row_number, row in enumerate(raw_rows, start=1):
            if row_number - 1 < first_data or not any(
                cell is not None and str(cell).strip() for cell in row
            ):
                continue
            rows.append(
                tuple(
                    ExtractedCell(
                        value=(str(value).strip() or None) if value is not None else None,
                        locator=f"{prefix}/r{row_number}c{column}",
                    )
                    for column, value in enumerate(row, start=1)
                )
            )
        output.append(
            ExtractedTable(name=f"page_{page_number}_aligned_table_{table_number}", rows=tuple(rows))
        )
    return output


def _aligned_header(table, first_data: int, page_words) -> list[str] | None:
    """Header names from the words above the first data row, or None."""

    try:
        data_top = table.rows[first_data].bbox[1]
        top = table.bbox[1]
    except Exception:  # noqa: BLE001
        return None
    columns = table.col_count
    extents: list[list[float]] = [[float("inf"), float("-inf")] for _ in range(columns)]
    for row in table.rows[first_data:]:
        for column, cell in enumerate(row.cells[:columns]):
            if not cell:
                continue
            for word in page_words:
                cx, cy = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
                if cell[0] <= cx <= cell[2] and cell[1] <= cy <= cell[3]:
                    extents[column][0] = min(extents[column][0], word[0])
                    extents[column][1] = max(extents[column][1], word[2])
    if any(low == float("inf") for low, _high in extents):
        return None
    bounds = [(extents[i][1] + extents[i + 1][0]) / 2 for i in range(columns - 1)]
    names: list[list[str]] = [[] for _ in range(columns)]
    header_words = [word for word in page_words if top - 1 <= word[1] < data_top - 1]
    for word in sorted(header_words, key=lambda item: (round(item[1]), item[0])):
        centre = (word[0] + word[2]) / 2
        names[sum(centre > bound for bound in bounds)].append(str(word[4]))
    header = [" ".join(parts) for parts in names]
    return header if sum(bool(name) for name in header) >= (columns + 1) // 2 else None


def parse_pdf(content: bytes) -> ParsedDocument:
    try:
        import pymupdf  # type: ignore[import-not-found]
    except ImportError as exc:
        raise WebError("parser_unavailable", "PDF okuyucusu kurulu değil") from exc
    try:
        document = pymupdf.open(stream=content, filetype="pdf")
        if document.page_count > MAX_PDF_PAGES:
            raise WebError("content_too_large", "PDF sayfa sınırını aşıyor")
        page_text: list[str] = []
        tables: list[ExtractedTable] = []
        text_blocks: list[dict[str, object]] = []
        words: list[dict[str, object]] = []
        text_aligned_tables: list[str] = []
        for page_number, page in enumerate(document, start=1):
            extracted = page.get_text("text") or ""
            page_text.append(f"[page:{page_number}]\n{extracted}")
            try:
                raw_dict = page.get_text("dict") or {}
            except Exception:
                raw_dict = {}
            try:
                for word in page.get_text("words") or []:
                    if len(word) < 5:
                        continue
                    x0, y0, x1, y1, text = word[:5]
                    cleaned = str(text).strip()
                    if not cleaned:
                        continue
                    words.append(
                        {
                            "page": page_number,
                            "text": cleaned,
                            "x0": float(x0),
                            "y0": float(y0),
                            "x1": float(x1),
                            "y1": float(y1),
                        }
                    )
            except Exception:
                pass
            ordinal = 0
            for block in raw_dict.get("blocks", []):
                if block.get("type") not in {0, None}:
                    continue
                pieces: list[str] = []
                for line in block.get("lines", ()):
                    for span in line.get("spans", ()):
                        piece = str(span.get("text", "")).strip()
                        if piece:
                            pieces.append(piece)
                joined_block = " ".join(pieces)
                if not joined_block:
                    continue
                ordinal += 1
                text_blocks.append(
                    {
                        "locator": f"page[{page_number}]/text[{ordinal}]",
                        "text": joined_block,
                        "page": page_number,
                    }
                )
            finder = getattr(page, "find_tables", None)
            if finder is not None:
                # PyMuPDF may print an optional-layout-package suggestion to
                # stdout. Parser stdout is a JSON protocol, so provider chatter
                # must never share it.
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    found_tables = finder().tables
                if not found_tables:
                    # No ruled table on this page. Many statistical PDFs
                    # (Borsa İstanbul's gold report) lay a table out by
                    # alignment alone; read it from word positions rather than
                    # handing the whole page to model extraction.
                    aligned = _text_aligned_tables(page, page_number, finder)
                    tables.extend(aligned)
                    if aligned:
                        text_aligned_tables.extend(table.name for table in aligned)
                    continue
                for table_number, table in enumerate(found_tables, start=1):
                    table_rows = table.extract()
                    tables.append(
                        ExtractedTable(
                            name=f"page_{page_number}_table_{table_number}",
                            rows=tuple(
                                tuple(
                                    ExtractedCell(
                                        value=value,
                                        locator=(
                                            f"page[{page_number}]/table[{table_number}]"
                                            f"/r{row_number}c{column_number}"
                                        ),
                                    )
                                    for column_number, value in enumerate(row, start=1)
                                )
                                for row_number, row in enumerate(table_rows, start=1)
                            ),
                        )
                    )
        joined = "\n".join(page_text)[:MAX_EXTRACTED_TEXT]
        return ParsedDocument(
            kind="pdf",
            text=joined,
            tables=tuple(tables),
            metadata={
                "page_count": document.page_count,
                "ocr_required_pages": [
                    index
                    for index, text in enumerate(page_text, start=1)
                    if not text.split("\n", 1)[-1].strip()
                ],
                "table_extraction": "pymupdf",
                # Tables found by text alignment, not ruling lines: their
                # header is rebuilt from word positions (`_text_aligned_tables`).
                "text_aligned_tables": text_aligned_tables,
                "text_blocks": bound_text_blocks(text_blocks),
                "words": words[:MAX_PDF_WORDS],
                "positional_fallback": False,
            },
        )
    except WebError:
        raise
    except Exception as exc:
        raise WebError("malformed_document", "PDF ayrıştırılamadı") from exc
    finally:
        if "document" in locals():
            document.close()


def inspect_image(content: bytes, media_type: str) -> ParsedDocument:
    try:
        from PIL import Image
    except ImportError as exc:
        raise WebError("parser_unavailable", "Görsel okuyucusu kurulu değil") from exc
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    width = 0
    height = 0
    try:
        with Image.open(io.BytesIO(content)) as header_image:
            width, height = header_image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise WebError("content_too_large", "Görsel piksel sınırını aşıyor")
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise WebError("content_too_large", "Görsel piksel sınırını aşıyor")
    except WebError:
        raise
    except Image.DecompressionBombError as exc:
        raise WebError("content_too_large", "Görsel piksel sınırını aşıyor") from exc
    except Exception as exc:
        raise WebError("malformed_document", "Görsel ayrıştırılamadı") from exc
    return ParsedDocument(
        kind="image",
        metadata={"width": width, "height": height, "media_type": media_type},
    )


def tables_from_ocr_markup(
    text: str, *, source_url: str, name_prefix: str = ""
) -> tuple[ExtractedTable, ...]:
    """Recover explicit HTML tables emitted by the registered OCR engine.

    Unlimited-OCR can return layout tokens plus a literal ``<table>`` block.
    Treating that whole response as plain text discards cell boundaries and
    forces a second model to recreate values. Reuse the deterministic HTML
    parser for only those explicit tables, then relabel every locator as OCR
    provenance. Free-form OCR prose is never inferred into a table here.
    """

    if "<table" not in text.casefold():
        return ()
    parsed = parse_html(text.encode("utf-8"), source_url=source_url)
    tables: list[ExtractedTable] = []
    for table_no, table in enumerate(parsed.tables[:20], start=1):
        rows: list[tuple[ExtractedCell, ...]] = []
        for row_no, row in enumerate(table.rows[:MAX_CSV_ROWS], start=1):
            rows.append(
                tuple(
                    ExtractedCell(
                        value=cell.value,
                        locator=f"{name_prefix}ocr/table[{table_no}]/r{row_no}c{column_no}",
                    )
                    for column_no, cell in enumerate(row[:MAX_CSV_COLUMNS], start=1)
                )
            )
        if rows:
            tables.append(
                ExtractedTable(name=f"{name_prefix}ocr_table_{table_no}", rows=tuple(rows))
            )
    return tuple(tables)


class ParserRegistry:
    """One registry for the four supported document families."""

    def parse(
        self,
        content: bytes,
        *,
        media_type: str,
        source_url: str,
        ocr_engine: OcrEngine | None = None,
    ) -> ParsedDocument:
        if media_type in {"text/html", "application/xhtml+xml"}:
            return parse_html(content, source_url=source_url)
        if media_type == "text/csv":
            return parse_csv(content)
        if media_type.startswith("text/") or media_type in {
            "application/json",
            "application/xml",
            "text/xml",
        }:
            return parse_text(content)
        if media_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
            return parse_xlsx(content)
        if media_type == "application/vnd.ms-excel":
            return parse_xls(content)
        if media_type == "application/pdf":
            return parse_pdf(content)
        if media_type.startswith("image/"):
            inspected = inspect_image(content, media_type)
            if ocr_engine is None:
                return ParsedDocument(
                    kind=inspected.kind,
                    metadata=inspected.metadata,
                    warnings=("OCR motoru yapılandırılmadı.",),
                )
            text = ocr_engine.extract(content, media_type=media_type)
            return ParsedDocument(
                kind="image",
                text=text[:MAX_EXTRACTED_TEXT],
                tables=tables_from_ocr_markup(
                    text[:MAX_EXTRACTED_TEXT], source_url=source_url
                ),
                metadata={**inspected.metadata, "ocr_engine": ocr_engine.name},
            )
        raise WebError("unsupported_media_type", "Dosya türü desteklenmiyor")


def serialise_parsed(document: ParsedDocument) -> str:
    return json.dumps(document.to_dict(), ensure_ascii=False, sort_keys=True)
