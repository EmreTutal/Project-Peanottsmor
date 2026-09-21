"""Closed request contract for inspecting an already-fetched document."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DocumentToolRequest(BaseModel):
    """One bounded operation over a server-owned ``docN`` reference.

    ``input_ref`` is intentionally a short reference rather than an artifact
    id or URL.  The executor resolves it against the current conversation,
    keeping raw storage paths and arbitrary network locations outside model
    control.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["inspect", "extract", "excerpt"]
    input_ref: str = Field(min_length=1, max_length=64, pattern=r"^doc[1-9][0-9]*$")
    query: str | None = Field(default=None, min_length=1, max_length=400)
    section: Literal["text", "tables", "links"] = "text"
    cursor: str | None = Field(default=None, min_length=1, max_length=200)
    target: str | None = Field(default=None, min_length=1, max_length=400)
    table_id: str | None = Field(default=None, min_length=1, max_length=80)
    pages: tuple[int, ...] | None = Field(default=None, min_length=1, max_length=5)
    locale: Literal["tr_TR", "en_US"] | None = None
    passage_refs: tuple[str, ...] = Field(default=(), min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_operation_fields(self) -> "DocumentToolRequest":
        if self.operation == "extract" and self.target is None:
            raise ValueError("extract işlemi için target gerekir")
        if self.operation == "excerpt" and not self.passage_refs:
            raise ValueError("excerpt işlemi için inspect'ten seçilen passage_refs gerekir")
        if self.operation != "inspect" and self.cursor is not None:
            raise ValueError("cursor yalnız inspect işleminde kullanılabilir")
        if self.operation != "extract" and (
            self.target is not None or self.table_id is not None or self.pages is not None
        ):
            raise ValueError("target, table_id ve pages yalnız extract işleminde kullanılabilir")
        if self.operation != "excerpt" and self.passage_refs:
            raise ValueError("passage_refs yalnız excerpt işleminde kullanılabilir")
        return self
