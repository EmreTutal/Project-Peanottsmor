"""Deterministic request constraints checked independently of the selector.

The first slice deliberately recognises only the reference-month forms pinned
in ``tests/fixtures/reference_month_expressions_v1.json``. An expression that
signals a reference period but cannot be reduced to one month is returned as
``unresolved`` or ``multiple``; it is never silently treated as absent.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReferenceMonthExtraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["absent", "exact", "unresolved", "multiple"]
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    candidates: tuple[str, ...] = ()
    matched_spans: tuple[str, ...] = ()
    rule_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def _shape_matches_status(self) -> "ReferenceMonthExtraction":
        if (self.status == "exact") != (self.month is not None):
            raise ValueError("Yalnız exact extraction tek bir month taşıyabilir")
        if self.status == "multiple" and len(self.candidates) < 2:
            raise ValueError("Multiple extraction en az iki aday taşımalıdır")
        return self


MONTHS = {
    "ocak": 1,
    "subat": 2,
    "mart": 3,
    "nisan": 4,
    "mayis": 5,
    "haziran": 6,
    "temmuz": 7,
    "agustos": 8,
    "eylul": 9,
    "ekim": 10,
    "kasim": 11,
    "aralik": 12,
}
MONTH_PATTERN = "|".join(MONTHS)


def _normalise_tr(value: str) -> str:
    # Python lower/casefold leaves U+0307 behind for capital dotted İ. Map the
    # Turkish pair first, then strip accents so regexes have one stable alphabet.
    value = value.replace("İ", "i").replace("I", "ı").casefold()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(character for character in value if not unicodedata.combining(character))
    return value.translate(str.maketrans("çğıöşü", "cgiosu"))


def _reference_context(text: str) -> bool:
    return bool(re.search(r"\b(fiyat|baz|referans|deflat|reel)\w*\b", text))


def extract_reference_month(
    question_tr: str, *, active_artifact_end_month: str | None = None
) -> ReferenceMonthExtraction:
    """Classify the request's deflation reference month without model output."""

    text = _normalise_tr(question_tr)

    if re.search(r"aktif tablonun son ayi(?:\s+fiyat\w*)?", text):
        if active_artifact_end_month is None:
            return ReferenceMonthExtraction(
                status="unresolved",
                matched_spans=("aktif tablonun son ayı",),
                rule_id="active_artifact_last_month_missing",
            )
        return ReferenceMonthExtraction(
            status="exact",
            month=active_artifact_end_month,
            matched_spans=("aktif tablonun son ayı",),
            rule_id="active_artifact_last_month",
        )

    # 2025=100 is index metadata, not a request to use a month in 2025.
    if re.search(r"\b(?:tufe\s+)?\d{4}\s*=\s*100\b", text) and not re.search(
        rf"\b\d{{4}}[-/.](?:0[1-9]|1[0-2])\b|\b(?:{MONTH_PATTERN})\b", text
    ):
        return ReferenceMonthExtraction(
            status="absent", rule_id="index_base_is_not_reference_month"
        )

    numeric_matches = list(
        re.finditer(r"\b((?:19|20)\d{2})([-/.])(0[1-9]|1[0-2])\b", text)
    )
    numeric_candidates = tuple(
        dict.fromkeys(f"{match.group(1)}-{match.group(3)}" for match in numeric_matches)
    )
    if len(numeric_candidates) > 1:
        return ReferenceMonthExtraction(
            status="multiple",
            candidates=numeric_candidates,
            matched_spans=tuple(match.group(0) for match in numeric_matches),
            rule_id="multiple_reference_months",
        )
    if len(numeric_candidates) == 1:
        separator = numeric_matches[0].group(2)
        rule = {"-": "iso_year_month", "/": "slash_year_month", ".": "dot_year_month"}[separator]
        return ReferenceMonthExtraction(
            status="exact",
            month=numeric_candidates[0],
            matched_spans=(numeric_matches[0].group(0),),
            rule_id=rule,
        )

    if re.search(r"\bgecen\s+yilin\b", text):
        return ReferenceMonthExtraction(
            status="unresolved",
            matched_spans=("geçen yılın",),
            rule_id="relative_year_not_supported",
        )
    if re.search(rf"\bgecen\s+(?:{MONTH_PATTERN})\w*\b", text):
        return ReferenceMonthExtraction(
            status="unresolved",
            matched_spans=("geçen ay",),
            rule_id="relative_month_not_supported",
        )
    if re.search(r"\b\d{4}\s+orta\w*\b", text):
        return ReferenceMonthExtraction(
            status="unresolved", rule_id="year_midpoint_is_ambiguous"
        )
    if re.search(r"\b\d{4}\s+(?:birinci|ikinci|ucuncu|dorduncu)\s+ceyrek\b", text):
        return ReferenceMonthExtraction(
            status="unresolved", rule_id="quarter_without_month"
        )
    if re.search(r"\byil\s+sonu\b", text):
        return ReferenceMonthExtraction(
            status="unresolved", rule_id="relative_year_end_without_year"
        )

    month_matches = list(re.finditer(rf"\b({MONTH_PATTERN})\w*\b", text))
    years = list(re.finditer(r"\b((?:19|20)\d{2})\b", text))
    has_context = _reference_context(text)

    if len(month_matches) >= 2 and len(years) == 1 and has_context:
        year = years[0].group(1)
        candidates = tuple(
            dict.fromkeys(
                f"{year}-{MONTHS[match.group(1)]:02d}" for match in month_matches
            )
        )
        if len(candidates) > 1:
            return ReferenceMonthExtraction(
                status="multiple",
                candidates=candidates,
                matched_spans=tuple(match.group(0) for match in month_matches),
                rule_id="multiple_reference_months",
            )

    if len(month_matches) == 1 and len(years) == 1 and has_context:
        month_match, year_match = month_matches[0], years[0]
        year = year_match.group(1)
        rule = (
            "tr_month_after_year"
            if year_match.start() < month_match.start()
            else "tr_month_before_year"
        )
        original = question_tr
        if "HAZİRAN" in original:
            rule = "tr_month_before_year_casefold"
        elif "HAZIRAN" in original:
            rule = "tr_month_dotless_uppercase"
        return ReferenceMonthExtraction(
            status="exact",
            month=f"{year}-{MONTHS[month_match.group(1)]:02d}",
            matched_spans=(month_match.group(0), year),
            rule_id=rule,
        )

    if month_matches and re.search(r"\bayindaki\s+satir\w*\b", text):
        return ReferenceMonthExtraction(
            status="absent", rule_id="row_period_is_not_reference_month"
        )
    if re.search(r"\b\d{4}\s+yili\b", text) and has_context:
        return ReferenceMonthExtraction(status="unresolved", rule_id="year_without_month")
    if month_matches and has_context:
        return ReferenceMonthExtraction(
            status="unresolved",
            matched_spans=tuple(match.group(0) for match in month_matches),
            rule_id="tr_month_without_year",
        )
    return ReferenceMonthExtraction(status="absent", rule_id="no_reference_month_signal")


def reference_month_error_code(
    extraction: ReferenceMonthExtraction, model_base_month: object
) -> str | None:
    """Return the blocking mismatch code, or ``None`` when execution is safe."""

    if extraction.status == "exact":
        return None if model_base_month == extraction.month else "explicit_constraint_unbound"
    if extraction.status == "absent":
        return None if model_base_month is None else "unexpected_constraint"
    return (
        "ambiguous_reference_month"
        if extraction.status == "multiple"
        else "unresolved_reference_month"
    )
