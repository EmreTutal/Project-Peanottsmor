# Mimari diyagram

**Durum tarihi:** 19 Eylül 2026 · commit tabanı `6b95e14` · Plan: `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md`

Diyagram kodun bugün yaptığından fazlasını iddia etmez. Her kutu üç durumdan biriyle işaretlidir:

- **✓ çalışıyor** — kodda var, testli, ürün akışında kullanılıyor
- **~ kısmen** — var ama kapsamı dar (ör. tek seri) veya varsayılan olarak kapalı
- **○ planlandı** — faz planında, henüz kod yok

## 1. Katmanlar: kaynaktan doğrulanmış cevaba

```mermaid
flowchart TB
    classDef done fill:#dff5e1,stroke:#2e7d32,color:#1b1b1b
    classDef partial fill:#fff4d6,stroke:#b7791f,color:#1b1b1b
    classDef planned fill:#eeeeee,stroke:#9e9e9e,color:#555555,stroke-dasharray: 4 3

    subgraph SRC["Kaynaklar"]
        EVDS["TCMB EVDS ✓"]
        BDDK["BDDK aylık / haftalık / FinTürk ✓"]
        TCMB["TCMB politika faizi ✓"]
        URL["Kullanıcının verdiği HTTPS URL<br/>PDF · Excel · görsel · metin ✓"]
    end

    subgraph DATA["Veri katmanı"]
        ING["ingestion/<br/>ham yanıt + manifest (SHA-256) ✓"]
        BRONZE["Bronze: data/raw + data/manifests<br/>değişmez, ingest id ile ✓"]
        SILVER["Silver: data/normalized<br/>tipli gözlem, doğal frekans, kalite ~<br/>(yalnız TP.KTF12)"]
        GOLD["Gold: data/curated<br/>calendar_month_mean@1 ~<br/>(yalnız TP.KTF12)"]
        HANDOFF["data/handoff<br/>incelenmiş snapshot paketleri ✓<br/>(medallion katmanı değil)"]
        CATALOG["Katalog = control plane ✓<br/>series registry · aliases · bindings · datasets"]
    end

    subgraph CORE["Genel agentic çekirdek"]
        LH["lakehouse/<br/>snapshot-pinned okuma, join ✓"]
        SEL["MIA selector<br/>yalnız kayıtlı tarif seçer ✓"]
        PLAN["Plan derleme + LangGraph ✓"]
        GATE["Kullanıcı onay kapısı<br/>(dış seri) ✓"]
        EXEC["Tarif / operatör yürütme ✓"]
        OPS["Genel operatör devamı + katalog serisi ekleme ✓"]
        WF["Sınırlı çok-adımlı workflow ✓<br/>tablo → oran → aylık değişim → anomaly"]
        VER["Bağımsız doğrulayıcılar ✓"]
        CLAIM["Claim renderer<br/>yalnız doğrulanmış değer ✓"]
        REF["Gerekçeli ret ✓"]
    end

    subgraph TOOLS["Altı public araç"]
        T1["lakehouse ✓"]
        T2["web_url ✓"]
        T3["web_search ~<br/>(fixture; SearXNG opt-in)"]
        T4["anomaly ✓"]
        T5["causality ✓<br/>(lagged_association)"]
        T6["change_detection ✓"]
    end

    subgraph EVID["Kanıt katmanı"]
        ART["Versiyonlu artifact + evidence.json ✓"]
        TRACE["Run trace ✓"]
        UI["Streamlit UI<br/>'Veri katmanları' kartı ✓"]
    end

    subgraph FIN["Finans paketi (çekirdeğin üstünde)"]
        FREC["Soruya özel finans tarifleri ✓<br/>(Q01, Q02, Q09, Q21, KFE …)"]
        FSEP["Fiziksel core/finance ayrımı ○<br/>(Faz 4)"]
        CANARY["Finans-dışı canary ~<br/>veri/katalog ✓ · import grafiği ○"]
    end

    EXT["Kısa dış seriyi uzun tabloya hizalı ekleme ✓<br/>alignment_policy: tam kapsam / ortak dönem"]

    EVDS & BDDK & TCMB --> ING --> BRONZE --> SILVER --> GOLD
    GOLD --> CATALOG
    HANDOFF --> CATALOG
    CATALOG --> LH
    URL --> T2 --> GATE
    SEL --> PLAN --> EXEC
    GATE --> EXEC
    EXEC --> LH
    EXEC --> OPS
    PLAN --> WF --> EXEC
    EXEC --> VER --> CLAIM --> ART --> TRACE --> UI
    SEL --> REF
    T1 & T4 & T5 & T6 --> EXEC
    FREC --> EXEC
    GATE --> EXT --> EXEC

    class EVDS,BDDK,TCMB,URL,ING,BRONZE,HANDOFF,CATALOG,LH,SEL,PLAN,GATE,EXEC,OPS,VER,CLAIM,REF,T1,T2,T4,T5,T6,ART,TRACE,UI,FREC,WF,EXT done
    class SILVER,GOLD,T3,CANARY partial
    class FSEP planned
```

**Okuma notları**

- `handoff`, `catalog` ve `artifacts` medallion katmanı sayılmaz: `handoff` incelenmiş dağıtım
  paketidir, `catalog` metadata/control plane'dir, `artifacts` bir kullanıcı çalıştırmasının
  sonucu ve kanıtıdır. Serilerin çoğu bugün hâlâ `handoff` üzerinden okunur; medallion'dan gelen
  tek seri `evds.housing_loan_rate`'tir.
- Model hesap yapmaz, SQL/Python/formül üretmez; yalnız kayıtlı tarifi ve argümanlarını seçer.
  Her yayımlanan sayı yayımlanmadan önce tariften bağımsız bir doğrulayıcıdan geçer.

## 2. Referans medallion dilimi: EVDS TP.KTF12 (Faz 1)

```mermaid
flowchart LR
    classDef done fill:#dff5e1,stroke:#2e7d32,color:#1b1b1b
    B["Bronze<br/>20260915T130224Z_1d809b37<br/>ham yanıt sha256 2ddb7533…"]
    S["Silver<br/>288 haftalık gözlem<br/>sha256 45307706…<br/>kalite pass"]
    G["Gold<br/>66 ay, 2021-01..2026-06<br/>sha256 05e4832c…<br/>kalite pass"]
    C["Katalog binding<br/>evds.housing_loan_rate →<br/>gold.evds_housing_loan_rate"]
    A["Q01 cevabı + Lakehouse tool<br/>evidence: gold snapshot id"]
    B -- "evds.parse_series_response@1" --> S
    S -- "calendar_month_mean@1<br/>Decimal, ROUND_HALF_UP" --> G
    G --> C --> A
    class B,S,G,C,A done
```

Pencere dışındaki `2026-07-03` gözlemi Silver'da izlenebilir, Gold'a girmez. Gold, incelenmiş
day-1 faiz serisiyle 66 ayda birebir aynıdır. Aynı Bronze aynı baytları üretir; bozulmuş bir
Bronze veya eksik haftalı bir ay Gold yayımlamaz, karantina kaydı bırakır
(`tests/test_medallion_evds_rate.py`).

## 3. Durum tablosu

| Bileşen | Durum | Kod | Kanıt |
|---|---|---|---|
| Ingestion + Bronze | ✓ | `ingestion/`, `data/raw`, `data/manifests` | D02 manifest, sha256 |
| Silver | ~ tek seri | `normalization/materialize.py` | `tests/test_medallion_evds_rate.py` |
| Gold | ~ tek seri | `curation/monthly.py` | aynı test, day-1 eşitliği |
| Katalog / control plane | ✓ | `catalog/`, `data/catalog/`, `scripts/build_catalog_bindings.py` | `tests/test_lakehouse_binding.py` |
| Lakehouse okuma ve join | ✓ | `lakehouse/` | `tests/test_lakehouse_*.py` |
| MIA selector | ✓ | `llm/selector.py` | canlı probe kayıtları (`TICKET-T02`) |
| Plan + LangGraph orkestrasyonu | ✓ | `orchestration/` | `tests/test_run_trace.py` vb. |
| Genel operatör devamı | ✓ | `analytics/recipes/operator_continuation.py` | `tests/test_operator_continuation.py` |
| Aktif tabloya katalog serisi ekleme | ✓ | `analytics/recipes/append_catalog_series.py` | `tests/test_append_catalog_series.py` |
| Sınırlı çok-adımlı workflow | ✓ | `workflows/`, `orchestration/langgraph_adapter.py` | `tests/test_bounded_workflow.py` |
| Kısa dış seri hizalı ekleme | ✓ | `analytics/recipes/append_external_series.py`, `verification/append_series.py` | `tests/test_append_external_series.py` |
| Bağımsız doğrulayıcılar + claim renderer | ✓ | `verification/`, `evidence/claims.py` | verifier testleri |
| Altı public araç | ✓ (web_search ~) | `tools/` | araç testleri |
| Kanıt + trace + UI kartı | ✓ | `evidence/`, `orchestration/trace.py`, `ui/` | trace ve medallion kart testleri |
| Fiziksel core/finance ayrımı | ○ Faz 4 | — | — |
| Finans-dışı canary | ~ veri/katalog düzeyi | `data/catalog/registries.json`, `config/catalog/sources.json` | `tests/test_domain_canary.py` |

Bu belge her faz kapanışında güncellenir; bir kutu ancak kodu ve testi commit'lendiğinde ✓ olur.
