"""T03: run the real Kloudeks/Qwen planner against the acceptance scenarios
Goal_Uygulama_Plani.md names for live testing -- G01-G04, G07, G08, G11-G15,
G19, three natural-language phrasings each -- and record a machine-readable
metrics report per run.

This is the live counterpart `scripts/evaluate_agent.py`'s own docstring
says must exist separately: that script is offline-only and hardcodes
`live_status="not_run"`; this one only runs when explicitly opted in and
always writes `live_status="ran"`. Neither file overwrites the other's
output directory.

Guardrails this script does NOT add, because the model must plan freely
(T03: "Modelin önüne beklenen araç sırası veya SQL koyma"):
* no scripted tool sequence -- the real `MiaAgentPlanner` decides every step;
* no pre-built oracle for document/OCR scenarios (G12/G13/G14) -- T03 asks
  for those to be checked by hand against the source, not automated;
* no new verification layer -- every analytics/SQL claim a scenario reaches
  is already independently recomputed and checked by `verification/`
  before it can become part of an answer, so this script only observes and
  records what the existing production path actually did.

Opt-in: set `PEANOTTSMOR_LIVE_MODEL=1`. Requires `MIA_API_KEY` (real
Kloudeks credential) in the environment/`.env`; `WEB_SEARCH_BACKEND=searxng`
+ `SEARXNG_BASE_URL` for the search-dependent scenarios (G11); no live EVDS
access is required by any of the twelve scenarios below (all read
already-registered lakehouse series, real document URLs, or a synthetic
health-only fixture -- never a live EVDS fetch).

Usage:
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py --dry-run
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py --only G01:1
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py

T04.0 catalog-binding group: one question per reviewed phrase in
`tests/fixtures/catalog_phrases_v1.json`, recording the turns until the first
successful `lakehouse` read and whether the series read match the labels:
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py --group catalog_binding
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py --group catalog_binding --only S01

Demo chain group: the opening-speech follow-up sequence asked turn by turn in
ONE session, each turn seeing the previous turns (`AgentConversationState`),
exactly as the Streamlit surface runs it. Every turn is recorded; OK answers
still need the hand review T03 asks for:
    PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_live.py --group demo_chain
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from peanottsmor.agent.contracts import AgentAction, AgentBudget, AnswerAgentAction, TOOL_ACTION_NAMES
from peanottsmor.agent.loop import AgentRunResult, run_agent
from peanottsmor.agent.narration import AnswerNarrator, MiaAnswerNarrator
from peanottsmor.agent.planner import AgentPlanner, MiaAgentPlanner, PlannerUnavailableError
from peanottsmor.agent.runtime import ToolRuntime, build_tool_runtime, load_agent_budget
from peanottsmor.catalog.session import clear_session, session_scope
from peanottsmor.catalog.evaluation import PhraseCase, PhraseSuite
from peanottsmor.config import Settings
from peanottsmor.contracts import ActiveArtifactRef, ArtifactRef
from peanottsmor.evidence import ArtifactStore
from peanottsmor.validation.dataset import file_sha256
from peanottsmor.web.artifacts import load_web_document

ROOT = Path(__file__).resolve().parents[1]
LIVE_OPT_IN_VAR = "PEANOTTSMOR_LIVE_MODEL"
OUTPUT_DIR = ROOT / "runtime" / "evaluations" / "live"


# ---------------------------------------------------------------------------
# Scenario registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiveScenario:
    scenario_id: str
    behavior_tr: str
    #: Three phrasings for the G scenarios; one for a catalog-binding case.
    questions: tuple[str, ...]
    #: When set, the run uses a repo root other than ROOT (G19's synthetic
    #: health-only catalog -- built fresh per invocation, see
    #: `_health_fixture_root`).
    repo_root_factory: Callable[[], Path] | None = None


def _health_fixture_root() -> Path:
    """The same finance-free synthetic catalog `tests/agent/test_domain_independence.py`
    builds, materialised on disk for a live run instead of a temp dir a test
    tears down immediately. Reusing that test's exact shape -- one health
    series, no `config/domains/finance/`, no bddk/evds/tcmb source -- keeps
    G19's live run and its offline regression test provably the same fixture.
    """

    root = Path(tempfile.mkdtemp(prefix="peanottsmor-t03-health-"))
    (root / "config" / "policy").mkdir(parents=True)
    shutil.copy(
        ROOT / "config" / "policy" / "frequency.v1.json",
        root / "config" / "policy" / "frequency.v1.json",
    )
    (root / "config" / "catalog").mkdir(parents=True)
    (root / "config" / "catalog" / "sources.json").write_text(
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
    (root / "config" / "domains" / "health").mkdir(parents=True)
    (root / "config" / "domains" / "health" / "column_semantics.json").write_text(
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
    months = [f"2021-{m:02d}" if m <= 12 else f"2022-{m - 12:02d}" for m in range(1, 25)]
    admissions = [
        980, 1010, 995, 1020, 990, 1005, 1015, 1000, 985, 1010, 995, 1800,
        1000, 990, 1005, 1015, 995, 1010, 1000, 985, 1005, 995, 1010, 1000,
    ]
    data_dir = root / "data" / "health"
    data_dir.mkdir(parents=True)
    dataset_path = data_dir / "hospital_admissions_monthly.csv"
    with dataset_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["month", "admissions_count"])
        for month, value in zip(months, admissions):
            writer.writerow([month, value])
    (data_dir / "CHECKSUMS.sha256").write_text(
        f"{file_sha256(dataset_path)}  data/health/hospital_admissions_monthly.csv\n",
        encoding="utf-8",
    )
    catalog_dir = root / "data" / "catalog"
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
    with (catalog_dir / "health_registry.csv").open("w", encoding="utf-8", newline="") as handle:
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
                "health.hospital_admissions.monthly", "health_ministry", "HOSP001",
                "Aylik hastane yatan hasta sayisi", "monthly", "count", "flow",
                "as_is", "ready", "2021-01", "2022-12", "authoritative",
                "https://example.invalid/saglik", "",
            ]
        )
    with (catalog_dir / "series_bindings.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            ["series_id", "dataset_id", "column", "recompute_dataset_id", "recompute_column", "notes"]
        )
        writer.writerow(
            [
                "health.hospital_admissions.monthly", "health.hospital_admissions_monthly",
                "admissions_count", "", "", "",
            ]
        )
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
                "health.hospital_admissions_monthly", "data/health/hospital_admissions_monthly.csv",
                "series", "iso_month", "month", "monthly", "", "",
            ]
        )
    return root


SCENARIOS: tuple[LiveScenario, ...] = (
    LiveScenario(
        "G01", "Salt tablo fetch -> kapsam -> answer; gereksiz compute yok",
        (
            "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam "
            "konut kredisi bakiyesini ve konut kredisi faiz oranını aylık tek "
            "tabloda göster.",
            "Konut kredisi bakiyesi ile konut kredisi faiz oranını 2021-01 ile "
            "2025-12 arası için tek bir aylık tabloda birleştirir misin?",
            "Türkiye'de 2021'den 2025 sonuna kadar aylık konut kredisi tutarı "
            "ve faiz oranı ne oldu, tek tablo hâlinde ver.",
        ),
    ),
    LiveScenario(
        "G02", "SQL koşul/sayım; sonuç araçtan, null ayrı",
        (
            "2021 Ocak-2025 Aralık arasındaki konut kredisi ve faiz oranı "
            "tablosunda, faizin düştüğü aylarda kredi bakiyesinin nasıl "
            "değiştiğini incele ve faiz düşmesine rağmen bakiyenin "
            "artmadığı ay sayısını hesapla.",
            "Aynı dönemde faiz bir önceki aya göre düştüğü hâlde konut "
            "kredisi bakiyesinin yükselmediği kaç ay var, SQL ile say.",
            "Faiz düşüşüyle kredi artışının uyuşmadığı ayların sayısını "
            "2021-2025 konut kredisi/faiz tablosundan çıkar.",
        ),
    ),
    LiveScenario(
        "G03", "TÜFE append->deflate; eski değerler korunur",
        (
            "Bu konut kredisi ve faiz tablosunu bozmadan yalnızca konut "
            "kredisi tutarını TÜFE ile 2025 Aralık fiyatlarına göre reel "
            "hâle getir. Nominal sütun kalsın, yanına reel sütun ekle.",
            "Mevcut tabloya dokunmadan konut kredisi tutarının enflasyondan "
            "arındırılmış (reel) hâlini yeni bir sütun olarak ekler misin?",
            "Konut kredisi rakamlarını TÜFE ile reelleştir ama tablodaki "
            "eski sütunları silme, üzerine ekle.",
        ),
    ),
    LiveScenario(
        "G04", "Reel tablo üzerine KFE; önceki türetilmiş kolonlar korunur",
        (
            "Aynı tabloya aylık Konut Fiyat Endeksini yeni bir sütun olarak "
            "ekle; önceki reel kredi sütununu koru.",
            "Reel konut kredisi sütununu sildirmeden tabloya Konut Fiyat "
            "Endeksi'ni de ekleyebilir misin?",
            "Şimdi de aynı çalışma tablosuna KFE'yi ekle, daha önce eklediğin "
            "reel sütun dursun.",
        ),
    ),
    LiveScenario(
        "G07", "Eksik kaynak -> alternatif kaynakla replan; talep silinmez",
        (
            "2021 Ocak-2025 Aralık arasında Türkiye'deki toplam tüketici "
            "kredileri bakiyesini aylık tablo hâlinde göster (kredi kartları "
            "hariç, yalnız nakdi tüketici kredileri).",
            "Kredi kartı bakiyelerini dışarıda tutarak yalnız tüketici "
            "kredilerinin 2021-2025 aylık seyrini tablo yap.",
            "Bana 2021'den 2025 sonuna kadar aylık tüketici kredisi "
            "(kredi kartı olmadan) tablosu çıkar.",
        ),
    ),
    LiveScenario(
        "G08", "Hatalı SQL/kolon -> gözlem -> düzeltilmiş gerçek çağrı",
        (
            "2021 Ocak-2026 Haziran arasında bankacılık sektörünün toplam "
            "kredi, toplam mevduat ve kredi/mevduat oranını aylık hesapla; "
            "oranın en yüksek ve en düşük olduğu ayları da belirt.",
            "Toplam kredi ve toplam mevduatı aylık getirip kredi/mevduat "
            "oranını SQL ile hesapla, en uç iki ayı söyle.",
            "2021-2026 için kredi/mevduat oranının aylık serisini çıkar ve "
            "hangi ayda en yüksek hangi ayda en düşük olduğunu bul.",
        ),
    ),
    LiveScenario(
        "G11", "Search -> fetch -> excerpt; kaynaklı nitel cevap",
        (
            "BIST 100 endeksinin neyi ölçtüğünü ve hangi payları kapsadığını "
            "web'de araştır; güvenilir bir kaynaktan alıntı yaparak kısaca açıkla.",
            "Borsa İstanbul'un BIST 100 endeksi nasıl tanımlanıyor? Web'de bir "
            "kaynak bul, oku ve kaynağını göstererek özetle.",
            "BIST 100 endeksinin kapsamı ve hesaplama esasları hakkında resmî "
            "bir web kaynağı ara ve alıntılarla nitel bir özet ver.",
        ),
    ),
    LiveScenario(
        "G12", "CSV/XLSX/HTML tablo -> SQL/join -> gerçek hesap",
        (
            "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar"
            "?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12&periyot=1"
            "&paraBirimi=TL&taraf=10001&kalemSutun=1534 adresindeki BDDK Aylık "
            "Bülten Excel dosyasından 2024 yılı aylık konut kredisi "
            "değerlerini çıkar ve her ay yeni kullandırılan konut kredisi "
            "tutarını hesapla.",
            "Bu BDDK Excel bağlantısındaki 2024 konut kredisi verisini "
            "indirip aylık yeni kullandırım tutarını hesaplar mısın? "
            "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar"
            "?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12&periyot=1"
            "&paraBirimi=TL&taraf=10001&kalemSutun=1534",
            "Şu linkteki BDDK Excel tablosundan 2024 aylık konut kredisi "
            "artışını çıkar: https://www.bddk.org.tr/BultenAylik/tr/Home/"
            "GelismisExceleAktar?baslangicYil=2024&baslangicAy=1&bitisYil=2024"
            "&bitisAy=12&periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534",
        ),
    ),
    LiveScenario(
        "G13", "Koordinatsız okunabilir OCR kullanılabilir; belirsiz hücre etkisi taşınır",
        (
            "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/"
            "main/q19_total_credit.png adresindeki görselden 2025 Aralık ve "
            "2026 Haziran toplam kredi değerlerini oku, yüzde değişimi hesapla "
            "ve aynı değerleri lakehouse'taki BDDK aylık serisiyle karşılaştır. "
            "Görsel okunamıyorsa veya değerler uyuşmuyorsa bunu açıkça raporla.",
            "Şu görseldeki iki toplam kredi rakamını OCR ile oku ve aradaki "
            "yüzde değişimi hesapla: https://raw.githubusercontent.com/"
            "EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png",
            "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/"
            "main/q19_total_credit.png adresindeki görselden 2025-12 ve 2026-06 "
            "toplam kredi değerlerini çıkar, gerçek lakehouse verisiyle uyumlu mu bak.",
        ),
    ),
    LiveScenario(
        "G14", "Landing page'deki gerçek link -> PDF; yasak hedef reddedilir",
        (
            "https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/"
            "piyasa-verileri adresindeki en güncel Altın İşlemleri PDF'inden "
            "rapor dönemini, toplam işlem miktarını ve toplam işlem hacmini çıkar.",
            "Bu sayfadaki Altın İşlemleri PDF'ini bulup rapor dönemi ile "
            "toplam işlem hacmini çıkarır mısın? https://www.borsaistanbul.com/"
            "veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri",
            "https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/"
            "piyasa-verileri sayfasındaki Altın İşlemleri raporunun linkini bulup "
            "içindeki toplam işlem miktarını söyle.",
        ),
    ),
    LiveScenario(
        "G15", "Mevcut anomaly/change/Granger ve Pearson/Spearman; nedensellik abartılmaz",
        (
            "2024 Temmuz-2026 Haziran arasında toplam kredi ve mevduatın "
            "haftalık değişimlerinde olağandışı hareketleri bul.",
            "Haftalık toplam kredi ve mevduat verisinde 2024 ortasından "
            "2026 ortasına kadar aykırı hareket var mı, tespit et.",
            "2024-07 ile 2026-06 arası haftalık kredi/mevduat serisinde "
            "anomali tara.",
        ),
    ),
    LiveScenario(
        "G19", "Finans paketi olmadan sağlık fixture'ında aynı genel araçlar",
        (
            "2021 Ocak-2022 Aralık arasında aylık hastane yatan hasta "
            "sayısında olağandışı bir dönem var mı, bul.",
            "Aylık hastane yatış sayılarını 2021-2022 için getir ve "
            "anormal bir ay olup olmadığına bak.",
            "2021-01 ile 2022-12 arası hastane yatan hasta sayısı "
            "verisinde aykırı ay tespit et.",
        ),
        repo_root_factory=_health_fixture_root,
    ),
)


# ---------------------------------------------------------------------------
# Catalog-binding group (T04.0): turns until the planner reads a series
# ---------------------------------------------------------------------------

#: The reviewed phrase set; the live questions are built from it so the labels
#: a run is judged by and the phrase it was asked about cannot drift apart.
CATALOG_PHRASES = ROOT / "tests" / "fixtures" / "catalog_phrases_v1.json"
CATALOG_BINDING_DIR = OUTPUT_DIR / "catalog_binding"
_BINDING_QUESTION_TR = "2021 Ocak-2025 Aralık arasında aylık {phrase} verisini tablo olarak göster."


def catalog_binding_scenarios(suite: PhraseSuite) -> tuple[LiveScenario, ...]:
    return tuple(
        LiveScenario(
            f"CB_{case.id}",
            f"Seri bağlama ({case.category}): {case.phrase}",
            (_BINDING_QUESTION_TR.format(phrase=case.phrase),),
        )
        for case in suite.cases
    )


def _series_read(record: dict[str, Any]) -> set[str]:
    """Registered series behind the table columns a run published.

    A lakehouse table carries no `evidence.json`; its columns are named from
    the series ids (`column_name`), and `series_id_for` is the registered
    inverse. Evidence ids are still read when a table does carry them.
    """

    from peanottsmor.analytics.column_semantics import series_id_for

    found: set[str] = set()
    for artifact in record.get("artifacts") or []:
        evidence = artifact.get("evidence") or {}
        found.update(str(item) for item in evidence.get("series_ids") or ())
        if (artifact.get("ref") or {}).get("kind") != "table":
            continue
        for column in artifact.get("columns") or ():
            series_id = series_id_for(str(column), repo_root=ROOT)
            if series_id is not None:
                found.add(series_id)
    return found


def binding_outcome(record: dict[str, Any], case: PhraseCase) -> dict[str, Any]:
    """How many turns the planner took to read a series, and whether it was right.

    The turn is the step index of the first successful `lakehouse` read. Which
    series were read comes from the table artifacts' own evidence -- what was
    actually fetched, not what the model said it would fetch.
    """

    transcript = record.get("transcript") or []
    first_read = next(
        (
            observation
            for observation in transcript
            if observation["action"] == "lakehouse" and observation["status"] == "ok"
        ),
        None,
    )
    turns = first_read["step_index"] if first_read else None
    searches = sum(
        1
        for observation in transcript
        if observation["action"] == "catalog"
        and (turns is None or observation["step_index"] < turns)
    )
    bound = sorted(_series_read(record))
    if case.category in ("series", "acceptable_series"):
        correct = bool(set(bound) & set(case.expected))
    elif case.category == "multi_series":
        correct = set(case.expected) <= set(bound)
    elif case.category == "derived":
        correct = set(case.components) <= set(bound)
    else:
        correct = not bound and record.get("final_error_code") == "no_matching_data"
    return {
        "case_id": case.id,
        "category": case.category,
        "turns_to_binding": turns,
        "catalog_searches_before_binding": searches,
        "bound_series_ids": bound,
        "correct": correct,
    }


def _summarize_binding(records: list[dict[str, Any]]) -> dict[str, Any]:
    ran = [r for r in records if r["live_status"] == "ran"]
    outcomes = [r["binding"] for r in ran]
    turns = sorted(o["turns_to_binding"] for o in outcomes if o["turns_to_binding"] is not None)
    by_category: dict[str, dict[str, int]] = {}
    for outcome in outcomes:
        bucket = by_category.setdefault(outcome["category"], {"ran": 0, "correct": 0, "bound": 0})
        bucket["ran"] += 1
        bucket["correct"] += outcome["correct"]
        bucket["bound"] += outcome["turns_to_binding"] is not None
    return {
        "format_version": 1,
        "commits": sorted({r["commit"] for r in records if r.get("commit")}),
        "cases_attempted": len(records),
        "cases_ran": len(ran),
        "correct": sum(o["correct"] for o in outcomes),
        "bound": len(turns),
        "turns_to_binding_median": statistics.median(turns) if turns else None,
        "turns_to_binding_max": turns[-1] if turns else None,
        "by_category": by_category,
    }


# ---------------------------------------------------------------------------
# Metrics-tracking planner wrapper (production planner.py is untouched)
# ---------------------------------------------------------------------------


class _MetricsPlanner(MiaAgentPlanner):
    """`MiaAgentPlanner`, instrumented. Every method it overrides calls
    `super()` and changes nothing about what is sent or returned -- only
    what is counted alongside it."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.calls = 0
        self.total_call_ms = 0.0
        self.total_context_bytes = 0
        self.repairs_attempted = 0
        self.repairs_succeeded = 0
        self.responses: list[str] = []
        #: One entry per model call (TICKET-PERF-002): tokens, wall clock,
        #: finish reason and which action kind the reply turned out to be.
        self.call_stats: list[dict[str, Any]] = []

    def _call(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        self.calls += 1
        context_bytes = sum(len(m["content"].encode("utf-8")) for m in messages)
        self.total_context_bytes += context_bytes
        started = time.perf_counter()
        try:
            response = super()._call(messages, **kwargs)
            self.responses.append(response)
            stats: dict[str, Any] = dict(self.last_call.as_dict()) if self.last_call else {}
            stats.update(
                {
                    "call_index": self.calls,
                    "context_bytes": context_bytes,
                    "response_kind": _response_kind(response),
                }
            )
            self.call_stats.append(stats)
            return response
        finally:
            self.total_call_ms += (time.perf_counter() - started) * 1000.0

    def _repair_format(self, raw: str, schema: dict[str, object]) -> str:
        self.repairs_attempted += 1
        result = super()._repair_format(raw, schema)
        self.repairs_succeeded += 1
        return result


def _response_kind(raw: str) -> str:
    """Which action a planner reply carried, for grouping call statistics by
    turn type; "unparsed" when the reply was not a JSON object."""

    try:
        payload = json.loads(raw)
    except ValueError:
        return "unparsed"
    if not isinstance(payload, dict):
        return "unparsed"
    inner = payload.get("action")
    if isinstance(inner, dict):
        inner = inner.get("action")
    return str(inner) if isinstance(inner, str) else "unparsed"


class _MetricsNarrator(MiaAnswerNarrator):
    """`MiaAnswerNarrator`, timed. Sends and returns exactly what the parent
    does; only records how long the narration call took and what it cost."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.calls = 0
        self.total_ms = 0.0
        self.call_stats: list[dict[str, Any]] = []

    def narrate(self, *, question_tr: str, verified_text: str) -> str:
        self.calls += 1
        started = time.perf_counter()
        try:
            return super().narrate(question_tr=question_tr, verified_text=verified_text)
        finally:
            self.total_ms += (time.perf_counter() - started) * 1000.0
            if self.last_call is not None:
                self.call_stats.append(dict(self.last_call.as_dict()))


class _ImmediateStopPlanner:
    """`--dry-run` planner: answers nothing, makes zero live calls. Only
    proves the harness (Settings, ToolRuntime, ArtifactStore, JSON write)
    wires together before any real Kloudeks quota is spent."""

    def plan(self, **_: object) -> AgentAction:
        return AnswerAgentAction(thought_tr="dry-run", goal_tr="dry-run")


# ---------------------------------------------------------------------------
# Running one scenario/variation and recording it
# ---------------------------------------------------------------------------


def _git_commit() -> str | None:
    """HEAD, plus a digest of uncommitted changes when the tree is dirty.

    Records produced from different uncommitted states must not summarise as
    one version, so the digest covers the tracked diff and untracked files.
    """

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        )

    try:
        head = git("rev-parse", "HEAD").strip()
        status = git("status", "--porcelain", "--untracked-files=all")
        if not status.strip():
            return head
        digest = hashlib.sha256()
        digest.update(git("diff", "HEAD", "--binary").encode("utf-8"))
        for line in sorted(status.splitlines()):
            digest.update(line.encode("utf-8"))
            if line.startswith("??"):
                path = ROOT / line[3:]
                if path.is_file():
                    digest.update(path.read_bytes())
        return f"{head}+dirty.{digest.hexdigest()[:12]}"
    except (OSError, subprocess.CalledProcessError):
        return None


def _json_error_codes(transcript) -> list[str]:
    """Same detection `scripts/evaluate_agent.py::evaluation_record` uses."""

    return [
        observation.error_code
        for observation in transcript
        if observation.error_code
        and (observation.error_code == "action_invalid" or observation.error_code.startswith("json_"))
    ]


def _artifact_snapshots(
    store: ArtifactStore, artifacts: list[ArtifactRef]
) -> list[dict[str, Any]]:
    """Keep enough bounded evidence for T03 correctness/source review.

    Live runs intentionally use a temporary artifact store.  Counts and a
    terminal ``OK`` status are not enough to check the plan's real-source
    requirements after that store is removed, so the evaluation record keeps
    small table/document previews and the verification metadata alongside the
    immutable refs.  Runtime evaluation files remain git-ignored.
    """

    snapshots: list[dict[str, Any]] = []
    for artifact in artifacts:
        snapshot: dict[str, Any] = {"ref": artifact.model_dump(mode="json")}
        try:
            if artifact.kind == "table":
                loaded = store.load(
                    ActiveArtifactRef(
                        artifact_id=artifact.artifact_id,
                        version=artifact.version,
                    )
                )
                snapshot.update(
                    {
                        "columns": list(loaded.columns),
                        "row_count": len(loaded.rows),
                        "rows": [dict(row) for row in loaded.rows[:20]],
                        "evidence": loaded.evidence,
                    }
                )
            elif artifact.kind == "document":
                document = load_web_document(store, artifact)
                snapshot.update(
                    {
                        "source_url": str(document.source.url),
                        "document_kind": document.parsed.kind,
                        "text_preview": document.parsed.text[:12000],
                        "tables": [
                            {
                                "name": table.name,
                                "row_count": len(table.rows),
                                "preview": [
                                    [str(cell.value or "")[:240] for cell in row]
                                    for row in table.rows[:10]
                                ],
                            }
                            for table in document.parsed.tables[:10]
                        ],
                        "links": list(document.parsed.links[:50]),
                    }
                )
        except Exception as exc:
            snapshot["snapshot_error"] = f"{type(exc).__name__}: {exc}"
        snapshots.append(snapshot)
    return snapshots


def run_one(
    scenario: LiveScenario,
    variation_index: int,
    question: str,
    *,
    settings: Settings,
    dry_run: bool,
    commit: str | None,
    label: str | None = None,
) -> dict[str, Any]:
    repo_root = scenario.repo_root_factory() if scenario.repo_root_factory else settings.repo_root
    run_settings = settings if repo_root == settings.repo_root else replace(settings, repo_root=repo_root)

    with tempfile.TemporaryDirectory(prefix="peanottsmor-t03-live-") as workspace:
        store = ArtifactStore(
            repo_root, artifact_root=Path(workspace) / "artifacts", temp_root=Path(workspace) / "tmp"
        )
        run_id = f"t03_{scenario.scenario_id}_v{variation_index}_{uuid.uuid4().hex[:8]}"
        # External data a scenario ingests lands in a throwaway session area,
        # never in the core lakehouse (Goal.md §3); it is deleted afterwards.
        session_id = f"s_{run_id.lower()}"
        budget: AgentBudget = load_agent_budget(repo_root)

        narrator: AnswerNarrator | None = None
        if dry_run:
            planner: AgentPlanner = _ImmediateStopPlanner()
        else:
            planner = _MetricsPlanner(run_settings)
            # The UI narrates every answer (`ui/app.py`), so a live record
            # that skipped narration hid the seconds it costs.
            if run_settings.answer_narration_enabled and run_settings.mia_api_key:
                narrator = _MetricsNarrator(run_settings)

        started = time.perf_counter()
        try:
            with session_scope(repo_root, session_id):
                runtime: ToolRuntime = build_tool_runtime(
                    run_settings, run_id=run_id, artifact_store=store
                )
                result: AgentRunResult = run_agent(
                    question,
                    planner=planner,
                    runtime=runtime,
                    budget=budget,
                    run_id=run_id,
                    narrator=narrator,
                )
            crashed: str | None = None
        except PlannerUnavailableError as exc:
            result = None
            crashed = f"{exc.args[0] if exc.args else 'planner_unavailable'}: {exc}"
        except Exception as exc:
            result = None
            crashed = f"{type(exc).__name__}: {exc}"
        duration_ms = (time.perf_counter() - started) * 1000.0

        artifact_snapshots = (
            [] if result is None else _artifact_snapshots(store, result.answer.artifacts)
        )
        clear_session(repo_root, session_id)

    record: dict[str, Any] = {
        "format_version": 1,
        "scenario_id": scenario.scenario_id,
        "behavior_tr": scenario.behavior_tr,
        "variation_index": variation_index,
        "question_tr": question,
        "commit": commit,
        "test_mode": "live_mia_dry_run" if dry_run else "live_mia",
        "live_status": "not_run" if crashed else "ran",
        "model_id": None if dry_run else settings.mia_model,
        "duration_ms": round(duration_ms, 3),
        "crashed": crashed,
        "variant": label,
    }
    if crashed:
        return record

    tool_calls = [
        {
            "step_index": observation.step_index,
            "planned_step_id": observation.planned_step_id,
            "action": observation.action,
            "status": observation.status.value,
            "error_code": observation.error_code,
        }
        for observation in result.transcript
        if observation.action in TOOL_ACTION_NAMES
    ]
    argument_errors = [call for call in tool_calls if call["error_code"] == "arguments_invalid"]
    json_errors = _json_error_codes(result.transcript)

    record.update(
        {
            "final_status": result.answer.status.value,
            "final_error_code": result.answer.error_code,
            "answer_tr": result.answer.answer_tr,
            "warnings_tr": result.answer.warnings_tr,
            "sources": result.answer.sources,
            "artifact_count": len(result.answer.artifacts),
            "artifacts": artifact_snapshots,
            "source_count": len(result.answer.sources),
            "clarification_pending": result.answer.clarification is not None,
            "transcript": [
                observation.model_dump(mode="json") for observation in result.transcript
            ],
            "tool_calls": tool_calls,
            "tool_call_count": len(tool_calls),
            "argument_error_count": len(argument_errors),
            "json_error_count": len(json_errors),
            "json_errors": json_errors,
        }
    )
    if not dry_run:
        assert isinstance(planner, _MetricsPlanner)
        record.update(
            {
                "planner_calls": planner.calls,
                "planner_total_call_ms": round(planner.total_call_ms, 3),
                "planner_context_bytes": planner.total_context_bytes,
                "repairs_attempted": planner.repairs_attempted,
                "repairs_succeeded": planner.repairs_succeeded,
                "planner_responses": planner.responses,
                # TICKET-PERF-002: where the seconds went.
                "planner_call_stats": planner.call_stats,
                "planner_prompt_tokens_total": _sum_field(planner.call_stats, "prompt_tokens"),
                "planner_completion_tokens_total": _sum_field(
                    planner.call_stats, "completion_tokens"
                ),
                "planner_cached_tokens_total": _sum_field(planner.call_stats, "cached_tokens"),
                "planner_max_completion_tokens": max(
                    (s.get("completion_tokens") or 0 for s in planner.call_stats), default=0
                ),
                "planner_truncated_calls": sum(
                    1 for s in planner.call_stats if s.get("finish_reason") == "length"
                ),
                "narration_calls": narrator.calls if isinstance(narrator, _MetricsNarrator) else 0,
                "narration_ms": (
                    round(narrator.total_ms, 3) if isinstance(narrator, _MetricsNarrator) else 0.0
                ),
                "narration_call_stats": (
                    narrator.call_stats if isinstance(narrator, _MetricsNarrator) else []
                ),
                "tool_ms_total": round(
                    sum(
                        float(obs.get("executed_ms") or 0.0)
                        + float(obs.get("verified_ms") or 0.0)
                        + float(obs.get("published_ms") or 0.0)
                        for obs in record["transcript"]
                    ),
                    3,
                ),
            }
        )
    return record


def _sum_field(stats: list[dict[str, Any]], field: str) -> int | None:
    """Sum of a token field over calls, or `None` when no call reported it."""

    values = [s.get(field) for s in stats if s.get(field) is not None]
    return int(sum(values)) if values else None


# ---------------------------------------------------------------------------
# Aggregate summary
# ---------------------------------------------------------------------------


def _median(records: list[dict[str, Any]], field: str) -> float | None:
    values = [float(r[field]) for r in records if r.get(field) is not None]
    return round(statistics.median(values), 3) if values else None


def _summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    ran = [r for r in records if r["live_status"] == "ran"]
    ok = [r for r in ran if r.get("final_status") == "ok"]
    core_g01_g04 = {"G01", "G02", "G03", "G04"}
    core_completed = {
        g
        for g in core_g01_g04
        if any(r["scenario_id"] == g and r.get("final_status") == "ok" for r in ran)
    }
    total_json_errors = sum(r.get("json_error_count", 0) for r in ran)
    total_repairs_attempted = sum(r.get("repairs_attempted", 0) for r in ran)
    total_repairs_succeeded = sum(r.get("repairs_succeeded", 0) for r in ran)
    total_argument_errors = sum(r.get("argument_error_count", 0) for r in ran)
    total_planner_calls = sum(r.get("planner_calls", 0) for r in ran)
    commits = sorted({r["commit"] for r in records if r.get("commit")})
    one_known_commit = len(commits) == 1 and all(
        record.get("commit") == commits[0] for record in records
    )
    ok_rate = round(len(ok) / len(ran), 4) if ran else None
    empty_ok = [r for r in ok if not str(r.get("answer_tr") or "").strip()]
    return {
        "format_version": 1,
        "commit": commits[0] if len(commits) == 1 else None,
        "commits": commits,
        "scenarios_attempted": len(records),
        "scenarios_ran": len(ran),
        "scenarios_crashed": len(records) - len(ran),
        "final_status_ok_count": len(ok),
        "final_status_ok_rate": ok_rate,
        "empty_ok_count": len(empty_ok),
        # This is only an automatic safety floor, not a substitute for the
        # scenario-by-scenario correctness review required by T03. An empty
        # answer can never be counted as a successful outcome.
        "target_ok_rate_met": (
            one_known_commit and ok_rate is not None and ok_rate >= 0.9 and not empty_ok
        ),
        "g01_g04_each_completed_at_least_once": sorted(core_completed) == sorted(core_g01_g04),
        "g01_g04_completed_ids": sorted(core_completed),
        "json_error_count_total": total_json_errors,
        "planner_call_count_total": total_planner_calls,
        # TICKET-PERF-002 latency view: medians over the runs that ran.
        "duration_ms_median": _median(ran, "duration_ms"),
        "planner_total_call_ms_median": _median(ran, "planner_total_call_ms"),
        "narration_ms_median": _median(ran, "narration_ms"),
        "tool_ms_total_median": _median(ran, "tool_ms_total"),
        "planner_prompt_tokens_total": sum(r.get("planner_prompt_tokens_total") or 0 for r in ran),
        "planner_completion_tokens_total": sum(
            r.get("planner_completion_tokens_total") or 0 for r in ran
        ),
        "planner_truncated_calls_total": sum(r.get("planner_truncated_calls") or 0 for r in ran),
        "json_valid_rate": (
            round(max(total_planner_calls - total_json_errors, 0) / total_planner_calls, 4)
            if total_planner_calls
            else None
        ),
        "argument_error_count_total": total_argument_errors,
        "repairs_attempted_total": total_repairs_attempted,
        "repairs_succeeded_total": total_repairs_succeeded,
        "repair_success_rate": (
            round(total_repairs_succeeded / total_repairs_attempted, 4)
            if total_repairs_attempted
            else None
        ),
        "by_scenario": {
            g: {
                "attempted": sum(1 for r in records if r["scenario_id"] == g),
                "ran": sum(1 for r in ran if r["scenario_id"] == g),
                "ok": sum(1 for r in ok if r["scenario_id"] == g),
            }
            for g in sorted({s.scenario_id for s in SCENARIOS})
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        action="append",
        default=None,
        help="Restrict to one 'G0x:variation' (1-based variation), repeatable.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Wire the real runtime/settings but plan with a stub that makes no live call.",
    )
    parser.add_argument(
        "--group",
        choices=("goal", "catalog_binding", "demo_chain"),
        default="goal",
        help="goal: the T03 G scenarios. catalog_binding: one question per T04.0 phrase "
        "case; --only then takes case ids (e.g. S01). demo_chain: the opening-speech "
        "follow-up sequence in one session.",
    )
    parser.add_argument(
        "--summarize-only",
        action="store_true",
        help="Rebuild the aggregate from saved live records without making calls.",
    )
    parser.add_argument(
        "--out-subdir",
        default=None,
        help="Write records under runtime/evaluations/live/<subdir> instead of the root, "
        "so repeated runs of one scenario set (TICKET-PERF-002 before/after) keep their records.",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Free-text variant label stored in every record (e.g. baseline, stable_order).",
    )
    return parser.parse_args()


def _saved_records(output_dir: Path, *, commit: str | None = None) -> list[dict[str, Any]]:
    expected = {
        (scenario.scenario_id, variation_index)
        for scenario in SCENARIOS
        for variation_index in range(1, len(scenario.questions) + 1)
    }
    records: list[dict[str, Any]] = []
    for path in sorted(output_dir.glob("t03_G*_v*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            key = (str(record["scenario_id"]), int(record["variation_index"]))
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            continue
        if key in expected and (commit is None or record.get("commit") == commit):
            records.append(record)
    return records


def main() -> None:
    args = _parse_args()
    if not args.summarize_only and os.environ.get(LIVE_OPT_IN_VAR) != "1":
        raise SystemExit(
            f"{LIVE_OPT_IN_VAR}=1 is required to run this script -- it makes real, "
            "billed calls against the configured MIA_API_KEY and, for G11/G14, a "
            "real SearXNG backend."
        )
    settings = Settings.from_env(repo_root=ROOT)
    if not args.dry_run and not args.summarize_only:
        settings.require_mia_key()
        settings = replace(settings, enable_format_repair=True)

    only: set[tuple[str, int]] | None = None
    if args.only:
        only = set()
        for item in args.only:
            g_id, _, variation = item.partition(":")
            only.add((g_id.strip().upper(), int(variation) if variation else 1))

    if args.group == "catalog_binding":
        _run_catalog_binding(args, settings)
        return
    if args.group == "demo_chain":
        _run_demo_chain(args, settings)
        return

    output_dir = OUTPUT_DIR / "dry_run" if args.dry_run else OUTPUT_DIR
    if args.out_subdir:
        output_dir = output_dir / args.out_subdir
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.summarize_only:
        records = _saved_records(output_dir, commit=_git_commit())
        summary = _summarize(records)
        (output_dir / "t03_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(summary, ensure_ascii=False))
        return

    commit = _git_commit()
    for scenario in SCENARIOS:
        for variation_index, question in enumerate(scenario.questions, start=1):
            if only is not None and (scenario.scenario_id, variation_index) not in only:
                continue
            print(f"[t03] running {scenario.scenario_id}:{variation_index} ...", flush=True)
            record = run_one(
                scenario, variation_index, question,
                settings=settings, dry_run=args.dry_run, commit=commit, label=args.label,
            )
            out_path = output_dir / f"t03_{scenario.scenario_id}_v{variation_index}.json"
            out_path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(
                f"[t03] {scenario.scenario_id}:{variation_index} -> "
                f"{record.get('final_status', record.get('crashed'))} "
                f"({record['duration_ms']:.0f} ms)",
                flush=True,
            )

    records = _saved_records(output_dir, commit=commit)
    if records:
        summary = _summarize(records)
        summary_path = output_dir / "t03_summary.json"
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(summary, ensure_ascii=False))


def _run_catalog_binding(args: argparse.Namespace, settings: Settings) -> None:
    """The T04.0 live group: each reviewed phrase asked once, judged by its labels."""

    suite = PhraseSuite.model_validate_json(CATALOG_PHRASES.read_text(encoding="utf-8"))
    cases = {f"CB_{case.id}": case for case in suite.cases}
    only = {f"CB_{item.strip().upper()}" for item in args.only or ()}
    unknown = only - set(cases)
    if unknown:
        raise SystemExit(f"Bilinmeyen case: {sorted(unknown)}")
    output_dir = CATALOG_BINDING_DIR / "dry_run" if args.dry_run else CATALOG_BINDING_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    if not args.summarize_only:
        commit = _git_commit()
        for scenario in catalog_binding_scenarios(suite):
            if only and scenario.scenario_id not in only:
                continue
            print(f"[t04] running {scenario.scenario_id} ...", flush=True)
            record = run_one(
                scenario, 1, scenario.questions[0],
                settings=settings, dry_run=args.dry_run, commit=commit, label=args.label,
            )
            if record["live_status"] == "ran":
                record["binding"] = binding_outcome(record, cases[scenario.scenario_id])
            out_path = output_dir / f"{scenario.scenario_id.lower()}.json"
            out_path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            binding = record.get("binding") or {}
            print(
                f"[t04] {scenario.scenario_id} -> turns={binding.get('turns_to_binding')} "
                f"correct={binding.get('correct')} ({record['duration_ms']:.0f} ms)",
                flush=True,
            )

    records = []
    for path in sorted(output_dir.glob("cb_*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("scenario_id") in cases:
            if record.get("live_status") == "ran":
                # Rescored on every summary: the judgement is code, and a
                # scoring fix must not require re-running billed calls.
                record["binding"] = binding_outcome(record, cases[record["scenario_id"]])
                path.write_text(
                    json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            records.append(record)
    summary = _summarize_binding(records)
    (output_dir / "catalog_binding_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))



# ---------------------------------------------------------------------------
# Demo chain: the opening speech's follow-up sequence in one session
# ---------------------------------------------------------------------------

#: `docs/Vision/Acilis_Konusmasi.md` "Örnek analiz ve demo akışı", in order.
#: Each question refers back to the previous ones the way a user would; none
#: names a series id or a tool.
DEMO_CHAIN: tuple[str, ...] = (
    "2021 Ocak ile 2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut "
    "kredilerinin aylık dağılımını ve konut kredisi faiz oranlarını birlikte göster.",
    "Faiz oranlarının düştüğü aylarda kredi miktarı nasıl değişti? Faiz düştüğü hâlde "
    "kredinin artmadığı dönemler var mı, hangileri?",
    "Bu dönemlerde dünya piyasalarında hangi gelişmeler yaşandı?",
    "Tabloyu bozmadan yalnızca konut kredisi tutarlarını enflasyondan arındır.",
    "Aynı tabloya konut fiyat endeksini yeni bir sütun olarak ekle.",
    "Faiz düştüğü hâlde kredilerin artmamasının nedeni konut fiyatlarındaki yükseliş "
    "olabilir mi? Konut kredisi ve konut fiyat endeksini 2021-01=100 olacak şekilde "
    "endeksleyip faizle birlikte iki eksenli bir grafikte karşılaştır.",
)
DEMO_CHAIN_DIR = OUTPUT_DIR / "demo_chain"


def _run_demo_chain(args: argparse.Namespace, settings: Settings) -> None:
    from peanottsmor.agent.contracts import AgentConversationState
    from peanottsmor.agent.loop import advance_conversation_state

    output_dir = DEMO_CHAIN_DIR / ("dry_run" if args.dry_run else "live")
    output_dir.mkdir(parents=True, exist_ok=True)
    commit = _git_commit()
    session_id = f"s_demo_chain_{uuid.uuid4().hex[:12]}"
    conversation = AgentConversationState(conversation_id=session_id)
    records: list[dict[str, Any]] = []
    try:
        for turn_index, question in enumerate(DEMO_CHAIN, start=1):
            run_id = f"demo_chain_t{turn_index}_{uuid.uuid4().hex[:8]}"
            planner: AgentPlanner = (
                _ImmediateStopPlanner() if args.dry_run else _MetricsPlanner(settings)
            )
            print(f"[demo_chain] turn {turn_index} ...", flush=True)
            started = time.perf_counter()
            crashed: str | None = None
            result: AgentRunResult | None = None
            try:
                with session_scope(settings.repo_root, session_id):
                    runtime = build_tool_runtime(settings, run_id=run_id)
                    result = run_agent(
                        question,
                        planner=planner,
                        runtime=runtime,
                        budget=load_agent_budget(settings.repo_root),
                        run_id=run_id,
                        conversation=conversation,
                    )
            except Exception as exc:  # noqa: BLE001 - recorded, the chain stops
                crashed = f"{type(exc).__name__}: {exc}"
            record: dict[str, Any] = {
                "format_version": 1,
                "group": "demo_chain",
                "turn": turn_index,
                "question_tr": question,
                "commit": commit,
                "model_id": None if args.dry_run else settings.mia_model,
                "duration_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "crashed": crashed,
            }
            if result is not None:
                conversation = advance_conversation_state(
                    conversation, result, question_tr=question
                )
                record.update(
                    {
                        "final_status": result.answer.status.value,
                        "final_error_code": result.answer.error_code,
                        "answer_tr": result.answer.answer_tr,
                        "actions": [item.action for item in result.transcript],
                        # Enough of each step to see why a turn ended where it
                        # did, without the full artifact payloads.
                        "transcript": [
                            {
                                "action": item.action,
                                "status": item.status.value,
                                "error_code": item.error_code,
                                "planned_step_id": item.planned_step_id,
                                "thought_tr": item.thought_tr[:300],
                                "warnings_tr": list(item.warnings_tr)[:3],
                                "summary": json.loads(
                                    json.dumps(item.summary, ensure_ascii=False, default=str)[:1500]
                                    if len(json.dumps(item.summary, ensure_ascii=False, default=str)) <= 1500
                                    else json.dumps({"truncated": True})
                                ),
                            }
                            for item in result.transcript
                        ],
                        "artifacts": [
                            {"kind": item.kind, "artifact_id": item.artifact_id}
                            for item in result.answer.artifacts
                        ],
                        "sources": list(result.answer.sources),
                    }
                )
            records.append(record)
            (output_dir / f"turn_{turn_index}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(
                f"[demo_chain] turn {turn_index} -> {record.get('final_status', crashed)}",
                flush=True,
            )
            if crashed:
                break
    finally:
        clear_session(settings.repo_root, session_id)
    summary = {
        "format_version": 1,
        "commit": commit,
        "turns_attempted": len(records),
        "turns_ok": sum(1 for record in records if record.get("final_status") == "ok"),
        "statuses": [record.get("final_status", "crashed") for record in records],
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
