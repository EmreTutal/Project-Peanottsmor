from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    QuestionRequest,
    ScriptRef,
    UnsupportedSelection,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.llm import SelectorOutcome
from peanottsmor.orchestration import answer_question
from peanottsmor.scripts.registry import build_registry


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class FixedSelector:
    outcomes: list[SelectorOutcome]
    calls: int = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        return self.outcomes.pop(0)


def _database(directory: str) -> Path:
    """Keep every test's checkpoints and command rows inside its own directory."""
    return Path(directory) / "orchestrator.sqlite3"


def _store(directory: str) -> ArtifactStore:
    root = Path(directory)
    return ArtifactStore(
        ROOT,
        artifact_root=root / "artifacts",
        temp_root=root / "tmp",
    )


def test_q01_then_q02_runs_one_script_per_question_and_versions_same_artifact() -> None:
    selector = FixedSelector(
        [
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=ScriptRef(
                        script_id="analyze_housing_credit_rate", version="1.0.0"
                    ),
                    arguments={"start_month": "2021-01", "end_month": "2025-12"},
                )
            ),
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=ScriptRef(
                        script_id="deflate_housing_credit", version="1.0.0"
                    ),
                    arguments={"base_month": None},
                )
            ),
        ]
    )
    with tempfile.TemporaryDirectory() as directory:
        store = _store(directory)
        q01 = answer_question(
            QuestionRequest(
                question_tr="2021 Ocak ile 2025 Aralık arasında krediyi ve faizi göster"
            ),
            selector=selector,
            registry=build_registry(),
            artifact_store=store,
            repo_root=ROOT,
            database_path=_database(directory),
            run_id="run_q01",
        )
        table_v1 = next(item for item in q01.artifacts if item.kind == "table")
        q02 = answer_question(
            QuestionRequest(
                question_tr="Bu tabloyu reel hale getir",
                active_artifact=ActiveArtifactRef(
                    artifact_id=table_v1.artifact_id, version=table_v1.version
                ),
            ),
            selector=selector,
            registry=build_registry(),
            artifact_store=store,
            repo_root=ROOT,
            database_path=_database(directory),
            run_id="run_q02",
        )
        table_v2 = next(item for item in q02.artifacts if item.kind == "table")
        assert selector.calls == 2
        assert table_v1.artifact_id == table_v2.artifact_id
        assert (table_v1.version, table_v2.version) == (1, 2)
        assert table_v2.parent == ActiveArtifactRef(
            artifact_id=table_v1.artifact_id, version=1
        )
        assert q02.selected_script == ScriptRef(
            script_id="deflate_housing_credit", version="1.0.0"
        )


def test_unsupported_selection_does_not_publish_an_artifact() -> None:
    selector = FixedSelector(
        [SelectorOutcome(UnsupportedSelection(decision="unsupported", reason_code="no_matching_script"))]
    )
    with tempfile.TemporaryDirectory() as directory:
        store = _store(directory)
        answer = answer_question(
            QuestionRequest(question_tr="BIST 100 verisini getir"),
            selector=selector,
            registry=build_registry(),
            artifact_store=store,
            repo_root=ROOT,
            database_path=_database(directory),
        )
        assert answer.error_code == "unsupported_question"
        assert answer.artifacts == []
        assert not store.root.exists()


def test_q02_selection_without_active_artifact_is_rejected_before_handler() -> None:
    selector = FixedSelector(
        [
            SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=ScriptRef(
                        script_id="deflate_housing_credit", version="1.0.0"
                    ),
                    arguments={},
                )
            )
        ]
    )
    with tempfile.TemporaryDirectory() as directory:
        answer = answer_question(
            QuestionRequest(question_tr="Bu tabloyu reel hale getir"),
            selector=selector,
            registry=build_registry(),
            artifact_store=_store(directory),
            repo_root=ROOT,
            database_path=_database(directory),
        )
        assert answer.error_code == "missing_context"
        assert answer.artifacts == []

