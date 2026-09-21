"""Raw ingestion for BDDK monthly, weekly and FinTürk report endpoints."""

from __future__ import annotations

import json
import re
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

from .common import StoredResponse, utc_now, write_raw_and_manifest
from .http import HttpResponse, send


DEFAULT_REPORT_URL = (
    "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"
)
LANDING_PAGE_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/Gelismis"
WEEKLY_LANDING_PAGE_URL = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"
WEEKLY_REPORT_URL = (
    "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis/GelismisRaporGetir"
)
FINTURK_REPORT_URL = "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"


def fetch_monthly_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
    item_column: str,
    party: str = "10001",
    period: str = "1",
    currency: str = "TL",
    report_url: str = DEFAULT_REPORT_URL,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    chunk_key: str | None = None,
    allow_empty: bool = False,
    ingest_id: str | None = None,
    parties: Sequence[str] | None = None,
) -> StoredResponse:
    """Archive one report response unchanged.

    `parties` asks for several parties in one response (`taraf[]`, one row per
    party and month, the party's label in each row's first cell); without it
    the single `party` is sent as before.
    """
    _validate_month_range(start_year, start_month, end_year, end_month)
    if not re.fullmatch(r"\d+(?:,\d+)*", item_column):
        raise ValueError("BDDK kalem sütun kimliği sayısal olmalıdır")
    if not party.isdigit() or not period.isdigit():
        raise ValueError("BDDK taraf ve periyot kimlikleri sayısal olmalıdır")
    party_codes = tuple(parties) if parties is not None else ()
    if parties is not None and (not party_codes or not all(code.isdigit() for code in party_codes)):
        raise ValueError("BDDK taraf listesi boş olmayan sayısal kimliklerden oluşmalıdır")
    if currency not in {"TL", "USD"}:
        raise ValueError("BDDK para birimi TL veya USD olmalıdır")

    form = {
        "baslangicYil": str(start_year),
        "baslangicAy": str(start_month),
        "bitisYil": str(end_year),
        "bitisAy": str(end_month),
        "periyot": period,
        "paraBirimi": currency,
        "kalemSutun": item_column,
        "gosterimTuru": "grid",
    }
    party_fields = (
        [("taraf[]", code) for code in party_codes] if party_codes else [("taraf", party)]
    )
    if chunk_key is not None:
        form["chunk_key"] = _validate_chunk_key(chunk_key)
    body = urlencode([*form.items(), *party_fields]).encode("ascii")
    request = Request(
        report_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    started_at = utc_now()
    response = http_send(request, timeout_seconds=timeout_seconds)
    payload = _validate_report_response(response.content, allow_empty=allow_empty)
    row_count = len(payload["Json"]["data"]["rows"])

    return write_raw_and_manifest(
        repo_root=repo_root,
        source="bddk",
        family="monthly",
        dataset_id=dataset_id,
        content=response.content,
        extension=".json",
        request_record={
            "method": "POST",
            "url": report_url,
            "landing_page_url": LANDING_PAGE_URL,
            "parameters": {
                **form,
                **({"taraf[]": list(party_codes)} if party_codes else {"taraf": party}),
            },
            "credentials_included": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
            "validated_row_count": row_count,
        },
        started_at=started_at,
        ingest_id=ingest_id,
    )


def fetch_weekly_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    start_date: str,
    end_date: str,
    item_column: str,
    party: str = "10001",
    currency: str = "TL",
    landing_url: str = WEEKLY_LANDING_PAGE_URL,
    report_url: str = WEEKLY_REPORT_URL,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] | None = None,
    chunk_key: str | None = None,
) -> StoredResponse:
    """Fetch one BDDK weekly grid, preserving the anti-forgery exchange in Bronze.

    The token itself is sent only in the POST body.  It is intentionally omitted
    from the manifest because a raw ingestion manifest is an audit record, not a
    credential store.
    """

    start, end = _parse_iso_date_range(start_date, end_date)
    if not item_column.isdigit():
        raise ValueError("BDDK kalem sütun kimliği sayısal olmalıdır")
    if not party.isdigit():
        raise ValueError("BDDK taraf kimliği sayısal olmalıdır")
    if currency not in {"TL", "USD"}:
        raise ValueError("BDDK para birimi TL veya USD olmalıdır")

    request_sender = http_send or _cookie_sender()
    landing_request = Request(
        landing_url,
        method="GET",
        headers={"Accept": "text/html", "User-Agent": _USER_AGENT},
    )
    started_at = utc_now()
    landing_response = request_sender(landing_request, timeout_seconds=timeout_seconds)
    token = _anti_forgery_token(landing_response.content)
    form = {
        "BaslangicTarihi": start.strftime("%d.%m.%Y"),
        "BitisTarihi": end.strftime("%d.%m.%Y"),
        "dil": "tr",
        "Kalemler": item_column,
        "Taraflar": party,
        "SeciliParalar": currency,
        "kalemSutun": "Toplam",
        "__RequestVerificationToken": token,
    }
    if chunk_key is not None:
        form["chunk_key"] = _validate_chunk_key(chunk_key)
    response = request_sender(
        Request(
            report_url,
            data=urlencode(form).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "text/html",
                "User-Agent": _USER_AGENT,
            },
        ),
        timeout_seconds=timeout_seconds,
    )
    row_count = _validate_weekly_response(response.content)
    # Do not place the token in the recorded request parameters.
    manifest_form = {key: value for key, value in form.items() if key != "__RequestVerificationToken"}
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="bddk",
        family="weekly",
        dataset_id=dataset_id,
        content=response.content,
        extension=".html",
        request_record={
            "method": "POST",
            "url": report_url,
            "landing_page_url": landing_url,
            "parameters": manifest_form,
            "credentials_included": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
            "validated_row_count": row_count,
        },
        started_at=started_at,
    )


def fetch_finturk_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    table_id: str,
    period: str,
    party: str = "10001",
    city: str = "HEPSİ",
    report_url: str = FINTURK_REPORT_URL,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    chunk_key: str | None = None,
) -> StoredResponse:
    """Fetch one FinTürk panel response without collapsing province/total keys."""

    if not table_id.isdigit() or not party.isdigit():
        raise ValueError("FinTürk tablo ve taraf kimlikleri sayısal olmalıdır")
    _validate_year_month(period)
    if not city.strip():
        raise ValueError("FinTürk şehir anahtarı boş olamaz")
    form = {
        "tabloNo": table_id,
        "donem": period,
        "tarafList[0]": party,
        "sehirList[0]": city,
    }
    if chunk_key is not None:
        form["chunk_key"] = _validate_chunk_key(chunk_key)
    request = Request(
        report_url,
        data=urlencode(form).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": _USER_AGENT,
        },
    )
    started_at = utc_now()
    response = http_send(request, timeout_seconds=timeout_seconds)
    payload = _validate_finturk_response(response.content)
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="bddk",
        family="finturk",
        dataset_id=dataset_id,
        content=response.content,
        extension=".json",
        request_record={
            "method": "POST",
            "url": report_url,
            "parameters": form,
            "credentials_included": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
            "validated_row_count": len(payload["Json"]["data"]["rows"]),
        },
        started_at=started_at,
    )


def _validate_report_response(content: bytes, *, allow_empty: bool = False) -> dict:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("BDDK yanıtı geçerli JSON değil") from exc
    if payload.get("success") is not True:
        raise ValueError(f"BDDK raporu başarısız: {payload.get('error', 'bilinmeyen hata')}")
    rows = payload.get("Json", {}).get("data", {}).get("rows")
    if not isinstance(rows, list) or (not rows and not allow_empty):
        raise ValueError("BDDK yanıtında veri satırı yok")
    return payload


_USER_AGENT = "Project-Peanottsmor/0.1 (+traceable-ingestion)"
_TOKEN_RE = re.compile(
    rb"<input[^>]+name=[\"']__RequestVerificationToken[\"'][^>]+value=[\"']([^\"']+)",
    re.IGNORECASE,
)


def _cookie_sender() -> Callable[..., HttpResponse]:
    """Return a request sender whose cookie jar spans the weekly GET and POST."""

    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def _send(request: Request, *, timeout_seconds: float) -> HttpResponse:
        with opener.open(request, timeout=timeout_seconds) as response:
            return HttpResponse(
                content=response.read(),
                status=getattr(response, "status", 200),
                content_type=response.headers.get("Content-Type"),
                final_url=response.geturl(),
            )

    return _send


def _anti_forgery_token(content: bytes) -> str:
    match = _TOKEN_RE.search(content)
    if match:
        return match.group(1).decode("utf-8")
    for tag in re.findall(rb"<input\b[^>]*>", content, re.IGNORECASE):
        if not re.search(
            rb"\bname=[\"']__RequestVerificationToken[\"']", tag, re.IGNORECASE
        ):
            continue
        value = re.search(rb"\bvalue=[\"']([^\"']+)", tag, re.IGNORECASE)
        if value:
            return value.group(1).decode("utf-8")
    raise ValueError("BDDK haftalık açılış sayfasında anti-forgery token yok")


def _validate_weekly_response(content: bytes) -> int:
    text = content.decode("utf-8", errors="replace")
    table = re.search(
        r'<table[^>]+id=["\']TabloExcelGelismis2["\'][^>]*>(.*?)</table>',
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if table is None:
        raise ValueError("BDDK haftalık yanıtında TabloExcelGelismis2 tablosu yok")
    rows = re.findall(r"<tr\b", table.group(1), re.IGNORECASE)
    if len(rows) < 2:
        raise ValueError("BDDK haftalık yanıtında veri satırı yok")
    return len(rows) - 1


def _validate_finturk_response(content: bytes) -> dict:
    payload = _validate_report_response(content)
    columns = payload.get("Json", {}).get("colNames")
    if not isinstance(columns, list) or not columns:
        raise ValueError("FinTürk yanıtında sütun listesi yok")
    return payload


def _parse_iso_date_range(start_date: str, end_date: str) -> tuple[datetime, datetime]:
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("BDDK haftalık tarihi YYYY-MM-DD olmalıdır") from exc
    if start > end:
        raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz")
    return start, end


def _validate_year_month(value: str) -> None:
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError as exc:
        raise ValueError("FinTürk dönemi YYYY-MM olmalıdır") from exc


def _validate_chunk_key(value: str) -> str:
    if not re.fullmatch(r"[0-9_-]{7,40}", value):
        raise ValueError("chunk_key güvenli bir tarih aralığı olmalıdır")
    return value


def _validate_month_range(
    start_year: int, start_month: int, end_year: int, end_month: int
) -> None:
    start = datetime(start_year, start_month, 1)
    end = datetime(end_year, end_month, 1)
    if start > end:
        raise ValueError("Başlangıç ayı bitiş ayından sonra olamaz")
