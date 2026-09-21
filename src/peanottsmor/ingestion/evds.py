"""Raw EVDS3 ingestion with the API key only in the request header."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import quote
from urllib.request import Request

from .common import StoredResponse, utc_now, write_raw_and_manifest
from .http import HttpResponse, send
from .sync import completed_chunk_keys


DEFAULT_BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
SERIES_RE = re.compile(r"^[A-Z0-9._]+$")
INVENTORY_ACTIONS = ("categories", "datagroups", "serieList")


@dataclass(frozen=True)
class InventorySyncResult:
    """Completed raw inventory pages and the series they actually list."""

    pages: tuple[StoredResponse, ...]
    data_group_codes: tuple[str, ...]
    series: tuple["InventorySeries", ...]


@dataclass(frozen=True)
class InventorySeries:
    """A source-published EVDS series identity, not a catalog approval."""

    code: str
    title: str | None
    data_group_code: str


def build_series_url(
    *,
    base_url: str,
    series: Sequence[str],
    start_date: str,
    end_date: str,
    response_type: str = "json",
) -> str:
    if not series:
        raise ValueError("En az bir EVDS seri kodu gerekir")
    for code in series:
        if not SERIES_RE.fullmatch(code):
            raise ValueError(f"Geçersiz EVDS seri kodu: {code!r}")
    _parse_evds_date(start_date)
    _parse_evds_date(end_date)
    if _parse_evds_date(start_date) > _parse_evds_date(end_date):
        raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz")
    if response_type not in {"json", "csv", "xml"}:
        raise ValueError("EVDS yanıt tipi json, csv veya xml olmalıdır")
    joined = "-".join(series)
    return (
        f"{base_url.rstrip('/')}/series={quote(joined, safe='.-_')}"
        f"&startDate={quote(start_date)}&endDate={quote(end_date)}"
        f"&type={response_type}"
    )


def fetch_series_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    series: Sequence[str],
    start_date: str,
    end_date: str,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    chunk_key: str | None = None,
    ingest_id: str | None = None,
) -> StoredResponse:
    resolved_key = api_key or os.environ.get("EVDS_API_KEY")
    if not resolved_key:
        raise RuntimeError(
            "EVDS_API_KEY tanımlı değil. EVDS profilinden anahtarı alıp ortam "
            "değişkeni olarak verin; anahtarı dosyaya veya komut satırına yazmayın."
        )
    resolved_base = base_url or os.environ.get("EVDS_BASE_URL", DEFAULT_BASE_URL)
    url = build_series_url(
        base_url=resolved_base,
        series=series,
        start_date=start_date,
        end_date=end_date,
    )
    request = Request(
        url,
        method="GET",
        headers={
            "key": resolved_key,
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    started_at = utc_now()
    response = http_send(request, timeout_seconds=timeout_seconds)
    _validate_json_response(response.content)

    return write_raw_and_manifest(
        repo_root=repo_root,
        source="evds",
        family=None,
        dataset_id=dataset_id,
        content=response.content,
        extension=".json",
        request_record={
            "method": "GET",
            "url": url,
            "parameters": {
                "series": list(series),
                "start_date": start_date,
                "end_date": end_date,
                "type": "json",
                **({"chunk_key": _validate_chunk_key(chunk_key)} if chunk_key else {}),
            },
            "credential_transport": "key request header",
            "credentials_included_in_manifest": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
        },
        started_at=started_at,
        ingest_id=ingest_id,
    )


def build_inventory_url(
    *,
    base_url: str,
    action: str,
    data_group_code: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
) -> str:
    """Build EVDS3 metadata URLs in its documented path-parameter form."""

    if action not in INVENTORY_ACTIONS:
        raise ValueError(f"Bilinmeyen EVDS envanter işlemi: {action!r}")
    parameters = ["type=json"]
    if action == "datagroups":
        parameters.insert(0, "mode=0")
    if action == "serieList":
        if not data_group_code or not re.fullmatch(r"[A-Za-z0-9_]+", data_group_code):
            raise ValueError("EVDS veri grubu kodu güvenli bir kimlik olmalıdır")
        parameters.insert(0, f"code={quote(data_group_code, safe='_')}")
    elif data_group_code is not None:
        raise ValueError(f"{action} için veri grubu kodu verilmez")
    if page is not None:
        if page < 1:
            raise ValueError("EVDS envanter sayfası en az 1 olmalıdır")
        parameters.append(f"page={page}")
    if page_size is not None:
        if not 1 <= page_size <= 1000:
            raise ValueError("EVDS envanter sayfa boyutu 1 ile 1000 arasında olmalıdır")
        parameters.append(f"pageSize={page_size}")
    return f"{base_url.rstrip('/')}/{action}/{'&'.join(parameters)}"


def fetch_inventory_page_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    action: str,
    api_key: str | None = None,
    base_url: str | None = None,
    data_group_code: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    chunk_key: str | None = None,
) -> StoredResponse:
    """Archive one unchanged EVDS metadata page as an immutable inventory chunk."""

    resolved_key = api_key or os.environ.get("EVDS_API_KEY")
    if not resolved_key:
        raise RuntimeError("EVDS envanteri için EVDS_API_KEY ortam değişkeni gerekir")
    resolved_base = base_url or os.environ.get("EVDS_BASE_URL", DEFAULT_BASE_URL)
    url = build_inventory_url(
        base_url=resolved_base,
        action=action,
        data_group_code=data_group_code,
        page=page,
        page_size=page_size,
    )
    request = Request(
        url,
        method="GET",
        headers={
            "key": resolved_key,
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    started_at = utc_now()
    response = http_send(request, timeout_seconds=timeout_seconds)
    payload = _inventory_payload(response.content)
    parameters: dict[str, object] = {
        "action": action,
        "data_group_code": data_group_code,
        "page": page,
        "page_size": page_size,
    }
    if chunk_key is not None:
        parameters["chunk_key"] = _validate_chunk_key(chunk_key)
    return write_raw_and_manifest(
        repo_root=repo_root,
        source="evds",
        family="inventory",
        dataset_id=dataset_id,
        content=response.content,
        extension=".json",
        request_record={
            "method": "GET",
            "url": url,
            "parameters": parameters,
            "credential_transport": "key request header",
            "credentials_included_in_manifest": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
            "validated_record_count": _record_count(payload),
        },
        started_at=started_at,
    )


def sync_full_inventory(
    *,
    repo_root: Path,
    dataset_id: str = "evds_series_inventory",
    api_key: str | None = None,
    base_url: str | None = None,
    page_size: int = 1000,
    resume: bool = True,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
) -> InventorySyncResult:
    """Fetch all listed EVDS data-group series pages, resuming completed chunks.

    The service exposes the full data-group list in one metadata response.  Each
    group is still a separately recorded chunk so an interruption can resume
    without pretending a partial inventory is a completed all-series inventory.
    """

    completed = (
        completed_chunk_keys(repo_root, source="evds", family="inventory", dataset_id=dataset_id)
        if resume
        else set()
    )
    pages: list[StoredResponse] = []
    groups_key = "inventory_datagroups"
    if groups_key not in completed:
        groups_page = fetch_inventory_page_raw(
            repo_root=repo_root,
            dataset_id=dataset_id,
            action="datagroups",
            api_key=api_key,
            base_url=base_url,
            page_size=page_size,
            timeout_seconds=timeout_seconds,
            http_send=http_send,
            chunk_key=groups_key,
        )
        pages.append(groups_page)
        group_content = groups_page.raw_path.read_bytes()
    else:
        group_content = _completed_chunk_content(
            repo_root, source="evds", family="inventory", dataset_id=dataset_id, chunk_key=groups_key
        )
    data_group_codes = _data_group_codes(_inventory_payload(group_content))
    if not data_group_codes:
        raise ValueError("EVDS veri grubu envanterinde hiç DATAGROUP_CODE bulunamadı")
    series: list[InventorySeries] = []
    for code in data_group_codes:
        page_number = 1
        while True:
            chunk_key = f"inventory_{code.lower()}_page_{page_number:05d}"
            if chunk_key in completed:
                series_content = _completed_chunk_content(
                    repo_root, source="evds", family="inventory", dataset_id=dataset_id, chunk_key=chunk_key
                )
            else:
                page = fetch_inventory_page_raw(
                    repo_root=repo_root,
                    dataset_id=dataset_id,
                    action="serieList",
                    data_group_code=code,
                    api_key=api_key,
                    base_url=base_url,
                    page=page_number,
                    page_size=page_size,
                    timeout_seconds=timeout_seconds,
                    http_send=http_send,
                    chunk_key=chunk_key,
                )
                pages.append(page)
                series_content = page.raw_path.read_bytes()
            payload = _inventory_payload(series_content)
            series.extend(_inventory_series(payload, code))
            if not _has_next_inventory_page(payload, page_number=page_number, page_size=page_size):
                break
            page_number += 1
    deduplicated = {item.code: item for item in series}
    return InventorySyncResult(
        pages=tuple(pages),
        data_group_codes=tuple(data_group_codes),
        series=tuple(deduplicated[code] for code in sorted(deduplicated)),
    )


def _parse_evds_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%d-%m-%Y")
    except ValueError as exc:
        raise ValueError(f"EVDS tarihi gg-aa-yyyy olmalıdır: {value!r}") from exc


def _validate_json_response(content: bytes) -> None:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("EVDS yanıtı geçerli JSON değil") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise ValueError(f"EVDS hatası: {payload['error']}")


def _inventory_payload(content: bytes) -> object:
    _validate_json_response(content)
    payload = json.loads(content)
    if not isinstance(payload, (dict, list)):
        raise ValueError("EVDS envanter yanıtı JSON nesnesi veya listesi değil")
    return payload


def _record_count(payload: object) -> int:
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for key in ("items", "categories", "datagroups", "series"):
            value = payload.get(key)
            if isinstance(value, list):
                return len(value)
    return 0


def _data_group_codes(payload: object) -> list[str]:
    found: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key.upper() == "DATAGROUP_CODE" and isinstance(item, str):
                    if re.fullmatch(r"[A-Za-z0-9_]+", item):
                        found.add(item)
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(payload)
    return sorted(found)


def _inventory_series(payload: object, data_group_code: str) -> list[InventorySeries]:
    entries: list[InventorySeries] = []

    def visit(value: object) -> None:
        if isinstance(value, dict):
            code = value.get("SERIE_CODE") or value.get("SERIES_CODE")
            if isinstance(code, str) and SERIES_RE.fullmatch(code):
                title = value.get("SERIE_NAME") or value.get("SERIES_NAME")
                entries.append(
                    InventorySeries(
                        code=code,
                        title=title.strip() if isinstance(title, str) and title.strip() else None,
                        data_group_code=data_group_code,
                    )
                )
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(payload)
    return entries


def _has_next_inventory_page(payload: object, *, page_number: int, page_size: int) -> bool:
    """Continue only when the source explicitly supplies a total or next-page flag."""

    if not isinstance(payload, dict):
        return False
    for key in ("hasMore", "has_more", "HAS_MORE"):
        value = payload.get(key)
        if isinstance(value, bool):
            return value
    for key in ("totalCount", "total_count", "TOTAL_COUNT"):
        total = payload.get(key)
        try:
            return int(total) > page_number * page_size
        except (TypeError, ValueError):
            continue
    return False


def _completed_chunk_content(
    repo_root: Path,
    *,
    source: str,
    family: str,
    dataset_id: str,
    chunk_key: str,
) -> bytes:
    manifests = repo_root.resolve() / "data" / "manifests" / "ingestion"
    for path in sorted(manifests.glob("*.json"), reverse=True):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        request = manifest.get("request")
        parameters = request.get("parameters") if isinstance(request, dict) else None
        if (
            manifest.get("status") == "complete"
            and manifest.get("source") == source
            and manifest.get("family") == family
            and manifest.get("dataset_id") == dataset_id
            and isinstance(parameters, dict)
            and parameters.get("chunk_key") == chunk_key
        ):
            files = manifest.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                raw_path = repo_root.resolve() / str(files[0].get("path", ""))
                if raw_path.is_file():
                    return raw_path.read_bytes()
    raise ValueError(f"Tamamlanmış EVDS envanter parçası okunamadı: {chunk_key}")


def _validate_chunk_key(value: str) -> str:
    if not re.fullmatch(r"[a-z0-9_-]{3,100}", value):
        raise ValueError("EVDS chunk_key güvenli bir kimlik olmalıdır")
    return value
