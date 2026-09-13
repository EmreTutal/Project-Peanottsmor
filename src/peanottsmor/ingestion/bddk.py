"""Raw ingestion for BDDK's monthly advanced-report web endpoint."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode
from urllib.request import Request

from .common import StoredResponse, utc_now, write_raw_and_manifest
from .http import HttpResponse, send


DEFAULT_REPORT_URL = (
    "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"
)
LANDING_PAGE_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/Gelismis"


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
) -> StoredResponse:
    _validate_month_range(start_year, start_month, end_year, end_month)
    if not item_column.isdigit():
        raise ValueError("BDDK kalem sütun kimliği sayısal olmalıdır")
    if not party.isdigit() or not period.isdigit():
        raise ValueError("BDDK taraf ve periyot kimlikleri sayısal olmalıdır")
    if currency not in {"TL", "USD"}:
        raise ValueError("BDDK para birimi TL veya USD olmalıdır")

    form = {
        "baslangicYil": str(start_year),
        "baslangicAy": str(start_month),
        "bitisYil": str(end_year),
        "bitisAy": str(end_month),
        "periyot": period,
        "paraBirimi": currency,
        "taraf": party,
        "kalemSutun": item_column,
        "gosterimTuru": "grid",
    }
    body = urlencode(form).encode("ascii")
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
    payload = _validate_report_response(response.content)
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
            "parameters": form,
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


def _validate_report_response(content: bytes) -> dict:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("BDDK yanıtı geçerli JSON değil") from exc
    if payload.get("success") is not True:
        raise ValueError(f"BDDK raporu başarısız: {payload.get('error', 'bilinmeyen hata')}")
    rows = payload.get("Json", {}).get("data", {}).get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("BDDK yanıtında veri satırı yok")
    return payload


def _validate_month_range(
    start_year: int, start_month: int, end_year: int, end_month: int
) -> None:
    start = datetime(start_year, start_month, 1)
    end = datetime(end_year, end_month, 1)
    if start > end:
        raise ValueError("Başlangıç ayı bitiş ayından sonra olamaz")

