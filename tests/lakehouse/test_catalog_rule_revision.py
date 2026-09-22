"""Re-declaring an admitted series' conversion method changes that and nothing else."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from peanottsmor.catalog import (
    AcquiredSeriesRegistration,
    AcquiredSemanticRevision,
    CatalogError,
    admit_acquired_series_batch,
    backfill_aggregation_rule,
    load_catalog,
    revise_acquired_aggregation_rules,
    promote_acquired_series_semantics,
)
from peanottsmor.catalog.acquired import (
    ACQUIRED_POINTER_RELATIVE,
    ALIASES_NAME,
    BINDINGS_NAME,
    DATASETS_NAME,
    active_acquired_paths,
)
from peanottsmor.contracts import (
    CumulationType,
    CatalogStatus,
    Frequency,
    MeasureType,
    Observation,
    QualityStatus,
    ResetFrequency,
    Source,
    TrustLevel,
)
from peanottsmor.normalization.materialize import materialize_observations
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS
from tests.lakehouse.test_catalog_batch_registration import _base_repo

ROOT = Path(__file__).resolve().parents[2]
STOCK = "bddk.rule.stock"
FLOW = "bddk.rule.flow"
RAW_FLOW = "bddk.rule.raw_flow"
NATIVE = "evds.rule.native"


def _observation(series_id: str, month: int, value: float, rule: str) -> Observation:
    return Observation(
        series_id=series_id,
        source=Source.BDDK,
        period_start=f"2021-{month:02d}-01",
        period_end=f"2021-{month:02d}-28",
        frequency=Frequency.MONTHLY,
        value=value,
        reported_value=value,
        unit="TRY_million",
        dimensions={},
        snapshot_id=f"snapshot_{series_id}",
        source_ref=f"fixture:{series_id}:{month}",
        quality_status=QualityStatus.OK,
        transformation_rule=rule,
    )


def _registration(
    root: Path,
    series_id: str,
    *,
    measure_type: MeasureType,
    rules: tuple[str, ...],
    status: CatalogStatus = CatalogStatus.READY,
) -> AcquiredSeriesRegistration:
    directory = root / "data/normalized/bddk" / series_id
    snapshot = materialize_observations(
        root,
        directory=directory,
        ingest_id=f"ingest_{series_id}",
        observations=[
            _observation(series_id, month, float(month), rule)
            for month, rule in enumerate(rules, start=1)
        ],
        frequency=Frequency.MONTHLY,
        manifest_metadata={"fixture": True},
    )
    cumulative = measure_type is MeasureType.FLOW
    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=series_id,
        source="bddk",
        official_series_code=series_id,
        series_name=f"Rule fixture {series_id}",
        unit="TRY_million",
        measure_type=measure_type,
        cumulation=CumulationType.YEAR_TO_DATE if cumulative else CumulationType.NONE,
        reset_frequency=ResetFrequency.YEARLY if cumulative else ResetFrequency.NONE,
        requires_prior_period=cumulative,
        coverage_start="2021-01",
        coverage_end=f"2021-{len(rules):02d}",
        observations_relative_path=(directory / SILVER_OBSERVATIONS).relative_to(root).as_posix(),
        source_url="https://www.bddk.org.tr/",
        observations_sha256=snapshot.observations_sha256,
        trust=TrustLevel.AUTHORITATIVE,
        status=status,
        notes="reviewed fixture",
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _base_repo(tmp_path)
    (tmp_path / "config/policy").mkdir(parents=True)
    shutil.copy(ROOT / "config/policy/frequency.v1.json", tmp_path / "config/policy")
    admit_acquired_series_batch(
        tmp_path,
        [
            _registration(
                tmp_path, STOCK, measure_type=MeasureType.STOCK, rules=("as_published",) * 3
            ),
            _registration(
                tmp_path,
                FLOW,
                measure_type=MeasureType.FLOW,
                rules=("year_to_date_reset", "year_to_date_difference", "year_to_date_difference"),
            ),
            _registration(
                tmp_path, RAW_FLOW, measure_type=MeasureType.FLOW, rules=("as_published",) * 3
            ),
            _registration(
                tmp_path,
                NATIVE,
                measure_type=MeasureType.UNKNOWN,
                rules=("as_published",) * 3,
                status=CatalogStatus.NATIVE_ONLY,
            ),
        ],
    )
    return tmp_path


def _rules(root: Path) -> dict[str, str]:
    return {item.series_id: item.aggregation_rule for item in load_catalog(root)}


def test_a_revision_changes_only_the_declared_rule(repo: Path) -> None:
    before = active_acquired_paths(repo)
    untouched = {name: before[name].read_bytes() for name in (DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)}
    old_revision = before[DATASETS_NAME].parent

    revised = revise_acquired_aggregation_rules(repo, {STOCK: "last_observation", FLOW: "sum"})

    assert [item.aggregation_rule for item in revised] == ["sum", "last_observation"]
    rules = _rules(repo)
    assert rules[STOCK] == "last_observation"
    assert rules[FLOW] == "sum"
    assert rules[RAW_FLOW] == "as_is_monthly"
    after = active_acquired_paths(repo)
    assert after[DATASETS_NAME].parent != old_revision
    assert {name: after[name].read_bytes() for name in untouched} == untouched
    # The previous bundle stays on disk: the pointer can be put back.
    assert old_revision.is_dir()


def test_a_rule_the_policy_does_not_allow_is_refused_and_nothing_is_published(repo: Path) -> None:
    pointer = (repo / ACQUIRED_POINTER_RELATIVE).read_bytes()

    with pytest.raises(CatalogError, match="onaylı"):
        revise_acquired_aggregation_rules(repo, {STOCK: "sum"})

    assert (repo / ACQUIRED_POINTER_RELATIVE).read_bytes() == pointer


def test_a_cumulative_flow_not_decumulated_in_silver_cannot_be_summed(repo: Path) -> None:
    with pytest.raises(CatalogError, match="onaylı"):
        revise_acquired_aggregation_rules(repo, {RAW_FLOW: "sum"})

    assert _rules(repo)[RAW_FLOW] == "as_is_monthly"


def test_an_unknown_series_or_rule_is_refused(repo: Path) -> None:
    with pytest.raises(CatalogError, match="olmayan seri"):
        revise_acquired_aggregation_rules(repo, {"bddk.rule.ghost": "sum"})
    with pytest.raises(CatalogError, match="taninmiyor"):
        revise_acquired_aggregation_rules(repo, {STOCK: "median"})


def test_backfill_rules_follow_the_measure_type() -> None:
    assert backfill_aggregation_rule(MeasureType.STOCK) == "last_observation"
    assert backfill_aggregation_rule(MeasureType.FLOW) == "sum"
    assert backfill_aggregation_rule(MeasureType.RATIO) == "last_observation"
    assert backfill_aggregation_rule(MeasureType.RATE) == "as_is_monthly"


def test_reviewed_semantics_promote_native_only_without_moving_data(repo: Path) -> None:
    before = active_acquired_paths(repo)
    untouched = {
        name: before[name].read_bytes()
        for name in (DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)
    }

    decision = AcquiredSemanticRevision(
        measure_type=MeasureType.INDEX,
        aggregation_rule="as_is",
        reviewer="fixture-reviewer",
        evidence_url="https://example.test/metadata",
        review_id="cohort-fixture",
    )
    promoted = promote_acquired_series_semantics(repo, {NATIVE: decision})

    assert promoted[0].status is CatalogStatus.READY
    assert promoted[0].measure_type is MeasureType.INDEX
    after = active_acquired_paths(repo)
    assert {name: after[name].read_bytes() for name in untouched} == untouched
    repeated = promote_acquired_series_semantics(repo, {NATIVE: decision})
    assert repeated[0].status is CatalogStatus.READY


def test_review_can_correct_unit_and_register_a_price(repo: Path) -> None:
    decision = AcquiredSemanticRevision(
        measure_type=MeasureType.PRICE,
        aggregation_rule="mean",
        unit="TL/m²",
        reviewer="fixture-reviewer",
        evidence_url="https://example.test/metadata",
        review_id="price-cohort",
    )

    first = promote_acquired_series_semantics(repo, {NATIVE: decision})
    repeated = promote_acquired_series_semantics(repo, {NATIVE: decision})

    assert first[0].unit == repeated[0].unit == "TL/m²"
    assert first[0].measure_type is MeasureType.PRICE
    assert first[0].aggregation_rule == "mean"
