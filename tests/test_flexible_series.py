from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.analytics.recipes.change_point import (
    ChangePointParams,
    detect_change_points,
)
from peanottsmor.analytics.recipes.external_monthly_series import (
    ExternalMonthlySeriesParams,
    onboard_external_monthly_series,
    using_inputs,
)
from peanottsmor.analytics.recipes.lagged_association import (
    LaggedAssociationParams,
    analyze_lagged_association,
)
from peanottsmor.analytics.recipes.registered_series_table import (
    SCRIPT_REF as REGISTERED_SCRIPT_REF,
    RegisteredSeriesTableParams,
    build_registered_series_table,
)
from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection
from peanottsmor.evidence import ArtifactStore
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.flexible_series import (
    verify_external_table,
    verify_registered_table,
)
from peanottsmor.verification.series import verify_series_binding
from peanottsmor.web.fetch import TransportResponse


ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.test/unemployment.csv"


class CsvTransport:
    def __init__(self, body: bytes, content_type: str = "text/csv; charset=utf-8") -> None:
        self.body = body
        self.content_type = content_type

    def get(self, url: str, **_: object) -> TransportResponse:
        assert url == URL
        return TransportResponse(
            status=200,
            headers={"content-type": self.content_type},
            body=self.body,
        )


class TextOcr:
    name = "fixture-ocr"

    def __init__(
        self, text: str = "Tarih İşsizlik Oranı\n2024-01 10,1\n2024-02 10,3\n"
    ) -> None:
        self.text = text

    def extract(self, image_bytes: bytes, *, media_type: str) -> str:
        assert image_bytes
        assert media_type == "image/png"
        return self.text


def _csv(months: int = 48) -> bytes:
    rows = ["Tarih;İşsizlik Oranı"]
    year, month = 2022, 1
    for index in range(months):
        value = 10 + (index % 12) / 10 + (2 if index >= 24 else 0)
        rows.append(f"{year:04d}-{month:02d};{value:.1f}".replace(".", ","))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return ("\n".join(rows) + "\n").encode("utf-8")


def _external_payload():
    params = ExternalMonthlySeriesParams(
        url=URL,
        series_name="TÜİK işsizlik oranı",
        period_label="Tarih",
        value_label="İşsizlik Oranı",
        unit="percent",
        measure_type="rate",
        comparison_series_queries=("konut kredileri",),
        expected_content_hint="text",
        confirmed=True,
    )
    with using_inputs(CsvTransport(_csv())):
        payload = onboard_external_monthly_series(
            params, ExecutionContext(repo_root=ROOT)
        )
    return params, payload


def _verification(params, payload) -> VerificationInput:
    return VerificationInput(
        run_id="flexible-test",
        script_ref=payload.result.script_ref,
        arguments=params.model_dump(mode="json"),
        table_rows=tuple(payload.table_rows),
        summary=payload.result.summary,
        evidence=payload.evidence,
        warnings_tr=tuple(payload.result.warnings_tr),
        sources=tuple(payload.result.sources),
    )


def test_registered_series_builder_is_catalog_bound_and_replayable() -> None:
    params = RegisteredSeriesTableParams(
        series_queries=("konut kredileri", "konut kredisi faizi"),
        start_month="2022-01",
        end_month="2023-12",
    )
    payload = build_registered_series_table(params, ExecutionContext(repo_root=ROOT))
    assert payload.result.summary["row_count"] == 24
    assert len(payload.result.summary["columns"]) == 2
    assert verify_registered_table(_verification(params, payload)).status == "passed"
    assert verify_series_binding(_verification(params, payload)).status == "passed"


def test_external_csv_is_confirmed_verified_and_usable_by_change_point(tmp_path: Path) -> None:
    params, payload = _external_payload()
    data = _verification(params, payload)
    assert verify_external_table(data).status == "passed"
    assert verify_series_binding(data).status == "passed"

    store = ArtifactStore(
        ROOT,
        artifact_root=tmp_path / "artifacts",
        temp_root=tmp_path / "tmp",
    )
    selection = ExecuteSelection(
        decision="execute",
        script_ref=payload.result.script_ref,
        arguments=params.model_dump(mode="json"),
    )
    answer = store.publish(run_id="external", selection=selection, payload=payload)
    ref = ActiveArtifactRef(
        artifact_id=answer.artifacts[0].artifact_id,
        version=answer.artifacts[0].version,
    )
    loaded = store.load(ref)
    assert loaded.evidence == payload.evidence
    column = str(payload.result.summary["column"])
    continuation = detect_change_points(
        ChangePointParams(column=column),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ref,
            active_rows=loaded.rows,
            active_producer=loaded.producer,
            active_evidence=loaded.evidence,
        ),
    )
    assert continuation.evidence["dataset_sha256"] == payload.evidence["dataset_sha256"]
    assert continuation.evidence["runtime_series"] == payload.evidence["runtime_series"]
    assert continuation.evidence["transform_origin"] == "registry"

    comparison_column = str(payload.result.summary["columns"][1])
    relation = analyze_lagged_association(
        LaggedAssociationParams(
            cause_column=column,
            effect_column=comparison_column,
            hypothesis_tr="İşsizlik oranı ile konut kredileri gecikmeli ilişkili mi?",
            claim_level="association",
        ),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ref,
            active_rows=loaded.rows,
            active_producer=loaded.producer,
            active_evidence=loaded.evidence,
        ),
    )
    assert relation.evidence["series_ids"] == payload.evidence["series_ids"]
    assert relation.evidence["dataset_sha256"] == payload.evidence["dataset_sha256"]


def test_external_series_refuses_ambiguous_duplicate_months() -> None:
    body = (
        "Tarih;İşsizlik Oranı\n2025-01;10,1\n2025-01;10,2\n"
    ).encode("utf-8")
    params = ExternalMonthlySeriesParams(
        url=URL,
        series_name="İşsizlik oranı",
        period_label="Tarih",
        value_label="İşsizlik Oranı",
        unit="percent",
        measure_type="rate",
        expected_content_hint="text",
        confirmed=True,
    )
    with using_inputs(CsvTransport(body)), pytest.raises(Exception) as caught:
        onboard_external_monthly_series(params, ExecutionContext(repo_root=ROOT))
    assert getattr(caught.value, "error_code", None) == "arguments_invalid"


def _onboard(
    body: bytes,
    *,
    measure_type: str = "rate",
    ocr_text: str | None = None,
    period_label: str = "Tarih",
):
    params = ExternalMonthlySeriesParams(
        url=URL,
        series_name="TÜİK işsizlik oranı",
        period_label=period_label,
        value_label="İşsizlik Oranı",
        unit="percent" if measure_type in {"rate", "ratio"} else "TRY million",
        measure_type=measure_type,
        expected_content_hint="image" if ocr_text is not None else "text",
        confirmed=True,
    )
    if ocr_text is None:
        inputs = using_inputs(CsvTransport(body))
    else:
        inputs = using_inputs(CsvTransport(body, "image/png"), TextOcr(ocr_text))
    with inputs:
        return onboard_external_monthly_series(params, ExecutionContext(repo_root=ROOT))


def _png() -> bytes:
    return (ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png").read_bytes()


def _values(payload) -> list[float]:
    column = str(payload.result.summary["column"])
    return [row[column] for row in payload.table_rows]


@pytest.mark.parametrize("measure_type", ["rate", "ratio", "index"])
def test_rate_with_three_decimals_is_refused_not_read_as_thousands(measure_type) -> None:
    body = "Tarih;İşsizlik Oranı\n2024-01;3,125\n2024-02;3,250\n".encode("utf-8")
    with pytest.raises(Exception) as caught:
        _onboard(body, measure_type=measure_type)
    assert getattr(caught.value, "error_code", None) == "malformed_document"


def test_rate_with_unambiguous_decimals_is_still_read() -> None:
    body = "Tarih;İşsizlik Oranı\n2024-01;3,12\n2024-02;1.234,5\n".encode("utf-8")
    assert _values(_onboard(body)) == [3.12, 1234.5]


def test_turkish_month_names_are_canonicalised() -> None:
    body = (
        "Dönem;İşsizlik Oranı\nOcak 2024;10,1\nŞubat 2024;10,3\n"
    ).encode("utf-8")
    payload = _onboard(body, period_label="Dönem")

    assert [row["month_start"] for row in payload.table_rows] == [
        "2024-01",
        "2024-02",
    ]


def test_separate_year_and_month_columns_require_both_explicit_labels() -> None:
    body = (
        "Yıl;Ay;İşsizlik Oranı\n2024;1;10,1\n2024;2;10,3\n"
    ).encode("utf-8")
    payload = _onboard(body, period_label="Yıl|Ay")

    assert [row["month_start"] for row in payload.table_rows] == [
        "2024-01",
        "2024-02",
    ]


def test_ocr_turkish_month_names_are_removed_before_reading_the_value() -> None:
    text = "Tarih İşsizlik Oranı\nOcak 2024 10,1\nŞubat 2024 10,3\n"
    payload = _onboard(_png(), ocr_text=text)

    assert [row["month_start"] for row in payload.table_rows] == [
        "2024-01",
        "2024-02",
    ]
    assert _values(payload) == [10.1, 10.3]


def test_stock_keeps_turkish_thousands_separator() -> None:
    body = "Tarih;İşsizlik Oranı\n2024-01;1.250\n2024-02;1.300\n".encode("utf-8")
    assert _values(_onboard(body, measure_type="stock")) == [1250.0, 1300.0]


def test_ocr_rate_with_three_decimals_is_refused_not_skipped() -> None:
    text = "Tarih İşsizlik Oranı\n2024-01 3,125\n2024-02 3,25\n2024-03 3,5\n"
    with pytest.raises(Exception) as caught:
        _onboard(_png(), ocr_text=text)
    assert getattr(caught.value, "error_code", None) == "malformed_document"


def test_text_takes_only_the_block_under_the_labelled_header() -> None:
    text = (
        "Bülten sayı 2024-05 12\n"
        "Tarih İşsizlik Oranı\n"
        "2024-01 10,1\n"
        "2024-02 10,3\n"
        "\n"
        "Enflasyon\n"
        "2024-03 64,8\n"
    )
    payload = _onboard(_png(), ocr_text=text)
    assert [row["month_start"] for row in payload.table_rows] == ["2024-01", "2024-02"]
    assert _values(payload) == [10.1, 10.3]
    assert verify_external_table(
        _verification(
            ExternalMonthlySeriesParams(
                url=URL,
                series_name="TÜİK işsizlik oranı",
                period_label="Tarih",
                value_label="İşsizlik Oranı",
                unit="percent",
                measure_type="rate",
                expected_content_hint="image",
                confirmed=True,
            ),
            payload,
        )
    ).status == "passed"


def test_text_refuses_when_labels_head_more_than_one_block() -> None:
    text = (
        "Tarih İşsizlik Oranı\n2024-01 10,1\n2024-02 10,3\n\n"
        "Tarih İşsizlik Oranı (genç)\n2024-03 18,1\n2024-04 18,4\n"
    )
    with pytest.raises(Exception) as caught:
        _onboard(_png(), ocr_text=text)
    assert getattr(caught.value, "error_code", None) == "arguments_invalid"


def test_text_refuses_a_block_row_with_several_numbers() -> None:
    text = "Tarih İşsizlik Oranı\n2024-01 10,1\n2024-02 10,3 9,9\n2024-03 10,5\n"
    with pytest.raises(Exception) as caught:
        _onboard(_png(), ocr_text=text)
    assert getattr(caught.value, "error_code", None) == "malformed_document"


def test_external_image_uses_ocr_but_not_semantic_guessing() -> None:
    image = (ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png").read_bytes()
    params = ExternalMonthlySeriesParams(
        url=URL,
        series_name="TÜİK işsizlik oranı",
        period_label="Tarih",
        value_label="İşsizlik Oranı",
        unit="percent",
        measure_type="rate",
        expected_content_hint="image",
        confirmed=True,
    )
    with using_inputs(CsvTransport(image, "image/png"), TextOcr()):
        payload = onboard_external_monthly_series(
            params, ExecutionContext(repo_root=ROOT)
        )
    assert len(payload.table_rows) == 2
    assert verify_external_table(_verification(params, payload)).status == "passed"


def test_registered_series_table_answers_through_the_orchestrator(tmp_path: Path) -> None:
    """The recipe alone passing is not enough: the product path must render it."""

    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.contracts import ExecutionStatus, QuestionRequest
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.scripts.registry import build_registry

    class _Selector:
        def select(self, request, descriptors, active_metadata):
            return SelectorOutcome(
                decision=ExecuteSelection(
                    decision="execute",
                    script_ref=REGISTERED_SCRIPT_REF,
                    arguments={
                        "series_queries": ["konut kredileri", "konut kredisi faizi"],
                        "start_month": "2022-01",
                        "end_month": "2023-12",
                    },
                )
            )

    answer = answer_question(
        QuestionRequest(
            question_tr="Konut kredileri ile faizini 2022-2023 için tek tabloda göster."
        ),
        selector=_Selector(),
        registry=build_registry(),
        artifact_store=ArtifactStore(
            ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
        ),
        repo_root=ROOT,
        database_path=tmp_path / "orchestrator.sqlite3",
    )
    assert answer.status is ExecutionStatus.OK, answer.answer_tr
    assert "2 kayıtlı seri" in answer.answer_tr
    assert "24 aylık" in answer.answer_tr
    assert any(ref.kind == "table" for ref in answer.artifacts)
