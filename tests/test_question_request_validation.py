"""GUVENLIK_GUARDRAIL_PLANI.md section 5.1: an empty-after-trim question is
refused, and NUL / other control characters are rejected, while real Turkish
text and normal whitespace are kept intact.

The plan also asks for a UTF-8 byte ceiling "ahead of" the existing
4000-character cap (`max_length=4000`), framed as a transport-level check
before JSON parsing. Not added here: UTF-8 caps every code point at 4 bytes,
so 4000 characters is at most 16000 bytes -- strictly under the plan's own
16 KiB (16384-byte) figure. The existing character cap already makes a
separate byte cap on this field unreachable dead code; the plan's own
"before JSON/string parse" framing describes a future HTTP API's request
body, which this codebase does not have yet (CLI and Streamlit call the
orchestrator directly, no JSON-over-HTTP boundary exists to check bytes
against before parsing).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from peanottsmor.contracts import QuestionRequest


def test_whitespace_only_question_is_refused_even_within_min_length() -> None:
    with pytest.raises(ValidationError):
        QuestionRequest(question_tr="     ")


def test_turkish_characters_and_normal_whitespace_are_preserved() -> None:
    request = QuestionRequest(
        question_tr="Konut kredisi\nfaiz oranı ile birlikte şubat ayında nasıldı?"
    )
    assert "ı" in request.question_tr and "ş" in request.question_tr
    assert "\n" in request.question_tr


def test_nul_byte_is_rejected() -> None:
    with pytest.raises(ValidationError):
        QuestionRequest(question_tr="Konut kredisi\x00 faiz oranı nedir?")


def test_other_control_characters_are_rejected() -> None:
    with pytest.raises(ValidationError):
        QuestionRequest(question_tr="Konut kredisi\x1b[31m faiz oranı nedir?")


def test_question_at_the_existing_char_cap_with_wide_utf8_characters_is_accepted() -> None:
    # 4000 four-byte UTF-8 characters is 16000 bytes -- the worst case UTF-8
    # allows within the existing character cap, and it still fits comfortably
    # under any reasonable byte ceiling. Pins the reasoning in this module's
    # docstring: a separate byte cap would never actually reject anything
    # this field can hold.
    QuestionRequest(question_tr="𝄞" * 4000)
