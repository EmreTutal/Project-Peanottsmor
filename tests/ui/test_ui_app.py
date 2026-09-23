"""`_latest_table_ref`: whether a run's table is handed to the next question.

Gated on the run's own verification integrity (`ERROR`), not on whether the
run answered the question completely (`OK`). Acilis_Konusmasi.md wants a
follow-up question to keep working on the same table even when the prior
turn was left INCONCLUSIVE; requiring `OK` threw away an otherwise sound
table for any reason short of a clean finish."""

from __future__ import annotations

import json
from pathlib import Path

from peanottsmor.config import Settings
from peanottsmor.contracts import ActiveArtifactRef, AnswerResponse, ArtifactRef, ExecutionStatus
from peanottsmor.ui.app import _column_units, _latest_table_ref, _render_table


def _table_ref(artifact_id: str = "art_1", version: int = 1) -> ArtifactRef:
    return ArtifactRef(
        artifact_id=artifact_id,
        version=version,
        kind="table",
        relative_path=f"data/artifacts/{artifact_id}/v{version:04d}/table.parquet",
        media_type="application/vnd.apache.parquet",
        sha256="0" * 64,
    )


def _answer(status: ExecutionStatus, artifacts: list[ArtifactRef]) -> AnswerResponse:
    return AnswerResponse(
        run_id="run_1", status=status, answer_tr="cevap", artifacts=artifacts
    )


def test_ok_run_with_a_table_hands_it_off() -> None:
    answer = _answer(ExecutionStatus.OK, [_table_ref()])

    ref = _latest_table_ref(answer)

    assert ref == ActiveArtifactRef(artifact_id="art_1", version=1)


def test_inconclusive_run_with_a_published_table_still_hands_it_off() -> None:
    """The fix: a budget-exhausted or a not-fully-verified run can still have
    a genuinely published table from its earlier, successful steps."""

    answer = _answer(ExecutionStatus.INCONCLUSIVE, [_table_ref()])

    ref = _latest_table_ref(answer)

    assert ref == ActiveArtifactRef(artifact_id="art_1", version=1)


def test_error_run_never_hands_off_a_table() -> None:
    """`ERROR` means a verification/lineage check failed -- nothing this run
    published is trustworthy, published or not."""

    answer = _answer(ExecutionStatus.ERROR, [_table_ref()])

    assert _latest_table_ref(answer) is None


def test_run_with_no_published_table_hands_off_nothing() -> None:
    answer = _answer(ExecutionStatus.OK, [])

    assert _latest_table_ref(answer) is None


def test_the_latest_of_several_table_versions_is_used() -> None:
    answer = _answer(
        ExecutionStatus.INCONCLUSIVE, [_table_ref(version=1), _table_ref(version=2)]
    )

    ref = _latest_table_ref(answer)

    assert ref == ActiveArtifactRef(artifact_id="art_1", version=2)


# =============================================================================
# `_column_units` and the per-unit chart split
#
# A stock in TRY million and a rate in percent sharing one y-axis makes the
# rate line read as flat. `_render_table` groups by unit; these tests pin
# where that unit comes from and what happens when it isn't there.
# =============================================================================


class _FakeSeries:
    def __init__(self, values: list[object]) -> None:
        self.values = values

    def is_numeric(self) -> bool:
        return all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in self.values)


class _FakeFrame:
    """Just enough of the Polars `DataFrame` surface for `_render_table`."""

    def __init__(self, columns: dict[str, list[object]]) -> None:
        self._columns = columns

    @property
    def columns(self) -> list[str]:
        return list(self._columns)

    @property
    def schema(self) -> dict[str, _FakeSeries]:
        return {name: _FakeSeries(values) for name, values in self._columns.items()}

    def select(self, names: list[str]) -> "_FakeFrame":
        return _FakeFrame({name: self._columns[name] for name in names})

    def to_pandas(self):
        import pandas as pd

        return pd.DataFrame(self._columns)


class _RecordingSt:
    def __init__(self) -> None:
        self.captions: list[str] = []
        self.charts: list[list[str]] = []
        self.warnings: list[str] = []

    def dataframe(self, *_args: object, **_kwargs: object) -> None:
        pass

    def caption(self, text: str) -> None:
        self.captions.append(text)

    def warning(self, text: str) -> None:
        self.warnings.append(text)

    def line_chart(self, chart, **_kwargs: object) -> None:
        self.charts.append(list(chart.columns))


def test_column_units_reads_the_sibling_evidence_file(tmp_path: Path) -> None:
    table_path = tmp_path / "table.csv"
    table_path.write_text("period,x\n2021-01,1\n", encoding="utf-8")
    (tmp_path / "evidence.json").write_text(
        json.dumps(
            {
                "runtime_column_semantics": {
                    "bddk_housing_loans_total": {"unit": "TRY_million"},
                    "evds_housing_loan_rate": {"unit": "percent"},
                }
            }
        ),
        encoding="utf-8",
    )

    units = _column_units(table_path)

    assert units == {
        "bddk_housing_loans_total": "TRY_million",
        "evds_housing_loan_rate": "percent",
    }


def test_column_units_is_empty_without_an_evidence_file(tmp_path: Path) -> None:
    assert _column_units(tmp_path / "table.csv") == {}


def test_column_units_is_empty_for_malformed_evidence_json(tmp_path: Path) -> None:
    table_path = tmp_path / "table.csv"
    (tmp_path / "evidence.json").write_text("not json", encoding="utf-8")

    assert _column_units(table_path) == {}


def test_render_table_charts_each_unit_separately(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "data" / "artifacts" / "art_1" / "v0001"
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "table.csv").write_text(
        "period,bddk_housing_loans_total,evds_housing_loan_rate\n"
        "2021-01,276000,18.39\n2021-02,276500,18.0\n",
        encoding="utf-8",
    )
    (artifact_dir / "evidence.json").write_text(
        json.dumps(
            {
                "runtime_column_semantics": {
                    "bddk_housing_loans_total": {"unit": "TRY_million"},
                    "evds_housing_loan_rate": {"unit": "percent"},
                }
            }
        ),
        encoding="utf-8",
    )
    frame = _FakeFrame(
        {
            "period": ["2021-01", "2021-02"],
            "bddk_housing_loans_total": [276000, 276500],
            "evds_housing_loan_rate": [18.39, 18.0],
        }
    )
    monkeypatch.setattr("peanottsmor.ui.app.pl.read_csv", lambda _path: frame)

    settings = Settings(repo_root=tmp_path, mia_api_key=None)
    answer = _answer(
        ExecutionStatus.OK,
        [
            ArtifactRef(
                artifact_id="art_1",
                version=1,
                kind="table",
                relative_path="data/artifacts/art_1/v0001/table.csv",
                media_type="text/csv",
                sha256="0" * 64,
            )
        ],
    )
    st = _RecordingSt()

    _render_table(st, settings, answer)

    assert not st.warnings
    assert sorted(st.captions) == ["Birim: %", "Birim: milyon TL"]
    assert sorted(st.charts) == [
        ["bddk_housing_loans_total"],
        ["evds_housing_loan_rate"],
    ]


def test_render_table_falls_back_to_one_chart_without_evidence(tmp_path: Path, monkeypatch) -> None:
    artifact_dir = tmp_path / "data" / "artifacts" / "art_1" / "v0001"
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "table.csv").write_text("period,x\n2021-01,1\n", encoding="utf-8")
    frame = _FakeFrame({"period": ["2021-01"], "x": [1]})
    monkeypatch.setattr("peanottsmor.ui.app.pl.read_csv", lambda _path: frame)

    settings = Settings(repo_root=tmp_path, mia_api_key=None)
    answer = _answer(
        ExecutionStatus.OK,
        [
            ArtifactRef(
                artifact_id="art_1",
                version=1,
                kind="table",
                relative_path="data/artifacts/art_1/v0001/table.csv",
                media_type="text/csv",
                sha256="0" * 64,
            )
        ],
    )
    st = _RecordingSt()

    _render_table(st, settings, answer)

    assert not st.captions
    assert st.charts == [["x"]]


def _deposits_and_rate_table(tmp_path: Path, monkeypatch) -> ArtifactRef:
    artifact_dir = tmp_path / "data" / "artifacts" / "art_1" / "v0001"
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "table.csv").write_text("period,a\n", encoding="utf-8")
    # The deposits came with the table; the policy rate was added later
    # (extend_active) and is missing from the evidence.
    (artifact_dir / "evidence.json").write_text(
        json.dumps({"runtime_column_semantics": {"deposits": {"unit": "TRY_million"}}}),
        encoding="utf-8",
    )
    frame = _FakeFrame(
        {"period": ["2024-01", "2024-02"], "deposits": [1.0, 2.0], "policy_rate": [45.0, 50.0]}
    )
    monkeypatch.setattr("peanottsmor.ui.app.pl.read_csv", lambda _path: frame)
    return ArtifactRef(
        artifact_id="art_1", version=1, kind="table", media_type="text/csv",
        relative_path="data/artifacts/art_1/v0001/table.csv", sha256="0" * 64,
    )


def test_render_table_takes_a_later_added_series_unit_from_the_catalog(
    tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    table = _deposits_and_rate_table(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "peanottsmor.ui.app._label_index",
        lambda _root: {"policy_rate": SimpleNamespace(unit="percent")},
    )
    monkeypatch.setattr("peanottsmor.ui.app._display_labels", lambda _s, cols: {c: c for c in cols})
    st = _RecordingSt()

    _render_table(st, Settings(repo_root=tmp_path, mia_api_key=None), _answer(ExecutionStatus.OK, [table]))

    assert sorted(st.captions) == ["Birim: %", "Birim: milyon TL"]


def test_render_table_leaves_charting_to_the_runs_own_chart(tmp_path: Path, monkeypatch) -> None:
    table = _deposits_and_rate_table(tmp_path, monkeypatch)
    chart = table.model_copy(
        update={"kind": "chart", "media_type": "image/svg+xml",
                "relative_path": "data/artifacts/art_1/v0001/chart.svg"}
    )
    st = _RecordingSt()

    _render_table(
        st, Settings(repo_root=tmp_path, mia_api_key=None), _answer(ExecutionStatus.OK, [table, chart])
    )

    assert st.charts == []
