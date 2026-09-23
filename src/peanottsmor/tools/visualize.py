"""Safe chart and standalone HTML report generation from one table artifact.

The model names columns only; every plotted value is read from the verified
table version. One call can draw several series over a shared x axis, on a
left and an optional right y axis -- a percentage next to an index is
unreadable on one scale (Goal.md §2 "karşılaştırmalı/çok eksenli grafikler").

Three presentations are published from the same table version:

* `chart.svg` -- a dependency-free drawing that works offline and inside the
  downloadable report;
* `chart.vl.json` -- the same chart as a Vega-Lite spec with the values
  inlined, which the Streamlit surface renders interactively;
* `report.html` -- the SVG plus the plotted rows.
"""

from __future__ import annotations

import html
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..contracts import ArtifactRef, ExecutionStatus, ToolResult
from ..evidence.artifacts import ArtifactStore, LoadedArtifact, publish_presentation_artifact
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary

TOOL_NAME = "visualize"
MAX_POINTS = 5_000
MAX_REPORT_ROWS = 200
MAX_SERIES = 6
VEGA_LITE_MEDIA_TYPE = "application/vnd.vegalite.v5+json"
_WIDTH = 820
_HEIGHT = 440
_LEFT = 64
_RIGHT_PAD = 64
_TOP = 56
_BOTTOM = 72
_COLORS = ("#2563eb", "#dc2626", "#059669", "#7c3aed", "#d97706", "#0891b2")
#: Units read as a share/percentage, which go to the right axis by default
#: when they are plotted next to levels or indices.
_PERCENT_MARKERS = ("%", "percent", "yuzde", "yüzde", "oran")


class VisualizeToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_ref: str = Field(min_length=1, max_length=64, pattern=r"^t[1-9][0-9]*$")
    kind: Literal["line", "bar", "scatter"]
    x: str = Field(min_length=1, max_length=160)
    #: One column, or up to `MAX_SERIES` columns drawn as separate series.
    y: str | tuple[str, ...]
    #: Columns drawn against a right-hand axis. Empty: decided from the
    #: columns' units (percentages go right when mixed with other units).
    right_y: tuple[str, ...] = ()
    group: str | None = Field(default=None, min_length=1, max_length=160)

    @field_validator("y")
    @classmethod
    def _y_columns(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        columns = (value,) if isinstance(value, str) else tuple(value)
        if not columns or len(columns) > MAX_SERIES:
            raise ValueError(f"y 1-{MAX_SERIES} sütun olmalı")
        if any(not column or len(column) > 160 for column in columns):
            raise ValueError("y sütun adları 1-160 karakter olmalı")
        if len(set(columns)) != len(columns):
            raise ValueError("y sütunları tekrarlanamaz")
        return value

    @model_validator(mode="after")
    def _shape(self) -> "VisualizeToolRequest":
        if not set(self.right_y) <= set(self.y_columns):
            raise ValueError("right_y yalnız y içindeki sütunları içerebilir")
        if len(self.y_columns) > 1 and self.group is not None:
            raise ValueError("group yalnız tek y sütunuyla kullanılabilir")
        if len(self.y_columns) > 1 and self.kind == "scatter":
            raise ValueError("scatter tek y sütunuyla çizilir")
        return self

    @property
    def y_columns(self) -> tuple[str, ...]:
        return (self.y,) if isinstance(self.y, str) else tuple(self.y)


@dataclass(frozen=True)
class VisualizeCall:
    result: ToolResult
    chart: ArtifactRef | None = None
    report: ArtifactRef | None = None
    spec: ArtifactRef | None = None


@dataclass(frozen=True)
class _Series:
    column: str
    label: str
    axis: Literal["left", "right"]
    unit: str | None
    color: str


def _numeric(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _unit_for(active: LoadedArtifact, column: str, repo_root: Path | None = None) -> str | None:
    evidence = active.evidence or {}
    semantics = evidence.get("runtime_column_semantics")
    if isinstance(semantics, dict):
        value = semantics.get(column)
        if isinstance(value, dict) and isinstance(value.get("unit"), str):
            return value["unit"]
    if repo_root is None:
        return None
    try:
        from ..analytics.column_semantics import resolve

        resolved = resolve(column, repo_root=repo_root)
    except Exception:  # noqa: BLE001 - a unit is a label, never a reason to fail
        return None
    return resolved.unit if resolved is not None and resolved.unit else None


def _is_percent(unit: str | None) -> bool:
    folded = (unit or "").casefold()
    return any(marker in folded for marker in _PERCENT_MARKERS)


def _series(
    request: VisualizeToolRequest, active: LoadedArtifact, repo_root: Path | None
) -> list[_Series] | str:
    """The series to draw and their axes, or a refusal code.

    One axis carries one unit. Without `right_y`, the columns' distinct known
    units decide: one unit, one axis; two units, two axes -- a percentage
    goes right, otherwise the second unit met does; more than two cannot be
    drawn honestly and are refused. A column with no known unit joins
    whichever axis it is put on.
    """

    columns = request.y_columns
    units = {column: _unit_for(active, column, repo_root) for column in columns}
    if request.right_y:
        right = set(request.right_y)
    else:
        distinct = list(dict.fromkeys(unit for unit in units.values() if unit is not None))
        if len(distinct) > 2:
            return "chart_too_many_units"
        right_unit = None
        if len(distinct) == 2:
            percent = [unit for unit in distinct if _is_percent(unit)]
            right_unit = percent[0] if len(percent) == 1 else distinct[1]
        right = {column for column in columns if right_unit is not None and units[column] == right_unit}
    left_units = {units[column] for column in columns if column not in right} - {None}
    right_units = {units[column] for column in right} - {None}
    if len(left_units) > 1 or len(right_units) > 1:
        return "chart_too_many_units"
    labels = _label_index(repo_root)
    return [
        _Series(
            column=column,
            label=_readable(column, units[column], labels),
            axis="right" if column in right else "left",
            unit=units[column],
            color=_COLORS[index % len(_COLORS)],
        )
        for index, column in enumerate(columns)
    ]


def _label_index(repo_root: Path | None) -> dict[str, object]:
    """Column name -> series for readable labels; empty without a catalog."""

    if repo_root is None:
        return {}
    try:
        from ..catalog import load_catalog
        from ..catalog.labels import label_index

        return label_index(load_catalog(repo_root))
    except Exception:  # noqa: BLE001 - a label is presentation, never a reason to fail
        return {}


def _readable(column: str, unit: str | None, index: dict[str, object]) -> str:
    """The catalog's words for a series column; the stored name otherwise."""

    from ..catalog.labels import column_label, unit_label

    if index:
        label = column_label(column, index)
        if label != column.replace("_", " ") or column == "period":
            return label
    return f"{column} ({unit_label(unit)})" if unit else column


def _title(active: LoadedArtifact, request: VisualizeToolRequest, series: list[_Series]) -> str:
    # The series' own labels already carry their units; the chart kind is
    # visible in the chart itself.
    return ", ".join(item.label for item in series)


def _rows(
    request: VisualizeToolRequest, active: LoadedArtifact, series: list[_Series]
) -> tuple[list[tuple[str, dict[str, float | None], str]], int]:
    """`(x, {column: value}, group)` per usable row, and how many were excluded."""

    rows: list[tuple[str, dict[str, float | None], str]] = []
    excluded = 0
    for row in active.rows:
        values = {item.column: _numeric(row.get(item.column)) for item in series}
        if request.kind == "scatter":
            x_numeric = _numeric(row.get(request.x))
            x = str(x_numeric) if x_numeric is not None else None
        else:
            raw_x = row.get(request.x)
            x = str(raw_x) if raw_x is not None and str(raw_x) else None
        if x is None or all(value is None for value in values.values()):
            excluded += 1
            continue
        group = str(row.get(request.group) or "") if request.group else ""
        rows.append((x, values, group))
    if len(rows) * len(series) > MAX_POINTS:
        raise ValueError("chart_too_many_points")
    return rows, excluded


def _ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if hi == lo:
        return [lo]
    step = (hi - lo) / (count - 1)
    return [lo + index * step for index in range(count)]


def _fmt(value: float) -> str:
    return f"{value:,.4g}".replace(",", " ")


def _svg(
    title: str,
    request: VisualizeToolRequest,
    series: list[_Series],
    rows: list[tuple[str, dict[str, float | None], str]],
) -> bytes:
    plot_left = _LEFT
    plot_right = _WIDTH - (_RIGHT_PAD if any(item.axis == "right" for item in series) else 24)
    plot_top = _TOP
    plot_bottom = _HEIGHT - _BOTTOM
    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top

    scales: dict[str, tuple[float, float]] = {}
    for axis in ("left", "right"):
        values = [
            value
            for _x, row_values, _group in rows
            for item in series
            if item.axis == axis
            for value in (row_values[item.column],)
            if value is not None
        ]
        if values:
            lo, hi = min(values), max(values)
            if request.kind == "bar":
                lo = min(lo, 0.0)
            scales[axis] = (lo, hi if hi != lo else lo + 1.0)

    def y_pixel(axis: str, value: float) -> float:
        lo, hi = scales[axis]
        return plot_bottom - (value - lo) / (hi - lo) * plot_height

    esc = html.escape
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_WIDTH}" height="{_HEIGHT}" '
        f'viewBox="0 0 {_WIDTH} {_HEIGHT}" role="img" aria-label="{esc(title, quote=True)}">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{plot_left}" y="26" font-family="sans-serif" font-size="15">{esc(title)}</text>',
        f'<line x1="{plot_left}" y1="{plot_bottom}" x2="{plot_right}" y2="{plot_bottom}" stroke="#64748b"/>',
    ]
    for axis, x_line, anchor, offset in (
        ("left", plot_left, "end", -6),
        ("right", plot_right, "start", 6),
    ):
        if axis not in scales:
            continue
        parts.append(
            f'<line x1="{x_line}" y1="{plot_top}" x2="{x_line}" y2="{plot_bottom}" stroke="#64748b"/>'
        )
        for tick in _ticks(*scales[axis]):
            y = y_pixel(axis, tick)
            parts.append(
                f'<text x="{x_line + offset}" y="{y + 4:.1f}" text-anchor="{anchor}" '
                f'font-family="sans-serif" font-size="10" fill="#334155">{esc(_fmt(tick))}</text>'
            )
            if axis == "left":
                parts.append(
                    f'<line x1="{plot_left}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}" '
                    'stroke="#e2e8f0"/>'
                )

    if request.kind == "scatter":
        item = series[0]
        xs = [float(x) for x, _values, _group in rows]
        x_lo, x_hi = min(xs), max(xs)
        x_span = x_hi - x_lo or 1.0
        groups = list(dict.fromkeys(group for _x, _values, group in rows))
        for x, values, group in rows:
            value = values[item.column]
            if value is None:
                continue
            cx = plot_left + (float(x) - x_lo) / x_span * plot_width
            color = _COLORS[groups.index(group) % len(_COLORS)]
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{y_pixel(item.axis, value):.1f}" r="3" fill="{color}"/>'
            )
    else:
        x_values = list(dict.fromkeys(x for x, _values, _group in rows))
        slots = max(1, len(x_values))
        slot_width = plot_width / slots

        def x_centre(x: str) -> float:
            return plot_left + (x_values.index(x) + 0.5) * slot_width

        if request.group:
            groups = list(dict.fromkeys(group for _x, _values, group in rows))
            drawn = [
                (group, _COLORS[index % len(_COLORS)], [row for row in rows if row[2] == group])
                for index, group in enumerate(groups)
            ]
            item = series[0]
            for _group, color, group_rows in drawn:
                points = [
                    f"{x_centre(x):.1f},{y_pixel(item.axis, values[item.column]):.1f}"
                    for x, values, _g in group_rows
                    if values[item.column] is not None
                ]
                parts.append(
                    f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{" ".join(points)}"/>'
                )
        elif request.kind == "line":
            for item in series:
                segment: list[str] = []
                for x, values, _group in rows:
                    value = values[item.column]
                    if value is None:
                        # A missing value breaks the line; it is never bridged.
                        if len(segment) > 1:
                            parts.append(
                                f'<polyline fill="none" stroke="{item.color}" stroke-width="2" '
                                f'points="{" ".join(segment)}"/>'
                            )
                        segment = []
                        continue
                    segment.append(f"{x_centre(x):.1f},{y_pixel(item.axis, value):.1f}")
                if len(segment) > 1:
                    parts.append(
                        f'<polyline fill="none" stroke="{item.color}" stroke-width="2" '
                        f'points="{" ".join(segment)}"/>'
                    )
                elif len(segment) == 1:
                    cx, cy = segment[0].split(",")
                    parts.append(f'<circle cx="{cx}" cy="{cy}" r="3" fill="{item.color}"/>')
        else:
            bar_width = max(1.0, slot_width * 0.8 / len(series))
            for index, item in enumerate(series):
                for x, values, _group in rows:
                    value = values[item.column]
                    if value is None:
                        continue
                    left = x_centre(x) - slot_width * 0.4 + index * bar_width
                    top = y_pixel(item.axis, max(value, 0.0))
                    bottom = y_pixel(item.axis, min(value, 0.0))
                    parts.append(
                        f'<rect x="{left:.1f}" y="{top:.1f}" width="{bar_width:.1f}" '
                        f'height="{max(bottom - top, 0.5):.1f}" fill="{item.color}"/>'
                    )
        # First, middle and last x labels: enough to read a time axis.
        for label in dict.fromkeys(
            [x_values[0], x_values[len(x_values) // 2], x_values[-1]] if x_values else []
        ):
            parts.append(
                f'<text x="{x_centre(label):.1f}" y="{plot_bottom + 16}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="10" fill="#334155">{esc(label)}</text>'
            )

    legend_y = _HEIGHT - 22
    legend_x = float(plot_left)
    if request.group:
        groups = list(dict.fromkeys(group for _x, _values, group in rows))
        entries = [
            (group or "diğer", _COLORS[index % len(_COLORS)]) for index, group in enumerate(groups)
        ]
    else:
        entries = [
            (f"{item.label}{' — sağ eksen' if item.axis == 'right' else ''}", item.color)
            for item in series
        ]
    for label, color in entries:
        parts.append(
            f'<rect x="{legend_x:.1f}" y="{legend_y - 9}" width="10" height="10" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{legend_x + 14:.1f}" y="{legend_y}" font-family="sans-serif" '
            f'font-size="11">{esc(label)}</text>'
        )
        legend_x += 24 + 6.2 * len(label)
    parts.append("</svg>")
    return "".join(parts).encode("utf-8")


def _vega_lite(
    title: str,
    request: VisualizeToolRequest,
    series: list[_Series],
    rows: list[tuple[str, dict[str, float | None], str]],
) -> bytes:
    """The same chart as data, for an interactive renderer. Values are inlined."""

    values = [
        {
            "x": x,
            "seri": group if request.group else item.label,
            "deger": row_values[item.column],
            "eksen": item.axis,
        }
        for x, row_values, group in rows
        for item in series
        if row_values[item.column] is not None
    ]
    mark = {"line": {"type": "line", "point": True}, "bar": "bar", "scatter": "point"}[request.kind]
    x_type = "quantitative" if request.kind == "scatter" else "ordinal"
    color = {
        "field": "seri",
        "type": "nominal",
        "scale": {
            "domain": [item.label for item in series] if not request.group else None,
            "range": list(_COLORS) if request.group else [item.color for item in series],
        },
        "title": None,
    }
    if request.group:
        color["scale"].pop("domain")

    def layer(axis: str) -> dict[str, object]:
        axis_units = {item.unit for item in series if item.axis == axis} - {None}
        return {
            "transform": [{"filter": {"field": "eksen", "equal": axis}}],
            "mark": mark,
            "encoding": {
                "x": {"field": "x", "type": x_type, "title": request.x},
                "y": {
                    "field": "deger",
                    "type": "quantitative",
                    "title": ", ".join(sorted(axis_units)) or None,
                    "axis": {"orient": axis},
                },
                "color": color,
                "tooltip": [
                    {"field": "x", "type": x_type},
                    {"field": "seri", "type": "nominal"},
                    {"field": "deger", "type": "quantitative"},
                ],
            },
        }

    axes = [axis for axis in ("left", "right") if any(item.axis == axis for item in series)]
    spec: dict[str, object] = {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "title": title,
        "data": {"values": values},
        "layer": [layer(axis) for axis in axes],
    }
    if len(axes) > 1:
        spec["resolve"] = {"scale": {"y": "independent"}}
    return json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _report_html(
    title: str,
    svg: bytes,
    active: LoadedArtifact,
    request: VisualizeToolRequest,
    series: list[_Series],
) -> bytes:
    columns = [request.x, *(item.column for item in series), *([request.group] if request.group else [])]
    headers = "".join(f"<th>{html.escape(column)}</th>" for column in columns)
    rows = []
    for row in active.rows[:MAX_REPORT_ROWS]:
        cells = "".join(f"<td>{html.escape(str(row.get(column, '')))}</td>" for column in columns)
        rows.append(f"<tr>{cells}</tr>")
    document = (
        '<!doctype html><html lang="tr"><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title>"
        "<style>body{font-family:system-ui;margin:2rem;color:#18212f}"
        "table{border-collapse:collapse}th,td{border:1px solid #cbd5e1;padding:.35rem;text-align:left}</style>"
        f"<h1>{html.escape(title)}</h1>"
        f"<p>Kaynak tablo: {html.escape(active.ref.artifact_id)} sürüm {active.ref.version}</p>"
        f"{svg.decode('utf-8')}<table><thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
        "</html>"
    )
    return document.encode("utf-8")


def run_visualize(
    arguments: Mapping[str, object],
    *,
    active: LoadedArtifact,
    store: ArtifactStore,
    run_id: str,
    repo_root: Path | None = None,
) -> VisualizeCall:
    """Render a chart/report without accepting model-authored values or markup."""

    held: dict[str, ArtifactRef] = {}

    def handler() -> ToolOutcome:
        try:
            request = VisualizeToolRequest.model_validate(arguments)
        except ValidationError as exc:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="arguments_invalid",
                summary=invalid_arguments_summary(exc),
                warnings_tr=("visualize parametreleri geçerli değil.",),
            )
        requested = [request.x, *request.y_columns, *([request.group] if request.group else [])]
        missing = [column for column in requested if column not in active.columns]
        if missing:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="column_not_found",
                summary={"columns": list(active.columns), "missing": missing},
                warnings_tr=("Grafik için seçilen sütun aktif tabloda yok.",),
            )
        series = _series(request, active, repo_root)
        if isinstance(series, str):
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code=series,
                summary={"y": list(request.y_columns)},
                warnings_tr=(
                    "Sütunlar ikiden fazla birim taşıyor; iki eksene sığmaz. Ya daha az "
                    "sütun seç ya da önce compute rebase_index ile ortak bir endekse getir.",
                ),
            )
        try:
            rows, excluded = _rows(request, active, series)
        except ValueError:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="chart_too_many_points",
                summary={"max_points": MAX_POINTS},
                warnings_tr=("Grafik için çok fazla nokta var; veri dönüştürülmeden daraltılmalıdır.",),
            )
        if not rows:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="chart_no_numeric_data",
                summary={"excluded_n": excluded},
                warnings_tr=("Grafik için eşleşmiş ve sayısal veri yok.",),
            )
        title = _title(active, request, series)
        svg = _svg(title, request, series, rows)
        common = dict(run_id=run_id, input_table=active.ref, title_tr=title, columns=tuple(requested))
        chart = publish_presentation_artifact(
            store, kind="chart", media_type="image/svg+xml", filename="chart.svg", content=svg,
            **common,
        )
        spec = publish_presentation_artifact(
            store,
            kind="chart",
            media_type=VEGA_LITE_MEDIA_TYPE,
            filename="chart.vl.json",
            content=_vega_lite(title, request, series, rows),
            **common,
        )
        report = publish_presentation_artifact(
            store,
            kind="report",
            media_type="text/html",
            filename="report.html",
            content=_report_html(title, svg, active, request, series),
            **common,
        )
        held["chart"] = chart
        held["spec"] = spec
        held["report"] = report
        document_extraction = (active.evidence or {}).get("document_extraction")
        warnings: list[str] = []
        if isinstance(document_extraction, dict):
            status_counts = document_extraction.get("cell_status_counts")
            if isinstance(status_counts, dict) and status_counts.get("model_extracted"):
                warnings.append("Grafikte OCR/model çıkarımıyla elde edilen değerler bulunuyor.")
            if isinstance(status_counts, dict) and (status_counts.get("ambiguous") or status_counts.get("missing")):
                warnings.append("Belirsiz veya eksik belge hücreleri grafiğe dahil edilmedi.")
        summary: dict[str, object] = {
            "kind": request.kind,
            "title": title,
            "input_ref": request.input_ref,
            "point_count": sum(
                1 for _x, values, _g in rows for value in values.values() if value is not None
            ),
            "excluded_n": excluded,
            "series": [
                {"column": item.column, "axis": item.axis, "unit": item.unit} for item in series
            ],
        }
        if len(series) == 1:
            summary["unit"] = series[0].unit
        return ToolOutcome(
            summary=summary,
            artifact_ids=(chart.artifact_id, spec.artifact_id, report.artifact_id),
            warnings_tr=warnings,
        )

    result = call_tool(TOOL_NAME, handler)
    return VisualizeCall(
        result=result, chart=held.get("chart"), report=held.get("report"), spec=held.get("spec")
    )
