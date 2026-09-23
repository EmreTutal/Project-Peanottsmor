"""G19: the same generic tools work on a health fixture with no finance
package present (Goal_Uygulama_Plani.md bölüm 7).

Everything here runs against a fully synthetic, finance-free repo root: its
own `config/catalog/sources.json`, `data/catalog/registries.json` and
registry CSV, its own `config/domains/health/column_semantics.json`, its
own `config/policy/frequency.v1.json` (copied verbatim -- the policy itself
is domain-neutral, per `policy/frequency.v1.json`'s own docstring: measure
type/cumulation accounting, not domain knowledge) -- no
`config/domains/finance/`, no `bddk`/`evds`/`tcmb` source, no
`housing`/`konut`/`faiz`/`kredi`/`cpi` name anywhere. The same core
functions the finance path uses run unmodified: `catalog.load_catalog`,
`lakehouse.discover_series`, `tools.lakehouse.run_lakehouse`,
`tools.sql.run_sql`, `analytics.anomaly.detect_anomalies`.

`analytics/_series.py:23`'s now-removed `from ..validation import
load_housing_dataset` was the one core import this stage found that
actually named a finance-specific loader from inside generic analytics
code; it was dead (only `handoff_sha256`, itself unused, called it) and is
gone. `analytics/causality.py::CONFOUNDER_WARNING_TR` and
`evidence/analytics_claims.py::LAGGED_NEED_TR` no longer name
"politika faizi, gelir, konut arzı" as example confounders -- a general
causality tool cannot know that those are the relevant omitted variables
for an arbitrary pair of columns, health or finance.
"""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import pyarrow.compute as pc

import pyarrow as pa

from peanottsmor.analytics.anomaly import AnomalyParams, detect_anomalies
from peanottsmor.analytics.runtime import AnalysisContext
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ActiveArtifactRef, ExecutionStatus, ScriptRef
from peanottsmor.lakehouse import build_series_table, column_name, discover_series
from peanottsmor.tools import LakehouseToolRequest, run_lakehouse
from peanottsmor.tools.sql import SqlToolRequest, run_sql
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]
PRODUCER = ScriptRef(script_id="build_registered_series_table", version="1.0.0")

_SERIES_ID = "health.hospital_admissions.monthly"
_COLUMN = "admissions_count"
_MONTHS = [f"2021-{m:02d}" if m <= 12 else f"2022-{m - 12:02d}" for m in range(1, 25)]
#: 24 months, mostly stable around 1000 with one clear spike (index 11, a
#: winter admissions surge) -- enough for MIN_OBSERVATIONS (24) and one
#: real anomaly to find.
_ADMISSIONS = [
    980, 1010, 995, 1020, 990, 1005, 1015, 1000, 985, 1010, 995, 1800,
    1000, 990, 1005, 1015, 995, 1010, 1000, 985, 1005, 995, 1010, 1000,
]


class SyntheticHealthCatalog:
    """A temp repo root with one health series and no finance package at all."""

    def __enter__(self) -> "SyntheticHealthCatalog":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

        (self.root / "config" / "policy").mkdir(parents=True)
        shutil.copy(
            ROOT / "config" / "policy" / "frequency.v1.json",
            self.root / "config" / "policy" / "frequency.v1.json",
        )

        (self.root / "config" / "catalog").mkdir(parents=True)
        # The resolver's Turkish morphology is domain-neutral and copied like
        # the frequency policy; the synonym dictionary is a domain's own
        # reviewed vocabulary, so this root starts with an empty one.
        shutil.copy(
            ROOT / "config" / "catalog" / "series_matching.v1.json",
            self.root / "config" / "catalog" / "series_matching.v1.json",
        )
        (self.root / "config" / "catalog" / "series_synonyms.v1.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "max_model_alternatives": 2,
                    "max_forms": 6,
                    "entries": [],
                }
            ),
            encoding="utf-8",
        )
        (self.root / "config" / "catalog" / "sources.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "_comment": "A new domain adds its sources here; nothing in core code names them.",
                    "sources": [
                        {
                            "source_id": "health_ministry",
                            "labels": ["Saglik Bakanligi"],
                            "name_tr": "Saglik Bakanligi",
                            "domain": "health",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        (self.root / "config" / "domains" / "health").mkdir(parents=True)
        (self.root / "config" / "domains" / "health" / "column_semantics.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "dataset_columns": {},
                    "derived_lineage": [],
                    "derived_measure": [],
                    "derived_units": [],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        data_dir = self.root / "data" / "health"
        data_dir.mkdir(parents=True)
        dataset_path = data_dir / "hospital_admissions_monthly.csv"
        with dataset_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["month", _COLUMN])
            for month, value in zip(_MONTHS, _ADMISSIONS):
                writer.writerow([month, value])
        (data_dir / "CHECKSUMS.sha256").write_text(
            f"{file_sha256(dataset_path)}  data/health/hospital_admissions_monthly.csv\n",
            encoding="utf-8",
        )

        catalog_dir = self.root / "data" / "catalog"
        catalog_dir.mkdir(parents=True)
        (catalog_dir / "registries.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "registries": [
                        {
                            "label": "health",
                            "path": "data/catalog/health_registry.csv",
                            "default_trust": "authoritative",
                            "required": True,
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with (catalog_dir / "health_registry.csv").open(
            "w", encoding="utf-8", newline=""
        ) as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(
                [
                    "series_id", "source", "official_series_code", "series_name",
                    "target_frequency", "unit", "stock_or_flow", "aggregation_rule",
                    "status", "start_date", "end_date", "trust", "source_url", "notes",
                ]
            )
            writer.writerow(
                [
                    _SERIES_ID, "health_ministry", "HOSP001",
                    "Aylik hastane yatan hasta sayisi", "monthly", "count", "flow",
                    "as_is", "ready", "2021-01", "2022-12", "authoritative",
                    "https://example.invalid/saglik", "",
                ]
            )
        with (catalog_dir / "series_bindings.csv").open(
            "w", encoding="utf-8", newline=""
        ) as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(
                ["series_id", "dataset_id", "column", "recompute_dataset_id", "recompute_column", "notes"]
            )
            writer.writerow([_SERIES_ID, "health.hospital_admissions_monthly", _COLUMN, "", "", ""])
        with (catalog_dir / "datasets.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(
                [
                    "dataset_id", "relative_path", "kind", "period_encoding",
                    "period_columns", "period_grain", "entity_column", "aggregate_entities",
                ]
            )
            writer.writerow(
                [
                    "health.hospital_admissions_monthly",
                    "data/health/hospital_admissions_monthly.csv",
                    "series", "iso_month", "month", "monthly", "", "",
                ]
            )

        self.catalog = load_catalog(self.root)
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class TheHealthCatalogLoadsWithNoFinanceAnywhereTests(unittest.TestCase):
    def test_the_catalog_holds_exactly_the_one_health_series(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            ids = {meta.series_id for meta in fixture.catalog}
            self.assertEqual(ids, {_SERIES_ID})

    def test_no_finance_source_or_domain_directory_exists_in_this_root(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            self.assertFalse((fixture.root / "config" / "domains" / "finance").exists())
            sources = json.loads(
                (fixture.root / "config" / "catalog" / "sources.json").read_text()
            )
            source_ids = {item["source_id"] for item in sources["sources"]}
            self.assertEqual(source_ids, {"health_ministry"})
            self.assertNotIn("bddk", source_ids)
            self.assertNotIn("evds", source_ids)


class DiscoveryThroughSqlAndAnomalyOnTheHealthFixtureTests(unittest.TestCase):
    def test_discovery_finds_the_health_series_by_a_turkish_phrase(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            result = discover_series(fixture.root, "hastane yatan hasta sayısı")
            self.assertEqual(result.verdict, "exact")
            self.assertEqual(result.selected_candidate.series_id, _SERIES_ID)

    def test_the_lakehouse_tool_fetches_the_health_series(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            call = run_lakehouse(
                LakehouseToolRequest(
                    series_ids=(_SERIES_ID,), start_month="2021-01", end_month="2022-12"
                ),
                catalog=fixture.catalog,
                repo_root=fixture.root,
            )
            self.assertEqual(call.result.status, ExecutionStatus.OK)
            self.assertEqual(call.result.summary["row_count"], 24)
            self.assertEqual(call.result.summary["grain"], "monthly")

    def test_sql_computes_a_summary_stat_over_the_health_table(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            table = build_series_table(
                (_SERIES_ID,),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2022-12",
            )
            column = column_name(_SERIES_ID)
            arrow_table = pa.table(
                {
                    "period": [row["period"] for row in table.rows],
                    column: [row[column] for row in table.rows],
                }
            )
            call = run_sql(
                SqlToolRequest(
                    inputs=("t1",), query=f"SELECT MAX({column}) AS peak FROM t1"
                ),
                tables={"t1": arrow_table},
            )
            self.assertEqual(call.result.status, ExecutionStatus.OK)
            self.assertEqual(call.verified.execution.rows[0]["peak"], 1800.0)
            self.assertEqual(
                pc.max(arrow_table.column(column)).as_py(), 1800.0
            )

    def test_anomaly_detection_finds_the_winter_surge(self) -> None:
        with SyntheticHealthCatalog() as fixture:
            table = build_series_table(
                (_SERIES_ID,),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2022-12",
            )
            column = column_name(_SERIES_ID)
            rows = tuple(
                {"period": row["period"], column: str(row[column])} for row in table.rows
            )
            context = AnalysisContext(
                repo_root=fixture.root,
                active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
                active_rows=rows,
                active_producer=PRODUCER,
                active_evidence=None,
            )
            payload = detect_anomalies(
                AnomalyParams(column=column, transform="none", deseasonalize="no"), context
            )
            self.assertEqual(payload.result.status, ExecutionStatus.OK)
            anomalous_months = {item["month"] for item in payload.result.summary["anomalies"]}
            self.assertIn("2021-12", anomalous_months)


if __name__ == "__main__":
    unittest.main()
