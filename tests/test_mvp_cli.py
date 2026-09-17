from __future__ import annotations

import json

from peanottsmor.cli import cli_answer_payload, main
from peanottsmor.config import settings as settings_module
from peanottsmor.contracts import (
    AnswerResponse,
    ArtifactRef,
    ExecutionStatus,
    ScriptRef,
)


_SHA = "a" * 64
_QUESTION = "2021 ile 2025 arasında konut kredisi ve faizini göster"


def _limitation_answer() -> AnswerResponse:
    return AnswerResponse(
        run_id="run_lim",
        status=ExecutionStatus.INCONCLUSIVE,
        selected_script=ScriptRef(
            script_id="extract_bddk_monthly_web", version="1.0.0"
        ),
        answer_tr="Ay sonu stok okundu; yeni kullandırım üretilmedi.",
        artifacts=[
            ArtifactRef(
                artifact_id="doc_1",
                version=1,
                kind="document",
                relative_path="data/artifacts/doc_1/v0001/document.bin",
                media_type="application/octet-stream",
                sha256=_SHA,
            ),
            ArtifactRef(
                artifact_id="doc_1",
                version=1,
                kind="evidence",
                relative_path="data/artifacts/doc_1/v0001/evidence.json",
                media_type="application/json",
                sha256=_SHA,
            ),
        ],
        sources=["https://www.bddk.org.tr/export?token=SECRETTOKEN"],
        error_code="data_limitation_stock_flow",
    )


def test_live_cli_fails_cleanly_without_mia_key(monkeypatch, capsys) -> None:
    # A developer .env would otherwise repopulate the key this test removes.
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.delenv("MIA_API_KEY", raising=False)
    exit_code = main(
        [
            "ask",
            "--question",
            _QUESTION,
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "MIA_API_KEY is missing" in captured.err


def test_cli_requires_artifact_id_and_version_together(capsys) -> None:
    exit_code = main(
        [
            "ask",
            "--question",
            "Bu tabloyu reel hale getir",
            "--artifact-id",
            "artifact_test",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "must be supplied together" in captured.err


def test_cli_json_surfaces_limitation_and_artifact_kinds(monkeypatch, capsys) -> None:
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.setenv("MIA_API_KEY", "test-key")
    monkeypatch.setattr("peanottsmor.cli.answer_question", lambda *args, **kwargs: _limitation_answer())
    exit_code = main(["ask", "--question", _QUESTION, "--json"])
    captured = capsys.readouterr()
    assert exit_code == 1
    payload = json.loads(captured.out)
    assert payload["limitation"]["error_code"] == "data_limitation_stock_flow"
    assert payload["artifact_kinds"] == ["document", "evidence"]
    assert payload["documents"]
    assert payload["evidence_artifacts"]
    assert "SECRETTOKEN" not in captured.out
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out


def test_cli_text_prints_document_evidence_and_limitation(monkeypatch, capsys) -> None:
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.setenv("MIA_API_KEY", "test-key")
    monkeypatch.setattr("peanottsmor.cli.answer_question", lambda *args, **kwargs: _limitation_answer())
    exit_code = main(["ask", "--question", _QUESTION])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "document:" in captured.out
    assert "evidence:" in captured.out
    assert "Sınırlama: data_limitation_stock_flow" in captured.out
    assert "SECRETTOKEN" not in captured.out
    assert "Traceback" not in captured.err


def test_cli_payload_redacts_signed_query_without_changing_status() -> None:
    payload = cli_answer_payload(_limitation_answer())
    assert payload["limitation"]["error_code"] == "data_limitation_stock_flow"
    joined = json.dumps(payload)
    assert "SECRETTOKEN" not in joined
    assert "token=" in payload["sources"][0]

