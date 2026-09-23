"""Property checks for the change_point table.

The recipe claims three things: that PELT with the recorded parameters places
breaks at the listed months, that every column of the previous table survived
untouched, and that the appended `regime_` column is a well-formed labelling
of the segments it reported. Each is recomputed here from the published rows.

Nothing in this module imports the recipe or the shared transform primitives.
The transform and the standardisation are written out again below so that a
mistake in the shared helper shows up as a disagreement instead of being
confirmed by the same code. `ruptures` itself is the oracle both sides call.
"""

from __future__ import annotations

import math

import numpy as np
import ruptures

from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, failed, passed


RECOMPUTE_ID = "change_point.recompute"
PARENT_COLUMNS_ID = "change_point.parent_columns_unchanged"
REGIME_COLUMN_ID = "change_point.regime_column_wellformed"

REGIME_PREFIX = "regime_"
#: Segment means are published rounded to four decimals.
MEAN_TOLERANCE = 1e-4
STABILITY_TOLERANCE_MONTHS = 1


def verify_recompute(data: VerificationInput) -> VerificationCheck:
    """Re-run the recorded method on the published column; the breaks must agree."""
    rule = (
        "Kayıtlı dönüşüm ve parametrelerle PELT yeniden çalıştırıldığında aynı "
        "kırılma ayları, aynı kararlılık ve aynı dönem ortalamaları çıkmalı"
    )
    try:
        spec = _summary_spec(data.summary)
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="summary_incomplete", observed=str(exc))

    try:
        months, values = _window(data.table_rows, spec["column"], spec["start"], spec["end"])
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="window_unreadable", observed=str(exc))

    transformed = _transform(values, spec["transform"])
    analysed = [
        (month, original, value)
        for month, original, value in zip(months, values, transformed)
        if value is not None
    ]
    if spec["transform"] != "none" and transformed[0] is not None:
        return failed(
            RECOMPUTE_ID, rule, failure_code="window_unreadable",
            observed="dönüşümün ilk değeri tanımlı olmamalıydı",
        )
    if len(analysed) != len(months) - (0 if spec["transform"] == "none" else 1):
        return failed(
            RECOMPUTE_ID, rule, failure_code="window_unreadable",
            observed="pencere içinde dönüşümü tanımsız ay var",
        )
    if len(analysed) != spec["n_observations"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="observation_count_mismatch",
            observed=f"{len(analysed)} gözlem sayıldı, {spec['n_observations']} iddia edildi",
        )

    series = [value for _, _, value in analysed]
    standardized = _zscore(series)
    penalty = spec["penalty"]
    min_size = spec["min_segment_months"]
    breaks = {
        candidate: _pelt(standardized, candidate, min_size)
        for candidate in (penalty / 2, penalty, penalty * 1.5)
    }
    main = breaks[penalty]
    recomputed_months = [analysed[index][0] for index in main]
    recomputed_stable = [
        sum(
            any(abs(other - index) <= STABILITY_TOLERANCE_MONTHS for other in breaks[candidate])
            for candidate in breaks
        )
        >= 2
        for index in main
    ]

    claimed = spec["breakpoints"]
    if len(main) != spec["n_breakpoints"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="breakpoints_mismatch",
            observed=f"{len(main)} kırılma hesaplandı, {spec['n_breakpoints']} iddia edildi",
        )
    listed = min(len(claimed), len(main))
    if [item["month"] for item in claimed] != recomputed_months[:listed] or len(claimed) > len(main):
        return failed(
            RECOMPUTE_ID, rule, failure_code="breakpoints_mismatch",
            observed=(
                "hesaplanan " + ", ".join(recomputed_months[:listed])
                + " / iddia " + ", ".join(str(item["month"]) for item in claimed)
            ),
        )
    if [bool(item["stable"]) for item in claimed] != recomputed_stable[:listed]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="stability_mismatch",
            observed="kararlılık bayrakları hesaplananla uyuşmuyor",
        )
    if sum(recomputed_stable) != spec["n_stable_breakpoints"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="stability_mismatch",
            observed=f"{sum(recomputed_stable)} kararlı kırılma hesaplandı",
        )

    boundaries = [0, *main, len(analysed)]
    if len(boundaries) - 1 != spec["n_segments"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="segment_means_mismatch",
            observed=f"{len(boundaries) - 1} dönem hesaplandı, {spec['n_segments']} iddia edildi",
        )
    for position, segment in enumerate(spec["segments"]):
        start_index, end_index = boundaries[position], boundaries[position + 1]
        chunk = analysed[start_index:end_index]
        mean_original = sum(original for _, original, _ in chunk) / len(chunk)
        mean_transformed = sum(value for _, _, value in chunk) / len(chunk)
        expected = {
            "start": chunk[0][0],
            "end": chunk[-1][0],
            "n": len(chunk),
        }
        if any(segment.get(key) != value for key, value in expected.items()):
            return failed(
                RECOMPUTE_ID, rule, failure_code="segment_means_mismatch",
                observed=f"dönem {position + 1} sınırları uyuşmuyor",
            )
        if (
            abs(float(segment["mean_original"]) - mean_original) > MEAN_TOLERANCE
            or abs(float(segment["mean_transformed"]) - mean_transformed) > MEAN_TOLERANCE
        ):
            return failed(
                RECOMPUTE_ID, rule, failure_code="segment_means_mismatch",
                observed=(
                    f"dönem {position + 1}: {mean_original:.4f} hesaplandı, "
                    f"{segment['mean_original']} iddia edildi"
                ),
            )
    return passed(
        RECOMPUTE_ID, rule,
        observed=f"{len(main)} kırılma, {sum(recomputed_stable)} kararlı, {len(analysed)} gözlem",
    )


def verify_parent_columns_unchanged(data: VerificationInput) -> VerificationCheck:
    """Every previous column survives byte for byte; exactly one regime column is added."""
    rule = (
        "Önceki tablonun bütün satırları ve sütunları aynen korunmalı; yalnız bir "
        "regime_ sütunu eklenmeli"
    )
    if data.parent_rows is None:
        return failed(
            PARENT_COLUMNS_ID, rule, failure_code="missing_active_artifact",
            observed="devam edilecek tablo yok",
        )
    if len(data.parent_rows) != len(data.table_rows):
        return failed(
            PARENT_COLUMNS_ID, rule, failure_code="row_count_changed",
            observed=f"{len(data.table_rows)} satır, önceki {len(data.parent_rows)} satır",
        )
    parent = data.parent_columns
    produced = data.columns
    dropped = [column for column in parent if column not in produced]
    if dropped:
        return failed(
            PARENT_COLUMNS_ID, rule, failure_code="parent_columns_dropped",
            observed=f"düşen sütunlar: {', '.join(dropped)}",
        )
    added = [column for column in produced if column not in parent]
    column = data.summary.get("column")
    expected_added = f"{REGIME_PREFIX}{column}" if isinstance(column, str) else None
    if len(added) != 1 or added[0] != expected_added:
        return failed(
            PARENT_COLUMNS_ID, rule, failure_code="unexpected_columns_added",
            observed=f"eklenen sütunlar: {', '.join(added) or 'yok'}",
        )
    for index, (original, produced_row) in enumerate(zip(data.parent_rows, data.table_rows)):
        for name in parent:
            if name not in produced_row or _cell_text(original[name]) != _cell_text(produced_row[name]):
                return failed(
                    PARENT_COLUMNS_ID, rule, failure_code="parent_column_values_changed",
                    observed=f"{index}. satırda {name} değeri değişti",
                )
    return passed(PARENT_COLUMNS_ID, rule, observed=added[0])


def verify_regime_column_wellformed(data: VerificationInput) -> VerificationCheck:
    """The regime ids label one contiguous block, start at 1 and step by at most 1."""
    rule = (
        "regime_ sütunu pencere içinde boşluksuz tek bir blok olmalı; kimlikler 1'den "
        "başlamalı, azalmamalı, en fazla birer artmalı ve kırılma aylarında artmalı"
    )
    column = data.summary.get("column")
    if not isinstance(column, str):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="summary_incomplete", observed="column yok"
        )
    regime_column = f"{REGIME_PREFIX}{column}"
    if regime_column not in data.columns:
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_column_missing", observed=regime_column
        )

    labelled: list[tuple[int, str, int]] = []
    for index, row in enumerate(data.table_rows):
        text = _cell_text(row.get(regime_column))
        if text == "":
            continue
        try:
            regime = int(text)
        except ValueError:
            return failed(
                REGIME_COLUMN_ID, rule, failure_code="regime_value_invalid",
                observed=f"{index}. satırda {text!r}",
            )
        if regime < 1:
            return failed(
                REGIME_COLUMN_ID, rule, failure_code="regime_value_invalid",
                observed=f"{index}. satırda {regime}",
            )
        try:
            labelled.append((index, _month_key(row), regime))
        except ValueError as exc:
            return failed(
                REGIME_COLUMN_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
            )

    if not labelled:
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_block_not_contiguous",
            observed="hiçbir satır etiketlenmemiş",
        )
    indices = [index for index, _, _ in labelled]
    if indices != list(range(indices[0], indices[-1] + 1)):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_block_not_contiguous",
            observed="etiketli satırlar arasında boş satır var",
        )
    if len(labelled) != data.summary.get("n_observations"):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_count_mismatch",
            observed=f"{len(labelled)} etiketli satır, {data.summary.get('n_observations')} gözlem",
        )
    start, end = data.summary.get("start_month"), data.summary.get("end_month")
    if not isinstance(start, str) or not isinstance(end, str) or not all(
        start <= month <= end for _, month, _ in labelled
    ):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_outside_window",
            observed=f"{labelled[0][1]}..{labelled[-1][1]} pencere {start}..{end}",
        )

    ids = [regime for _, _, regime in labelled]
    if ids[0] != 1 or any(after - before not in (0, 1) for before, after in zip(ids, ids[1:])):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_ids_not_contiguous",
            observed=f"kimlikler {ids[0]}..{ids[-1]}",
        )
    increments = [
        month for (_, month, regime), (_, _, previous) in zip(labelled[1:], labelled)
        if regime != previous
    ]
    if len(increments) != data.summary.get("n_breakpoints") or ids[-1] != data.summary.get("n_segments"):
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_breakpoints_mismatch",
            observed=f"{len(increments)} artış, {ids[-1]} dönem",
        )
    claimed = data.summary.get("breakpoints")
    if not isinstance(claimed, list) or [
        item.get("month") for item in claimed
    ] != increments[: len(claimed)]:
        return failed(
            REGIME_COLUMN_ID, rule, failure_code="regime_breakpoints_mismatch",
            observed="kimlik artışları özetteki kırılma aylarıyla uyuşmuyor",
        )
    return passed(REGIME_COLUMN_ID, rule, observed=f"{ids[-1]} dönem, {len(labelled)} satır")


def _summary_spec(summary: dict[str, object]) -> dict[str, object]:
    def text(name: str) -> str:
        value = summary.get(name)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{name} eksik")
        return value

    def count(name: str) -> int:
        value = summary.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} eksik")
        return value

    transform = text("transform")
    if transform not in {"none", "pct_change", "log_diff", "diff"}:
        raise ValueError(f"bilinmeyen dönüşüm {transform!r}")
    if summary.get("method") != "pelt_l2":
        raise ValueError("method pelt_l2 değil")
    penalty = summary.get("penalty")
    if isinstance(penalty, bool) or not isinstance(penalty, (int, float)) or penalty <= 0:
        raise ValueError("penalty eksik")
    breakpoints = summary.get("breakpoints")
    segments = summary.get("segments")
    if not isinstance(breakpoints, list) or not isinstance(segments, list) or not segments:
        raise ValueError("breakpoints/segments eksik")
    if any(not isinstance(item, dict) or "month" not in item or "stable" not in item for item in breakpoints):
        raise ValueError("breakpoints biçimi bozuk")
    if any(
        not isinstance(item, dict)
        or any(key not in item for key in ("start", "end", "n", "mean_transformed", "mean_original"))
        for item in segments
    ):
        raise ValueError("segments biçimi bozuk")
    return {
        "column": text("column"),
        "transform": transform,
        "penalty": float(penalty),
        "min_segment_months": count("min_segment_months"),
        "start": text("start_month"),
        "end": text("end_month"),
        "n_observations": count("n_observations"),
        "n_breakpoints": count("n_breakpoints"),
        "n_stable_breakpoints": count("n_stable_breakpoints"),
        "n_segments": count("n_segments"),
        "breakpoints": breakpoints,
        "segments": segments,
    }


def _window(
    rows: tuple[dict[str, object], ...], column: str, start: str, end: str
) -> tuple[list[str], list[float]]:
    months: list[str] = []
    values: list[float] = []
    for row in rows:
        month = _month_key(row)
        if not start <= month <= end:
            continue
        if column not in row:
            raise ValueError(f"{column} sütunu yok")
        text = _cell_text(row[column])
        if text == "":
            raise ValueError(f"{month} için {column} boş")
        try:
            value = float(text)
        except ValueError as exc:
            raise ValueError(f"{month} için {column} sayı değil") from exc
        if math.isnan(value):
            raise ValueError(f"{month} için {column} boş")
        months.append(month)
        values.append(value)
    if not months:
        raise ValueError("pencerede satır yok")
    return months, values


def _transform(values: list[float], kind: str) -> list[float | None]:
    if kind == "none":
        return [float(value) for value in values]
    result: list[float | None] = [None]
    for previous, current in zip(values, values[1:]):
        if kind == "diff":
            result.append(current - previous)
        elif kind == "pct_change":
            result.append(None if previous == 0 else (current - previous) / previous * 100.0)
        else:
            result.append(
                None if previous <= 0 or current <= 0 else math.log(current) - math.log(previous)
            )
    return result


def _zscore(values: list[float]) -> list[float]:
    mean = sum(values) / len(values)
    scale = math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))
    return [0.0 if scale == 0 else (value - mean) / scale for value in values]


def _pelt(standardized: list[float], penalty: float, min_size: int) -> list[int]:
    signal = np.asarray(standardized, dtype=float).reshape(-1, 1)
    if len(signal) < 2 * min_size:
        return []
    algorithm = ruptures.Pelt(model="l2", min_size=min_size, jump=1).fit(signal)
    return [int(index) for index in algorithm.predict(pen=penalty) if index < len(signal)]


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value)


def _month_key(row: dict[str, object]) -> str:
    """`2021-01-01` or `2021-01` -> `2021-01`, from `month_start` or `period`."""
    for key in ("month_start", "period"):
        raw = row.get(key)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw[:7]
    raise ValueError(f"ay anahtarı okunamadı: {row.get('month_start', row.get('period'))!r}")
