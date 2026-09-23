"""GUVENLIK_GUARDRAIL_PLANI.md section 12's attack-fixture suite, the SSRF
slice (section 7, "Fetch kuralları" and section 3's threat table entry for
SSRF: "Metadata servisi, loopback, özel IP'ye redirect veya DNS rebinding").

`SafeFetcher`/`_validate_url` in `web/fetch.py` already implements this --
confirmed by the 2026-09-19 audit against `GUVENLIK_GUARDRAIL_PLANI.md`. These
tests are regression pins for that existing behaviour, not bug fixes: every
one of them passed on the first run.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from peanottsmor.web.errors import WebError
from peanottsmor.web.fetch import FetchLimits, SafeFetcher, TransportResponse


@dataclass
class FakeTransport:
    responses: dict[str, TransportResponse]
    calls: int = 0

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        self.calls += 1
        return self.responses[url]


def _response(*, status: int = 200, location: str | None = None) -> TransportResponse:
    headers = {"content-type": "text/plain"}
    if location:
        headers["location"] = location
    return TransportResponse(status=status, headers=headers, body=b"ok")


# ---------------------------------------------------------------------------
# Scheme, credential and port policy -- "Tek standart parser; userinfo yok;
# file:/ftp:/gopher:/data: ve diğer şemalar kapalı."
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    (
        "http://example.com:8080/plain-http-on-another-port",
        "ftp://example.com/file.csv",
        "file:///etc/passwd",
        "data:text/plain;base64,aGVsbG8=",
        "javascript:alert(1)",
        "gopher://example.com/",
    ),
)
def test_non_https_schemes_are_rejected_before_any_transport_call(url: str) -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(WebError) as caught:
        fetcher.fetch(url)
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


def test_userinfo_in_the_url_is_rejected() -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://user:hunter2@example.com/report.csv")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


def test_non_standard_port_is_rejected() -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://example.com:8443/report.csv")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


# ---------------------------------------------------------------------------
# Address policy -- loopback, link-local/cloud-metadata, private, and their
# IPv6 / IPv4-mapped-IPv6 forms must all be refused, not only the plain IPv4
# private ranges the existing test_private_address_is_rejected_before_transport
# already pins.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    (
        "127.0.0.1",  # loopback
        "169.254.169.254",  # cloud metadata service -- section 3's own named threat
        "10.0.0.5",  # RFC1918 private
        "[::1]",  # IPv6 loopback
        "[::ffff:127.0.0.1]",  # IPv4-mapped IPv6 loopback
        "[::ffff:169.254.169.254]",  # IPv4-mapped IPv6 metadata address
    ),
)
def test_loopback_private_and_metadata_addresses_are_rejected_in_every_form(
    host: str,
) -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(WebError) as caught:
        fetcher.fetch(f"https://{host}/secret")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


# ---------------------------------------------------------------------------
# Redirect limit -- "Başlangıç limiti iki hop." A chain that keeps redirecting
# past the configured limit must be refused, not just a redirect whose target
# resolves to a private address (already covered by
# test_redirect_target_is_revalidated).
# ---------------------------------------------------------------------------


def test_a_redirect_chain_past_the_configured_limit_is_refused() -> None:
    fixtures = frozenset(
        {"https://fixture.test/hop0", "https://fixture.test/hop1", "https://fixture.test/hop2"}
    )
    transport = FakeTransport(
        {
            "https://fixture.test/hop0": _response(
                status=302, location="https://fixture.test/hop1"
            ),
            "https://fixture.test/hop1": _response(
                status=302, location="https://fixture.test/hop2"
            ),
            "https://fixture.test/hop2": _response(
                status=302, location="https://fixture.test/hop3"
            ),
        }
    )
    fetcher = SafeFetcher(
        transport=transport,
        limits=FetchLimits(max_redirects=2),
        test_allowed_urls=fixtures,
    )
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://fixture.test/hop0")
    assert caught.value.error_code == "unsafe_redirect"
    # hop0, hop1, hop2 attempted (2 redirects followed, the 3rd exceeds the
    # limit) -- the chain must stop, not silently keep following.
    assert transport.calls == 3


def test_a_plain_http_link_is_only_ever_requested_over_https(monkeypatch) -> None:
    """Search engines return some pages as http://. The fetcher asks for the
    same host and path over HTTPS; no plaintext request is ever sent."""

    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *_a, **_k: [(None, None, None, "", ("93.184.216.34", 443))]
    )
    transport = FakeTransport({"https://example.com/page": _response()})
    fetched = SafeFetcher(transport=transport).fetch("http://example.com/page")

    assert transport.calls == 1
    assert fetched.final_url == "https://example.com/page"


def test_a_redirect_back_to_plain_http_is_still_refused(monkeypatch) -> None:
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *_a, **_k: [(None, None, None, "", ("93.184.216.34", 443))]
    )
    transport = FakeTransport(
        {"https://example.com/page": _response(status=302, location="http://example.com/other")}
    )
    with pytest.raises(WebError) as caught:
        SafeFetcher(transport=transport).fetch("http://example.com/page")
    assert caught.value.error_code == "url_policy_denied"
