"""TLS trust policy for the public HTTPS fetcher.

Hostname verification and certificate expiry stay on. A reviewed CA bundle may
be supplied through ``WEB_CA_BUNDLE``; the file bytes are hashed, not the PEM
text of any one certificate. Verification is never disabled.
"""

from __future__ import annotations

import hashlib
import os
import ssl
from dataclasses import dataclass
from pathlib import Path

from .errors import WebError


@dataclass(frozen=True)
class TlsDiagnostics:
    """Redacted handshake facts. Never includes certificates or secrets."""

    hostname: str | None
    issuer_cn: str | None
    reason: str | None


@dataclass(frozen=True)
class TlsTrace:
    """Successful-path TLS facts recorded on a fetch, never a cert dump."""

    hostname_verified: bool = True
    ca_bundle_sha256: str | None = None


@dataclass(frozen=True)
class TlsTrustPolicy:
    """Platform default trust, or an optional reviewed CA bundle file."""

    ca_bundle_path: str | None = None
    bundle_sha256: str | None = None

    @classmethod
    def from_bundle_path(cls, path: str) -> "TlsTrustPolicy":
        bundle = Path(path)
        try:
            data = bundle.read_bytes()
        except OSError as exc:
            raise WebError("arguments_invalid", "TLS CA paketi okunamadı") from exc
        return cls(
            ca_bundle_path=str(bundle),
            bundle_sha256=hashlib.sha256(data).hexdigest(),
        )

    @classmethod
    def from_env(cls) -> "TlsTrustPolicy":
        raw = os.environ.get("WEB_CA_BUNDLE", "").strip()
        if not raw:
            return cls()
        return cls.from_bundle_path(raw)

    def ssl_context(self) -> ssl.SSLContext:
        context = ssl.create_default_context()
        if self.ca_bundle_path:
            try:
                context.load_verify_locations(cafile=self.ca_bundle_path)
            except OSError as exc:
                raise WebError("arguments_invalid", "TLS CA paketi okunamadı") from exc
        if (not context.check_hostname) or context.verify_mode != ssl.CERT_REQUIRED:
            raise WebError("tls_unverified", "TLS doğrulama politikası güvenli değil")
        return context

    def trace(self) -> TlsTrace:
        return TlsTrace(hostname_verified=True, ca_bundle_sha256=self.bundle_sha256)


def _safe_reason(exc: BaseException) -> str:
    text = str(exc)
    if "-----BEGIN" in text.upper() or "PRIVATE KEY" in text.upper():
        return "CERTIFICATE_VERIFY_FAILED"
    verify_message = getattr(exc, "verify_message", None)
    if isinstance(verify_message, str) and verify_message and "-----BEGIN" not in verify_message:
        return verify_message[:200]
    verify_code = getattr(exc, "verify_code", None)
    if verify_code is not None:
        return str(verify_code)
    compact = " ".join(text.split())
    return compact[:200] or "CERTIFICATE_VERIFY_FAILED"


def _issuer_cn(exc: BaseException) -> str | None:
    verify_message = getattr(exc, "verify_message", None)
    if not isinstance(verify_message, str) or "-----BEGIN" in verify_message:
        return None
    marker = "CN="
    upper = verify_message
    index = upper.upper().find(marker)
    if index < 0:
        return None
    rest = verify_message[index + len(marker) :]
    token = rest.split(",", 1)[0].split("/", 1)[0].strip()
    if not token or len(token) > 200:
        return None
    return token


def tls_unverified_error(exc: BaseException, *, hostname: str | None) -> WebError:
    """Map a certificate verification failure to a secret-free WebError."""

    return WebError(
        "tls_unverified",
        "TLS sertifikası doğrulanamadı",
        diagnostics=TlsDiagnostics(
            hostname=hostname,
            issuer_cn=_issuer_cn(exc),
            reason=_safe_reason(exc),
        ),
    )


def is_certificate_verification_error(exc: BaseException) -> bool:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    if isinstance(exc, ssl.SSLError):
        reason = getattr(exc, "reason", "") or str(exc)
        token = str(reason).upper()
        return "CERTIFICATE_VERIFY_FAILED" in token or "CERTIFICATE" in token
    return False
