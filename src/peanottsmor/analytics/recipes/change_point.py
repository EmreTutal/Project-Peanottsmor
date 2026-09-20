"""change_point@1.0.0: months where the typical level or growth of a column changed.

The recipe answers one narrow question about one column of the active table:
at which months does a mean-shift model (PELT, L2 cost) place a break, and do
those breaks survive halving the penalty and raising it by half. It reports dates,
segments, the method and its parameters. It never reports a cause: a break
coinciding with an event is a coincidence until something else shows more.

The model chooses the column, the window and two tuning knobs. It does not
choose the transform when the series registry can: a rate is analysed in
level, a stock as month-on-month growth. A column the registry does not know
gets no automatic transform, and the run is refused until one is stated.
"""

from __future__ import annotations

import csv
import hashlib
import io
from typing import Literal

import numpy as np
import ruptures
from pydantic import BaseModel, ConfigDict, Field

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...evidence.recipe_claims import analytics_claim
from ...scripts.spec import ExecutionContext, ScriptExecutionError, recipe_definition
from ...scripts.caveats import finding_caveats
from ...scripts.value_extractors import change_point_values
from ..column_semantics import lineage
from ..primitives import TransformKind, apply_transform, auto_transform_for, zscore
from ._common import (
    active_dataset_sha256,
    inherited_runtime_evidence,
    resolve_semantics,
    runtime_semantics,
)


SCRIPT_REF = ScriptRef(script_id="change_point", version="1.0.0")
METHOD = "pelt_l2"
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
REGIME_COLUMN_PREFIX = "regime_"
#: MVP tables key rows by `month_start`; Lakehouse-produced tables by `period`.
ROW_KEYS = ("month_start", "period")
#: Below this many observations a segment model on monthly data says nothing.
MIN_OBSERVATIONS = 24
#: A breakpoint is stable when a break lands within this many months of it at
#: both sensitivity penalties.
STABILITY_TOLERANCE_MONTHS = 1
#: Sensitivity band around the requested penalty: half of it and one and a
#: half times it. Doubling was too strict on monthly growth series: a break
#: PELT keeps at every penalty up to 1.6x disappeared at 2x.
SENSITIVITY_MULTIPLIERS = (0.5, 1.0, 1.5)
#: The summary must stay under about 1 KB; beyond this many breakpoints the
#: rest are counted, kept in evidence, and left out of the summary.
MAX_SUMMARY_BREAKPOINTS = 4
MEAN_DECIMALS = 4
CAUSE_DISCLAIMER_TR = "Kırılma tarihi tek başına neden göstermez."


TransformParam = Literal["auto", "none", "pct_change", "log_diff"]


class ChangePointParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(
        min_length=1,
        description="Aktif tablodaki tek bir sayısal sütunun adı.",
    )
    transform: TransformParam = Field(
        default="auto",
        description=(
            "Yalnızca seri kayıtta yoksa açıkça verilir; 'auto' kayıttaki "
            "stok/akım bilgisinden çözülür."
        ),
    )
    penalty: float = Field(
        default=5.0,
        ge=1.0,
        le=20.0,
        description="PELT cezası; standartlaştırılmış seriye uygulanır.",
    )
    min_segment_months: int = Field(default=6, ge=3, le=24)
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)


def transform_warning_tr(column: str, kind: TransformKind) -> str:
    labels = {
        "pct_change": "aylık yüzde değişim",
        "log_diff": "logaritmik fark",
        "diff": "aylık fark",
    }
    return (
        f"{column} sütunu seviye yerine {labels[kind]} olarak analiz edildi; "
        "kırılmalar büyüme hızındaki değişimleri gösterir."
    )


DROPPED_FIRST_ROW_WARNING_TR = (
    "Dönüşüm nedeniyle pencerenin ilk ayı analiz dışı bırakıldı; bu satır için "
    "rejim değeri boş bırakıldı."
)
CONSTANT_SERIES_WARNING_TR = (
    "Dönüştürülmüş seri sabittir; kırılma aranacak bir değişkenlik yoktur."
)
SHORT_WINDOW_WARNING_TR = (
    "Gözlem sayısı asgari dönem uzunluğunun iki katından az olduğu için PELT bu "
    "dönem uzunluğunda hiçbir kırılma yerleştiremez; pencereyi genişletin veya "
    "asgari dönem uzunluğunu düşürün."
)
NO_STABLE_BREAK_WARNING_TR = (
    "Hassasiyet kontrolünde kararlı kalan kırılma bulunamadı; sonuç "
    "'inconclusive' olarak raporlandı."
)


def unstable_breakpoints_warning_tr(months: list[str]) -> str:
    return (
        "Şu kırılma adayları ceza yarıya indirildiğinde veya yarı yarıya "
        "artırıldığında kaybolduğu için kararsız sayıldı: " + ", ".join(months) + "."
    )


TRUNCATED_SUMMARY_WARNING_TR = (
    "Kırılma adayı sayısı özet sınırını aştı; özet yalnız ilk adayları listeler, "
    "tamamı kanıt dosyasındadır."
)


def table_sha256(rows: tuple[dict[str, str], ...]) -> str:
    """Hash the rows as the artifact store serialises them.

    `ArtifactStore.publish` writes `csv.DictWriter` output with `\\n` line
    endings and UTF-8 without a BOM; re-serialising the loaded rows the same
    way reproduces the file byte for byte, so this equals the table's
    recorded `sha256` without the recipe ever opening the artifact directory.
    """

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return hashlib.sha256(buffer.getvalue().encode("utf-8")).hexdigest()


def pelt_breakpoints(standardized: list[float], *, penalty: float, min_size: int) -> list[int]:
    """Indices at which a new segment starts, excluding the series end."""

    signal = np.asarray(standardized, dtype=float).reshape(-1, 1)
    if len(signal) < 2 * min_size:
        return []
    algorithm = ruptures.Pelt(model="l2", min_size=min_size, jump=1).fit(signal)
    return [int(index) for index in algorithm.predict(pen=penalty) if index < len(signal)]


def _round(value: float) -> float:
    return round(float(value), MEAN_DECIMALS)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def detect_change_points(params: BaseModel, context: ExecutionContext) -> RecipePayload:
    if not isinstance(params, ChangePointParams):
        raise TypeError("ChangePointParams is required")
    if context.active_artifact is None or context.active_rows is None:
        raise ScriptExecutionError(
            "missing_context", "change_point requires an active table to analyse"
        )
    rows = context.active_rows
    if not rows:
        raise ScriptExecutionError("missing_context", "Active table is empty")

    column = params.column
    columns = list(rows[0])
    regime_column = f"{REGIME_COLUMN_PREFIX}{column}"
    if column not in columns:
        raise ScriptExecutionError(
            "arguments_invalid", f"Column is not in the active table: {column}"
        )
    if column in ROW_KEYS:
        raise ScriptExecutionError("arguments_invalid", f"{column} is the row key, not a series")
    if regime_column in columns:
        raise ScriptExecutionError(
            "arguments_invalid",
            f"Active table already carries {regime_column}; run on a fresh version",
        )

    months = _months(rows)
    start = params.start_month or months[0]
    end = params.end_month or months[-1]
    if start > end:
        raise ScriptExecutionError("arguments_invalid", "start_month must not be after end_month")
    if start not in months or end not in months:
        raise ScriptExecutionError(
            "data_out_of_range", f"Window {start}..{end} is outside the active table"
        )
    window = [index for index, month in enumerate(months) if start <= month <= end]
    _require_contiguous(months, window)

    values = [_cell_value(rows[index][column], column, months[index]) for index in window]
    for offset, value in enumerate(values):
        if value is None:
            raise ScriptExecutionError(
                "missing_observation",
                f"{column} has no observation for {months[window[offset]]}; "
                "the tool never fills gaps",
            )
    if len(values) < MIN_OBSERVATIONS:
        raise ScriptExecutionError(
            "insufficient_data",
            f"{column} has {len(values)} observations in the window; "
            f"at least {MIN_OBSERVATIONS} are required",
        )

    runtime = runtime_semantics(context)
    semantics = resolve_semantics(column, context.repo_root, runtime)
    if params.transform == "auto":
        if semantics is None:
            raise ScriptExecutionError(
                "arguments_invalid",
                f"{column} is not a registered series, so 'auto' cannot choose a "
                "transform; state transform explicitly",
            )
        transform: TransformKind = auto_transform_for(semantics.stock_or_flow)
        transform_origin = "registry"
    else:
        transform = params.transform
        transform_origin = "explicit"
    if semantics is not None and semantics.status != "ready":
        raise ScriptExecutionError(
            "arguments_invalid",
            f"{column} is registered with status {semantics.status!r}; only ready "
            "series may be analysed",
        )

    warnings_tr: list[str] = []
    transformed = apply_transform(values, transform)
    if transform != "none":
        warnings_tr.append(transform_warning_tr(column, transform))
        warnings_tr.append(DROPPED_FIRST_ROW_WARNING_TR)
    analysed_offsets = [offset for offset in range(len(values)) if offset > 0 or transform == "none"]
    for offset in analysed_offsets:
        if transformed[offset] is None:
            raise ScriptExecutionError(
                "transform_undefined",
                f"{transform} is undefined for {column} at {months[window[offset]]}",
            )
    series = [float(transformed[offset]) for offset in analysed_offsets]  # type: ignore[arg-type]
    originals = [values[offset] for offset in analysed_offsets]
    analysed_months = [months[window[offset]] for offset in analysed_offsets]
    n_observations = len(series)

    standardized = [float(value) for value in zscore(series)]  # type: ignore[arg-type]
    if all(value == 0.0 for value in standardized):
        warnings_tr.append(CONSTANT_SERIES_WARNING_TR)
    if n_observations < 2 * params.min_segment_months:
        warnings_tr.append(SHORT_WINDOW_WARNING_TR)

    sensitivity = [params.penalty * factor for factor in SENSITIVITY_MULTIPLIERS]
    breaks_by_penalty = {
        penalty: pelt_breakpoints(
            standardized, penalty=penalty, min_size=params.min_segment_months
        )
        for penalty in sensitivity
    }
    main_breaks = breaks_by_penalty[params.penalty]
    boundaries = [0, *main_breaks, n_observations]

    segments: list[dict[str, object]] = []
    for segment_start, segment_end in zip(boundaries, boundaries[1:]):
        segments.append(
            {
                "start": analysed_months[segment_start],
                "end": analysed_months[segment_end - 1],
                "n": segment_end - segment_start,
                "mean_transformed": _round(_mean(series[segment_start:segment_end])),
                "mean_original": _round(_mean(originals[segment_start:segment_end])),
            }
        )

    breakpoints: list[dict[str, object]] = []
    for position, index in enumerate(main_breaks):
        present_at = [
            penalty
            for penalty in sensitivity
            if any(
                abs(candidate - index) <= STABILITY_TOLERANCE_MONTHS
                for candidate in breaks_by_penalty[penalty]
            )
        ]
        stable = len(present_at) == len(sensitivity)
        breakpoints.append(
            {
                "month": analysed_months[index],
                "stable": stable,
                "index": index,
                "penalties_present": present_at,
                "mean_before_transformed": segments[position]["mean_transformed"],
                "mean_after_transformed": segments[position + 1]["mean_transformed"],
                "mean_before_original": segments[position]["mean_original"],
                "mean_after_original": segments[position + 1]["mean_original"],
            }
        )
    stable_months = [str(item["month"]) for item in breakpoints if item["stable"]]
    # Warnings may only name months the verifier will confirm, and those are
    # the breakpoints the summary lists; the rest are counted and kept in evidence.
    unstable_months = [
        str(item["month"])
        for item in breakpoints[:MAX_SUMMARY_BREAKPOINTS]
        if not item["stable"]
    ]
    if unstable_months:
        warnings_tr.append(unstable_breakpoints_warning_tr(unstable_months))
    status = ExecutionStatus.OK if stable_months else ExecutionStatus.INCONCLUSIVE
    if status is ExecutionStatus.INCONCLUSIVE:
        warnings_tr.append(NO_STABLE_BREAK_WARNING_TR)

    regime_by_offset: dict[int, int] = {}
    for regime, (segment_start, segment_end) in enumerate(zip(boundaries, boundaries[1:]), start=1):
        for position in range(segment_start, segment_end):
            regime_by_offset[analysed_offsets[position]] = regime
    output: list[dict[str, str | float | int | bool | None]] = []
    for index, row in enumerate(rows):
        enriched: dict[str, str | float | int | bool | None] = dict(row)
        offset = index - window[0] if window[0] <= index <= window[-1] else None
        enriched[regime_column] = (
            regime_by_offset.get(offset) if offset is not None else None
        )
        output.append(enriched)

    summary_breakpoints = [
        {"month": item["month"], "stable": item["stable"]}
        for item in breakpoints[:MAX_SUMMARY_BREAKPOINTS]
    ]
    summary_segments = segments[: MAX_SUMMARY_BREAKPOINTS + 1]
    if len(breakpoints) > MAX_SUMMARY_BREAKPOINTS:
        warnings_tr.append(TRUNCATED_SUMMARY_WARNING_TR)
    summary: dict[str, object] = {
        "column": column,
        "unit": semantics.unit if semantics else "",
        "transform": transform,
        "method": METHOD,
        "penalty": params.penalty,
        "min_segment_months": params.min_segment_months,
        "start_month": start,
        "end_month": end,
        "n_observations": n_observations,
        "n_breakpoints": len(breakpoints),
        "n_stable_breakpoints": len(stable_months),
        "n_segments": len(segments),
        "breakpoints": summary_breakpoints,
        "segments": summary_segments,
        "regime_column": regime_column,
    }

    sources_lineage = lineage(
        column, repo_root=context.repo_root, runtime=runtime
    )
    evidence_id = f"change-point-{column}-v1"
    evidence: dict[str, object] = {
        "evidence_id": evidence_id,
        "dataset_sha256": active_dataset_sha256(context),
        "input_table_sha256": table_sha256(rows),
        "parent": context.active_artifact.model_dump(mode="json"),
        "series_ids": list(dict.fromkeys(item.series_id for item in sources_lineage)),
        "column": column,
        "unit": semantics.unit if semantics else "",
        "transform": transform,
        "transform_origin": transform_origin,
        "method": METHOD,
        "params": {
            "penalty": params.penalty,
            "min_segment_months": params.min_segment_months,
            "sensitivity_penalties": sensitivity,
            "jump": 1,
            "cost": "l2",
            "standardized": True,
            "stability_tolerance_months": STABILITY_TOLERANCE_MONTHS,
        },
        "window": {"start": start, "end": end},
        "n_observations": n_observations,
        "breakpoints": breakpoints,
        "segments": segments,
        "breakpoint_month_convention": "first month of the new segment",
        **inherited_runtime_evidence(context),
    }
    sources = list(dict.fromkeys(item.source_url for item in sources_lineage))

    return RecipePayload(
        result=ScriptResult(
            status=status,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=sources,
            warnings_tr=warnings_tr,
        ),
        # The user-facing sentence is composed by the renderer from verified
        # values only; the recipe supplies just the fixed disclaimer.
        answer_tr=CAUSE_DISCLAIMER_TR,
        table_rows=output,
        evidence=evidence,
    )


def _months(rows: tuple[dict[str, str], ...]) -> list[str]:
    key = next((key for key in ROW_KEYS if key in rows[0]), None)
    if key is None:
        raise ScriptExecutionError(
            "data_precondition_failed", "Active table has neither month_start nor period"
        )
    months: list[str] = []
    for index, row in enumerate(rows):
        raw = str(row.get(key, ""))
        if len(raw) < 7 or raw[4] != "-" or raw[8:10] not in {"", "01"}:
            raise ScriptExecutionError(
                "data_precondition_failed", f"Row {index} has no readable month_start: {raw!r}"
            )
        months.append(raw[:7])
    if months != sorted(months) or len(set(months)) != len(months):
        raise ScriptExecutionError(
            "data_precondition_failed", "Active table months are not unique and ascending"
        )
    return months


def _require_contiguous(months: list[str], window: list[int]) -> None:
    for previous, current in zip(window, window[1:]):
        year, month = (int(part) for part in months[previous].split("-"))
        month += 1
        if month == 13:
            year, month = year + 1, 1
        expected = f"{year:04d}-{month:02d}"
        if months[current] != expected:
            raise ScriptExecutionError(
                "missing_observation",
                f"Month {expected} is missing from the active table; the tool never fills gaps",
            )


def _cell_value(raw: object, column: str, month: str) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if text == "" or text.lower() == "nan":
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ScriptExecutionError(
            "arguments_invalid", f"{column} is not numeric at {month}: {text!r}"
        ) from exc
    if value != value:  # NaN written as a float
        return None
    return value


DEFINITION = recipe_definition(
    script_ref=SCRIPT_REF,
    name_tr="Kırılma noktası tespiti",
    description_tr=(
        "Aylık bir serinin ortalama seviyesinin veya büyüme hızının "
        "değiştiği tarihleri bulur. Neden belirtmez. Aktif tablodaki bir "
        "sütunun 'seviyesi ne zaman değişti', 'ne zaman kırıldı' veya "
        "'rejim değiştirdi' soruları bu tarife gider; tabloyu yeniden üretmez."
    ),
    params_model=ChangePointParams,
    handler=detect_change_points,
    requirement_ids=("R_change_points",),
    verifier_ids=(
        "change_point.recompute", "change_point.parent_columns_unchanged",
        "change_point.regime_column_wellformed", "common.evidence_binding",
        "common.series_binding",
    ),
    verified_value_extractor=change_point_values,
    claim_renderer=analytics_claim,
    caveat_provider=finding_caveats,
    public_tool="change_detection",
    domain="core",
    input_kind="active_artifact",
    capability_categories=("zaman serisi tanılama",),
    claimable_statuses=frozenset({ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}),
    requires_active_artifact=True,
)
