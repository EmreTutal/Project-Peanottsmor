"""Safe SVG chart and standalone HTML report generation from one table artifact."""

from __future__ import annotations

import html
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..contracts import ArtifactRef, ExecutionStatus, ToolResult
from ..evidence.artifacts import ArtifactStore, LoadedArtifact, publish_presentation_artifact
from .boundary import ToolOutcome, call_tool, invalid_arguments_summary

TOOL_NAME = "visualize"
MAX_POINTS = 5_000
MAX_REPORT_ROWS = 200
_WIDTH = 760
_HEIGHT = 420
_PADDING = 48


class VisualizeToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input_ref: str = Field(min_length=1, max_length=64, pattern=r"^t[1-9][0-9]*$")
    kind: Literal["line", "bar", "scatter"]
    x: str = Field(min_length=1, max_length=160)
    y: str = Field(min_length=1, max_length=160)
    group: str | None = Field(default=None, min_length=1, max_length=160)


@dataclass(frozen=True)
class VisualizeCall:
    result: ToolResult
    chart: ArtifactRef | None = None
    report: ArtifactRef | None = None


def _numeric(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _unit_for(active: LoadedArtifact, column: str) -> str | None:
    evidence = active.evidence or {}
    semantics = evidence.get("runtime_column_semantics")
    if isinstance(semantics, dict):
        value = semantics.get(column)
        if isinstance(value, dict) and isinstance(value.get("unit"), str):
            return value["unit"]
    return None


def _title(active: LoadedArtifact, request: VisualizeToolRequest) -> str:
    unit = _unit_for(active, request.y)
    label = f"{request.y} · {request.kind}"
    return f"{label} ({unit})" if unit else label


def _point_coordinates(
    request: VisualizeToolRequest, active: LoadedArtifact
) -> tuple[list[tuple[str, float, str]], int]:
    points: list[tuple[str, float, str]] = []
    excluded = 0
    for row in active.rows:
        y = _numeric(row.get(request.y))
        if request.kind == "scatter":
            x_numeric = _numeric(row.get(request.x))
            x = str(x_numeric) if x_numeric is not None else None
        else:
            raw_x = row.get(request.x)
            x = str(raw_x) if raw_x is not None and str(raw_x) else None
        if y is None or x is None:
            excluded += 1
            continue
        group = str(row.get(request.group) or "") if request.group else ""
        points.append((x, y, group))
    if len(points) > MAX_POINTS:
        raise ValueError("chart_too_many_points")
    return points, excluded


def _svg(title: str, request: VisualizeToolRequest, points: list[tuple[str, float, str]]) -> bytes:
    values = [point[1] for point in points]
    lo = min(values)
    hi = max(values)
    span = hi - lo or 1.0
    plot_width = _WIDTH - 2 * _PADDING
    plot_height = _HEIGHT - 2 * _PADDING
    colors = ("#2563eb", "#dc2626", "#059669", "#7c3aed", "#d97706")
    groups = list(dict.fromkeys(point[2] for point in points))
    color_for = {group: colors[index % len(colors)] for index, group in enumerate(groups)}

    def y_pixel(value: float) -> float:
        return _HEIGHT - _PADDING - ((value - lo) / span * plot_height)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_WIDTH}" height="{_HEIGHT}" viewBox="0 0 {_WIDTH} {_HEIGHT}" role="img" aria-label="{html.escape(title, quote=True)}">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{_PADDING}" y="24" font-family="sans-serif" font-size="16">{html.escape(title)}</text>',
        f'<line x1="{_PADDING}" y1="{_HEIGHT - _PADDING}" x2="{_WIDTH - _PADDING}" y2="{_HEIGHT - _PADDING}" stroke="#64748b"/>',
        f'<line x1="{_PADDING}" y1="{_PADDING}" x2="{_PADDING}" y2="{_HEIGHT - _PADDING}" stroke="#64748b"/>',
        f'<text x="4" y="{_PADDING + 5}" font-family="sans-serif" font-size="11">{hi:.3g}</text>',
        f'<text x="4" y="{_HEIGHT - _PADDING + 4}" font-family="sans-serif" font-size="11">{lo:.3g}</text>',
    ]
    count = max(1, len(points) - 1)
    if request.kind == "line":
        for group in groups:
            series = [point for point in points if point[2] == group]
            path = " ".join(
                f"{_PADDING + (index / count * plot_width):.1f},{y_pixel(value):.1f}"
                for index, (_x, value, _group) in enumerate(series)
            )
            parts.append(f'<polyline fill="none" stroke="{color_for[group]}" stroke-width="2" points="{path}"/>')
    elif request.kind == "bar":
        width = max(1.0, plot_width / max(1, len(points)) * 0.8)
        for index, (_x, value, group) in enumerate(points):
            x = _PADDING + index / max(1, len(points)) * plot_width
            y = y_pixel(value)
            height = _HEIGHT - _PADDING - y
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" fill="{color_for[group]}"/>')
    else:
        x_values = [float(point[0]) for point in points]
        x_lo, x_hi = min(x_values), max(x_values)
        x_span = x_hi - x_lo or 1.0
        for x_value, value, group in points:
            x = _PADDING + ((float(x_value) - x_lo) / x_span * plot_width)
            parts.append(f'<circle cx="{x:.1f}" cy="{y_pixel(value):.1f}" r="3" fill="{color_for[group]}"/>')
    if request.group:
        legend = " · ".join(html.escape(group or "diğer") for group in groups)
        parts.append(f'<text x="{_PADDING}" y="{_HEIGHT - 12}" font-family="sans-serif" font-size="11">{legend}</text>')
    parts.append("</svg>")
    return "".join(parts).encode("utf-8")


def _report_html(title: str, svg: bytes, active: LoadedArtifact, request: VisualizeToolRequest) -> bytes:
    columns = [request.x, request.y, *([request.group] if request.group else [])]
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
        requested = [request.x, request.y, *([request.group] if request.group else [])]
        missing = [column for column in requested if column not in active.columns]
        if missing:
            return ToolOutcome(
                status=ExecutionStatus.INVALID,
                error_code="column_not_found",
                summary={"columns": list(active.columns)},
                warnings_tr=("Grafik için seçilen sütun aktif tabloda yok.",),
            )
        try:
            points, excluded = _point_coordinates(request, active)
        except ValueError:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="chart_too_many_points",
                summary={"max_points": MAX_POINTS},
                warnings_tr=("Grafik için çok fazla nokta var; veri dönüştürülmeden daraltılmalıdır.",),
            )
        if not points:
            return ToolOutcome(
                status=ExecutionStatus.INCONCLUSIVE,
                error_code="chart_no_numeric_data",
                summary={"excluded_n": excluded},
                warnings_tr=("Grafik için eşleşmiş ve sayısal veri yok.",),
            )
        title = _title(active, request)
        svg = _svg(title, request, points)
        chart = publish_presentation_artifact(
            store,
            run_id=run_id,
            input_table=active.ref,
            title_tr=title,
            columns=tuple(requested),
            kind="chart",
            media_type="image/svg+xml",
            filename="chart.svg",
            content=svg,
        )
        report = publish_presentation_artifact(
            store,
            run_id=run_id,
            input_table=active.ref,
            title_tr=title,
            columns=tuple(requested),
            kind="report",
            media_type="text/html",
            filename="report.html",
            content=_report_html(title, svg, active, request),
        )
        held["chart"] = chart
        held["report"] = report
        document_extraction = (active.evidence or {}).get("document_extraction")
        warnings: list[str] = []
        if isinstance(document_extraction, dict):
            status_counts = document_extraction.get("cell_status_counts")
            if isinstance(status_counts, dict) and status_counts.get("model_extracted"):
                warnings.append("Grafikte OCR/model çıkarımıyla elde edilen değerler bulunuyor.")
            if isinstance(status_counts, dict) and (status_counts.get("ambiguous") or status_counts.get("missing")):
                warnings.append("Belirsiz veya eksik belge hücreleri grafiğe dahil edilmedi.")
        return ToolOutcome(
            summary={
                "kind": request.kind,
                "title": title,
                "input_ref": request.input_ref,
                "point_count": len(points),
                "excluded_n": excluded,
                "unit": _unit_for(active, request.y),
            },
            artifact_ids=(chart.artifact_id, report.artifact_id),
            warnings_tr=warnings,
        )

    result = call_tool(TOOL_NAME, handler)
    return VisualizeCall(result=result, chart=held.get("chart"), report=held.get("report"))

