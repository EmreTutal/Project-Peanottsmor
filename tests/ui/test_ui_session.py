"""The Streamlit surface keeps one conversation and one temporary data area per tab."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from peanottsmor.agent.loop import AgentRunResult
from peanottsmor.catalog.session import SESSION_MARKER, SESSIONS_RELATIVE, session_scope
from peanottsmor.config import Settings
from peanottsmor.contracts import AnswerResponse, ExecutionStatus
from peanottsmor.ui import app


def _st() -> SimpleNamespace:
    return SimpleNamespace(session_state={})


def _result(run_id: str) -> AgentRunResult:
    return AgentRunResult(
        answer=AnswerResponse(run_id=run_id, status=ExecutionStatus.OK, answer_tr="Tamam."),
        transcript=(),
    )


def test_each_finished_turn_extends_history_and_conversation() -> None:
    st = _st()

    app._store_agent_result(st, _result("r1"), "ilk soru")
    app._store_agent_result(st, _result("r2"), "devam sorusu")

    assert [item["question"] for item in st.session_state[app.HISTORY_KEY]] == [
        "ilk soru",
        "devam sorusu",
    ]
    conversation = app._conversation(st)
    assert [turn.question_tr for turn in conversation.turns] == ["ilk soru", "devam sorusu"]
    assert conversation.conversation_id == st.session_state[app.SESSION_ID_KEY]


def test_new_analysis_forgets_the_conversation_and_deletes_session_data(tmp_path: Path) -> None:
    st = _st()
    settings = Settings(repo_root=tmp_path, mia_api_key="fake-key")
    session_id = app._session_id(st)
    with session_scope(tmp_path, session_id) as scope:
        (scope.data_root / "raw").mkdir(parents=True)
    app._store_agent_result(st, _result("r1"), "ilk soru")

    app._clear_analysis(st, settings)

    assert not (tmp_path / SESSIONS_RELATIVE / session_id).exists()
    assert app.HISTORY_KEY not in st.session_state
    assert app._session_id(st) != session_id
    assert app._conversation(st).turns == ()


def test_expired_sessions_are_swept_again_after_the_interval(tmp_path: Path) -> None:
    st = _st()
    settings = Settings(repo_root=tmp_path, mia_api_key="fake-key")
    app._sweep_expired_sessions_periodically(st, settings, now_monotonic=0.0)

    with session_scope(tmp_path, "s_expired_after_start"):
        pass
    old_session = tmp_path / SESSIONS_RELATIVE / "s_expired_after_start"
    marker = old_session / SESSION_MARKER
    payload = json.loads(marker.read_text(encoding="utf-8"))
    payload["last_used_at"] = 0.0
    marker.write_text(json.dumps(payload), encoding="utf-8")

    app._sweep_expired_sessions_periodically(st, settings, now_monotonic=1800.0)
    assert old_session.is_dir()

    app._sweep_expired_sessions_periodically(st, settings, now_monotonic=3601.0)
    assert not old_session.exists()


def test_an_interactive_chart_replaces_its_svg_twin(tmp_path: Path) -> None:
    import json

    from peanottsmor.contracts import ActiveArtifactRef, ArtifactRef
    from peanottsmor.tools.visualize import VEGA_LITE_MEDIA_TYPE
    from peanottsmor.validation.dataset import file_sha256

    parent = ActiveArtifactRef(artifact_id="artifact_t", version=1)

    def publish(name: str, filename: str, media_type: str, content: str) -> ArtifactRef:
        path = tmp_path / "runtime" / name / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return ArtifactRef(
            artifact_id=name, version=1, kind="chart", media_type=media_type,
            relative_path=path.relative_to(tmp_path).as_posix(), sha256=file_sha256(path),
            parent=parent,
        )

    svg = publish("artifact_svg", "chart.svg", "image/svg+xml", "<svg/>")
    spec = publish("artifact_vl", "chart.vl.json", VEGA_LITE_MEDIA_TYPE, json.dumps({"mark": "line"}))
    calls: list[str] = []
    st = SimpleNamespace(
        vega_lite_chart=lambda spec, **_: calls.append(f"vega:{spec['mark']}"),
        image=lambda *_a, **_k: calls.append("image"),
        download_button=lambda *_a, **_k: calls.append("download"),
    )
    answer = AnswerResponse(run_id="r", status=ExecutionStatus.OK, answer_tr="x", artifacts=[svg, spec])

    app._render_downloads_and_presentations(st, Settings(repo_root=tmp_path, mia_api_key="k"), answer)

    assert calls == ["vega:line"]
