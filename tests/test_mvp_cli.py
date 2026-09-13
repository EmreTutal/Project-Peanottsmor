from __future__ import annotations

from peanottsmor.cli import main
from peanottsmor.config import settings as settings_module


def test_live_cli_fails_cleanly_without_mia_key(monkeypatch, capsys) -> None:
    # A developer .env would otherwise repopulate the key this test removes.
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.delenv("MIA_API_KEY", raising=False)
    exit_code = main(
        [
            "ask",
            "--question",
            "2021 ile 2025 arasında konut kredisi ve faizini göster",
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

