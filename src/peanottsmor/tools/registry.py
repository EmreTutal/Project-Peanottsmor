"""The one place tool metadata is declared: name, description, parameter
model, and the real handler that runs the call.

`agent/catalogue.py` builds the model-facing menu from this dict and
`agent/executor.py` dispatches through it, so there is exactly one list of
"what tools exist and what they do" instead of the menu describing one set
and the dispatcher switching on another. This module deliberately knows
nothing about `agent/` (no plan, no deliverable, no observation) -- `tools/`
sits below `agent/` in the dependency order, so `produces` is a plain
`frozenset[str]` of deliverable-kind names, not the `DeliverableKind` type
`agent/contracts.py` defines over the same strings.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from ..analytics.anomaly import AnomalyParams
from ..analytics.causality import LaggedAssociationParams
from ..analytics.change_detection import ChangePointParams
from ..contracts import DocumentToolRequest, WebSearchArgs, WebUrlArgs
from . import (
    CatalogToolRequest,
    ComputeToolParams,
    CorrelationToolRequest,
    DescribeToolRequest,
    IngestSeriesRequest,
    LakehouseToolRequest,
    SqlToolRequest,
    VisualizeToolRequest,
    run_anomaly,
    run_catalog,
    run_correlation,
    run_describe,
    run_ingest_series,
    run_causality,
    run_change_detection,
    run_compute,
    run_lakehouse,
    run_sql,
    run_web_search,
    run_web_url,
    run_document,
    run_visualize,
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description_tr: str
    params_model: type[BaseModel]
    handler: Callable[..., Any]
    requires_active_table: bool
    produces: frozenset[str]
    intent_tags: frozenset[str]
    negative_intent_tags: frozenset[str]
    default_timeout_seconds: float
    mutates_table: bool


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "lakehouse": ToolSpec(
        name="lakehouse",
        description_tr=(
            "Kayıtlı seri id'lerini ve ay aralığını lakehouse'tan tek tabloya getirir; "
            "extend_active=true ile aktif tabloyu koruyup seriyi yeni sütun olarak ekler."
        ),
        params_model=LakehouseToolRequest,
        handler=run_lakehouse,
        requires_active_table=False,
        produces=frozenset({"table", "evidence"}),
        intent_tags=frozenset({"fetch", "raw_data", "table", "series"}),
        negative_intent_tags=frozenset({"analysis", "flag", "ratio"}),
        default_timeout_seconds=30.0,
        mutates_table=True,
    ),
    "web_search": ToolSpec(
        name="web_search",
        description_tr="Lakehouse'ta olmayan bir bilgiyi web'de arar; kanıt üretmez, yalnız aday listesi döner.",
        params_model=WebSearchArgs,
        handler=run_web_search,
        requires_active_table=False,
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"search", "candidates", "query"}),
        negative_intent_tags=frozenset({"table", "compute"}),
        default_timeout_seconds=15.0,
        mutates_table=False,
    ),
    "web_url": ToolSpec(
        name="web_url",
        description_tr=(
            "Bir web sayfasını veya bir önceki web_search adımının adayını "
            "getirip okur; HTML, PDF, Excel, görsel içerikten metin/tablo çıkarır. "
            "Aktif tablo üretmez: belgedeki tabloyla hesap için varsayılan yol "
            "document extract, ardından sql'dir. ingest_series yalnız dış bir seri "
            "lakehouse serileriyle aynı tabloda birleştirilecekse kullanılır ve "
            "kullanıcı onayı bekler."
        ),
        params_model=WebUrlArgs,
        handler=run_web_url,
        requires_active_table=False,
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"fetch_document", "extract", "url"}),
        negative_intent_tags=frozenset({"compute"}),
        default_timeout_seconds=30.0,
        mutates_table=False,
    ),
    "ingest_series": ToolSpec(
        name="ingest_series",
        description_tr=(
            "Kullanıcının verdiği HTTPS kaynaktan açıkça adlandırılmış tek bir "
            "seriyi edinir, kalite kapısından geçirir ve yalnız bu oturumun geçici "
            "kataloğuna kaydeder (çekirdek lakehouse'a yazmaz, oturum bitince "
            "silinir). Çalışmayı kullanıcı onayına kadar durdurur; yalnız dış seri "
            "lakehouse serileriyle birleştirilecekse seç. Belgedeki tabloyla tek "
            "seferlik hesap için web_url + document extract + sql kullan."
        ),
        params_model=IngestSeriesRequest,
        handler=run_ingest_series,
        requires_active_table=False,
        # The registration is evidenced by its source URL; it renders no
        # verified sentence of its own, so it cannot satisfy a summary.
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"ingest", "acquire", "register", "external_url"}),
        negative_intent_tags=frozenset({"analysis", "compute", "search"}),
        default_timeout_seconds=30.0,
        mutates_table=False,
    ),
    "document": ToolSpec(
        name="document",
        description_tr=(
            "Önceden web_url ile yayımlanmış bir belgeyi sayfalı olarak inceler "
            "(inspect), seçilen pasajı gösterir (excerpt) veya yapısal tablosunu "
            "çıkarıp geçici çalışma tablosu yapar (extract)."
        ),
        params_model=DocumentToolRequest,
        handler=run_document,
        requires_active_table=False,
        produces=frozenset({"evidence", "table", "summary"}),
        intent_tags=frozenset({"inspect_document", "extract_table", "excerpt"}),
        negative_intent_tags=frozenset({"compute"}),
        default_timeout_seconds=30.0,
        mutates_table=True,
    ),
    "correlation": ToolSpec(
        name="correlation",
        description_tr=(
            "Seçilen yayımlanmış tablodaki iki sütunun Pearson veya Spearman "
            "korelasyonunu, eşleşmiş ve elenen gözlem sayılarını bildirir."
        ),
        params_model=CorrelationToolRequest,
        handler=run_correlation,
        requires_active_table=False,
        produces=frozenset({"analysis", "summary", "evidence"}),
        intent_tags=frozenset({"correlation", "association", "pearson", "spearman"}),
        negative_intent_tags=frozenset({"causality"}),
        default_timeout_seconds=20.0,
        mutates_table=False,
    ),
    "describe": ToolSpec(
        name="describe",
        description_tr=(
            "Seçilen yayımlanmış tablodaki tek bir sayısal sütunu tek çağrıda özetler: "
            "en yüksek ve en düşük değer ile dönemleri, ilk ve son değer, dönem içi "
            "değişim, ortalama ve ortanca. Tabloyu değiştirmez; 'en yüksek ne zaman', "
            "'ne kadar değişti' gibi sorularda sql yerine bunu kullan."
        ),
        params_model=DescribeToolRequest,
        handler=run_describe,
        requires_active_table=False,
        # Not "analysis": plan validation refuses an analysis-producing tool in
        # a plan that has no analysis deliverable, and "when was it highest" is
        # planned as a summary.
        produces=frozenset({"summary", "evidence"}),
        intent_tags=frozenset({"describe", "summary", "min", "max", "mean", "change"}),
        negative_intent_tags=frozenset({"anomaly", "causality", "rank"}),
        default_timeout_seconds=10.0,
        mutates_table=False,
    ),
    "visualize": ToolSpec(
        name="visualize",
        description_tr=(
            "Seçilen yayımlanmış tablodan modelin değer göndermediği line, bar "
            "veya scatter grafik ile aynı veriye bağlı bağımsız HTML rapor üretir."
        ),
        params_model=VisualizeToolRequest,
        handler=run_visualize,
        requires_active_table=False,
        produces=frozenset({"chart", "report"}),
        intent_tags=frozenset({"chart", "graph", "visualize", "report"}),
        negative_intent_tags=frozenset({"compute"}),
        default_timeout_seconds=20.0,
        mutates_table=False,
    ),
    "compute": ToolSpec(
        name="compute",
        description_tr=(
            "Aktif tablodaki sütunlardan yeni bir sütun türetir: oran (ratio), "
            "yüzde değişim (pct_change), fark (delta), baz endeks (rebase_index), "
            "reel dönüşüm (deflate) veya koşullu işaret (conditional_flag). Birbirine "
            "bağlı birkaç türetme tek adımda 'operations' listesiyle sırayla yapılabilir."
        ),
        params_model=ComputeToolParams,
        handler=run_compute,
        requires_active_table=True,
        produces=frozenset({"table", "evidence"}),
        intent_tags=frozenset(
            {
                "derive",
                "ratio",
                "pct_change",
                "delta",
                "rebase_index",
                "deflate",
                "conditional_flag",
            }
        ),
        negative_intent_tags=frozenset({"anomaly", "causality", "break"}),
        default_timeout_seconds=15.0,
        mutates_table=True,
    ),
    "anomaly": ToolSpec(
        name="anomaly",
        description_tr="Aktif tablodaki bir sütunda sıra dışı (aykırı) ayları işaretler.",
        params_model=AnomalyParams,
        handler=run_anomaly,
        requires_active_table=True,
        produces=frozenset({"analysis", "evidence"}),
        intent_tags=frozenset({"anomaly", "outlier", "unusual"}),
        negative_intent_tags=frozenset({"ratio", "deflate"}),
        default_timeout_seconds=20.0,
        mutates_table=True,
    ),
    "change_detection": ToolSpec(
        name="change_detection",
        description_tr="Aktif tablodaki bir sütunda trend/seviye kırılma noktalarını bulur.",
        params_model=ChangePointParams,
        handler=run_change_detection,
        requires_active_table=True,
        produces=frozenset({"analysis", "evidence"}),
        intent_tags=frozenset({"change_point", "regime", "break", "structural_change"}),
        negative_intent_tags=frozenset({"ratio", "deflate"}),
        default_timeout_seconds=20.0,
        mutates_table=True,
    ),
    "causality": ToolSpec(
        name="causality",
        description_tr="Aktif tablodaki iki sütun arasında gecikmeli (lagged) ilişkiyi test eder.",
        params_model=LaggedAssociationParams,
        handler=run_causality,
        requires_active_table=True,
        produces=frozenset({"analysis", "evidence"}),
        intent_tags=frozenset({"lagged_association", "causality", "relationship", "granger"}),
        negative_intent_tags=frozenset({"ratio", "growth"}),
        default_timeout_seconds=25.0,
        mutates_table=False,
    ),
    "catalog": ToolSpec(
        name="catalog",
        description_tr=(
            "Kayıtlı seri kataloğunda serbest metin arama (search) veya verilen "
            "id'ler için tam açıklama (describe) yapar; her tur bütün kataloğu göstermez."
        ),
        params_model=CatalogToolRequest,
        handler=run_catalog,
        requires_active_table=False,
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"search", "discover", "describe", "catalog"}),
        negative_intent_tags=frozenset(),
        default_timeout_seconds=10.0,
        mutates_table=False,
    ),
    "sql": ToolSpec(
        name="sql",
        description_tr=(
            "Verilen tablo ref'leri üzerinde tek bir güvenli SELECT sorgusu "
            "çalıştırır (DuckDB, SQLGlot politikasıyla denetlenmiş); dosya, "
            "URL veya verilmemiş bir tabloya erişemez."
        ),
        params_model=SqlToolRequest,
        handler=run_sql,
        requires_active_table=False,
        produces=frozenset({"table", "summary", "evidence"}),
        intent_tags=frozenset({"sql", "query", "join", "aggregate", "count"}),
        negative_intent_tags=frozenset(),
        default_timeout_seconds=30.0,
        mutates_table=True,
    ),
}
