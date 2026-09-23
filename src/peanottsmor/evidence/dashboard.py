"""A session dashboard: every verified output of one conversation on one page.

Goal.md §2 "Karar Destek Çıktıları" names dashboards next to charts and
tables. This one is assembled deterministically from what the conversation's
own runs already published -- answers, charts, tables and sources, each with
the artifact version it came from. No model writes any of it, and nothing is
recomputed here: a chart is the SVG its run published, a table the rows its
run verified.
"""

from __future__ import annotations

import csv
import html
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

from ..contracts import AnswerResponse, ExecutionStatus

#: Rows of one table shown on the dashboard; the full table is in the run's CSV.
MAX_DASHBOARD_ROWS = 60
_STATUS_TR = {
    ExecutionStatus.OK: "doğrulandı",
    ExecutionStatus.INCONCLUSIVE: "kısmi",
    ExecutionStatus.ERROR: "hata",
}


@dataclass(frozen=True)
class DashboardEntry:
    question_tr: str
    answer: AnswerResponse


def _contained(repo_root: Path, relative_path: str) -> Path | None:
    candidate = (repo_root / relative_path).resolve()
    try:
        candidate.relative_to(repo_root.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _table_html(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            return ""
        shown = list(islice(reader, MAX_DASHBOARD_ROWS))
        has_more = next(reader, None) is not None
    head = "".join(f"<th>{html.escape(cell)}</th>" for cell in header)
    lines = "".join(
        "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>"
        for row in shown
    )
    more = (
        "<p class='note'>Daha fazla satır var; tamamı run tablosunun CSV'sinde.</p>"
        if has_more
        else ""
    )
    return f"<div class='table'><table><thead><tr>{head}</tr></thead><tbody>{lines}</tbody></table>{more}</div>"


def build_dashboard_html(
    repo_root: Path, entries: Sequence[DashboardEntry], *, title_tr: str = "Oturum panosu"
) -> bytes:
    """One standalone, offline HTML page for the conversation so far."""

    sections: list[str] = []
    for number, entry in enumerate(entries, start=1):
        answer = entry.answer
        if answer.conversational:
            continue
        charts: list[str] = []
        tables: list[str] = []
        for artifact in answer.artifacts:
            path = _contained(repo_root, artifact.relative_path)
            if path is None:
                continue
            if artifact.kind == "chart" and artifact.media_type == "image/svg+xml":
                svg = path.read_text(encoding="utf-8")
                # Tool-rendered SVG is escaped at write time; embed only if it
                # carries no script, as a second line of defence.
                if "<script" not in svg.casefold():
                    charts.append(f"<figure>{svg}</figure>")
            elif artifact.kind == "table":
                tables.append(_table_html(path))
        sources = "".join(
            f"<li>{html.escape(source)}</li>" for source in dict.fromkeys(answer.sources)
        )
        provenance = ", ".join(
            f"{html.escape(item.kind)} {html.escape(item.artifact_id[:20])}…v{item.version}"
            for item in answer.artifacts
        )
        sections.append(
            "<section>"
            f"<h2>{number}. {html.escape(entry.question_tr)}</h2>"
            f"<p class='status {answer.status.value}'>{_STATUS_TR.get(answer.status, answer.status.value)}</p>"
            f"<p>{html.escape(answer.answer_tr)}</p>"
            f"<div class='charts'>{''.join(charts)}</div>"
            f"{''.join(tables[-1:])}"
            + (f"<details><summary>Kaynaklar</summary><ul>{sources}</ul></details>" if sources else "")
            + (f"<p class='note'>Artifact'lar: {provenance}</p>" if provenance else "")
            + "</section>"
        )
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    document = (
        '<!doctype html><html lang="tr"><meta charset="utf-8">'
        f"<title>{html.escape(title_tr)}</title>"
        "<style>"
        "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:1100px;color:#18212f;padding:0 1rem}"
        "section{border:1px solid #e2e8f0;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}"
        "h2{font-size:1.05rem;margin:.2rem 0 .5rem}"
        ".charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:.75rem}"
        "figure{margin:0;overflow-x:auto}svg{max-width:100%;height:auto}"
        ".table{overflow-x:auto}table{border-collapse:collapse;font-size:.85rem}"
        "th,td{border:1px solid #cbd5e1;padding:.25rem .4rem;text-align:right}th{background:#f1f5f9}"
        ".status{display:inline-block;font-size:.8rem;padding:.1rem .5rem;border-radius:99px;background:#e2e8f0}"
        ".status.ok{background:#dcfce7}.status.inconclusive{background:#fef9c3}.status.error{background:#fee2e2}"
        ".note{color:#64748b;font-size:.8rem}"
        "</style>"
        f"<h1>{html.escape(title_tr)}</h1>"
        f"<p class='note'>Yalnız bu oturumda araçların doğruladığı çıktılar · {generated}</p>"
        f"{''.join(sections) or '<p>Henüz analiz yok.</p>'}"
        "</html>"
    )
    return document.encode("utf-8")


def dashboard_entries(history: Sequence[dict[str, object]]) -> list[DashboardEntry]:
    """The UI's stored history (`question`, `answer`) as dashboard entries."""

    entries: list[DashboardEntry] = []
    for item in history:
        try:
            entries.append(
                DashboardEntry(
                    question_tr=str(item["question"]),
                    answer=AnswerResponse.model_validate(item["answer"]),
                )
            )
        except (KeyError, ValueError):
            continue
    return entries


__all__ = ["DashboardEntry", "build_dashboard_html", "dashboard_entries"]
