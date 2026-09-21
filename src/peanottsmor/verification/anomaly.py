"""Property checks for the anomaly table.

Three claims are recomputed from the published rows: the scores and flags
follow from the recorded transform, seasonal step, regime grouping and
threshold; the previous table survived byte for byte with exactly two columns
added; and the flag column is a consistent reading of the score column.

The transform, the median/MAD score and the grouping are written out again
here rather than imported, so a mistake in the shared helper is a disagreement
and not a confirmation. `statsmodels` STL is the oracle both sides call.
"""

from __future__ import annotations

import math

import numpy as np
from statsmodels.tsa.seasonal import STL

from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, failed, passed


RECOMPUTE_ID = "anomaly.recompute"
PARENT_COLUMNS_ID = "anomaly.parent_columns_unchanged"
FLAG_COLUMN_ID = "anomaly.flag_column_wellformed"

FLAG_PREFIX = "anomaly_"
SCORE_PREFIX = "anomaly_score_"
REGIME_PREFIX = "regime_"
SCORE_TOLERANCE = 1e-3
SEASONAL_PERIOD = 12
MAD_TO_SIGMA = 1.4826
#: Matches `analytics/anomaly.py::MIN_REGIME_GROUP_SIZE` -- written out
#: again rather than imported, same as every other constant in this file. A
#: group under this size is never scored by the recipe (too few points for a
#: meaningful MAD); its score/flag cells are expected empty, not a value to
#: recompute and compare.
MIN_REGIME_GROUP_SIZE = 6


def verify_recompute(data: VerificationInput) -> VerificationCheck:
    """Recompute every score and flag from the column with the recorded settings."""
    rule = (
        "Kayıtlı dönüşüm, mevsimsellik ayarı, rejim gruplaması ve eşikle puanlar "
        "yeniden hesaplandığında aynı bayraklar ve (1e-3 içinde) aynı puanlar çıkmalı"
    )
    try:
        spec = _summary_spec(data.summary)
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="summary_incomplete", observed=str(exc))
    column = spec["column"]
    flag_column = f"{FLAG_PREFIX}{column}"
    score_column = f"{SCORE_PREFIX}{column}"
    regime_column = f"{REGIME_PREFIX}{column}"
    if flag_column not in data.columns or score_column not in data.columns:
        return failed(
            RECOMPUTE_ID, rule, failure_code="anomaly_columns_missing",
            observed=f"{flag_column} / {score_column}",
        )

    try:
        window = _window(
            data.table_rows,
            column,
            spec["start"],
            spec["end"],
            spec["frequency"],
        )
    except ValueError as exc:
        return failed(RECOMPUTE_ID, rule, failure_code="window_unreadable", observed=str(exc))
    values = [value for _, _, value in window]
    transformed = _transform(values, spec["transform"])
    analysed = [
        (index, month, value)
        for (index, month, _), value in zip(window, transformed)
        if value is not None
    ]
    if len(analysed) != len(window) - (0 if spec["transform"] == "none" else 1):
        return failed(
            RECOMPUTE_ID, rule, failure_code="window_unreadable",
            observed="pencere içinde dönüşümü tanımsız ay var",
        )
    if len(analysed) != spec["n_observations"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="observation_count_mismatch",
            observed=f"{len(analysed)} gözlem sayıldı, {spec['n_observations']} iddia edildi",
        )

    base = [value for _, _, value in analysed]
    if spec["deseasonalized"]:
        # The recipe's own `seasonal_period` (`analytics/anomaly.py`'s
        # `evidence["seasonal_period"]`, from the frequency policy for the
        # active table -- 12 for monthly, 4 for quarterly), not a hardcoded
        # constant: a quarterly claim recomputed with period=12 would fail
        # this check for a reason that has nothing to do with the claim.
        seasonal_period = data.evidence.get("seasonal_period", SEASONAL_PERIOD)
        residual = STL(np.asarray(base, dtype=float), period=seasonal_period, robust=True).fit().resid
        base = [float(value) for value in residual]
    if spec["per_regime"]:
        if regime_column not in data.columns:
            return failed(
                RECOMPUTE_ID, rule, failure_code="regime_column_missing", observed=regime_column
            )
        try:
            keys = [_regime_key(data.table_rows[index].get(regime_column)) for index, _, _ in analysed]
        except ValueError as exc:
            return failed(RECOMPUTE_ID, rule, failure_code="regime_unreadable", observed=str(exc))
    else:
        keys = [None] * len(analysed)

    scores: list[float | None] = [0.0] * len(analysed)
    skipped_positions: set[int] = set()
    for key in dict.fromkeys(keys):
        positions = [position for position, item in enumerate(keys) if item == key]
        if len(positions) < MIN_REGIME_GROUP_SIZE:
            skipped_positions.update(positions)
            for position in positions:
                scores[position] = None
            continue
        for position, score in zip(positions, _robust_z([base[position] for position in positions])):
            scores[position] = round(score, 3)
    flags = [
        0 if score is None else (1 if abs(score) >= spec["threshold"] else 0)
        for score in scores
    ]

    analysed_indices = {index for index, _, _ in analysed}
    for position, (index, month, _) in enumerate(analysed):
        row = data.table_rows[index]
        if position in skipped_positions:
            # Unscored, not flagged: the score cell must be empty (nothing
            # to recompute against), but the flag cell is a real "0" --
            # unscored still means "not flagged", the same value a scored,
            # genuinely-non-anomalous month would publish.
            if _cell_text(row[score_column]) != "" or _cell_text(row[flag_column]) != "0":
                return failed(
                    RECOMPUTE_ID, rule, failure_code="scores_mismatch",
                    observed=f"{month}: rejim {MIN_REGIME_GROUP_SIZE} aydan küçük, "
                    "puanlanmamış olmalıydı",
                )
            continue
        try:
            published_flag = int(_cell_text(row[flag_column]) or "-1")
            published_score = float(_cell_text(row[score_column]))
        except ValueError:
            return failed(
                RECOMPUTE_ID, rule, failure_code="anomaly_cells_unreadable", observed=month
            )
        if published_flag != flags[position]:
            return failed(
                RECOMPUTE_ID, rule, failure_code="flags_mismatch",
                observed=f"{month}: bayrak {published_flag}, hesaplanan {flags[position]}",
            )
        if abs(published_score - scores[position]) > SCORE_TOLERANCE:
            return failed(
                RECOMPUTE_ID, rule, failure_code="scores_mismatch",
                observed=f"{month}: puan {published_score}, hesaplanan {scores[position]}",
            )
    for index, row in enumerate(data.table_rows):
        if index not in analysed_indices and (
            _cell_text(row[flag_column]) != "" or _cell_text(row[score_column]) != ""
        ):
            return failed(
                RECOMPUTE_ID, rule, failure_code="cells_outside_window",
                observed=f"{index}. satır pencere dışında ama puanlanmış",
            )

    recomputed = sorted(
        (
            (analysed[position][1], scores[position])
            for position in range(len(analysed))
            if flags[position]
        ),
        key=lambda item: (-abs(item[1]), item[0]),
    )
    if len(recomputed) != spec["n_anomalies"]:
        return failed(
            RECOMPUTE_ID, rule, failure_code="anomaly_count_mismatch",
            observed=f"{len(recomputed)} aykırı ay hesaplandı, {spec['n_anomalies']} iddia edildi",
        )
    listed = spec["anomalies"]
    if len(listed) > len(recomputed):
        return failed(
            RECOMPUTE_ID, rule, failure_code="anomalies_mismatch",
            observed="özet, hesaplanandan fazla aykırı ay listeliyor",
        )
    for item, (month, score) in zip(listed, recomputed):
        if item["month"] != month or abs(float(item["score"]) - score) > SCORE_TOLERANCE:
            return failed(
                RECOMPUTE_ID, rule, failure_code="anomalies_mismatch",
                observed=f"özet {item['month']} {item['score']}, hesaplanan {month} {score}",
            )
        expected_direction = "up" if score > 0 else "down"
        if item.get("direction") != expected_direction:
            return failed(
                RECOMPUTE_ID, rule, failure_code="anomalies_mismatch",
                observed=f"{month}: yön {item.get('direction')!r}, hesaplanan {expected_direction!r}",
            )
    return passed(
        RECOMPUTE_ID, rule,
        observed=f"{len(recomputed)} aykırı ay, {len(analysed)} gözlem",
    )


def verify_parent_columns_unchanged(data: VerificationInput) -> VerificationCheck:
    """Every previous column survives byte for byte; exactly the two anomaly columns are added."""
    rule = (
        "Önceki tablonun bütün satırları ve sütunları aynen korunmalı; yalnız "
        "anomaly_ ve anomaly_score_ sütunları eklenmeli"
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
    expected = (
        {f"{FLAG_PREFIX}{column}", f"{SCORE_PREFIX}{column}"} if isinstance(column, str) else set()
    )
    if set(added) != expected or len(added) != 2:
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
    return passed(PARENT_COLUMNS_ID, rule, observed=", ".join(sorted(added)))


def verify_flag_column_wellformed(data: VerificationInput) -> VerificationCheck:
    """Flags are 0/1, set exactly where |score| reaches the threshold, and the summary lists them."""
    rule = (
        "anomaly_ sütunu yalnız boş, 0 veya 1 olmalı; 1 tam olarak |puan| eşiğe "
        "ulaşan aylarda olmalı; sayı ve özetteki liste tabloyla eşleşmeli"
    )
    column = data.summary.get("column")
    threshold = data.summary.get("threshold")
    if not isinstance(column, str) or isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        return failed(
            FLAG_COLUMN_ID, rule, failure_code="summary_incomplete",
            observed=f"column={column!r} threshold={threshold!r}",
        )
    flag_column = f"{FLAG_PREFIX}{column}"
    score_column = f"{SCORE_PREFIX}{column}"
    if flag_column not in data.columns or score_column not in data.columns:
        return failed(
            FLAG_COLUMN_ID, rule, failure_code="anomaly_columns_missing",
            observed=f"{flag_column} / {score_column}",
        )

    flagged: list[tuple[str, float]] = []
    for index, row in enumerate(data.table_rows):
        flag = _cell_text(row[flag_column])
        score_text = _cell_text(row[score_column])
        if flag not in {"", "0", "1"}:
            return failed(
                FLAG_COLUMN_ID, rule, failure_code="flag_value_invalid",
                observed=f"{index}. satırda {flag!r}",
            )
        if (flag == "") != (score_text == ""):
            return failed(
                FLAG_COLUMN_ID, rule, failure_code="flag_score_alignment",
                observed=f"{index}. satırda bayrak ve puan biri boş biri dolu",
            )
        if flag == "":
            continue
        try:
            score = float(score_text)
        except ValueError:
            return failed(
                FLAG_COLUMN_ID, rule, failure_code="score_value_invalid",
                observed=f"{index}. satırda {score_text!r}",
            )
        if math.isnan(score):
            return failed(
                FLAG_COLUMN_ID, rule, failure_code="score_value_invalid",
                observed=f"{index}. satırda NaN",
            )
        expected = "1" if abs(score) >= float(threshold) else "0"
        if flag != expected:
            return failed(
                FLAG_COLUMN_ID, rule, failure_code="flag_threshold_mismatch",
                observed=f"{index}. satırda puan {score}, bayrak {flag}",
            )
        if flag == "1":
            try:
                flagged.append(
                    (_period_key(row, str(data.summary.get("frequency", "monthly"))), score)
                )
            except ValueError as exc:
                return failed(
                    FLAG_COLUMN_ID, rule, failure_code="month_keys_unreadable", observed=str(exc)
                )

    if len(flagged) != data.summary.get("n_anomalies"):
        return failed(
            FLAG_COLUMN_ID, rule, failure_code="anomaly_count_mismatch",
            observed=f"{len(flagged)} bayrak, {data.summary.get('n_anomalies')} iddia edildi",
        )
    listed = data.summary.get("anomalies")
    ordered = sorted(flagged, key=lambda item: (-abs(item[1]), item[0]))
    if (
        not isinstance(listed, list)
        or len(listed) > len(ordered)
        or [item.get("month") for item in listed] != [month for month, _ in ordered[: len(listed)]]
    ):
        return failed(
            FLAG_COLUMN_ID, rule, failure_code="listed_anomalies_mismatch",
            observed="özetteki aylar bayraklı ayların |puan| sırasıyla uyuşmuyor",
        )
    return passed(FLAG_COLUMN_ID, rule, observed=f"{len(flagged)} bayrak")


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

    def flag(name: str) -> bool:
        value = summary.get(name)
        if not isinstance(value, bool):
            raise ValueError(f"{name} eksik")
        return value

    transform = text("transform")
    if transform not in {"none", "pct_change", "log_diff", "diff"}:
        raise ValueError(f"bilinmeyen dönüşüm {transform!r}")
    if summary.get("method") != "robust_mad":
        raise ValueError("method robust_mad değil")
    threshold = summary.get("threshold")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or threshold <= 0:
        raise ValueError("threshold eksik")
    anomalies = summary.get("anomalies")
    if not isinstance(anomalies, list) or any(
        not isinstance(item, dict) or "month" not in item or "score" not in item
        for item in anomalies
    ):
        raise ValueError("anomalies biçimi bozuk")
    return {
        "column": text("column"),
        "transform": transform,
        "threshold": float(threshold),
        "deseasonalized": flag("deseasonalized"),
        "per_regime": flag("per_regime"),
        "start": text("start_month"),
        "end": text("end_month"),
        "frequency": str(summary.get("frequency", "monthly")),
        "n_observations": count("n_observations"),
        "n_anomalies": count("n_anomalies"),
        "anomalies": anomalies,
    }


def _window(
    rows: tuple[dict[str, object], ...],
    column: str,
    start: str,
    end: str,
    frequency: str,
) -> list[tuple[int, str, float]]:
    window: list[tuple[int, str, float]] = []
    for index, row in enumerate(rows):
        month = _period_key(row, frequency)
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
        window.append((index, month, value))
    if not window:
        raise ValueError("pencerede satır yok")
    return window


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


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _robust_z(values: list[float]) -> list[float]:
    centre = _median(values)
    scale = MAD_TO_SIGMA * _median([abs(value - centre) for value in values])
    return [0.0 if scale == 0 else (value - centre) / scale for value in values]


def _regime_key(raw: object) -> int | None:
    text = _cell_text(raw)
    if text == "":
        return None
    try:
        return int(float(text))
    except ValueError as exc:
        raise ValueError(f"rejim etiketi tam sayı değil: {text!r}") from exc


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value)


def _period_key(row: dict[str, object], frequency: str = "monthly") -> str:
    """`2021-01-01` or `2021-01` -> `2021-01`, from `month_start` or `period`."""
    for key in ("month_start", "period"):
        raw = row.get(key)
        if isinstance(raw, str) and len(raw) >= 7:
            return raw if frequency in {"daily", "weekly"} else raw[:7]
    raise ValueError(f"ay anahtarı okunamadı: {row.get('month_start', row.get('period'))!r}")


def _month_key(row: dict[str, object]) -> str:
    """Backward-compatible monthly key used by older focused tests."""

    return _period_key(row)
