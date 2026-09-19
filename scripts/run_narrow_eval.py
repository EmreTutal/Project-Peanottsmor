"""Run the locked question set end to end and report what actually happened.

Narrow on purpose. This active set is not a statistical sample, so nothing here
averages a score: each case either reaches its expected disposition or it does
not, and the report names which. A pass rate over so few cases would invite
reading noise as signal.

Two axes are kept apart, because the plan requires it and because conflating
them is the standard way an agent demo overstates itself:

* **routing** — did the model return a parseable decision naming a registered
  script? Only measurable against a live model, so fixture runs report it as
  not measured rather than as a hundred percent.
* **semantic** — did the run end where the question said it should?

The cases to run come from the single current capability matrix. The question
fixture supplies acceptance inputs, while its `scope` field remains a historical
v1 lock and cannot silently activate or deactivate current product behavior.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.analytics.recipes.reconcile_ocr_credit_web import (  # noqa: E402
    PUBLIC_IMAGE_URL as Q19_PUBLIC_IMAGE_URL,
)
from peanottsmor.contracts import (  # noqa: E402
    ActiveArtifactRef,
    ClarificationAnswer,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
    ScriptRef,
)
from peanottsmor.evidence import ArtifactStore  # noqa: E402
from peanottsmor.llm import SelectorOutcome  # noqa: E402
from peanottsmor.orchestration import (  # noqa: E402
    IdentityRateLimiter,
    answer_clarification,
    answer_question,
)

#: All cases in one `run_eval` pass share a single "eval_session" identity
#: (see `run_case` below) so `produced` can chain continuations across them --
#: that is a deliberate, trusted internal measurement tool making many calls
#: quickly, not an interactive user session, so it is exempt from the
#: interactive default (GUVENLIK_GUARDRAIL_PLANI.md section 8) rather than
#: loosening that default for everyone.
_EVAL_RATE_LIMITER = IdentityRateLimiter(max_per_window=1000)
from peanottsmor.scripts.registry import build_registry  # noqa: E402

QUESTION_FIXTURE = ROOT / "tests" / "fixtures" / "agent_questions_v1.json"
CAPABILITY_MATRIX = ROOT / "docs" / "analysis" / "CAPABILITY_MATRIX.json"
DEFAULT_REPORT = ROOT / "runtime" / "logs" / "narrow_eval.json"
Q19_FIXTURE_OCR_TEXT = """BANKACILIK SEKTÖRÜ TOPLAM KREDİ
BDDK Aylık Bülten • Stok değer • Birim: milyon TL
Dönem Toplam kredi (milyon TL)
2025 Aralık 23.122.195
2026 Haziran 26.783.572
Kaynak: BDDK Aylık Bankacılık Sektörü Verileri
"""

#: What a fixture run should decide for each activated case that reaches the selector.
#: Q20 never does — the contradiction is settled before any model call — and
#: Q21 continues the verified Q02 table.
FIXTURE_DECISIONS: dict[str, tuple[str, dict[str, object]]] = {
    "Q01": (
        "analyze_housing_credit_rate",
        {"start_month": "2021-01", "end_month": "2025-12"},
    ),
    "Q02": ("deflate_housing_credit", {"base_month": "2025-12"}),
    "Q05": (
        "analyze_consumer_loan_composition",
        {"start_year": 2021, "end_year": 2025},
    ),
    "Q13": (
        "analyze_province_credit_deposit",
        {"year": 2026, "quarter": 2},
    ),
    "Q14": (
        "analyze_province_real_per_capita_growth",
        {
            "start_year": 2021,
            "start_quarter": 1,
            "end_year": 2026,
            "end_quarter": 2,
        },
    ),
    "Q15": (
        "analyze_province_sector_concentration",
        {
            "start_year": 2021,
            "start_quarter": 1,
            "end_year": 2026,
            "end_quarter": 2,
        },
    ),
    "Q17": (
        "extract_bddk_monthly_web",
        {
            "url": (
                "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar"
                "?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12"
                "&periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534"
            ),
            "required_year": 2024,
            "expected_content_hint": "excel",
        },
    ),
    "Q18": ("analyze_bist_gold_web", {}),
    "Q19": (
        "reconcile_ocr_credit_web",
        {
            "url": Q19_PUBLIC_IMAGE_URL,
            "start_month": "2025-12",
            "end_month": "2026-06",
            "tolerance": "0",
        },
    ),
    "Q21": ("append_mortgaged_sales_share", {}),
}

#: Cases whose answer continues the table an earlier case produced.
CONTINUES: dict[str, str] = {"Q02": "Q01", "Q21": "Q02"}


class _MapTransport:
    def __init__(self, responses: dict[str, tuple[str, bytes]]) -> None:
        self._responses = responses

    def get(self, url: str, **kwargs: object) -> object:
        del kwargs
        from peanottsmor.web.fetch import TransportResponse

        media_type, body = self._responses[url]
        return TransportResponse(
            status=200,
            headers={"Content-Type": media_type},
            body=body,
        )


@dataclass
class _FixtureOcr:
    text: str
    name: str = "narrow-eval-fixture-ocr"

    def extract(self, image_bytes: bytes, *, media_type: str) -> str:
        if not image_bytes.startswith(b"\x89PNG") or media_type != "image/png":
            raise AssertionError("Q19 fixture must remain a PNG image")
        return self.text


@contextmanager
def _fixture_web_sources():
    """Serve committed Q17-Q19 inputs so fixture eval stays offline and keyless."""

    from peanottsmor.analytics.recipes.analyze_bist_gold_web import (
        DEFAULT_LANDING_URL,
        using_fetcher as q18_using_fetcher,
    )
    from peanottsmor.analytics.recipes.extract_bddk_monthly_web import (
        OFFICIAL_BDDK_MONTHLY_EXCEL_URL,
        using_fetcher as q17_using_fetcher,
    )
    from peanottsmor.analytics.recipes.reconcile_ocr_credit_web import (
        using_inputs as q19_using_inputs,
    )
    from peanottsmor.web.fetch import SafeFetcher

    fixtures = ROOT / "tests" / "fixtures" / "web"
    q17 = {
        OFFICIAL_BDDK_MONTHLY_EXCEL_URL: (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            (fixtures / "q17_bddk_monthly_stock.xlsx").read_bytes(),
        )
    }
    landing = DEFAULT_LANDING_URL
    pdf_url = "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf"
    q18 = {
        landing: ("text/html", (fixtures / "q18_kmp_landing.html").read_bytes()),
        pdf_url: ("application/pdf", (fixtures / "q18_kmp_au_official.pdf").read_bytes()),
    }
    q19 = {
        Q19_PUBLIC_IMAGE_URL: (
            "image/png",
            (fixtures / "q19_total_credit.png").read_bytes(),
        )
    }
    q17_fetcher = SafeFetcher(
        transport=_MapTransport(q17),
        test_allowed_urls=frozenset(q17),
    )
    q18_fetcher = SafeFetcher(
        transport=_MapTransport(q18),
        test_allowed_urls=frozenset(q18),
    )
    with (
        q17_using_fetcher(q17_fetcher),
        q18_using_fetcher(q18_fetcher),
        q19_using_inputs(_MapTransport(q19), _FixtureOcr(Q19_FIXTURE_OCR_TEXT)),
    ):
        yield


class _FixtureSelector:
    """Returns one prepared decision. Complains if asked for another."""

    def __init__(self, decision: SelectorOutcome | None) -> None:
        self._decision = decision
        self.calls = 0

    def select(self, request, descriptors, active_metadata):
        self.calls += 1
        if self._decision is None:
            raise AssertionError("bu vaka için hazırlanmış bir seçim yok")
        return self._decision


@dataclass
class CaseOutcome:
    case_id: str
    expected: str
    observed: str
    semantic_ok: bool
    routing: str
    error_code: str | None
    duration_ms: int
    note: str = ""

    def as_json(self, question_sha256: str) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "question_sha256": question_sha256,
            "expected": self.expected,
            "observed": self.observed,
            "semantic_ok": self.semantic_ok,
            "routing": self.routing,
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
            "note": self.note,
        }


def evaluation_cases(case_ids: tuple[str, ...] | None = None) -> list[dict]:
    suite = json.loads(QUESTION_FIXTURE.read_text(encoding="utf-8"))
    if case_ids is not None:
        requested = set(case_ids)
        known = {case["id"] for case in suite["cases"]}
        unknown = requested - known
        if unknown:
            raise ValueError(f"bilinmeyen değerlendirme vakaları: {sorted(unknown)}")
        return [case for case in suite["cases"] if case["id"] in requested]

    matrix = json.loads(CAPABILITY_MATRIX.read_text(encoding="utf-8"))
    active_ids = {
        question["id"]
        for question in matrix["questions"]
        if question["status"] in {"supported", "guardrail"}
    }
    return [case for case in suite["cases"] if case["id"] in active_ids]


def _question_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _decision(case_id: str) -> SelectorOutcome | None:
    entry = FIXTURE_DECISIONS.get(case_id)
    if entry is None:
        return None
    script_id, arguments = entry
    return SelectorOutcome(
        ExecuteSelection(
            decision="execute",
            script_ref=ScriptRef(script_id=script_id, version="1.0.0"),
            arguments=arguments,
        )
    )


def _observed_disposition(answer) -> str:
    if answer.status is ExecutionStatus.OK and not answer.error_code:
        return "answer"
    if answer.error_code == "clarification_required":
        return "clarify"
    if answer.error_code in {"data_limitation", "data_limitation_stock_flow"}:
        return "data_limitation"
    return f"error:{answer.error_code}"


def _semantic_ok(expected: str, observed: str) -> bool:
    if expected == "answer_or_data_limitation":
        return observed in {"answer", "data_limitation"}
    return observed == expected


def _routing_verdict(live: bool, answer) -> str:
    """Say whether the model's decision was usable, or that we did not measure.

    A fixture run hands the runtime a decision we wrote, so calling that a
    routing success would be measuring our own test data.
    """
    if not live:
        return "not_measured"
    if answer.error_code == "selector_unavailable":
        return "transport_error"
    if answer.error_code in {
        "selection_invalid",
        "unsupported_question",
        "script_not_registered",
        "arguments_invalid",
    }:
        return "failed"
    return "ok"


def _run_clarification_case(
    case: dict, *, selector, store: ArtifactStore, database: Path, live: bool
) -> CaseOutcome:
    """Q20: ask first, then stop on a stated data limitation."""
    started = time.perf_counter()
    asked = answer_question(
        QuestionRequest(question_tr=case["question_tr"]),
        selector=selector,
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        run_id=f"eval_{case['id']}",
        session_id=f"eval_session_{case['id']}",
        command_id=f"eval_ask_{case['id']}",
        database_path=database,
        rate_limiter=_EVAL_RATE_LIMITER,
    )
    if asked.clarification is None:
        return CaseOutcome(
            case_id=case["id"],
            expected=case["expected_disposition"],
            observed=_observed_disposition(asked),
            semantic_ok=False,
            routing=_routing_verdict(live, asked),
            error_code=asked.error_code,
            duration_ms=int((time.perf_counter() - started) * 1000),
            note="netleştirme sorulmadı",
        )

    resumed = answer_clarification(
        ClarificationAnswer(
            clarification_id=asked.clarification.clarification_id,
            resume_token=asked.clarification.resume_token,
            selected_choice_id=asked.clarification.choices[0].choice_id,
        ),
        run_id=asked.run_id,
        session_id=f"eval_session_{case['id']}",
        command_id=f"eval_answer_{case['id']}",
        repo_root=ROOT,
        database_path=database,
    )
    observed = (
        "clarify_then_data_limitation"
        if _observed_disposition(resumed) == "data_limitation"
        else _observed_disposition(resumed)
    )
    return CaseOutcome(
        case_id=case["id"],
        expected=case["expected_disposition"],
        observed=observed,
        semantic_ok=observed == case["expected_disposition"],
        # The contradiction is read from the question text, so no decision was
        # ever asked of the model. Reporting routing as "ok" here would claim a
        # measurement that never happened.
        routing="not_measured",
        error_code=resumed.error_code,
        duration_ms=int((time.perf_counter() - started) * 1000),
        note="seçim sonrası kayıtlı veri hattı yok",
    )


def run_case(
    case: dict,
    *,
    selector_factory,
    store: ArtifactStore,
    database: Path,
    live: bool,
    produced: dict[str, ActiveArtifactRef],
) -> CaseOutcome:
    case_id = case["id"]
    expected = case["expected_disposition"]

    if "clarification" in case["required_outputs"]:
        return _run_clarification_case(
            case,
            selector=selector_factory(case_id),
            store=store,
            database=database,
            live=live,
        )

    # A locked question with no registered recipe is not a wrong answer; it is
    # work that has not been done, and the report says so in its own words.
    # This holds in live mode too: sending it to the model would spend quota to
    # be told what the registry already knows, and the honest `unsupported`
    # reply would then be scored as a routing failure.
    if case_id not in FIXTURE_DECISIONS:
        return CaseOutcome(
            case_id=case_id,
            expected=expected,
            observed="not_implemented",
            semantic_ok=False,
            routing="not_measured",
            error_code=None,
            duration_ms=0,
            note="kilitli kapsamda ama kayıtlı recipe yok",
        )

    parent = produced.get(CONTINUES.get(case_id, ""))
    started = time.perf_counter()
    answer = answer_question(
        QuestionRequest(question_tr=case["question_tr"], active_artifact=parent),
        selector=selector_factory(case_id),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        run_id=f"eval_{case_id}",
        session_id="eval_session",
        command_id=f"eval_{case_id}",
        database_path=database,
        rate_limiter=_EVAL_RATE_LIMITER,
    )
    duration_ms = int((time.perf_counter() - started) * 1000)
    observed = _observed_disposition(answer)

    table = next((ref for ref in answer.artifacts if ref.kind == "table"), None)
    if table is not None:
        produced[case_id] = ActiveArtifactRef(
            artifact_id=table.artifact_id, version=table.version
        )
    return CaseOutcome(
        case_id=case_id,
        expected=expected,
        observed=observed,
        semantic_ok=_semantic_ok(expected, observed),
        routing=_routing_verdict(live, answer),
        error_code=answer.error_code,
        duration_ms=duration_ms,
    )


def run_eval(
    *,
    live: bool,
    workspace: Path,
    case_ids: tuple[str, ...] | None = None,
) -> dict[str, object]:
    """Run active cases, or explicitly selected cases, in fixture order."""

    store = ArtifactStore(
        ROOT, artifact_root=workspace / "artifacts", temp_root=workspace / "tmp"
    )
    database = workspace / "orchestrator.sqlite3"

    if live:
        from peanottsmor.config import Settings
        from peanottsmor.llm import MiaSelector

        live_selector = MiaSelector(Settings.from_env())

        def selector_factory(case_id: str):
            return live_selector

    else:

        def selector_factory(case_id: str):
            return _FixtureSelector(_decision(case_id))

    produced: dict[str, ActiveArtifactRef] = {}
    cases = evaluation_cases(case_ids)
    stack = ExitStack()
    if not live:
        stack.enter_context(_fixture_web_sources())
    with stack:
        outcomes = [
            run_case(
                case,
                selector_factory=selector_factory,
                store=store,
                database=database,
                live=live,
                produced=produced,
            )
            for case in cases
        ]

    by_id = {case["id"]: case for case in cases}
    return {
        "suite_id": "agent_questions_v1",
        "mode": "live" if live else "fixture",
        "selection_scope": (
            "capability_matrix" if case_ids is None else "explicit_case"
        ),
        "requested_case_ids": list(case_ids or ()),
        "locked_case_count": sum(case.get("scope") == "locked_v1" for case in cases),
        "active_case_count": len(cases),
        "semantic_passed": sum(1 for outcome in outcomes if outcome.semantic_ok),
        "not_implemented": [
            outcome.case_id
            for outcome in outcomes
            if outcome.observed == "not_implemented"
        ],
        # Routing is only meaningful against a real model; saying so beats
        # printing a number that measures our own fixture.
        "routing_measured": live,
        "cases": [
            outcome.as_json(_question_sha256(by_id[outcome.case_id]["question_tr"]))
            for outcome in outcomes
        ],
    }


def _print_summary(report: dict[str, object]) -> None:
    cases: list[dict] = report["cases"]  # type: ignore[assignment]
    print(
        f"mod: {report['mode']} | aktif vaka: {report['active_case_count']} "
        f"(v1 kilidi: {report['locked_case_count']})"
    )
    for case in cases:
        mark = "OK  " if case["semantic_ok"] else "FAIL"
        note = f"  ({case['note']})" if case["note"] else ""
        print(
            f"  {mark} {case['case_id']}: beklenen={case['expected']} "
            f"gözlenen={case['observed']} routing={case['routing']} "
            f"{case['duration_ms']}ms{note}"
        )
    print(
        f"semantik geçen: {report['semantic_passed']}/{report['active_case_count']}"
        + ("" if report["routing_measured"] else " | routing ölçülmedi (fixture)")
    )
    missing: list[str] = report["not_implemented"]  # type: ignore[assignment]
    if missing:
        print("uygulanmamış: " + ", ".join(missing))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selector", choices=("fixture", "live"), default="fixture")
    parser.add_argument(
        "--case",
        action="append",
        dest="case_ids",
        help=(
            "Yalnız belirtilen fixture vakasını çalıştırır; capability durumunu "
            "değiştirmez. Tekrarlanabilir."
        ),
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    temp_root = ROOT / "runtime" / "tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="narrow_eval_", dir=temp_root) as directory:
        report = run_eval(
            live=args.selector == "live",
            workspace=Path(directory),
            case_ids=tuple(args.case_ids) if args.case_ids else None,
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _print_summary(report)
    print(f"rapor: {args.out}")
    # Not-implemented cases are a scope fact, not a regression, so they do not
    # fail the run; a case that reached the wrong disposition does.
    cases: list[dict] = report["cases"]  # type: ignore[assignment]
    regressions = [
        case
        for case in cases
        if not case["semantic_ok"] and case["observed"] != "not_implemented"
    ]
    return 1 if regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())
