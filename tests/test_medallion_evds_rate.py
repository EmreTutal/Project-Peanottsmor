"""The reference medallion slice: EVDS TP.KTF12 Bronze → Silver → Gold → answer.

One test per implementation gate in `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md`
(Faz 1). The pipeline logic runs on a small synthetic EVDS payload in a temporary
repo, so it runs in a clean clone; the real-data test needs the local Bronze and
is skipped without it; the committed Gold and its catalog binding are always
checked.
"""

from __future__ import annotations

import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from peanottsmor.contracts import Frequency
from peanottsmor.curation import curate_calendar_month_mean
from peanottsmor.normalization.materialize import MedallionError, materialize_evds_silver

ROOT = Path(__file__).resolve().parents[1]
INGEST = "20260915T130224Z_1d809b37"
GOLD_DIR = ROOT / "data" / "curated" / "evds" / "housing_loan_rate_monthly" / INGEST
GOLD_DATASET = "gold.evds_housing_loan_rate"


def _payload(weeks: list[tuple[str, str | None]]) -> bytes:
    items = [
        {"Tarih": day, "TP_KTF12": value, "YEARWEEK": "x", "UNIXTIME": {"$numberLong": "0"}}
        for day, value in weeks
    ]
    return json.dumps({"totalCount": len(items), "items": items}).encode("utf-8")


def _bronze(repo: Path, content: bytes, ingest: str = "20990101T000000Z_test0001") -> str:
    raw = repo / "data" / "raw" / "evds" / ingest / "part-0001.json"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    manifest = {
        "ingest_id": ingest,
        "status": "complete",
        "source": "evds",
        "request": {"url": "https://evds3.tcmb.gov.tr/igmevdsms-dis/series=TP.KTF12"},
        "response": {"sha256": digest, "size_bytes": len(content)},
        "files": [{
            "role": "raw_response",
            "path": raw.relative_to(repo).as_posix(),
            "size_bytes": len(content),
            "sha256": digest,
        }],
    }
    path = repo / "data" / "manifests" / "ingestion" / f"{ingest}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return ingest


#: Two months of weekly rates plus one boundary week past the window. January's
#: mean is 10.005 exactly, which ROUND_HALF_UP makes 10.01 and banker's 10.00.
WEEKS = [
    ("01-01-2021", "10.00"),
    ("08-01-2021", "10.01"),
    ("05-02-2021", "12.00"),
    ("12-02-2021", "12.50"),
    ("05-03-2021", "99.00"),
]


def _build(repo: Path, weeks=WEEKS):
    ingest = _bronze(repo, _payload(weeks))
    silver = materialize_evds_silver(
        repo, ingest, series_id="evds.housing_loan_rate", series_code="TP.KTF12",
        unit="percent", frequency=Frequency.WEEKLY,
    )
    gold = curate_calendar_month_mean(
        repo, silver.directory, window_start="2021-01", window_end="2021-02",
        places="0.01", value_column="housing_loan_rate_percent",
        dataset_path="evds/housing_loan_rate_monthly",
    )
    return ingest, silver, gold


def _gold_rows(gold) -> list[dict[str, str]]:
    return list(csv.DictReader((gold.directory / "observations.csv").open(encoding="utf-8")))


def test_silver_keeps_weekly_rows_and_gold_is_the_window_mean(tmp_path) -> None:
    _, silver, gold = _build(tmp_path)

    silver_rows = list(csv.DictReader((silver.directory / "observations.csv").open(encoding="utf-8")))
    assert silver.row_count == 5
    assert {row["frequency"] for row in silver_rows} == {"weekly"}
    # The boundary week is traceable in Silver and absent from Gold.
    assert "2021-03-05" in {row["period_end"] for row in silver_rows}
    assert [row["month"] for row in _gold_rows(gold)] == ["2021-01", "2021-02"]
    assert gold.manifest["excluded_observations"][0]["period_end"] == "2021-03-05"
    # ROUND_HALF_UP on an exact decimal half, not float, not banker's rounding.
    assert _gold_rows(gold)[0]["housing_loan_rate_percent"] == "10.01"
    assert _gold_rows(gold)[1]["housing_loan_rate_percent"] == "12.25"


def test_gold_manifest_chains_back_to_the_bronze_bytes(tmp_path) -> None:
    ingest, silver, gold = _build(tmp_path)
    raw = tmp_path / "data" / "raw" / "evds" / ingest / "part-0001.json"
    assert gold.manifest["bronze"]["raw_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    assert gold.manifest["silver"]["observations_sha256"] == silver.observations_sha256
    assert gold.manifest["transform"] == "calendar_month_mean@1"


def test_same_bronze_gives_the_same_bytes_in_another_repo(tmp_path) -> None:
    first = _build(tmp_path / "a")[2]
    second = _build(tmp_path / "b")[2]
    for name in ("observations.csv", "quality.json", "gold_manifest.json", "CHECKSUMS.sha256"):
        assert (first.directory / name).read_bytes() == (second.directory / name).read_bytes(), name


def test_a_tampered_bronze_is_quarantined_and_nothing_is_published(tmp_path) -> None:
    ingest = _bronze(tmp_path, _payload(WEEKS))
    raw = tmp_path / "data" / "raw" / "evds" / ingest / "part-0001.json"
    raw.write_bytes(raw.read_bytes().replace(b"12.50", b"12.60"))

    with pytest.raises(MedallionError) as caught:
        materialize_evds_silver(
            tmp_path, ingest, series_id="evds.housing_loan_rate", series_code="TP.KTF12",
            unit="percent", frequency=Frequency.WEEKLY,
        )
    assert caught.value.error_code == "bronze_hash_mismatch"
    assert not (tmp_path / "data" / "normalized" / "evds" / ingest).exists()
    assert (tmp_path / "data" / "quarantine" / "evds" / ingest / "bronze.json").is_file()


def test_a_month_with_a_missing_week_publishes_no_gold(tmp_path) -> None:
    weeks = [*WEEKS[:3], ("12-02-2021", None), WEEKS[4]]
    with pytest.raises(MedallionError) as caught:
        _build(tmp_path, weeks)
    assert caught.value.error_code == "missing_value_in_month"
    assert not (tmp_path / "data" / "curated").exists()
    assert list((tmp_path / "data" / "quarantine").rglob("gold.json"))


def test_a_layer_is_never_rewritten_with_different_bytes(tmp_path) -> None:
    _, silver, _ = _build(tmp_path)
    observations = silver.directory / "observations.csv"
    observations.write_bytes(observations.read_bytes() + b"# edited\n")
    with pytest.raises(MedallionError) as caught:
        materialize_evds_silver(
            tmp_path, silver.ingest_id, series_id="evds.housing_loan_rate",
            series_code="TP.KTF12", unit="percent", frequency=Frequency.WEEKLY,
        )
    assert caught.value.error_code == "silver_immutable"


# --- The real slice --------------------------------------------------------------


def test_committed_gold_is_intact_and_equals_the_reviewed_day1_rates() -> None:
    from peanottsmor.validation.dataset import file_sha256

    for line in (GOLD_DIR / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines():
        expected, relative = line.split(None, 1)
        assert file_sha256(ROOT / relative.strip()) == expected, relative

    gold = {
        row["month"]: Decimal(row["housing_loan_rate_percent"])
        for row in csv.DictReader((GOLD_DIR / "observations.csv").open(encoding="utf-8"))
    }
    day1 = {
        row["month_start"][:7]: Decimal(row["housing_loan_rate_percent"])
        for row in csv.DictReader(
            (ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv").open(encoding="utf-8-sig")
        )
    }
    assert len(gold) == 66 and min(gold) == "2021-01" and max(gold) == "2026-06"
    assert gold == day1

    manifest = json.loads((GOLD_DIR / "gold_manifest.json").read_text(encoding="utf-8"))
    assert manifest["bronze"]["ingest_id"] == INGEST
    assert [item["period_end"] for item in manifest["excluded_observations"]] == ["2026-07-03"]


@pytest.mark.skipif(
    not (ROOT / "data" / "raw" / "evds" / INGEST / "part-0001.json").is_file(),
    reason="the D02 Bronze payload is local data, not in a clean clone",
)
def test_the_real_bronze_rebuilds_the_committed_gold_byte_for_byte(tmp_path) -> None:
    for relative in (
        f"data/raw/evds/{INGEST}/part-0001.json",
        f"data/manifests/ingestion/{INGEST}.json",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / relative).read_bytes())
    silver = materialize_evds_silver(
        tmp_path, INGEST, series_id="evds.housing_loan_rate", series_code="TP.KTF12",
        unit="percent", frequency=Frequency.WEEKLY,
    )
    assert silver.row_count == 288
    gold = curate_calendar_month_mean(
        tmp_path, silver.directory, window_start="2021-01", window_end="2026-06",
        places="0.01", value_column="housing_loan_rate_percent",
        dataset_path="evds/housing_loan_rate_monthly",
    )
    for name in ("observations.csv", "quality.json", "gold_manifest.json"):
        assert (gold.directory / name).read_bytes() == (GOLD_DIR / name).read_bytes(), name


def test_the_catalog_reads_the_rate_from_gold_and_q01_evidence_names_it() -> None:
    from peanottsmor.analytics.recipes.housing_credit_rate import (
        HousingCreditRateParams,
        analyze_housing_credit_rate,
    )
    from peanottsmor.lakehouse import load_bindings, load_datasets
    from peanottsmor.scripts.spec import ExecutionContext

    assert load_bindings(ROOT)["evds.housing_loan_rate"].dataset_id == GOLD_DATASET
    gold_snapshot = load_datasets(ROOT)[GOLD_DATASET].snapshot_id

    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-02", end_month="2026-06"),
        ExecutionContext(repo_root=ROOT),
    )
    assert gold_snapshot in payload.evidence["snapshot_ids"]


# --- The jury-facing card: the chain reaches the answer's trace ------------------


def test_lineage_is_reported_only_for_the_bytes_the_answer_read() -> None:
    from peanottsmor.lakehouse.medallion import medallion_lineage

    gold_sha = json.loads((GOLD_DIR / "gold_manifest.json").read_text(encoding="utf-8"))[
        "gold"
    ]["observations_sha256"]
    cited = medallion_lineage(
        ROOT, ["day1.p0_monthly@27af3b282d65", f"{GOLD_DATASET}@{gold_sha[:12]}"]
    )
    assert [item.dataset_id for item in cited] == [GOLD_DATASET]
    assert cited[0].silver_row_count == 288 and cited[0].gold_row_count == 66
    assert cited[0].excluded_periods == ("2026-07-03",)
    # A snapshot id whose hash is not this Gold's is not given this Gold's story.
    assert medallion_lineage(ROOT, [f"{GOLD_DATASET}@000000000000"]) == ()


def test_a_q01_answer_trace_shows_bronze_silver_gold(tmp_path) -> None:
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.analytics.recipes.housing_credit_rate import SCRIPT_REF as Q01
    from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection, QuestionRequest
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.orchestration.trace import build_run_trace
    from peanottsmor.scripts.registry import build_registry
    from peanottsmor.ui.trace_view import trace_lines

    class _Selector:
        def select(self, request, descriptors, active_metadata):
            return SelectorOutcome(
                decision=ExecuteSelection(
                    decision="execute", script_ref=Q01,
                    arguments={"start_month": "2021-01", "end_month": "2025-12"},
                )
            )

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    database = tmp_path / "orchestrator.sqlite3"
    answer = answer_question(
        QuestionRequest(question_tr="konut kredisi ve faizini göster"),
        selector=_Selector(), registry=build_registry(), artifact_store=store,
        repo_root=ROOT, database_path=database,
    )
    assert answer.error_code is None, answer.answer_tr
    table = next(ref for ref in answer.artifacts if ref.kind == "table")
    trace = build_run_trace(
        artifact_store=store,
        artifact=ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version),
        database_path=database,
    )

    assert [item.dataset_id for item in trace.medallion] == [GOLD_DATASET]
    lines = trace_lines(trace)
    for prefix in ("Veri katmanları: evds.housing_loan_rate", "Bronze: ", "Silver: ", "Gold: "):
        assert any(line.startswith(prefix) for line in lines), prefix
    assert "  ↓ calendar_month_mean@1 (0.01 ROUND_HALF_UP)" in lines
