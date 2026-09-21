"""Shared helpers for source parsers: periods, numbers and failure reporting.

Two rules are enforced here rather than in each parser:

1. A value the source did not publish becomes `None` with `QualityStatus.MISSING`.
   It is never zero-filled and never interpolated.
2. An unexpected response shape raises `ParseError` naming what was observed.
   Guessing a layout silently is how a wrong number reaches a demo.
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date, datetime, timedelta


class ParseError(ValueError):
    """Raised when a raw response does not match the shape the parser expects."""


def month_bounds(year: int, month: int) -> tuple[str, str]:
    """Return ISO period start and end for a calendar month."""
    if not 1 <= month <= 12:
        raise ParseError(f"Geçersiz ay: {month!r}")
    if not 1990 <= year <= 2100:
        raise ParseError(f"Geçersiz yıl: {year!r}")
    last_day = monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}"


def quarter_bounds(year: int, month: int) -> tuple[str, str]:
    """Return ISO period start and end for the calendar quarter holding `month`."""
    if not 1 <= month <= 12:
        raise ParseError(f"Geçersiz ay: {month!r}")
    first = 3 * ((month - 1) // 3) + 1
    start, _ = month_bounds(year, first)
    _, end = month_bounds(year, first + 2)
    return start, end


def week_bounds(observed: date, *, anchor: str = "end") -> tuple[str, str]:
    """Return ISO bounds for the week a weekly observation covers.

    TCMB publishes weekly credit rates against a single date. Whether that date
    is the first or the last day of the covered week is confirmed in D02; until
    then the choice stays an explicit argument instead of a hidden assumption.
    """
    if anchor == "end":
        start, end = observed - timedelta(days=6), observed
    elif anchor == "start":
        start, end = observed, observed + timedelta(days=6)
    else:
        raise ParseError(f"Bilinmeyen hafta çıpası: {anchor!r}")
    return start.isoformat(), end.isoformat()


def parse_source_date(raw: object) -> tuple[date, str]:
    """Parse a source date and report which granularity it carried.

    Returns the date plus one of `day`, `month`, `quarter` or `year`. EVDS
    uses `GG-AA-YYYY` for sub-monthly series, `YYYY-AA` for monthly,
    `YYYY-Qn` for quarterly (dated to the quarter's first day) and `YYYY` --
    sometimes as a JSON number -- for yearly ones, so the granularity decides
    how period bounds are built.
    """
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = str(raw)
    if not isinstance(raw, str) or not raw.strip():
        raise ParseError(f"Tarih alanı okunamadı: {raw!r}")
    text = raw.strip()
    quarter = re.fullmatch(r"(\d{4})-Q([1-4])", text)
    if quarter:
        return date(int(quarter.group(1)), 3 * int(quarter.group(2)) - 2, 1), "quarter"
    for pattern, grain in (("%d-%m-%Y", "day"), ("%Y-%m", "month"), ("%Y", "year")):
        try:
            return datetime.strptime(text, pattern).date(), grain
        except ValueError:
            continue
    raise ParseError(f"Bilinmeyen tarih biçimi: {raw!r}")


def parse_number(raw: object) -> float | None:
    """Convert a source cell to a float, or None when the source has no figure.

    An empty string, a null or a source "no data" marker means "not published"
    and stays missing all the way to the user.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ParseError(f"Sayısal alanda mantıksal değer: {raw!r}")
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if text in {"", "-", "null", "NULL", "ND", "nd"}:
            return None
        try:
            return float(text.replace(" ", ""))
        except ValueError as exc:
            raise ParseError(f"Sayıya çevrilemeyen değer: {raw!r}") from exc
    raise ParseError(f"Beklenmeyen değer tipi: {type(raw).__name__}")
