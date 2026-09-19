"""W4-7: CLI/UI/trace redaction and web step fields from the run record."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from peanottsmor.cli import cli_answer_payload
from peanottsmor.config import Settings, SettingsError
from peanottsmor.config import settings as settings_module
from peanottsmor.config.settings import DEFAULT_MIA_OCR_MODEL
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AnswerResponse,
    ArtifactRef,
    ExecutionStatus,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.orchestration.trace import (
    build_run_trace,
    redact_recorded_url,
)
from peanottsmor.ui import app as ui_app
from peanottsmor.ui.trace_view import trace_lines
from peanottsmor.web.fetch import redact_url_for_storage


_SHA = "c" * 64
SIGNED = "https://files.example/doc.xlsx?token=SECRETTOKEN&sig=SUPERSECRET"
WITH_USERINFO = "https://user:hunter2@cdn.example/report.pdf?Signature=AWSSECRET"


def test_redact_recorded_url_reuses_storage_redaction_and_strips_userinfo() -> None:
    stored = redact_url_for_storage(SIGNED)
    shown = redact_recorded_url(SIGNED)
    assert shown == stored
    assert "SECRETTOKEN" not in shown
    assert "SUPERSECRET" not in shown
    userinfo = redact_recorded_url(WITH_USERINFO)
    assert "hunter2" not in userinfo
    assert "user:" not in userinfo
    assert "AWSSECRET" not in userinfo
    assert "cdn.example" in userinfo


def test_cli_and_trace_redact_signed_query_and_credentials() -> None:
    answer = AnswerResponse(
        run_id="run_redact",
        status=ExecutionStatus.INCONCLUSIVE,
        selected_script=ScriptRef(script_id="extract_bddk_monthly_web", version="1.0.0"),
        answer_tr="sınırlama",
        artifacts=[
            ArtifactRef(
                artifact_id="doc",
                version=1,
                kind="document",
                relative_path="data/artifacts/doc/v0001/document.bin",
                media_type="application/vnd.ms-excel",
                sha256=_SHA,
            ),
            ArtifactRef(
                artifact_id="doc",
                version=1,
                kind="evidence",
                relative_path="data/artifacts/doc/v0001/evidence.json",
                media_type="application/json",
                sha256=_SHA,
            ),
        ],
        sources=[SIGNED, WITH_USERINFO],
        error_code="data_limitation_stock_flow",
    )
    payload = cli_answer_payload(answer)
    dumped = json.dumps(payload, ensure_ascii=False)
    assert payload["limitation"]["error_code"] == "data_limitation_stock_flow"
    assert payload["artifact_kinds"] == ["document", "evidence"]
    assert "SECRETTOKEN" not in dumped
    assert "hunter2" not in dumped
    assert "AWSSECRET" not in dumped
    assert "Traceback" not in dumped


def test_web_trace_fields_are_shown_only_when_the_record_has_them(tmp_path: Path) -> None:
    identity = "artifact_web"
    version_dir = tmp_path / "artifacts" / identity / "v0001"
    version_dir.mkdir(parents=True)
    result = {
        "run_id": "run_web",
        "status": "ok",
        "selected_script": {"script_id": "analyze_bist_gold_web", "version": "1.0.0"},
        "answer_tr": "ok",
        "artifacts": [
            {
                "artifact_id": identity,
                "version": 1,
                "kind": "table",
                "relative_path": f"data/artifacts/{identity}/v0001/table.csv",
                "media_type": "text/csv",
                "sha256": _SHA,
            }
        ],
        "sources": [SIGNED],
        "warnings_tr": [],
        "error_code": None,
        "tool_name": "web_url",
    }
    evidence = {
        "evidence_id": "q18",
        "dataset_sha256": "d" * 64,
        "document_sha256": "e" * 64,
        "backend_id": "searxng",
        "parser_ref": {"script_id": "pdf_text", "version": "1.0.0"},
        "extractor_ref": {"script_id": "bist_gold_transactions", "version": "1.0.0"},
        "elapsed_ms": 12,
        "fetched_at": "2026-09-17T00:00:00+00:00",
        "extraction_method": "pdf_text",
        "ocr_model_id": "kkbhackathon2026/Unlimited-OCR",
        "producer": "web_url",
        "grade": "descriptive",
        "renderer_version": "test@1",
        "verification": {
            "checks": [
                {"verifier_id": "web_bist.fields_and_units", "status": "passed"}
            ]
        },
    }
    (version_dir / "result.json").write_text(
        json.dumps(result), encoding="utf-8"
    )
    (version_dir / "evidence.json").write_text(
        json.dumps(evidence), encoding="utf-8"
    )
    store = ArtifactStore(
        Path(__file__).resolve().parents[1],
        artifact_root=tmp_path / "artifacts",
        temp_root=tmp_path / "tmp",
    )
    trace = build_run_trace(
        artifact_store=store,
        artifact=ActiveArtifactRef(artifact_id=identity, version=1),
        database_path=tmp_path / "missing.sqlite3",
    )
    shown = "\n".join(trace_lines(trace))
    assert trace.last_tool_name == "web_url"
    assert trace.search_backend_id == "searxng"
    assert trace.document_sha256 == "e" * 64
    assert trace.parser_version == "pdf_text@1.0.0"
    assert trace.extractor_version == "bist_gold_transactions@1.0.0"
    assert trace.elapsed_ms == 12
    assert "Araç: web_url" in shown
    assert "Arama backend: searxng" in shown
    assert "Belge sha256: " + ("e" * 64) in shown
    assert "Parser: pdf_text@1.0.0" in shown
    assert "Extractor: bist_gold_transactions@1.0.0" in shown
    assert "Süre: 12 ms" in shown
    assert "SECRETTOKEN" not in shown
    assert "Yöntem: pdf_text" in shown


def test_web_trace_omits_elapsed_when_the_record_has_none(tmp_path: Path) -> None:
    identity = "artifact_plain"
    version_dir = tmp_path / "artifacts" / identity / "v0001"
    version_dir.mkdir(parents=True)
    result = {
        "run_id": "run_plain",
        "status": "ok",
        "selected_script": {"script_id": "analyze_housing_credit_rate", "version": "1.0.0"},
        "answer_tr": "ok",
        "artifacts": [
            {
                "artifact_id": identity,
                "version": 1,
                "kind": "table",
                "relative_path": f"data/artifacts/{identity}/v0001/table.csv",
                "media_type": "text/csv",
                "sha256": _SHA,
            }
        ],
        "sources": ["https://evds.example/series"],
        "warnings_tr": [],
        "error_code": None,
    }
    evidence = {
        "dataset_sha256": "f" * 64,
        "verification": {"checks": []},
    }
    (version_dir / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (version_dir / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
    store = ArtifactStore(
        Path(__file__).resolve().parents[1],
        artifact_root=tmp_path / "artifacts",
        temp_root=tmp_path / "tmp",
    )
    trace = build_run_trace(
        artifact_store=store,
        artifact=ActiveArtifactRef(artifact_id=identity, version=1),
        database_path=tmp_path / "missing.sqlite3",
    )
    shown = "\n".join(trace_lines(trace))
    assert trace.elapsed_ms is None
    assert trace.last_tool_name is None
    assert "Süre:" not in shown
    assert "Araç:" not in shown


def test_settings_surfaces_ocr_model_and_ca_bundle(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.setenv("WEB_SEARCH_BACKEND", "unavailable")
    monkeypatch.delenv("WEB_CA_BUNDLE", raising=False)
    monkeypatch.delenv("MIA_OCR_MODEL", raising=False)
    settings = Settings.from_env()
    assert settings.mia_ocr_model == DEFAULT_MIA_OCR_MODEL
    assert settings.web_ca_bundle is None
    assert settings.web_search_backend == "unavailable"
    assert settings.web_url_enabled is True

    monkeypatch.setenv("WEB_URL_ENABLED", "0")
    disabled = Settings.from_env()
    assert disabled.web_url_enabled is False
    monkeypatch.setenv("WEB_URL_ENABLED", "1")

    bundle = tmp_path / "reviewed.pem"
    bundle.write_text("dummy-ca\n", encoding="utf-8")
    monkeypatch.setenv("WEB_CA_BUNDLE", str(bundle))
    monkeypatch.setenv("MIA_OCR_MODEL", "kkbhackathon2026/Unlimited-OCR")
    loaded = Settings.from_env()
    assert loaded.web_ca_bundle == str(bundle)
    assert loaded.mia_ocr_model == "kkbhackathon2026/Unlimited-OCR"
    source = inspect.getsource(Settings.from_env)
    assert "verify=False" not in source
    assert "verify=False" not in inspect.getsource(settings_module)


def test_settings_rejects_missing_ca_bundle(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings_module, "load_dotenv", lambda repo_root: None)
    monkeypatch.setenv("WEB_CA_BUNDLE", str(tmp_path / "missing.pem"))
    with pytest.raises(SettingsError, match="WEB_CA_BUNDLE"):
        Settings.from_env()


def test_ui_does_not_enable_html_for_fetched_content() -> None:
    source = inspect.getsource(ui_app)
    assert source.count("unsafe_allow_html=True") == 1
    assert "layout CSS only" in source
    assert "st.components" not in source
    assert "components.v1.html" not in source
    render = inspect.getsource(ui_app._render_answer)
    assert "document.bin" not in render
    assert "unsafe_allow_html" not in render


def test_trace_panel_is_a_single_structured_renderer_used_everywhere() -> None:
    """T12-D004: one badge-based trace renderer, not two flat caption loops."""

    assert hasattr(ui_app, "_render_trace_panel")
    panel_source = inspect.getsource(ui_app._render_trace_panel)
    assert ".badge(" in panel_source
    assert "unsafe_allow_html" not in panel_source

    trace_source = inspect.getsource(ui_app._render_trace)
    answer_source = inspect.getsource(ui_app._render_answer)
    for caller_source in (trace_source, answer_source):
        assert "_render_trace_panel(" in caller_source
        # The old flat loop must be gone from both call sites, not duplicated
        # alongside the new panel.
        assert "for line in trace_lines(trace)" not in caller_source


def test_regime_band_has_explicit_pixel_height_and_independent_y_scale() -> None:
    """T12 acceptance: a regime_<column> band must actually paint.

    Verified live (2026-09-18, browser DOM/console inspection against a real
    change_point output table, both directly and through a loop-shaped
    standalone repro) against four real bugs, all silent or JS-only (no
    Python exception, no Streamlit error banner):

    1. A `mark_rect` layered with a quantitative-y line, encoding only `x`,
       renders zero filled shapes -- needs an explicit pixel-value y/y2.
    2. Even with that, Vega-Lite drops the rect mark's `mark-rect` group
       entirely unless the layered chart resolves y independently -- a
       pixel-value y and a data-scaled y cannot share one scale.
    3. Even with both of those, calling `.interactive()` on a layer group
       that nests the regime rect makes Vega-Lite register the named hover
       selection's signal twice -- browser console: `Duplicate signal name:
       "hover_N_tuple"` -- a hard JS error that aborts the *entire* chart
       embed (not just the rect; confirmed via an empty `.stVegaLiteChart`
       div, no svg/canvas child at all).
    4. Even with `.interactive()` gone, the `nearest=True` hover/tooltip
       point selection alone still triggers the same "no field on y"
       projection warning and silently suppresses just the rect mark (no
       crash this time, but still no band).

    Both `.interactive()` and the hover/tooltip selection must be skipped
    for exactly the columns that carry a regime band; confirmed live by
    toggling each on/off independently and watching the rect appear only
    when both are off.
    """

    source = inspect.getsource(ui_app._render_generic_chart)
    rect_start = source.index("mark_rect(")
    rect_block = source[rect_start : rect_start + 400]
    assert "alt.value(" in rect_block, (
        "regime mark_rect must set y/y2 via alt.value(...) -- data-scaled y "
        "renders zero filled shapes when layered with a quantitative line"
    )
    assert "y2=" in rect_block
    assert 'resolve_scale(y="independent")' in source, (
        "layering a pixel-value-y rect with a data-scaled-y line needs "
        "independent y resolution, or Vega-Lite drops the rect mark "
        "entirely with no error"
    )
    interactive_idx = source.index(".interactive()")
    guard_block = source[max(0, interactive_idx - 200) : interactive_idx]
    assert "if not has_regime" in guard_block, (
        "'.interactive()' must be skipped when a chart carries the regime "
        "rect -- combined with the nested layer, it makes Vega-Lite "
        "double-register the hover selection's signal and abort the whole "
        "chart embed, not just the rect"
    )
    hover_idx = source.index("selection_point(")
    hover_guard_block = source[max(0, hover_idx - 900) : hover_idx]
    assert "if not has_regime" in hover_guard_block, (
        "the nearest=True hover/tooltip selection must also be skipped for "
        "regime columns -- it alone (even without .interactive()) still "
        "triggers Vega-Lite's 'no field on y' projection warning and "
        "silently suppresses the rect mark"
    )


class _FakeStreamlit:
    """Enough of the `st` surface for `_render_generic_chart` to run headless."""

    def __init__(self) -> None:
        self.altair_charts: list = []

    def subheader(self, *args, **kwargs) -> None:
        pass

    def caption(self, *args, **kwargs) -> None:
        pass

    def line_chart(self, *args, **kwargs) -> None:
        pass

    def altair_chart(self, chart, **kwargs) -> None:
        self.altair_charts.append(chart)


def test_anomaly_marker_only_plots_rows_the_recipe_actually_flagged() -> None:
    """T12 acceptance: `anomaly_<column>` months must be marked -- and *only*
    those months, not every row.

    Found 2026-09-18 while checking the anomaly triangle for the same class
    of silent bug the regime band had (see
    `test_regime_band_has_explicit_pixel_height_and_independent_y_scale`
    above). It is a different bug, but just as silent: the CSV-loaded flag
    column round-trips through Polars as `Int64` (values `0`/`1`), and
    `chart_frame.loc[chart_frame[flag_col].fillna(False)]` uses an int
    Series as the mask. pandas does not treat a non-bool Series as a
    boolean mask for `.loc[]` -- it does *label-based* selection instead,
    picking whichever rows happen to sit at index labels `0` and `1` and
    repeating them once per entry in the mask. Live DOM inspection against
    a real `anomaly` run (7 genuinely flagged months out of 66) showed 66
    filled triangles clustered at only 2 distinct x-positions -- the chart
    was silently plotting the wrong months, repeated, not the flagged ones.
    No Python exception, no Streamlit error banner, just wrong data on a
    picture the demo needs to be trusted.
    """

    import polars as pl

    column = "npl_ratio"
    flag_col = f"anomaly_{column}"
    periods = [f"2021-{month:02d}" for month in range(1, 7)]
    # Flags deliberately avoid rows 0 and 1 -- the buggy label-based
    # selection would return rows 0/1 regardless of these values, so a test
    # that happened to flag row 0 or 1 could pass even with the bug.
    flags = [0, 0, 0, 1, 0, 1]
    frame = pl.DataFrame(
        {
            "period": periods,
            column: [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            flag_col: flags,
        }
    )

    fake_st = _FakeStreamlit()
    ui_app._render_generic_chart(fake_st, frame)

    assert fake_st.altair_charts, "expected at least one chart to be rendered"
    layered = fake_st.altair_charts[0]
    # No regime column in this frame, so `layered` is `data_group` itself
    # (not wrapped in an outer rect/data-group layer) -- see
    # `_render_generic_chart`'s `layered = alt.layer(rect_layer, data_group)
    # if rect_layer is not None else data_group` branch.
    anomaly_layer = layered.layer[-1]
    flagged_periods = sorted(anomaly_layer.data["period"].tolist())
    assert flagged_periods == ["2021-04", "2021-06"], (
        f"expected only the truly-flagged months, got {flagged_periods} -- "
        "the flag column's dtype must be cast to bool before use as a "
        "pandas boolean mask, or .loc[] silently does label-based "
        "selection instead"
    )


def test_table_path_resolution_refuses_to_escape_the_artifact_root() -> None:
    """GUVENLIK_GUARDRAIL_PLANI.md section 9: a published `ArtifactRef.relative_path`
    is an unconstrained `str` (no pattern), and the UI previously joined it
    onto `repo_root` and opened the result with no containment check. It is
    always server-generated today, but "always" is not a security boundary
    -- a future artifact source (e.g. a tool-published table) or a bug could
    set it to something like `../../../../etc/passwd` and the UI would open
    whatever that resolves to. The resolved path must stay inside the
    artifact root, or the read must be refused, not merely attempted-and-
    hopefully-fail.
    """

    root = Path(__file__).resolve().parents[1]
    inside = ui_app._resolve_contained_table_path(
        root, "data/artifacts/artifact_x/v0001/table.csv"
    )
    assert inside is not None
    assert inside == (root / "data" / "artifacts" / "artifact_x" / "v0001" / "table.csv")

    for escape in (
        "../outside.csv",
        "../../../../../../etc/passwd",
        "data/artifacts/../../README.md",
    ):
        assert ui_app._resolve_contained_table_path(root, escape) is None, (
            f"expected {escape!r} to be refused as outside the artifact root"
        )


def test_live_web_smokes_remain_opt_in() -> None:
    marked = Path(__file__).resolve().parents[1] / "tests"
    search = (marked / "test_web_search_backend.py").read_text(encoding="utf-8")
    assert "PEANOTTSMOR_LIVE_SEARCH" in search
    q17 = (marked / "test_q17_web_excel.py").read_text(encoding="utf-8")
    q18 = (marked / "test_q18_web_pdf.py").read_text(encoding="utf-8")
    q19 = (marked / "test_q19_web_ocr.py").read_text(encoding="utf-8")
    assert "PEANOTTSMOR_LIVE_Q17" in q17
    assert "PEANOTTSMOR_LIVE_Q18" in q18
    assert "PEANOTTSMOR_LIVE_OCR" in q19
    assert "PEANOTTSMOR_LIVE_Q19_PUBLIC" in q19
