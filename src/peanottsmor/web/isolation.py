"""Keyless, bounded subprocess wrapper for deterministic document parsing."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from typing import Any

from .errors import WebError
from .parsers import ParsedDocument

MAX_OCR_PDF_PAGES = 5
MAX_RENDERED_BYTES = 10 * 1024 * 1024


def worker_environment() -> dict[str, str]:
    """Minimal env for the parser worker: no API keys, no inherited secrets."""

    environment = {
        "PATH": os.environ.get("PATH", ""),
        "LANG": "C.UTF-8",
        "PYTHONIOENCODING": "utf-8",
    }
    if os.name == "nt":
        # Windows' interpreter needs these to resolve its own installation and
        # the per-user site-packages an editable install lands in; without
        # them the worker can start but fails to import `peanottsmor` at all.
        # SYSTEMDRIVE is required too: TEMP/TMP values often contain
        # `%SystemDrive%`, and an unset variable expands to a literal
        # `%SystemDrive%` folder in the working directory.
        for name in (
            "SYSTEMDRIVE",
            "SYSTEMROOT",
            "LOCALAPPDATA",
            "APPDATA",
            "TEMP",
            "TMP",
            "USERPROFILE",
        ):
            value = os.environ.get(name)
            if value:
                environment[name] = value
    return environment


def _limit_worker() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        memory = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    except (ImportError, OSError, ValueError):
        # Parent timeout and byte caps remain active on unsupported platforms.
        pass


def parse_isolated(
    content: bytes,
    *,
    media_type: str,
    source_url: str,
    timeout_seconds: float = 15.0,
) -> ParsedDocument:
    request = json.dumps(
        {
            "operation": "parse",
            "content": base64.b64encode(content).decode("ascii"),
            "media_type": media_type,
            "source_url": source_url,
        },
        separators=(",", ":"),
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "peanottsmor.web.worker"],
            input=request,
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            env=worker_environment(),
            preexec_fn=_limit_worker if os.name == "posix" else None,
        )
    except subprocess.TimeoutExpired as exc:
        raise WebError("parser_timeout", "Belge ayrıştırma zaman sınırını aştı") from exc
    if completed.returncode != 0:
        raise WebError("parser_failed", "Belge ayrıştırma alt süreci başarısız oldu")
    try:
        envelope: dict[str, Any] = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise WebError("parser_failed", "Belge ayrıştırıcı geçersiz çıktı üretti") from exc
    if not envelope.get("ok"):
        raise WebError(
            str(envelope.get("error_code", "parser_failed")),
            str(envelope.get("message", "Belge ayrıştırılamadı")),
        )
    return ParsedDocument.from_dict(envelope["document"])


def render_pdf_pages_isolated(
    content: bytes,
    *,
    page_numbers: tuple[int, ...],
    timeout_seconds: float = 15.0,
) -> tuple[tuple[int, bytes], ...]:
    if not page_numbers or len(page_numbers) > MAX_OCR_PDF_PAGES:
        raise WebError("ocr_required", "OCR sayfa seçimi boş veya sınırı aşıyor")
    if any(page < 1 or page > 200 for page in page_numbers):
        raise WebError("arguments_invalid", "PDF OCR sayfa numarası geçersiz")
    request = json.dumps(
        {
            "operation": "render_pdf_pages",
            "content": base64.b64encode(content).decode("ascii"),
            "page_numbers": page_numbers,
        },
        separators=(",", ":"),
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "peanottsmor.web.worker"],
            input=request,
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            env=worker_environment(),
            preexec_fn=_limit_worker if os.name == "posix" else None,
        )
    except subprocess.TimeoutExpired as exc:
        raise WebError("parser_timeout", "PDF sayfa görüntüleme zaman sınırını aştı") from exc
    if completed.returncode != 0:
        raise WebError("parser_failed", "PDF sayfa görüntüleme alt süreci başarısız oldu")
    try:
        envelope: dict[str, Any] = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise WebError("parser_failed", "PDF görüntüleyici geçersiz çıktı üretti") from exc
    if not envelope.get("ok"):
        raise WebError(
            str(envelope.get("error_code", "parser_failed")),
            str(envelope.get("message", "PDF sayfası görüntülenemedi")),
        )
    images = tuple(
        (int(item["page"]), base64.b64decode(item["content"], validate=True))
        for item in envelope["images"]
    )
    if sum(len(image) for _, image in images) > MAX_RENDERED_BYTES:
        raise WebError("content_too_large", "PDF OCR görüntüleri boyut sınırını aşıyor")
    return images
