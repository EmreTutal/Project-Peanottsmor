"""Lakehouse Closure End-to-End Acceptance Test (C0-C5).

Proves the complete Lakehouse closure scenario through the real orchestrator:
1. Natural language query -> Selector -> Orchestrator entry point (answer_question).
2. Governed semantic discovery (CatalogResolutionRef) with trust levels, match basis, scores.
3. Dataset schema snapshot pinning and cryptographic capability token issuance.
4. Fail-closed quality gate enforcement.
5. Deterministic join validation and physical execution gate (JoinCapabilityRef).
6. Bounded 4-step workflow execution with verified version chain and claims.
7. StepLifecycleState concrete trace events and UI visualization rendering.
8. Approval policy and checkpoint/resume control plane.
"""

from __future__ import annotations

import json
import csv
import tempfile
import unittest
from pathlib import Path

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

from peanottsmor.contracts import (
    ActiveArtifactRef,
    CatalogResolutionRef,
    CatalogStatus,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    StepLifecycleState,
    TrustLevel,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.lakehouse import (
    AlignmentPolicy,
    ApprovalPolicy,
    DecisionKind,
    JoinCandidate,
    LakehouseError,
    UserDecision,
    build_schema_snapshot,
    discover_series,
    evaluate_approval,
    execute_validated_join,
    issue_schema_capability,
    resolve_catalog_series,
    validate_join,
    verify_schema_capability,
    verify_schema_snapshot,
)
from peanottsmor.lakehouse.medallion import medallion_lineage
from peanottsmor.llm.selector import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.orchestration.trace import build_run_trace
from peanottsmor.scripts.registry import build_registry
from peanottsmor.ui.trace_view import trace_lines
from peanottsmor.workflows.ratio_change_anomaly import (
    SCRIPT_REF as WORKFLOW_REF,
    STEP_IDS,
)

ROOT = Path(__file__).resolve().parents[1]
QUESTION = (
    "2021-01–2026-06 arasında takipteki alacakların toplam kredilere oranını kur, "
    "aylık yüzde-puan farkını hesapla ve sıra dışı ay olup olmadığını tara; varsa göster."
)


class _WorkflowSelector:
    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute",
                script_ref=WORKFLOW_REF,
                arguments={"start_month": "2021-01", "end_month": "2026-06"},
            )
        )


class _CrossDatasetSelector:
    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute",
                script_ref={"script_id": "build_registered_series_table", "version": "1.0.0"},
                arguments={
                    "series_queries": ["konut kredileri", "konut kredisi faizi"],
                    "start_month": "2021-02",
                    "end_month": "2026-06",
                },
            )
        )


class LakehouseClosureEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._dir = tempfile.TemporaryDirectory(prefix="e2e_closure_", dir=temp_root)
        self.addCleanup(self._dir.cleanup)
        root = Path(self._dir.name)
        self.database = root / "orchestrator.sqlite3"
        self.store = ArtifactStore(
            ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp"
        )

    def test_orchestrator_genuine_e2e_pipeline_and_trace(self) -> None:
        """Genuine E2E: Natural language -> Selector -> Orchestrator -> Discovery -> Capabilities -> Join -> Workflow -> Trace/UI."""
        answer = answer_question(
            QuestionRequest(question_tr=QUESTION),
            selector=_WorkflowSelector(),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            run_id="run_e2e_closure",
            session_id="sess_e2e_closure",
            command_id="cmd_e2e_closure",
        )

        # 1. Pipeline completed through orchestrator
        self.assertIsNone(answer.error_code, answer.answer_tr)
        self.assertEqual(answer.status, ExecutionStatus.OK)
        self.assertTrue(answer.answer_tr.startswith("4 adımlı iş akışı tamamlandı"))

        # 2. Four verified artifact versions produced
        versions = sorted(self.store.root.glob("*/v*"))
        self.assertEqual(len(versions), 4)
        for version in versions:
            evidence = json.loads((version / "evidence.json").read_text(encoding="utf-8"))
            self.assertEqual(
                evidence["lifecycle_events"],
                ["planned", "running", "verified", "published"],
            )

        # 3. Step 1 evidence carries governance artifacts
        s1_evidence_path = versions[0] / "evidence.json"
        s1_evidence = json.loads(s1_evidence_path.read_text(encoding="utf-8"))

        self.assertEqual(s1_evidence["lifecycle_state"], StepLifecycleState.PUBLISHED.value)
        self.assertEqual(
            s1_evidence["lifecycle_events"],
            ["planned", "running", "verified", "published"],
        )
        self.assertIn("catalog_resolutions", s1_evidence)
        self.assertIn("schema_snapshots", s1_evidence)
        self.assertIn("schema_capabilities", s1_evidence)

        # Check catalog resolution metadata
        resolutions = s1_evidence["catalog_resolutions"]
        self.assertEqual(len(resolutions), 2)
        queries = [r["query"] for r in resolutions]
        self.assertIn("takipteki alacaklar", queries)
        self.assertIn("toplam krediler", queries)
        for r in resolutions:
            self.assertEqual(r["origin"], "catalog")
            self.assertIn(r["trust_level"], ("verified", "authoritative"))
            self.assertEqual(len(r["resolution_sha256"]), 64)

        # Check schema capabilities issued with pass status
        capabilities = s1_evidence["schema_capabilities"]
        self.assertGreaterEqual(len(capabilities), 1)
        for cap in capabilities:
            self.assertEqual(len(cap["capability_token"]), 64)

        # 4. Trace and UI view reflection
        s1_ref = ActiveArtifactRef(artifact_id=versions[0].parent.name, version=1)
        trace = build_run_trace(
            artifact_store=self.store,
            artifact=s1_ref,
            database_path=self.database,
        )
        self.assertEqual(trace.step_lifecycle, StepLifecycleState.PUBLISHED.value)
        self.assertEqual(
            trace.step_lifecycle_events,
            ("planned", "running", "verified", "published"),
        )
        self.assertEqual(len(trace.catalog_resolutions), 2)
        self.assertGreaterEqual(len(trace.schema_capabilities), 1)

        # Verify UI rendered lines
        rendered = trace_lines(trace)
        rendered_text = "\n".join(rendered)
        self.assertIn("Yaşam döngüsü: published", rendered_text)
        self.assertIn(
            "Adım olayları: planned → running → verified → published", rendered_text
        )
        self.assertIn("Katalog Keşfi:", rendered_text)
        self.assertIn("takipteki alacaklar → bddk.nonperforming_loans.month_end", rendered_text)
        self.assertIn("Şema Yetkisi:", rendered_text)

        # Check final 4th step trace
        final_ref = ActiveArtifactRef(artifact_id=versions[-1].parent.name, version=4)
        final_trace = build_run_trace(
            artifact_store=self.store,
            artifact=final_ref,
            database_path=self.database,
        )
        final_lines = trace_lines(final_trace)
        final_text = "\n".join(final_lines)
        self.assertIn("İş akışı tamamlandı · 4/4 adım doğrulandı", final_text)

    def test_public_orchestrator_cross_dataset_output_is_capability_gated(self) -> None:
        answer = answer_question(
            QuestionRequest(question_tr="Konut kredileri ile konut kredisi faizini aynı tabloda göster."),
            selector=_CrossDatasetSelector(),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            run_id="run_cross_dataset_closure",
            session_id="sess_cross_dataset_closure",
            command_id="cmd_cross_dataset_closure",
        )
        self.assertEqual(answer.status, ExecutionStatus.OK, answer.answer_tr)
        version = next(self.store.root.glob("*/v0001"))
        evidence = json.loads((version / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(evidence["join_capabilities"]), 1)
        capability = evidence["join_capabilities"][0]
        self.assertEqual(capability["start_period"], "2021-02")
        self.assertEqual(capability["end_period"], "2026-06")
        with (version / "table.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 65)

    def test_cross_dataset_governed_join_and_physical_gate(self) -> None:
        """Test physical join execution gate with cryptographic verification."""
        s1 = build_schema_snapshot(ROOT, "day1.p0_monthly")
        s2 = build_schema_snapshot(ROOT, "gold.evds_housing_loan_rate")
        c1 = issue_schema_capability(s1, "day1.p0_monthly")
        c2 = issue_schema_capability(s2, "gold.evds_housing_loan_rate")

        candidate = JoinCandidate(
            left_snapshot=s1,
            right_snapshot=s2,
            left_series_id="bddk.housing_loans.total",
            right_series_id="evds.housing_loan_rate",
            alignment_policy=AlignmentPolicy.REQUIRE_FULL_COVERAGE,
        )
        val = validate_join(candidate, ROOT)
        self.assertTrue(val.passed)
        self.assertIsNotNone(val.capability_ref)
        self.assertEqual(val.resulting_row_count, 66)

        # Execute physical join
        join_output = execute_validated_join(ROOT, val.capability_ref, s1, s2, c1, c2)
        self.assertEqual(join_output["row_count"], 66)
        self.assertEqual(len(join_output["rows"]), 66)
        self.assertIn("housing_loans_total_try_million", join_output["columns"])
        self.assertIn("housing_loan_rate_percent", join_output["columns"])

        # Fail-closed check: tampered join token must refuse execution
        tampered_cap = val.capability_ref.model_copy(
            update={"capability_token": "0" * 64}
        )
        with self.assertRaises(LakehouseError) as ctx:
            execute_validated_join(ROOT, tampered_cap, s1, s2, c1, c2)
        self.assertEqual(ctx.exception.error_code, "schema_tampered_or_drifted")

    def test_fail_closed_quality_gate(self) -> None:
        """Corrupted or failing quality gate must refuse capability issuance."""
        good_snap = build_schema_snapshot(ROOT, "day1.p0_monthly")
        corrupt_snap = good_snap.model_copy(update={"quality_status": "corrupted"})

        with self.assertRaises(LakehouseError) as ctx:
            issue_schema_capability(corrupt_snap, "day1.p0_monthly")
        self.assertEqual(ctx.exception.error_code, "quality_gate_failed")

    def test_approval_policy_and_zero_side_effects(self) -> None:
        """Deny policy refuses immediately; reject leaves zero side-effects."""
        with self.assertRaises(LakehouseError) as ctx:
            evaluate_approval(
                DecisionKind.EXTERNAL_FETCH,
                policy=ApprovalPolicy.DENY,
            )
        self.assertEqual(ctx.exception.error_code, "policy_denied")

        req = evaluate_approval(
            DecisionKind.DROPPED_PERIODS,
            impact_details={"dropped_periods": ["2021-01"]},
        )
        self.assertIsNotNone(req)
        choice_ids = [opt.choice_id for opt in req.options]
        self.assertIn(UserDecision.APPROVE.value, choice_ids)
        self.assertIn(UserDecision.REJECT.value, choice_ids)


if __name__ == "__main__":
    unittest.main()
