# P03/P04 teknik devir özeti

Bu dosya bir yönerge değildir. Davranış kaynağı hâlâ `docs/Vision/Goal.md`,
kapsam kaynağı `docs/Vision/Acilis_Konusmasi.md`, uygulama planı
`docs/Vision/Goal_Uygulama_Plani.md`, çalışma kuralları `AGENTS.md`'dir. Bu
belge sadece P03/P04'ü devralacak modelin sıfırdan keşif yapmadan başlaması
için P00-P02'de kurulan durumu ve alınan kararları özetler. Plan metniyle bu
özet çatışırsa plan metni geçerlidir.

## 1. Şu an neredeyiz

- Dal: `feat/refactor-and-improvments`.
- P00, P01, P02 tamamlandı ve commit edildi (`f8c8a2e` P00-P01; P02 henüz
  commit edilmedi — çalışma ağacında duruyor, kullanıcı istemeden commit
  atma).
- Tam paket: **1047 passed, 3 skipped, 225 subtests passed**
  (`.venv/bin/python -m pytest -q -p no:cacheprovider`).
- P02'ye özel: `.venv/bin/python -m pytest tests/test_sql_tool.py
  tests/test_sql_policy.py -q -p no:cacheprovider` → 57 passed.
- P03/P04'e başlamadan önce bu iki komutu çalıştırıp aynı sayıları gördüğünü
  doğrula; farklıysa aradaki commit'e bak.

## 2. Model-facing sözleşme (P01'den kalan, P03/P04 boyunca sabit tutulmalı)

`agent/contracts.py`:

- `DeliverableSpec`: `id`, `description_tr`, `required`, `kind`. `kind` artık
  `Literal["table","summary","analysis","evidence","chart","report"]`.
  **`chart`/`report` P04'te üretici bulacak — henüz hiçbir araç bunları
  üretmiyor.** Eski `acceptance` (hash/predicate/expected_value) alanı tamamen
  kaldırıldı; bir deliverable'ın doğrulanması yalnız ona bağlı adımın gerçek
  çıktısından hesaplanıyor (`agent/deliverables.py:_produced_real_output`).
  Bu kuralı bozma: yeni bir `kind` eklersen (`chart`/`report` için P04'te
  gerekecek) `_produced_real_output`'a o kind için "gerçek çıktı" tanımını
  ekle (artifact_ids mi, verified_answer_tr mi, başka bir şey mi).
- `PlannedStep`: `id`, `tool`, `purpose_tr`, `outputs_for` (boş liste
  geçerli — keşif/hazırlık adımı). `depends_on` yok; yürütme sıralı.
- `ToolAgentAction`: `action`, `planned_step_id`, `outputs_for`, `arguments`.
  `outputs_for` planın ilgili adımıyla birebir eşleşmeli (`plan_validation.py`).
- `AgentObservation.table_ref`: bir adım gerçek bir tablo yayımladığında
  `loop.py` ona `t1`, `t2`, ... kısa ref atar. Model yeni bir araçta
  (`document`, `correlation`, `visualize`) tablo referans etmesi gerekiyorsa
  **bu ref sistemini kullan**, yeni bir referans mekanizması icat etme.
  Kayıt `run_agent` içindeki `table_refs: dict[str, ActiveArtifactRef]`
  closure'ında tutuluyor (`agent/loop.py`); yeni bir araç bu sözlüğe okuma
  erişimi ister eriyor (bkz. `executor.py::_sql_outcome`'un `table_refs`
  parametresi).

## 3. Bir araç eklerken dokunulması gereken TÜM yerler (P02'de sql/catalog eklerken çıkan liste)

Yeni bir araç (`document` P03'te, `correlation`/`visualize` P04'te) eklerken
şu dosyaların **hepsi** güncellenmeli, biri unutulursa test kırılır ama hata
mesajı uzak bir yerden gelir:

1. `tools/<name>.py` — `<Name>ToolRequest` (pydantic, `extra="forbid"`) +
   `run_<name>()` (bkz. `tools/sql.py`, `tools/catalog.py`).
2. `tools/registry.py` — `TOOL_REGISTRY` içine `ToolSpec` girdisi
   (`params_model`, `handler`, `produces`, `requires_active_table`,
   `mutates_table`, `default_timeout_seconds`).
3. `tools/__init__.py` — `run_<name>`/`<Name>ToolRequest` export.
4. `agent/contracts.py` — `AgentActionName`, `ToolActionName`,
   `TOOL_ACTION_NAMES` üçüne de yeni aksiyon adını ekle (**üçünü de**; P02'de
   ilk denemede `ToolAgentAction.action`'ın kendi ayrı `Literal` listesi
   olduğu unutulup bir tur kaybedildi — artık `action: ToolActionName` olarak
   birleştirildi, bunu tekrar ayrıştırma).
5. `contracts/tool.py` — `ToolName` Literal'ine ekle (`ToolResult.tool_name`
   bunu kullanıyor; unutulursa `call_tool` içinde pydantic `ValidationError`
   alırsın, hata mesajı yanıltıcı olabilir).
6. `ui/agent_progress.py` — `ACTION_LABELS_TR` sözlüğüne bir satır
   (`test_agent_progress.py::test_every_action_name_has_a_label` bunu
   zorunlu kılıyor).
7. `agent/executor.py` — `_dispatch()`'e yeni `if action.action == "..."`
   dalı + `_<name>_outcome()` fonksiyonu.
8. `agent/catalogue.py` — `_FIELD_DESCRIPTIONS_TR` içine model alanlarının
   Türkçe açıklaması (opsiyonel ama prompt kalitesi için önemli).
9. `agent/planner.py` — sistem promptuna yeni aracın ne zaman/nasıl
   kullanılacağına dair 2-3 cümle.
10. Her yeni `error_code` için **ikisi birden**:
    - `tools/boundary.py::_STATUS_BY_ERROR_CODE` — hangi `ExecutionStatus`'a
      düşüyor.
    - `agent/refusal.py::EXPLANATIONS` — en az 2 cümlelik Türkçe açıklama.
    `tests/test_refusal_explanations.py::test_every_routed_refusal_code_has_its_own_sentence`
    ilkini, aynı dosyadaki `test_every_code_the_loop_and_gate_can_emit_has_an_explanation`
    ikincisini (ama sadece `loop.py`/`completion.py` içindeki literal'ler
    için) zorunlu kılıyor.

`plan_validation.py`'daki `TOOL_CAPABILITIES[tool].produces` frozenset'i,
bir aracın hangi `DeliverableKind`'ları karşılayabileceğini kontrol eder;
yeni aracın `produces`'ını `tools/registry.py`'de doğru sınırla (P04'te
`visualize` muhtemelen `chart`, `correlation` `summary`/`analysis` üretecek).

## 4. Artifact/tablo yayınlama deseni (P02'de SQL için kurulan emsal)

Bir araç yeni bir "genel tablo" türü üretiyorsa (P03'te belge çıkarımından
gelen tablo, P04'te olası bir HTML rapor) ve bu tablo mevcut `SeriesTable`/
`DerivedTable` + `TableColumn`/`DerivedColumn` şemasına (kayıtlı seri,
versiyonlu operatör) zorlanamıyorsa, **o şemayı genişletmeye çalışma** —
`SqlTableArtifactMetadata` (`contracts/artifacts.py`) ve
`publish_sql_table`/`ArtifactStore.load()`'un üçüncü dalı
(`evidence/artifacts.py`) örneğini takip et: kendi hafif metadata kaydını
tanımla, `ArtifactStore.load()`'a onu tanıyan bir dal ekle. Bilinmeyen
birim/measure_type icat etme; "unknown" olması gereken bir şeyi
`runtime_column_semantics`'e hiç yazmayarak dürüst bırak
(`analytics/column_semantics.py:_runtime_resolve` zaten `None` semantiği
kabul ediyor).

`agent/sql_bridge.py`, `LoadedArtifact` (CSV, string satırlar) ile
`pyarrow.Table` arasında geçiş ve "parent tablo korunuyor mu" kontrolü
(`check_table_preserved`) için genel amaçlı yardımcılar içeriyor; belge/tablo
işleyen P03 araçları bunları yeniden yazmadan kullanabilir.

## 5. P03 — Gerçekçi web ve OCR çıkarımı (henüz başlanmadı)

Plan bölümü: `Goal_Uygulama_Plani.md` P03. Dosyalar: yeni `tools/document.py`,
`contracts/document.py`; mevcut `web/{parsers,ocr,artifacts}.py`,
`tools/web_url.py`, `agent/{executor,context}.py`.

Mevcut durum (dokunulmadı):
- `web/parsers.py` (789 satır): HTML/CSV/XLSX/PDF ayrıştırma, sayfa/tablo/
  hücre locator'ları zaten var.
- `web/ocr.py` (104 satır): `MiaOcrEngine` — MIA_OCR_MODEL ile görselden metin
  çıkarıyor, yapılandırılmış alan çıkarımı yapmıyor.
- `web/fetch.py` (409 satır): `SafeFetcher` — SSRF/TLS/redirect/boyut
  sınırları kurulu, dokunmaya gerek yok.
- `tools/web_url.py` (149 satır): tek işlemli araç, `inspect|extract|excerpt`
  ayrımı yok; şu an tüm belgeyi tek seferde döndürüyor gibi davranıyor.

Yapılacaklar (plan md:184-201'den, tekrar özetlemiyorum, oraya bak):
tek `document` aracı (`inspect|extract|excerpt`), sayfa/pasaj/cursor ref'leri,
`parsed|model_extracted|ambiguous|missing` hücre durumu, OCR çıkarım
etiketinin sonuçtan kaybolmaması. **Bölüm 3'teki 10 maddelik kontrol
listesini** yeni `document` aracı için de uygula (ToolName, ACTION_LABELS_TR,
vb.).

Dikkat: OCR/belge çıkarımı sonucu bir "table" veya "summary" deliverable'ı
karşılıyorsa, `deliverables.py::_produced_real_output`'un `kind="table"` için
sadece `artifact_ids` kontrol ettiğini unutma — `model_extracted` etiketli
ama gerçek bir artifact'e bağlanmamış bir çıkarım "verified" sayılmamalı.

## 6. P04 — Analitik ve sunumu çalışan akışa bağla (henüz başlanmadı)

Plan bölümü: `Goal_Uygulama_Plani.md` P04. Dosyalar: mevcut
`analytics/{anomaly,change_detection,causality}.py`, yeni
`tools/{correlation,visualize}.py`, `analytics/correlation.py`,
`agent/answer_composition.py`, `ui/{app,agent_progress}.py`.

Mevcut durum (dokunulmadı):
- `analytics/anomaly.py` (340), `change_detection.py` (459), `causality.py`
  (530): çalışan, doğrulanmış (`verification/{anomaly,change_point,
  lagged_association}.py`) analitik araçlar. **Yeniden yazma** — P04 sadece
  "kullanılabilir tut" diyor.
- `agent/answer_composition.py` (115 satır): plan sırasına göre cevap
  metni kuruyor, tablo-kapsam cümlesini `lakehouse` özetinden okuyor
  (`_table_scope_tr`). Yeni `correlation`/`visualize` claim'leri de aynı
  `VerifiedClaimRef` mekanizmasından geçerse (yani `verified_answer_tr`
  üretirlerse) bu modül **değişmeden** onları da sıraya koyar.
- `ui/app.py` (310 satır), `ui/agent_progress.py`: P02'de sadece
  `ACTION_LABELS_TR`'a iki satır eklendi, başka dokunulmadı. P04'ün istediği
  "plan/revizyon/araç sonucu gösterimi", "grafik/rapor" UI'ı henüz yok.

Yapılacaklar (plan md:203-217): `correlation` aracı (`x`,`y`,`method`,
Pearson/Spearman, SciPy — yeni istatistik framework'ü yok), sıfır-MAD/tek
sıçrama ayrımı (`anomaly`'nin robust-z'si), `visualize` aracı (kaynak
metadata'dan başlık/birim, model değer göndermez), CSV indirme + inline
SVG/gömülü görüntülü bağımsız HTML rapor (yeni hesap yapmaz, mevcut
renderer'ı kullanır).

## 7. Test altyapısı notları

- `tests/support/agent.py`: `make_runtime(tmp_path)` gerçek `ArtifactStore` +
  gerçek `load_catalog`; `ScriptedPlanner` sabit aksiyon listesi oynatıp
  bitince `AnswerAgentAction` döner; `synthesize_plan_for_actions` bir aksiyon
  listesinden otomatik plan kurar (yeni testlerde elle plan kurmak yerine
  önce bunu dene). `NPL`/`TOTAL_CREDIT` gerçek kayıtlı BDDK serileri —
  P03/P04 testlerinde de gerçek veri için bunları kullan, sahte seri icat
  etme.
- P02'de kurulan emsal: `tests/test_<tool>_policy.py` (saf, agent'sız birim
  testleri) + `tests/test_<tool>_tool.py` (tool boundary + gerçek `run_agent`
  entegrasyonu, `tests/fixtures/agentic/` gibi paylaşılan sabitler). P03/P04
  için de bu iki dosya ayrımını sürdür.
- `tests/test_goal_scenarios.py` (P00) ve `tests/fixtures/agentic/
  g02_g04_credit_rate_cpi.json`: G01/G09/G10 zaten gerçek araç zinciriyle
  kapalı. P03 belge senaryoları (G12-G14) ve P04 analitik senaryoları (G15)
  için aynı dosyaya yeni test fonksiyonları eklemek, yeni bir dosya açmaktan
  daha tutarlı.
- Standart komutlar: odaklı `.venv/bin/python -m pytest
  tests/test_<ilgili>.py -q -p no:cacheprovider`; teslimden önce tam paket.

## 8. P02'de bilinçli olarak sığ bırakılan yerler

- `config/agent/runtime.v1.json`'daki `sql` alt bloğu belgeleyici; sayılar
  `lakehouse/sql.py`'nin sabit varsayılanlarıyla eşleşiyor ama dinamik
  yüklenmiyor.
- Genel SQL JOIN kontrolü (`verification/sql.py::_check_join_key_cardinality`)
  yalnız **açıkça tablo-nitelikli** (`a.col = b.col`) eşitlik koşullarını
  çözüyor; nitelenmemiş kolonlarda kontrolsüz bırakılıyor (DuckDB'nin kendi
  hata vermesine bırakılıyor).
- `agent/sql_bridge.py::check_table_preserved` anahtar kolonu `period`/
  `month_start`'tan tahmin ediyor; farklı bir anahtar adı olan bir tabloda
  (P03'ün belge tabloları farklı isimler taşıyabilir) sütun kaybı hâlâ
  yakalanır ama satır-seviyesi koruma atlanır. P03'te belge tablolarını
  `preserve_current_table` ile genişletme senaryosu varsa bu fonksiyonu
  gözden geçir.
- UI (`ui/app.py`) P02 boyunca kozmetik dışında değişmedi; P04'ün istediği
  görsel sunum bu dosyada gerçek bir iş gerektiriyor.
