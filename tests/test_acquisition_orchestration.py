"""Integration tests for closed-loop data acquisition orchestration (Phase C).

Tests the full closed loop:
resolve_series miss -> deterministic source routing -> acquire_series -> quality gate ->
register_acquired_series -> catalog revision update -> re-resolve in same run -> table generation.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest

from peanottsmor.lakehouse.adapters.evds_adapter import EvdsSourceAdapter

from peanottsmor.catalog import (
    compute_catalog_revision,
    load_catalog,
    resolve_series,
)
from peanottsmor.catalog.loader import (
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    MANIFEST_RELATIVE,
    REGISTRY_RELATIVE,
    SOURCES_RELATIVE,
)
from peanottsmor.contracts import (
    ClarificationAnswer,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.lakehouse import REFRESH_POLICY_RELATIVE, load_datasets
from peanottsmor.lakehouse.binding import BINDINGS_RELATIVE
from peanottsmor.lakehouse.datasets import DATASETS_RELATIVE
from peanottsmor.llm.selector import SelectorOutcome
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.orchestration.execution import RunFailure
from peanottsmor.scripts.registry import build_registry


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

REAL_REPO_ROOT = Path(__file__).resolve().parents[1]


class _UnsupportedSelector:
    def select(self, request, descriptors, active_metadata):
        raise RunFailure(
            status=ExecutionStatus.INVALID,
            error_code="unsupported_question",
            answer_tr="Bu soru için doğrudan kayıtlı bir tarif bulunamadı.",
        )


class _MissQuerySelector:
    """Selector that picks build_registered_series_table with an uncatalogued series query."""

    def __init__(self, query: str) -> None:
        self.query = query

    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute",
                script_ref=ScriptRef(
                    script_id="build_registered_series_table",
                    version="1.0.0",
                ),
                arguments={
                    "series_queries": [self.query],
                    "start_month": "2021-01",
                    "end_month": "2026-06",
                },
            )
        )


class AcquisitionOrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Setup catalog directories & files
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / SOURCES_RELATIVE, self.root / SOURCES_RELATIVE)
        # Every run now judges staleness, so the committed policy travels with
        # the copied config the way the source definitions do.
        shutil.copy(
            REAL_REPO_ROOT / REFRESH_POLICY_RELATIVE,
            self.root / REFRESH_POLICY_RELATIVE,
        )
        routing_source = REAL_REPO_ROOT / "config" / "catalog" / "source_routing.v1.json"
        routing_payload = json.loads(routing_source.read_text(encoding="utf-8"))
        # The shipped routes are deliberately unverified: nobody has confirmed
        # their series codes against the live sources yet, so the real config
        # refuses to acquire from them. These tests are about the loop, not
        # about those codes, so the copy they run against is marked verified.
        for route in routing_payload["routes"]:
            route["verified"] = True
        (self.root / "config" / "catalog" / "source_routing.v1.json").write_text(
            json.dumps(routing_payload, ensure_ascii=False), encoding="utf-8"
        )

        (self.root / "data" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / MANIFEST_RELATIVE, self.root / MANIFEST_RELATIVE)
        shutil.copy(
            REAL_REPO_ROOT / FULL_V1_REGISTRY_RELATIVE,
            self.root / FULL_V1_REGISTRY_RELATIVE,
        )
        shutil.copy(REAL_REPO_ROOT / ALIASES_RELATIVE, self.root / ALIASES_RELATIVE)

        (self.root / "data" / "handoff" / "day1").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / REGISTRY_RELATIVE, self.root / REGISTRY_RELATIVE)

        base_csv = self.root / "data" / "handoff" / "day1" / "base_monthly.csv"
        base_csv.write_text("period_end,dummy_val\n2024-01-31,100\n", encoding="utf-8")

        datasets_csv = (
            "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,entity_column,aggregate_entities\n"
            "reviewed.base_monthly,data/handoff/day1/base_monthly.csv,series,iso_date,period_end,monthly,,\n"
        )
        (self.root / DATASETS_RELATIVE).parent.mkdir(parents=True, exist_ok=True)
        (self.root / DATASETS_RELATIVE).write_text(datasets_csv, encoding="utf-8")

        bindings_csv = (
            "series_id,dataset_id,value_column,trust\n"
            "reviewed.base_series,reviewed.base_monthly,dummy_val,curated\n"
        )
        (self.root / BINDINGS_RELATIVE).write_text(bindings_csv, encoding="utf-8")

        # Setup sources config
        (self.root / "config" / "sources").mkdir(parents=True)
        evds_config = {
            "schema_version": "1.0",
            "adapter_id": "evds",
            "source_id": "evds",
            "allowed_datasets": ["evds_monthly"],
            "series_code_pattern": r"^[A-Za-z0-9._]+$",
            "fetch_date_format": "%d-%m-%Y",
        }
        (self.root / "config" / "sources" / "evds.json").write_text(
            json.dumps(evds_config), encoding="utf-8"
        )

        bddk_config = {
            "schema_version": "1.0",
            "adapter_id": "bddk",
            "source_id": "bddk_monthly",
            "allowed_datasets": ["bddk_monthly"],
            "series_code_pattern": r"^\d+$",
            "fetch_date_format": "%Y-%m",
        }
        (self.root / "config" / "sources" / "bddk_monthly.json").write_text(
            json.dumps(bddk_config), encoding="utf-8"
        )

        (self.root / "data" / "raw").mkdir(parents=True)
        (self.root / "data" / "manifests" / "ingestion").mkdir(parents=True)
        (self.root / "data" / "normalized").mkdir(parents=True)

        self.database = self.root / "orchestrator.sqlite3"
        self.artifact_store = ArtifactStore(
            self.root,
            artifact_root=self.root / "artifacts",
            temp_root=self.root / "tmp",
        )
        self.registry = build_registry()

        self._current_ingest_id = "test_ingest"
        self.fetch_patch = patch("peanottsmor.lakehouse.adapters.evds_adapter.fetch_series_raw")
        self.mock_fetch = self.fetch_patch.start()
        self.mock_fetch.side_effect = lambda repo_root, dataset_id, series, start_date, end_date, **kwargs: type(
            "Stored", (), {
                "ingest_id": self._current_ingest_id,
                "raw_path": self.root / "data" / "raw" / "evds" / f"{self._current_ingest_id}.json",
                "manifest_path": self.root / "data" / "manifests" / "ingestion" / f"{self._current_ingest_id}.json",
            }
        )()

    def tearDown(self) -> None:
        self.fetch_patch.stop()
        load_datasets.cache_clear()
        self.temp_dir.cleanup()

    def _setup_mock_evds(self, ingest_id: str, quality_status: str = "pass") -> None:
        self._current_ingest_id = ingest_id
        if quality_status == "pass":
            content = json.dumps(
                {
                    "totalCount": 3,
                    "items": [
                        {"Tarih": "2024-01", "TP_FG_J0": "100.0"},
                        {"Tarih": "2024-02", "TP_FG_J0": "104.5"},
                        {"Tarih": "2024-03", "TP_FG_J0": "108.2"},
                    ],
                }
            ).encode("utf-8")
        else:
            content = b"{corrupt-json}"

        raw_path = self.root / "data" / "raw" / "evds" / f"{ingest_id}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        manifest_path = (
            self.root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
        )
        manifest_path.write_text(
            json.dumps(
                {
                    "ingest_id": ingest_id,
                    "source": "evds",
                    "family": "series",
                    "status": "complete" if quality_status == "pass" else "failed",
                    "files": [
                        {
                            "path": raw_path.relative_to(self.root).as_posix(),
                            "role": "raw_response",
                            "sha256": digest,
                            "size_bytes": len(content),
                        }
                    ],
                    "response": {"sha256": digest, "validated_row_count": 3},
                    "request": {"url": "https://evds2.tcmb.gov.tr/service/evds/"},
                }
            ),
            encoding="utf-8",
        )

    def _approve_acquisition(self, paused, *, session_id: str, command_id: str):
        """Answer the approval gate every external fetch now passes through.

        The gate is not a test detail: no source is fetched from without the
        user saying so, so a run that acquires data always pauses once here.
        """

        self.assertEqual(paused.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(paused.error_code, "clarification_required")
        self.assertIsNotNone(paused.clarification)
        self.assertEqual(
            paused.clarification.clarification_id, "confirm_external_series"
        )
        self.assertIn(
            "Bu dış kaynaktan veri çekme işlemini onaylıyor musunuz?",
            paused.clarification.question_tr,
        )
        return answer_clarification(
            ClarificationAnswer(
                clarification_id=paused.clarification.clarification_id,
                resume_token=paused.clarification.resume_token,
                selected_choice_id="approve",
            ),
            run_id=paused.run_id,
            session_id=session_id,
            command_id=command_id,
            repo_root=self.root,
            database_path=self.database,
            registry=self.registry,
            artifact_store=self.artifact_store,
        )

    def test_e2e_miss_triggers_acquisition_and_finishes_in_same_run(self) -> None:
        """Catalog miss -> routing -> acquisition -> registration -> re-resolve -> completed."""
        ingest_id = "test_ingest_evds_cpi"
        self._setup_mock_evds(ingest_id, quality_status="pass")

        # Query matches evds_cpi_monthly via "enflasyon" token
        req = QuestionRequest(question_tr="Enflasyon verilerini getir")
        selector = _UnsupportedSelector()

        paused = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_acq_1",
            session_id="sess_acq_1",
            command_id="cmd_acq_1",
        )
        res = self._approve_acquisition(
            paused, session_id="sess_acq_1", command_id="cmd_acq_1_ok"
        )

        self.assertEqual(res.status, ExecutionStatus.OK)
        self.assertIsNone(res.error_code)
        # Check that table artifact was published
        table_artifacts = [a for a in res.artifacts if a.kind == "table"]
        self.assertTrue(len(table_artifacts) >= 1)

        # Verify series was registered to acquired catalog
        catalog = load_catalog(self.root)
        resolved = resolve_series("evds.cpi.acquired_monthly", catalog=catalog)
        self.assertEqual(resolved.verdict, "exact")

    def test_e2e_series_query_miss_triggers_acquisition(self) -> None:
        """Recipe chosen but with an uncatalogued series_queries argument."""
        ingest_id = "test_ingest_evds_cpi_2"
        self._setup_mock_evds(ingest_id, quality_status="pass")

        req = QuestionRequest(question_tr="Enflasyon serisini göster")
        selector = _MissQuerySelector("enflasyon")

        paused = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_acq_2",
            session_id="sess_acq_2",
            command_id="cmd_acq_2",
        )
        res = self._approve_acquisition(
            paused, session_id="sess_acq_2", command_id="cmd_acq_2_ok"
        )

        self.assertEqual(res.status, ExecutionStatus.OK)
        self.assertIsNone(res.error_code)

    def test_unmapped_miss_refusal(self) -> None:
        """Miss with no matching route in source_routing.v1.json refuses safely."""
        req = QuestionRequest(question_tr="Mars gezegeni roket yakıtı fiyatı")
        selector = _UnsupportedSelector()

        res = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_unmapped",
            session_id="sess_unmapped",
            command_id="cmd_unmapped",
        )

        self.assertEqual(res.status, ExecutionStatus.INVALID)
        self.assertEqual(res.error_code, "unsupported_question")

    def test_unmapped_series_query_refuses_with_source_not_mapped(self) -> None:
        """Selection exists but specific series query has no route."""
        req = QuestionRequest(question_tr="Bilinmeyen seriyi getir")
        selector = _MissQuerySelector("tamamen_bilinmeyen_seri_xyz")

        res = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_not_mapped",
            session_id="sess_not_mapped",
            command_id="cmd_not_mapped",
        )

        self.assertEqual(res.status, ExecutionStatus.INVALID)
        self.assertEqual(res.error_code, "source_not_mapped")

    def test_ambiguity_triggers_clarification_and_resumes(self) -> None:
        """When multiple routes match equally, pause for clarification and resume upon choice."""
        # Create a temporary route in source_routing.v1.json that collides with cpi route
        routing_path = self.root / "config" / "catalog" / "source_routing.v1.json"
        data = json.loads(routing_path.read_text(encoding="utf-8"))
        data["routes"].append(
            {
                "route_id": "evds_cpi_alternate",
                "tokens": ["tufe", "cpi", "enflasyon"],
                "source_id": "evds",
                "dataset_id": "evds_monthly",
                "series_codes": ["TP.FG.J0.ALT"],
                "target_series_id": "evds.cpi.alt_monthly",
                "series_name": "Tüketici Fiyat Endeksi Alternatif",
                "target_frequency": "monthly",
                "unit": "index",
                "stock_or_flow": "index",
                "aliases": ["tufe", "cpi", "enflasyon", "tuketici_fiyat_endeksi"],
                "fetch_window": {"start_month": "2021-01", "end_month": "2026-06"},
                "verified": True,
            }
        )
        routing_path.write_text(json.dumps(data), encoding="utf-8")

        req = QuestionRequest(question_tr="Enflasyon verileri")
        selector = _UnsupportedSelector()

        asked = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_ambig",
            session_id="sess_ambig",
            command_id="cmd_ambig",
        )

        self.assertEqual(asked.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(asked.error_code, "clarification_required")
        self.assertIsNotNone(asked.clarification)
        self.assertEqual(asked.clarification.clarification_id, "clarify_source_route")
        self.assertTrue(len(asked.clarification.choices) >= 2)

        # Now resume with choice
        ingest_id = "test_ingest_evds_cpi_ambig"
        self._setup_mock_evds(ingest_id, quality_status="pass")

        chosen = answer_clarification(
            ClarificationAnswer(
                clarification_id=asked.clarification.clarification_id,
                resume_token=asked.clarification.resume_token,
                selected_choice_id="evds_cpi_monthly",
            ),
            run_id=asked.run_id,
            session_id="sess_ambig",
            command_id="cmd_resume_ambig",
            repo_root=self.root,
            database_path=self.database,
            registry=self.registry,
            artifact_store=self.artifact_store,
        )

        # Choosing the route settles which source; it does not authorise the
        # fetch, so the run pauses once more at the approval gate.
        answered = self._approve_acquisition(
            chosen, session_id="sess_ambig", command_id="cmd_resume_ambig_ok"
        )

        self.assertEqual(answered.status, ExecutionStatus.OK)
        self.assertIsNone(answered.error_code)

    def test_budget_exhaustion_protects_against_repeat_acquisition(self) -> None:
        """An acquisition route whose fingerprint is already in spent_fingerprints is refused."""
        from peanottsmor.orchestration.langgraph_adapter import (
            _RunCarrier,
            _build_nodes,
        )
        from peanottsmor.catalog.routing import SourceRoute

        route = SourceRoute(
            route_id="evds_cpi_monthly",
            tokens=("tufe",),
            source_id="evds",
            dataset_id="evds_monthly",
            series_codes=("TP.FG.J0",),
            target_series_id="evds.cpi.acquired_monthly",
            series_name="Tüketici Fiyat Endeksi Genel",
            fetch_start_month="2021-01",
            fetch_end_month="2026-06",
            verified=True,
        )
        carrier = _RunCarrier(
            pending_acquisition=route,
            spent_fingerprints=[f"acquire:{route.source_id}:{route.dataset_id}:{','.join(route.series_codes)}"],
        )
        from peanottsmor.orchestration.langgraph_adapter import RunDependencies, _NoSelector
        deps = RunDependencies(
            request=QuestionRequest(question_tr="tufe enflasyon verisi"),
            selector=_NoSelector(),
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
        )
        nodes = _build_nodes(deps, carrier)
        from peanottsmor.orchestration.graph_state import RunStateModel, to_graph_state
        from peanottsmor.contracts import Phase
        state = to_graph_state(
            RunStateModel(
                run_id="run_budget",
                session_id="sess_budget",
                command_id="cmd_budget",
                domain_revision=0,
                phase=Phase.DATA_ACQUISITION,
                question_sha256="0" * 64,
            )
        )
        result_state = nodes.acquire_data(state)
        self.assertEqual(result_state["phase"], Phase.INCONCLUSIVE.value)
        self.assertEqual(result_state["error_code"], "acquisition_budget_exhausted")

    def test_budget_survives_a_pause_because_it_lives_in_the_checkpoint(self) -> None:
        """A fresh carrier is what a resume builds; the spend must outlive it."""
        from peanottsmor.orchestration.langgraph_adapter import (
            RunDependencies,
            _NoSelector,
            _RunCarrier,
            _build_nodes,
        )
        from peanottsmor.catalog.routing import SourceRoute
        from peanottsmor.orchestration.graph_state import RunStateModel, to_graph_state
        from peanottsmor.contracts import Phase

        route = SourceRoute(
            route_id="evds_cpi_monthly",
            tokens=("tufe",),
            source_id="evds",
            dataset_id="evds_monthly",
            series_codes=("TP.FG.J0",),
            target_series_id="evds.cpi.acquired_monthly",
            series_name="Tüketici Fiyat Endeksi Genel",
            fetch_start_month="2021-01",
            fetch_end_month="2026-06",
            verified=True,
        )
        fingerprint = (
            f"acquire:{route.source_id}:{route.dataset_id}:"
            f"{','.join(route.series_codes)}"
        )
        # The carrier is empty, as it is on every resume. Only the checkpoint
        # remembers that this acquisition already ran.
        carrier = _RunCarrier(pending_acquisition=route)
        deps = RunDependencies(
            request=QuestionRequest(question_tr="tufe enflasyon verisi"),
            selector=_NoSelector(),
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
        )
        nodes = _build_nodes(deps, carrier)
        state = to_graph_state(
            RunStateModel(
                run_id="run_budget_resume",
                session_id="sess_budget_resume",
                command_id="cmd_budget_resume",
                domain_revision=0,
                phase=Phase.DATA_ACQUISITION,
                question_sha256="0" * 64,
                spent_acquisitions=[fingerprint],
            )
        )

        result_state = nodes.acquire_data(state)

        self.assertEqual(result_state["phase"], Phase.INCONCLUSIVE.value)
        self.assertEqual(result_state["error_code"], "acquisition_budget_exhausted")

    def _run_acquisition_to_answer(self, *, run: str, as_of: str):
        """One full loop -- miss, route, approval, fetch, table -- at a given date."""
        self._setup_mock_evds(f"ing_{run}", quality_status="pass")
        paused = answer_question(
            QuestionRequest(question_tr="Enflasyon verilerini getir"),
            selector=_UnsupportedSelector(),
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id=f"run_{run}",
            session_id=f"sess_{run}",
            command_id=f"cmd_{run}",
            as_of_date=as_of,
        )
        return self._approve_acquisition(
            paused, session_id=f"sess_{run}", command_id=f"cmd_{run}_ok"
        )

    def test_a_stale_dataset_reaches_the_reader_as_a_caveat(self) -> None:
        """The point of the whole freshness path: no silently stale number."""
        # The fixture's observations end in 2024-03; judged from 2030 they are
        # years behind any declared policy.
        res = self._run_acquisition_to_answer(run="stale", as_of="2030-01-01")

        self.assertEqual(res.status, ExecutionStatus.OK)
        stale_warnings = [w for w in res.warnings_tr if "gerisinde" in w.lower()]
        self.assertTrue(stale_warnings, f"bayatlik uyarisi yok: {res.warnings_tr}")
        # The published sentence carries no digits, because a number a reader
        # sees must be one verification accounted for.
        self.assertFalse(
            [c for c in " ".join(stale_warnings) if c.isdigit()], stale_warnings
        )

    def test_a_fresh_dataset_adds_no_staleness_caveat(self) -> None:
        """The same run, judged from inside the window, says nothing about it."""
        res = self._run_acquisition_to_answer(run="fresh", as_of="2024-04-05")

        self.assertEqual(res.status, ExecutionStatus.OK)
        self.assertEqual(
            [w for w in res.warnings_tr if "gerisinde" in w.lower()], []
        )

    def test_the_reference_date_is_recorded_so_a_replay_agrees(self) -> None:
        """A verdict measured against today must not be re-measured tomorrow."""
        from peanottsmor.orchestration.graph_state import RunStateModel, from_graph_state
        from langgraph.checkpoint.sqlite import SqliteSaver

        self._run_acquisition_to_answer(run="recorded", as_of="2030-01-01")

        with SqliteSaver.from_conn_string(str(self.database)) as saver:
            stored = saver.get({"configurable": {"thread_id": "run_recorded"}})
        state = from_graph_state(
            {
                key: value
                for key, value in stored["channel_values"].items()
                if key in RunStateModel.model_fields
            }
        )

        self.assertEqual(state.as_of_date, "2030-01-01")

    def test_unverified_route_refuses_instead_of_fetching(self) -> None:
        """A route nobody checked is not a route; it is a reason to stop."""
        routing_path = self.root / "config" / "catalog" / "source_routing.v1.json"
        data = json.loads(routing_path.read_text(encoding="utf-8"))
        for route in data["routes"]:
            route["verified"] = False
        routing_path.write_text(json.dumps(data), encoding="utf-8")

        res = answer_question(
            QuestionRequest(question_tr="Enflasyon verilerini getir"),
            selector=_UnsupportedSelector(),
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_unverified",
            session_id="sess_unverified",
            command_id="cmd_unverified",
        )

        self.assertEqual(res.status, ExecutionStatus.INVALID)
        self.assertEqual(res.error_code, "source_route_unverified")
        self.assertNotIn("source_route_unverified", res.answer_tr)

    def test_shipped_routes_are_declared_and_currently_unverified(self) -> None:
        """The committed routes parse, and none of them is cleared for use yet."""
        from peanottsmor.catalog.routing import load_source_routes

        routes = load_source_routes(REAL_REPO_ROOT)

        self.assertTrue(routes)
        for route in routes:
            with self.subTest(route_id=route.route_id):
                self.assertTrue(route.series_codes)
                self.assertTrue(route.fetch_start_month)
                self.assertTrue(route.fetch_end_month)
                # Flipping one of these to true is a claim that a person checked
                # its series codes against the live source. Until then the loop
                # refuses rather than fetching a plausible wrong series.
                self.assertFalse(route.verified)

    def test_fail_closed_on_quality_failure(self) -> None:
        """When raw data fails the quality gate, run stops with acquisition_quality_failed."""
        ingest_id = "test_ingest_bad_quality"
        self._setup_mock_evds(ingest_id, quality_status="pass")

        req = QuestionRequest(question_tr="TÜFE enflasyon verileri")
        selector = _UnsupportedSelector()

        paused = answer_question(
            req,
            selector=selector,
            registry=self.registry,
            artifact_store=self.artifact_store,
            repo_root=self.root,
            database_path=self.database,
            run_id="run_bad_quality",
            session_id="sess_bad_quality",
            command_id="cmd_bad_quality",
        )

        # The fetch happens after approval, so that is where the gate is felt.
        with patch.object(
            EvdsSourceAdapter,
            "quality_report",
            return_value=type("QR", (), {"status": "quarantined"})(),
        ):
            res = self._approve_acquisition(
                paused,
                session_id="sess_bad_quality",
                command_id="cmd_bad_quality_ok",
            )

        self.assertEqual(res.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(res.error_code, "acquisition_quality_failed")


if __name__ == "__main__":
    unittest.main()
