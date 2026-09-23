"""The session dashboard is assembled from published outputs only."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

from peanottsmor.contracts import ActiveArtifactRef, AnswerResponse, ArtifactRef, ExecutionStatus
from peanottsmor.evidence.dashboard import (
    MAX_DASHBOARD_ROWS,
    _table_html,
    build_dashboard_html,
    dashboard_entries,
)
from peanottsmor.validation.dataset import file_sha256


def _artifact(root: Path, name: str, kind: str, media_type: str, content: str) -> ArtifactRef:
    relative = Path("runtime/sessions/s_dash01/artifacts") / name / "v0001" / (
        "chart.svg" if kind == "chart" else "table.csv"
    )
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return ArtifactRef(
        artifact_id=name,
        version=1,
        kind=kind,
        relative_path=relative.as_posix(),
        media_type=media_type,
        sha256=file_sha256(path),
        parent=ActiveArtifactRef(artifact_id="artifact_table", version=1) if kind == "chart" else None,
    )


def test_the_dashboard_holds_each_turns_answer_chart_and_table(tmp_path: Path) -> None:
    table = _artifact(tmp_path, "artifact_table", "table", "text/csv", "period,x\n2021-01,1\n2021-02,2\n")
    chart = _artifact(tmp_path, "artifact_chart", "chart", "image/svg+xml", "<svg><text>grafik</text></svg>")
    history = [
        {
            "question": "Konut kredisi <b>tablosu</b>",
            "answer": AnswerResponse(
                run_id="r1", status=ExecutionStatus.OK, answer_tr="Tablo hazır.",
                artifacts=[table, chart], sources=["katalog:bddk.housing_loans.total"],
            ).model_dump(mode="json"),
        },
        {
            "question": "Merhaba",
            "answer": AnswerResponse(
                run_id="r2", status=ExecutionStatus.OK, answer_tr="Merhaba!", conversational=True
            ).model_dump(mode="json"),
        },
    ]

    page = build_dashboard_html(tmp_path, dashboard_entries(history)).decode("utf-8")

    assert "Konut kredisi &lt;b&gt;tablosu&lt;/b&gt;" in page
    assert "<svg><text>grafik</text></svg>" in page
    assert "<td>2021-02</td>" in page
    assert "katalog:bddk.housing_loans.total" in page
    assert "Merhaba!" not in page, "a greeting is not an analysis"


def test_a_chart_carrying_script_is_not_embedded(tmp_path: Path) -> None:
    chart = _artifact(tmp_path, "artifact_bad", "chart", "image/svg+xml", "<svg><script>x()</script></svg>")
    history = [
        {
            "question": "q",
            "answer": AnswerResponse(
                run_id="r", status=ExecutionStatus.OK, answer_tr="a", artifacts=[chart]
            ).model_dump(mode="json"),
        }
    ]

    assert "<script" not in build_dashboard_html(tmp_path, dashboard_entries(history)).decode()


def test_an_artifact_path_outside_the_repository_is_ignored(tmp_path: Path) -> None:
    outside = ArtifactRef(
        artifact_id="artifact_x", version=1, kind="table", relative_path="../../etc/passwd",
        media_type="text/csv", sha256="0" * 64,
    )
    history = [
        {
            "question": "q",
            "answer": AnswerResponse(
                run_id="r", status=ExecutionStatus.OK, answer_tr="a", artifacts=[outside]
            ).model_dump(mode="json"),
        }
    ]

    assert "root:" not in build_dashboard_html(tmp_path, dashboard_entries(history)).decode()


def test_table_preview_stops_reading_after_the_first_unshown_row() -> None:
    class BoundedCsv(StringIO):
        lines_read = 0

        def __next__(self) -> str:
            self.lines_read += 1
            if self.lines_read > MAX_DASHBOARD_ROWS + 2:
                raise AssertionError("dashboard read beyond its preview")
            return super().__next__()

    content = "period,value\n" + "".join(
        f"2021-{index:03d},{index}\n" for index in range(1, 201)
    )
    stream = BoundedCsv(content)

    class StreamPath:
        def open(self, *args: object, **kwargs: object) -> BoundedCsv:
            return stream

    page = _table_html(StreamPath())  # type: ignore[arg-type]

    assert stream.lines_read == MAX_DASHBOARD_ROWS + 2
    assert "2021-060" in page
    assert "2021-061" not in page
    assert "Daha fazla satır var" in page
