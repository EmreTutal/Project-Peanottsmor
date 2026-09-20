"""T23 C+: an external series is only admitted after the user confirms it.

The model proposes the labels, unit and measure type; it cannot also approve
them. The first turn therefore stops before anything is fetched and shows the
proposal, and only the user's own answer turns `confirmed` on. A cancelled
proposal must leave no fetch, no table and no pending question behind.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes.external_monthly_series import (
    SCRIPT_REF,
    ExternalMonthlySeriesParams,
    onboard_external_monthly_series,
    using_inputs,
)
from peanottsmor.analytics.recipes.anomaly import SCRIPT_REF as ANOMALY_REF
from peanottsmor.analytics.recipes.change_point import SCRIPT_REF as CHANGE_POINT_REF
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ClarificationAnswer,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm.selector import SelectorOutcome
from peanottsmor.orchestration import answer_clarification, answer_question
from peanottsmor.orchestration.state_store import OrchestratorStateStore
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.web.fetch import TransportResponse


pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.test/issizlik.csv"
QUESTION = f"{URL} adresindeki aylık TÜİK işsizlik oranını tabloya al."
PROPOSAL = {
    "url": URL,
    "series_name": "TÜİK işsizlik oranı",
    "period_label": "Tarih",
    "value_label": "İşsizlik Oranı",
    "unit": "percent",
    "measure_type": "rate",
    "expected_content_hint": "text",
    # The model sets this itself; the gate must not believe it.
    "confirmed": True,
}


class _CsvTransport:
    def __init__(self) -> None:
        self.calls = 0

    def get(self, url: str, **_: object) -> TransportResponse:
        assert url == URL
        self.calls += 1
        rows = ["Tarih;İşsizlik Oranı"]
        for index in range(48):
            year = 2022 + index // 12
            month = index % 12 + 1
            value = 10.0 if index < 18 else 20.0
            rows.append(
                f"{year:04d}-{month:02d};{value:.1f}".replace(".", ",")
            )
        body = "\n".join(rows) + "\n"
        return TransportResponse(
            status=200,
            headers={"content-type": "text/csv; charset=utf-8"},
            body=body.encode("utf-8"),
        )


class _ProposingSelector:
    def __init__(self) -> None:
        self.calls = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute", script_ref=SCRIPT_REF, arguments=dict(PROPOSAL)
            )
        )


class _FixedSelector:
    def __init__(self, script_ref, arguments: dict[str, object]) -> None:
        self.script_ref = script_ref
        self.arguments = arguments

    def select(self, request, descriptors, active_metadata):
        return SelectorOutcome(
            decision=ExecuteSelection(
                decision="execute",
                script_ref=self.script_ref,
                arguments=self.arguments,
            )
        )


class ConfirmationGateTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._directory = tempfile.TemporaryDirectory(
            prefix="t23_confirm_", dir=temp_root
        )
        self.addCleanup(self._directory.cleanup)
        root = Path(self._directory.name)
        self.database = root / "orchestrator.sqlite3"
        self.store = ArtifactStore(
            ROOT, artifact_root=root / "artifacts", temp_root=root / "tmp"
        )
        self.transport = _CsvTransport()
        self.selector = _ProposingSelector()

    def _ask(self):
        with using_inputs(self.transport):
            return answer_question(
                QuestionRequest(question_tr=QUESTION),
                selector=self.selector,
                registry=build_registry(),
                artifact_store=self.store,
                repo_root=ROOT,
                database_path=self.database,
                run_id="run_t23",
                session_id="sess_t23",
                command_id="cmd_ask",
            )

    def _answer(self, asked, choice_id: str, payload=None):
        with using_inputs(self.transport):
            return answer_clarification(
                ClarificationAnswer(
                    clarification_id=asked.clarification.clarification_id,
                    resume_token=asked.clarification.resume_token,
                    selected_choice_id=choice_id,
                    payload=payload,
                ),
                run_id=asked.run_id,
                session_id="sess_t23",
                command_id=f"cmd_{choice_id}",
                repo_root=ROOT,
                database_path=self.database,
                artifact_store=self.store,
            )

    def _session(self):
        return OrchestratorStateStore(self.database).read_session("sess_t23")

    def test_the_proposal_is_shown_before_anything_is_fetched(self) -> None:
        asked = self._ask()
        self.assertEqual(asked.error_code, "clarification_required")
        self.assertEqual(asked.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(asked.artifacts, [])
        self.assertEqual(self.transport.calls, 0)
        clarification = asked.clarification
        self.assertIsNotNone(clarification)
        self.assertEqual(
            [choice.choice_id for choice in clarification.choices],
            ["approve", "edit", "reject", "respond"],
        )
        for shown in (URL, "Tarih", "İşsizlik Oranı", "percent", "rate"):
            self.assertIn(shown, clarification.question_tr)
        self.assertEqual(self._session().pending_run_id, "run_t23")

    def test_confirming_runs_the_recipe_and_activates_its_table(self) -> None:
        asked = self._ask()
        answered = self._answer(asked, "confirm")
        self.assertEqual(answered.status, ExecutionStatus.OK, answered.answer_tr)
        self.assertEqual(answered.selected_script, SCRIPT_REF)
        self.assertEqual(self.transport.calls, 1)
        self.assertEqual(self.selector.calls, 1)
        table = next(ref for ref in answered.artifacts if ref.kind == "table")
        session = self._session()
        self.assertIsNone(session.pending_run_id)
        self.assertEqual(
            session.active_artifact,
            {"artifact_id": table.artifact_id, "version": table.version},
        )

    def test_cancelling_fetches_nothing_and_clears_the_question(self) -> None:
        asked = self._ask()
        answered = self._answer(asked, "cancel")
        self.assertEqual(answered.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(answered.artifacts, [])
        self.assertEqual(self.transport.calls, 0)
        session = self._session()
        self.assertIsNone(session.pending_run_id)
        self.assertIsNone(session.active_artifact)

    def test_shared_reject_choice_has_zero_side_effects(self) -> None:
        asked = self._ask()
        answered = self._answer(asked, "reject")
        self.assertEqual(answered.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(answered.error_code, "user_declined")
        self.assertEqual(self.transport.calls, 0)
        self.assertIsNone(self._session().active_artifact)

    def test_edit_choice_revalidates_arguments_before_fetch(self) -> None:
        asked = self._ask()
        answered = self._answer(
            asked,
            "edit",
            payload={"arguments": {"series_name": "Düzenlenmiş İşsizlik Oranı"}},
        )
        self.assertEqual(answered.status, ExecutionStatus.OK, answered.answer_tr)
        self.assertEqual(self.transport.calls, 1)

    def test_an_answer_cannot_be_spent_twice(self) -> None:
        asked = self._ask()
        self.assertEqual(self._answer(asked, "cancel").status, ExecutionStatus.INCONCLUSIVE)
        again = self._answer(asked, "confirm")
        self.assertNotEqual(again.status, ExecutionStatus.OK)
        self.assertEqual(self.transport.calls, 0)

    def test_confirmed_external_table_continues_through_analytics_and_renderer(self) -> None:
        asked = self._ask()
        external = self._answer(asked, "confirm")
        table_v1 = next(ref for ref in external.artifacts if ref.kind == "table")
        active_v1 = ActiveArtifactRef(
            artifact_id=table_v1.artifact_id, version=table_v1.version
        )
        column = "external_tuik_issizlik_orani"

        change = answer_question(
            QuestionRequest(
                question_tr="İşsizlik oranındaki seviye kırılmasını bul.",
                active_artifact=active_v1,
            ),
            selector=_FixedSelector(CHANGE_POINT_REF, {"column": column}),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            run_id="run_t23_change",
            session_id="sess_t23_continuation",
            command_id="cmd_t23_change",
        )
        self.assertEqual(change.status, ExecutionStatus.OK, change.answer_tr)
        self.assertIn("2023-07", change.answer_tr)
        table_v2 = next(ref for ref in change.artifacts if ref.kind == "table")

        anomaly = answer_question(
            QuestionRequest(
                question_tr="Aynı seride olağandışı ayları işaretle.",
                active_artifact=ActiveArtifactRef(
                    artifact_id=table_v2.artifact_id, version=table_v2.version
                ),
            ),
            selector=_FixedSelector(ANOMALY_REF, {"column": column}),
            registry=build_registry(),
            artifact_store=self.store,
            repo_root=ROOT,
            database_path=self.database,
            run_id="run_t23_anomaly",
            session_id="sess_t23_continuation",
            command_id="cmd_t23_anomaly",
        )
        self.assertEqual(anomaly.status, ExecutionStatus.INCONCLUSIVE)
        self.assertIsNone(anomaly.error_code)
        self.assertIn("aykırı", anomaly.answer_tr.lower())
        self.assertTrue(any(ref.kind == "table" for ref in anomaly.artifacts))


def test_the_model_is_not_shown_a_confirmation_field() -> None:
    spec = next(
        spec
        for spec in build_registry().descriptors()
        if spec.script_ref == SCRIPT_REF
    )
    schema = spec.model_dump(mode="json")["parameters_schema"]
    assert "confirmed" not in schema["properties"]
    assert "confirmed" not in schema.get("required", [])


def test_the_recipe_refuses_to_run_unconfirmed() -> None:
    params = ExternalMonthlySeriesParams(
        **{key: value for key, value in PROPOSAL.items() if key != "confirmed"}
    )
    with using_inputs(_CsvTransport()), pytest.raises(ScriptExecutionError) as caught:
        onboard_external_monthly_series(params, ExecutionContext(repo_root=ROOT))
    assert caught.value.error_code == "clarification_required"
