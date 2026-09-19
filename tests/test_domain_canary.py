"""Faz 4 canary: the core runs a non-finance domain with no finance data present.

A temporary repo root holds only a small synthetic energy domain: its own source
registry, catalog manifest, series registry, aliases, dataset and bindings. No
BDDK, EVDS or day-1 file exists there. The generic chain

    general table → append series → percent change → anomaly

runs through the real recipes, the real verifiers and the real claim renderer
against that root. If the core still reached for a finance file, a finance
source enum or the real repo's catalog, this test is where it shows.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import math
from pathlib import Path

import pytest

from peanottsmor.contracts import ActiveArtifactRef, ExecuteSelection, QuestionRequest, ScriptRef
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.evidence.claims import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.orchestration.execution import execute_recipe
from peanottsmor.scripts.registry import build_registry
from peanottsmor.verification.registry import verify_recipe_payload

REGISTRY = build_registry()
ELECTRICITY = "energy.electricity_consumption"
INDUSTRY = "energy.industrial_production_index"


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _energy_repo(root: Path) -> Path:
    months = [f"{2020 + index // 12:04d}-{index % 12 + 1:02d}" for index in range(48)]
    lines = ["month,electricity_gwh,industrial_index"]
    for index, month in enumerate(months):
        seasonal = 1 + 0.12 * math.cos(2 * math.pi * (index % 12) / 12)
        electricity = round(25000 * seasonal * (1 + 0.004 * index), 2)
        if month == "2022-02":
            electricity = round(electricity * 1.6, 2)  # one planted unusual month
        industry = round(100 + 0.5 * index, 2)
        lines.append(f"{month},{electricity},{industry}")
    table = "\n".join(lines) + "\n"
    _write(root, "data/energy/monthly.csv", table)
    digest = hashlib.sha256(table.encode("utf-8")).hexdigest()
    _write(root, "data/energy/CHECKSUMS.sha256", f"{digest}  data/energy/monthly.csv\n")

    _write(root, "config/catalog/sources.json", json.dumps({
        "schema_version": "1.0",
        "sources": [{"source_id": "synthetic_energy", "labels": ["Sentetik Enerji"],
                     "name_tr": "Sentetik enerji istatistikleri"}],
    }))
    _write(root, "data/catalog/registries.json", json.dumps({
        "schema_version": "1.0",
        "registries": [{"label": "energy", "path": "data/catalog/energy_registry.csv",
                        "default_trust": "verified", "required": True}],
    }))
    header = ("series_id,source,official_series_code,series_name,target_frequency,unit,"
              "stock_or_flow,aggregation_rule,status,start_date,end_date,trust,source_url,notes")
    _write(root, "data/catalog/energy_registry.csv", "\n".join([
        header,
        f"{ELECTRICITY},Sentetik Enerji,E1,Elektrik tüketimi,monthly,GWh,flow,as_is,ready,"
        "2020-01,2023-12,verified,https://example.org/energy,",
        f"{INDUSTRY},Sentetik Enerji,E2,Sanayi üretim endeksi,monthly,index,index,as_is,ready,"
        "2020-01,2023-12,verified,https://example.org/energy,",
    ]) + "\n")
    _write(root, "data/catalog/series_aliases.csv",
           f"series_id,alias\n{ELECTRICITY},elektrik tüketimi\n{INDUSTRY},sanayi üretim endeksi\n")
    _write(root, "data/catalog/datasets.csv",
           "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,"
           "entity_column,aggregate_entities\n"
           "energy.monthly,data/energy/monthly.csv,series,iso_month,month,monthly,,\n")
    _write(root, "data/catalog/series_bindings.csv",
           "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n"
           f"{ELECTRICITY},energy.monthly,electricity_gwh,,,\n"
           f"{INDUSTRY},energy.monthly,industrial_index,,,\n")
    return root


def _loaded(payload, version: int) -> LoadedArtifact:
    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_energy", version=version),
        producer=payload.result.script_ref,
        columns=tuple(rows[0]),
        rows=rows,
        evidence=payload.evidence,
    )


def _step(root: Path, script_id: str, arguments: dict, active: LoadedArtifact | None):
    script_ref = ScriptRef(script_id=script_id, version="1.0.0")
    payload = execute_recipe(
        run_id="run_canary",
        selection=ExecuteSelection(decision="execute", script_ref=script_ref, arguments=arguments),
        warnings_tr=(),
        request=QuestionRequest(
            question_tr="enerji kanarya adımı", active_artifact=active.ref if active else None
        ),
        active=active,
        registry=REGISTRY,
        repo_root=root,
    )
    payload = add_required_caveats(payload)
    template = PLAN_TEMPLATES[script_id]
    report = verify_recipe_payload(
        run_id="run_canary",
        script_ref=script_ref,
        arguments=arguments,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
        parent_rows=tuple(dict(row) for row in active.rows) if active else None,
        repo_root=root,
    )
    failing = [
        (check.verifier_id, check.status.value, check.observed)
        for check in report.checks
        if check.status.value in {"failed", "not_testable"}
    ]
    assert not failing, (script_id, failing)
    return render_verified_payload(payload, report)


def test_the_core_runs_an_energy_domain_with_no_finance_data(tmp_path) -> None:
    root = _energy_repo(tmp_path / "energy_repo")
    assert not (root / "data" / "handoff").exists()

    table = _step(root, "build_registered_series_table", {
        "series_queries": ["elektrik tüketimi"], "start_month": "2020-01", "end_month": "2023-12",
    }, None)
    v1 = _loaded(table, 1)

    appended = _step(root, "append_catalog_series_to_active_table",
                     {"series_queries": ["sanayi üretim endeksi"]}, v1)
    v2 = _loaded(appended, 2)
    electricity_column = next(name for name in v2.columns if "electricity" in name)

    growth = _step(root, "apply_operator_to_active_table",
                   {"operation": "pct_change", "column": electricity_column}, v2)
    v3 = _loaded(growth, 3)
    growth_column = f"{electricity_column}_pct_change"
    assert growth_column in v3.columns

    unusual = _step(root, "anomaly", {
        "column": growth_column, "transform": "none", "start_month": "2020-02",
    }, v3)
    assert unusual.answer_tr
    # The evidence names only the energy series: nothing from finance leaked in.
    assert set(unusual.evidence["series_ids"]) <= {ELECTRICITY, INDUSTRY}


def test_an_unregistered_source_label_is_refused_not_guessed(tmp_path) -> None:
    from peanottsmor.catalog import CatalogError, load_catalog

    root = _energy_repo(tmp_path / "energy_repo")
    registry = root / "data/catalog/energy_registry.csv"
    registry.write_text(
        registry.read_text(encoding="utf-8").replace("Sentetik Enerji", "Bilinmeyen Kurum", 1),
        encoding="utf-8",
    )
    with pytest.raises(CatalogError):
        load_catalog(root)


def test_core_modules_do_not_import_the_finance_domain() -> None:
    """Only composition roots and historical shims may point into finance."""

    package = Path(__file__).resolve().parents[1] / "src" / "peanottsmor"
    roots = (
        package / "analytics" / "primitives",
        package / "evidence",
        package / "orchestration",
    )
    offenders: list[str] = []
    for root in roots:
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = tuple(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    names = (node.module or "",)
                else:
                    continue
                if any("domains.finance" in name for name in names):
                    offenders.append(str(path.relative_to(package)))
    assert offenders == []


def test_finance_implementations_are_physically_owned_by_the_domain_package() -> None:
    from peanottsmor.domains.finance.housing_credit_rate import HousingCreditRateParams
    from peanottsmor.verification.registry import VERIFIERS

    assert HousingCreditRateParams.__module__.startswith("peanottsmor.domains.finance")
    assert VERIFIERS["housing.row_count"].__module__.startswith(
        "peanottsmor.domains.finance.verification"
    )


def test_historical_finance_imports_alias_the_canonical_modules() -> None:
    recipe_modules = (
        "analyze_bist_gold_web", "banking_ratios", "consumer_loan_composition",
        "deflate_housing_credit", "extract_bddk_monthly_web", "housing_credit_rate",
        "housing_credit_share", "housing_price_index", "mortgaged_sales_share",
        "pipeline", "province_credit_deposit", "province_real_per_capita_growth",
        "province_sector_concentration", "real_housing_credit_index",
        "reconcile_ocr_credit_web",
    )
    verifier_modules = (
        "banking_ratios", "consumer_loan_composition", "deflate", "housing",
        "housing_price_index", "mortgaged_share", "province_credit_deposit",
        "province_real_per_capita_growth", "province_sector_concentration",
        "web_bddk", "web_bist", "web_ocr",
    )
    for name in recipe_modules:
        historical = importlib.import_module(f"peanottsmor.analytics.recipes.{name}")
        canonical = importlib.import_module(f"peanottsmor.domains.finance.{name}")
        assert historical is canonical
    for name in verifier_modules:
        historical = importlib.import_module(f"peanottsmor.verification.{name}")
        canonical = importlib.import_module(
            f"peanottsmor.domains.finance.verification.{name}"
        )
        assert historical is canonical
