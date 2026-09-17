"""Expected web-boundary refusals."""

from __future__ import annotations


class WebError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        diagnostics: object | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.diagnostics = diagnostics
