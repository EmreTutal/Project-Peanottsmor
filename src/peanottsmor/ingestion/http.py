"""Small HTTP adapter so ingestion code stays testable without network access."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class HttpResponse:
    content: bytes
    status: int
    content_type: str | None
    final_url: str


def send(request: Request, *, timeout_seconds: float) -> HttpResponse:
    with urlopen(request, timeout=timeout_seconds) as response:
        return HttpResponse(
            content=response.read(),
            status=getattr(response, "status", 200),
            content_type=response.headers.get("Content-Type"),
            final_url=response.geturl(),
        )

