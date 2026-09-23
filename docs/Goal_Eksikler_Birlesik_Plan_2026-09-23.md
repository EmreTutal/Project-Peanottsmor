# Goal.md hedefine kalan doğrulanmış eksikler: birleşik uygulama planı

**Tarih:** 23 Eylül 2026  
**Taban:** `main` @ `26fcba3` (tam offline suite: 1874 passed, 3 skipped, 217047 subtests)  
**Davranış kaynağı:** Yalnız `Goal.md`. Çalışma kuralları: `AGENTS.md`.  
**Birleştirilen belgeler:**

- `docs/Goal_Denetimi_Kritik_5_Bulgu_2026-09-23.md` — B1–B5 (yeniden doğrulanmış, satır numaraları `26fcba3`'e göre).
- `docs/Goal_Denetimi_Ek_Kritik_Bulgular_2026-09-23.md` — E1–E18.

**İlerleme raporu:** Uygulamadaki bütün ilerleme, yapılan işler, test sonuçları ve ölçümler `docs/report.md` dosyasına raporlanır. Dosyanın kuralları ve şablonu §14'tedir.

Bu plan, iki belgedeki bütün bulguları tek bir uygulama sırasına, ortak sözleşmelere ve iş paketlerine (İP) bağlar. Her bulgunun kanıtı, yeniden üretim kodu ve gerekçesi kaynak belgededir; bu plan uygulayacak model için **ne, hangi sırayla, hangi dosyada, hangi testle ve hangi koşulda bitmiş sayılacak** sorularını cevaplar. Bir iş paketine başlamadan önce ilgili bulgunun kaynak belgedeki bölümü okunmalıdır.

## 0. Uygulayacak model için kurallar

1. **Okuma sırası:** `Goal.md` → `AGENTS.md` → bu plan → çalışılan iş paketinin kaynak bulgu bölümü(leri). `docs/Vision/Goal_Uygulama_Plani.md` yalnız bağlamdır; bu planla çakıştığı yerler §10'da listelenmiştir ve Goal.md esas alınır.
2. **Önce kırmızı test:** Her iş paketinde önce kaynak belgedeki yeniden üretim bir regresyon testine çevrilir ve mevcut kodda başarısız olduğu görülür; sonra düzeltme yapılır. Test ve düzeltme aynı değişiklik setinde kalır. Başarısızlığı gizlemek için `skip`/`xfail` eklenmez. Beklenen değerler üreticinin aynı fonksiyonuyla hesaplanmaz; elle denetlenmiş küçük fixture, bağımsız hesap veya bilinçli olarak bozulmuş çıktı kullanılır.
3. **Sınırlar:** Runtime davranışı Markdown'dan okunmaz; her yeni politika/eşik/sözlük `config/` altında makinece okunabilir dosyada tutulur ve kod tarafından tüketildiği testle gösterilir. Yeni public araç veya araç parametresi yalnız `src/peanottsmor/tools/registry.py` üzerinden kaydedilir. Tipli sözleşmeler (`pydantic`, `extra="forbid"`) korunur; gevşek dict protokolü kurulmaz.
4. **Güvenlik ve veri:** `.env`, anahtarlar, veri paketi, `data/` altındaki üretilmiş dosyalar ve `runtime/` çıktıları commit'e girmez. `PEANOTTSMOR_LIVE_MODEL` ve `PEANOTTSMOR_LIVE_SEARCH` yalnız kullanıcının açık izniyle açılır. Paylaşılan veriyi indiren, yayımlayan veya değiştiren script (`data_bundle.py publish`, `gold_catalog_publish --apply` vb.) kullanıcı izni olmadan çalıştırılmaz.
5. **Git:** Her iş paketi ayrı bir dal ve odaklı commit(ler) olarak hazırlanır; commit ve push yalnız kullanıcı isterse yapılır. Commit mesajları depodaki biçimi izler (`fix(agent): …`, `feat(lakehouse): …`).
6. **Test döngüsü:** Önce iş paketinin odak testleri, sonra tam suite: `.venv/bin/python -m pytest -q -p no:cacheprovider`. Tam suite her iş paketi sonunda yeşil olmalıdır.
7. **Genel amaçlılık:** Hiçbir düzeltme belirli bir soruya, seri kimliğine veya finans terimine göre dallanmaz; alan bilgisi `config/domains/<alan>/` altında durur.
8. **İlerleme raporu (`docs/report.md`):** İlerleme, yapılan işler, değişen dosyalar, test ve ölçüm sonuçları, plandan sapmalar, engeller ve yeni bulunan eksikler `docs/report.md`'ye §14'teki kurallar ve şablonla yazılır. Dosya İP-0'da oluşturulur; her iş paketinin başında durum tablosu, sonunda kayıt güncellenir. **Rapor kaydı yazılmadan hiçbir iş paketi bitmiş sayılmaz.** Bu dosya kullanıcının açık isteğiyle tutulur; `AGENTS.md`'deki "kullanıcı açıkça istemedikçe yeni Markdown raporu/durum dosyası oluşturma" kuralının tek istisnasıdır. Başka rapor, durum veya handoff dosyası oluşturulmaz.

## 1. Bulgu envanteri

| No | Bulgu (kısa) | Öncelik | İş paketi | Bağımlılık |
|---|---|---|---|---|
| B1 | Frekans dönüşümü ham join satırlarıyla eziliyor; kapsam farkı ve 3+ veri kümesi reddi; kısmi dönem görülmüyor | P0 | İP-3 | — |
| B2 | Serbest model metni (reply, narrator) doğruluk sınırını aşıyor | P0 | İP-1 (+ İP-8, İP-13) | — |
| B3 | Teslim kapısı hazırlık çıktısını tamamlanmış iş sayıyor | P0 | İP-2 (Aşama A), İP-17 (Aşama B/C) | — |
| B4 | SQL uydurma sabit, güvensiz join, birim karışımı kabul ediyor | P0 | İP-4, İP-4b | İP-6 (birim), İP-8 (kanıt) |
| B5 | Belge çıkarımı değeri yanlış pasaj/alanla eşliyor | P0 | İP-7 | — |
| E1 | Seri çözümleyici tam katalogda yanlış `exact` üretiyor | P0 | İP-5 | — |
| E2 | Birim modeli standart değil; SQL ölçekleri sessizce birleştiriyor | P0 | İP-6 | İP-4 (köken) |
| E3 | Netleştirme akışı yok; ret metinleri yanlış/eskimiş | P1 | İP-11 | İP-1 |
| E4 | Araç bütçesi, kalan süre ve bağlam sınırı uygulanmıyor | P1 | İP-9 | — |
| E5 | Sayısal sonuçların kanıtı kalıcı değil; korelasyon doğrulanmıyor | P1 | İP-8 | İP-2 |
| E6 | Dış tablo ↔ lakehouse dönem anahtarı ve sayı biçimi | P1 | İP-10 | İP-3 |
| E7 | Kullanıcı dosyası yüklenemiyor | P1 | İP-14 | İP-7, İP-10 |
| E8 | FinTürk il paneli ajan yolundan erişilemiyor | P1 | İP-15 | İP-3 |
| E9 | Sunum standardı (etiket, kaynak, birim, frekans, dönem sonu, kırılma) | P1 | İP-13 | İP-6, İP-8 |
| E10 | Bağlamsal zenginleştirme yok | P1 | İP-16 | İP-12 |
| E11 | Onay/bilgilendirme politikası yalnız `ingest_series`'te | P1 | İP-12 | İP-11 |
| E12 | Kabul ölçümü ürün ayarından farklı; oracle yok; veri paketi sabit değil | P1 | İP-19 | Faz 1–3 |
| E13 | Oturum temizliği eksik parçalar | P2 | İP-20 | — |
| E14 | Kullanılmayan, soruya özel kod/config ve "tarif" metinleri | P2 | İP-21 | İP-11 |
| E15 | Planner istemi alan-özel; ajan düzeyi alan testi yok | P2 | İP-22 | İP-1 |
| E16 | Prompt injection, URL ile veri sızdırma, UI markdown | P2 | İP-23 | İP-1 |
| E17 | EVDS kapsamında kullanılamayan seriler | P2 | İP-24 | İP-6 |
| E18 | Aktif tablo yalnız aylıkken genişletilebiliyor | P2 | İP-18 | İP-10 |

**Fazlar:** Faz 0 hazırlık → Faz 1 P0 yanlış-başarı yolları (İP-1…İP-7) → Faz 2 ortak altyapı (İP-8, İP-4b, İP-9, İP-10) → Faz 3 eksik yetenekler (İP-11…İP-18) → Faz 4 kabul (İP-19) → Faz 5 hijyen (İP-20…İP-24). Aynı fazdaki bağımsız iş paketleri paralel yürütülebilir; bağımlılık sütunu sırayı bağlar.

## 2. Ortak sözleşmeler

Aşağıdaki sözleşmeler birden fazla iş paketi tarafından kullanılır. Her biri ilk kullanıldığı iş paketinde tanımlanır; sonraki paketler onu genişletir, ikinci bir paralel yapı kurmaz.

### S1 — Araç çağrısı kanıt kaydı (İP-8'de tanımlanır; İP-2, İP-4b, İP-7, İP-13 kullanır)

- **Yer:** `src/peanottsmor/contracts/evidence.py` → `ToolCallEvidence`; yayın `src/peanottsmor/evidence/artifacts.py::publish_tool_evidence()`.
- **Alanlar:** `tool`, `tool_version`, `run_id`, `step_index`, `arguments` (temizlenmiş; SQL metni dahil; sır içeremez), `arguments_sha256`, `inputs` (`ref`, `artifact_id`, `version`, `sha256`), `outputs` (aynı biçim), `result` (sınırlı satır/değer), `verification` (`verifier`, `version`, `status`, `details`), `policy_versions` (SQL politikası, frekans politikası, birim kaydı, eşleşme ayarları), `duration_ms`.
- **Değişmezler:** Değişmez ve hash'li artifact; oturum deposunda; `ArtifactStore.load()` hash doğrular. `VerifiedClaimRef.artifact_id` hiçbir zaman `"none"` veya claim'i üretmemiş bir tablo olamaz.

### S2 — Kanonik birim (İP-6'da tanımlanır; İP-4, İP-13, İP-24 kullanır)

- **Yer:** `config/units/units.v1.json` + `src/peanottsmor/policy/units.py`.
- **Alanlar:** `quantity` (`currency | percent | percentage_point | index | count | ratio | price | duration | people | other`), `currency`, `scale` (1, 1e3, 1e6, 1e9), `index_base`, `label_tr`; tanınmayan birim `unknown`.
- **Değişmezler:** Ham `unit` metni provenance için korunur. Farklı `quantity`/`currency` hiçbir yolda sessizce birleşmez; ölçek farkı ya reddedilir ya da kayıtlı hizalamayla çözülür.

### S3 — Kanonik dönem anahtarı (İP-10'da tanımlanır; İP-3, İP-15, İP-18 kullanır)

- **Yer:** `src/peanottsmor/normalization/periods.py` (`web/monthly_series.py`'deki `_month`, `_date`, `_month_from_parts` buraya taşınır).
- **Çıktı:** kanonik anahtar (`YYYY-MM`, `YYYY-MM-DD`, `YYYY-Qn`, `YYYY`), grain, `ambiguous` bayrağı.
- **Değişmezler:** Dönem biçimli metin hiçbir zaman sayıya çevrilmez; gün/ay sırası belirsiz biçim tahmin edilmez. İki dönem karşılaştırması aynı grain'de ve aynı fonksiyonla yapılır (`YYYY-MM` ile `YYYY-MM-DD` doğrudan string karşılaştırması yasaktır).

### S4 — Süre ve bütçe taşıma (İP-9'da tanımlanır)

- `AgentBudget.deadline` her model ve araç çağrısına kalan süre olarak iletilir; her dış çağrının zaman aşımı `min(yapılandırılmış, kalan - pay)`'dır. Kalan süre bitmişse çağrı yapılmaz.

### S5 — Güvenli renderer ve gösterim metadatası (İP-1'de başlar, İP-13'te tamamlanır)

- Kullanıcıya giden analitik metin yalnız doğrulanmış claim kayıtlarından ve config'teki şablonlardan üretilir. Model metni (`reply_tr`, `thought_tr`, `goal_tr`, `selection_reason_tr`) cevap gövdesine girmez; gösterilecekse "planlayıcı notu (doğrulanmamış)" etiketiyle ayrı alanda gösterilir.
- Tablo sütunları `display_label_tr`, `unit_label_tr`, `frequency`, `source`, `coverage` taşır (E9).

### S6 — Politika dosyaları

Bu planla eklenen/tüketilmeye başlanan config dosyaları: `config/agent/runtime.v1.json` (tüm sınırlar tüketilir), `config/policy/approval.v1.json`, `config/policy/frequency.v1.json` (tamlık ve haftalık akış atama kuralları), `config/units/units.v1.json`, `config/catalog/series_matching.v1.json` (`inflectional_endings`, `generic_terms`), `config/web/document_extraction.v1.json` (`period_headers`), `config/data/bundle.v1.json`, `config/domains/<alan>/related_indicators.v1.json`, `config/domains/<alan>/planner_hints.v1.json`, `config/assistant/persona.v1.json` (kimlik/yetenek kalıpları, analitik ipuçları). Her dosya için bir yükleme/doğrulama testi ve "kod tarafından tüketiliyor" testi yazılır.

## 3. Faz 0 — Hazırlık

### İP-0 — Ortam, taban ölçüm ve çalışma düzeni

1. `.venv/bin/python` kullan (`python` PATH'te yok). Gerekirse `.venv/bin/python -m pip install -e ".[dev,web,ui]"`.
2. Taban: `.venv/bin/python -m pytest -q -p no:cacheprovider` → 1874 passed, 3 skipped beklenir.
3. Tam katalog çözümleme tabanı (yerel veri paketi varsa; ağsız): `.venv/bin/python scripts/evaluate_catalog_phrases.py --output runtime/evaluations/catalog_phrases/taban.json` → beklenen: top-1 27/42, top-5 32/42, top-10 34/42, yanlış exact 4. Bu dosya commit edilmez.
4. Kaynak belgelerdeki yeniden üretimleri çalıştırıp aynı çıktıları gördüğünü doğrula; farklıysa önce farkın nedenini kaydet.
5. `docs/report.md`'yi §14'teki şablonla başlat. Dosya yoksa oluştur; varsa (boş olsa bile) mevcut içeriği silme, şablonun eksik bölümlerini ekle. Durum tablosunda bütün iş paketleri (İP-0 … İP-24, İP-4b dahil) `Başlamadı`; ölçüm geçmişine 2–4. adımdaki taban sonuçlarını yaz; İP-0 kaydını ekle.

**Bitti:** Taban sayılar biliniyor ve `docs/report.md`'de kayıtlı; her iş paketi kendi kırmızı testiyle başlayacak.

## 4. Faz 1 — P0 yanlış-başarı yollarını kapat

### İP-1 — B2: Serbest model metnini cevap yolundan çıkar

**Kaynak:** B2 (madde 1–4, 7). **Dosyalar:** `agent/loop.py`, `agent/conversation.py`, `agent/narration.py`, `agent/completion.py`, `config/settings.py`, `config/assistant/persona.v1.json`, `ui/app.py`, `ui/agent_progress.py`, `.env.example`.

1. **Narrator kapalı:** `CompletionGate._narrate()` doğrulanmış metni aynen döndürsün; `ui/app.py` narrator oluşturmasın. `MIA_ANSWER_NARRATION` kaldırılsın ya da yalnız İP-13'teki yapılandırılmış sıralama modunu açan bir bayrağa dönüşsün; serbest metin hiçbir ayarla geri gelmesin. `.env.example` açıklaması güncellensin.
2. **Deterministik sohbet sınıfı:** `persona.v1.json` `prefilter.intents`'e `identity` ("kimsin", "sen kimsin", "adın ne", …) ve `capabilities` ("neler yapabilirsin", "ne yapabilirsin", "yeteneklerin neler", …) kalıpları ve ayrı bir `analytic_cues` listesi (sayı, dönem sözcükleri, "arttı/azaldı/göster/hesapla/karşılaştır/neden/kaç" gibi kalıplar) eklensin. `prefilter_reply()` bu niyetleri de mesajın tamamı eşleşirse şablonla cevaplasın.
3. **`reply` aksiyonu:** `loop.py` `NEEDS_PLAN` dalında `ReplyAgentAction` yalnız şu durumda kabul edilir: `intent` ∈ {identity, capabilities, smalltalk} ve mesaj `analytic_cues` içermiyor, ya da `intent == off_topic` ve mesaj `analytic_cues` içermiyor ve katalog/eş anlam sözlüğünde terim geçmiyor. Kabul edildiğinde cevap **her zaman** `persona.fallback_replies_tr[intent]` şablonudur; `action.reply_tr` kullanılmaz. Diğer bütün durumlarda gözlem `INVALID/plan_required` olur, uyarı planner'a döner ve bütçe içinde devam edilir (mevcut `:1035-1064` davranışı ilk soruya ve bütün niyetlere genelleşir).
4. `safe_reply()` artık cevap üretmediği için kaldırılır ya da yalnız log amaçlı kalır; `ReplyAgentAction.reply_tr` şemadan çıkarılabilir (planner istemi buna göre güncellenir).
5. **Etiketleme:** `ui/agent_progress.py` ve `_render_transcript` `thought_tr`/`goal_tr`'yi "Planlayıcı notu (doğrulanmamış)" etiketiyle gösterir.

**Testler:** `tests/agent/test_agent_conversation.py` — "İki ile ikiyi topla", "Enflasyon arttı mı?", "Merhaba, krediyi göster" + enjekte `reply` → `OK/conversational` olamaz, `plan_required` gözlemi; "Merhaba", "Teşekkürler", "Sen kimsin?", "Neler yapabilirsin?" → şablon cevap, sayısal iddia yok; model `reply_tr` metni cevapta asla görünmez. `tests/agent/test_agent_answer_narration.py` — narrator verilmiş olsa bile cevap deterministik metne eşit; kısmi cevapta da. `tests/ui/test_ui_app.py` — planlayıcı notu etiketi.

**Bitti:** B2 kabul ölçütleri sağlanır; kullanıcıya giden hiçbir analitik cümle model tarafından serbestçe yazılmaz.

### İP-2 — B3 Aşama A: teslim tamamlanması ve claim bağı

**Kaynak:** B3 (Aşama A, madde 6–8), E5 (claim bağı). **Dosyalar:** `agent/deliverables.py`, `agent/loop.py`, `agent/completion.py`, `agent/contracts.py`.

1. `deliverables.py`'ye `DeliverableEvaluation` (status, `bound_step_ids` plan sırasıyla, `missing_step_ids`, `final_step_id`, `final_artifact` (id, version)) ekle. `compute_deliverable_statuses()` bir teslimi yalnız bağlı adımların **tamamı** doğrulanmış çıktı ürettiğinde `verified` saysın; eksik bağlı adım varsa `pending`, bağlı bir adım hata/ret verdi ve sonra aynı adımda başarı gelmediyse `failed`/`unavailable` (mevcut kod kuralları). Eski dict dönen API ince sarmalayıcı olarak kalsın.
2. `loop.py` answer dalı eksik teslim uyarısında eksik adımları adıyla söylesin ("`indexed` için `rebase` adımı çalışmadı").
3. Claim üretimi: claim yalnız teslimi tamamlayan (plan sırasında son bağlı) adımda üretilir. Claim'in artifact'ı o adımın kendi yayımladığı sürümdür; yayım yoksa (sql özeti, correlation, describe) adımın **girdi** tablosudur ve `artifact_role="input"` işaretlenir (İP-8 bunu kanıt artifact'ıyla değiştirir). Aktif tabloya ve `"none"` değerine geri düşüş kaldırılır. `VerifiedClaimRef`'e `artifact_role: Literal["output", "input", "evidence"]` ve `artifact_id != "none"` doğrulayıcısı eklenir.
4. `CompletionGate.evaluate()`, loop'un answer dalı ve `advance_conversation_state()` aynı `DeliverableEvaluation`'ı kullanır; `advance_conversation_state()` yalnız gerçekten doğrulanmış teslimleri kendi artifact referanslarıyla "verified" yazar.
5. Başarısız veya hiç çalışmamış bağlı adım `revise_plan` ile plandan çıkarılabilir; `_retroactive_deliverable_error` korunur.

**Testler:** `tests/agent/test_completion_gate.py`, `test_agent_answer_gate.py` — B3 yeniden üretimi (`plan → lakehouse → answer`) `OK` olamaz ve uyarı eksik adımı söyler; `plan → lakehouse → compute(rebase_index) → answer` gerçek endeks sütunuyla `OK` (endeksin ilk değeri 100, bağımsız hesap); iki bağlı üreticiden biri çalışmadan teslim tamamlanmaz; claim hiçbir zaman `"none"` veya ilgisiz tabloya bağlanmaz; saf tablo sorusu ve doğrulanmış null finding çalışmaya devam eder; `advance_conversation_state` testleri.

**Bitti:** B3 yeniden üretimi kapanır; `OK` bütün bağlı adımların doğrulanmış çıktısı anlamına gelir.

### İP-3 — B1: tek veri hattı, dönem karşılaştırması ve kapsam

**Kaynak:** B1 (madde 1–8). **Dosyalar:** `tools/lakehouse.py`, `lakehouse/tables.py`, `lakehouse/frequency_rule.py`, `curation/frequency.py`, `lakehouse/join.py`, `lakehouse/__init__.py`, `verification/frequency.py`, `config/policy/frequency.v1.json`, `config/agent/runtime.v1.json`.

1. `run_lakehouse()`: `validate_join`/`execute_validated_join`/`series_table_from_validated_join` yolunu kaldır; tablo her durumda `build_series_table()` ile kurulsun. Okumadan önce her farklı veri kümesi için `build_schema_snapshot()` + `issue_schema_capability()` + `require_schema_capability()` bütünlük denetimi çalışsın.
2. `build_series_table()`: `_read_once()` sonrasında her serinin pencere içindeki (dönüştürülmüş) dönem anahtarları tekil değilse `join_cardinality_violation`.
3. `multi_dataset_join_unsupported` ve `multi_series_cross_dataset_unsupported` kaldırılsın; `runtime.v1.json`'a `max_series_per_table` (başlangıç 12) eklensin, aşımda `too_many_series`. Pencere içinde hiç gözlemi olmayan istenmiş seri `series_out_of_window` ile adıyla reddedilsin; diğer kapsam farkları NULL + seri başına eksik dönem listesi (özet ve evidence) olarak raporlansın.
4. `lakehouse/join.py`: üretimde çağıranı kalmazsa kaldırılsın ve `lakehouse/__init__.py` dışa aktarımları temizlensin (ilgili testler `build_series_table` çok veri kümeli testlerine taşınsın); kalırsa pencere karşılaştırması S3 kuralına çekilsin.
5. **Tamlık:** `frequency.v1.json`'a `completeness` bloğu ekle: haftalık seride serinin kendi aralığı 7 gün; iki ardışık gözlem arası >7 gün olan hedef dönem `incomplete`; aylık→çeyrek/yıl için beklenen ay sayısı 3/12; günlük seride yayın takvimi kaydı yoksa `coverage_unverified` bayrağı; `incomplete_period_behavior: "refuse" | "null"` (başlangıç `refuse`). `frequency_rule_applied()` ve `curate_frequency()` aynı kuralı kullansın; Gold `quality.json` beklenen/gözlenen sayıyı yazsın.
6. **Haftalık akış:** `frequency.v1.json`'a `weekly_flow_month_assignment` (`"week_end_date"` + `disclose: true` veya `"refuse"`) ekle; ay sınırını aşan haftası olan akış dönüşümü seçilen kurala göre ya reddedilsin ya da uyarı + evidence kaydıyla yapılsın. Haftayı günlere bölme yok.
7. **Evidence:** `_table_evidence()` seri başına `native_frequency`, `conversion_method`, `policy_version`, `stored_cumulation`, dönem başına gözlem sayısı ve kapsam bayraklarını yazsın.
8. **Bağımsız doğrulayıcı:** `verification/frequency.py::verify_frequency_rule_applied` sorgu anı dönüşümünü de doğrulayacak biçimde genişletilsin: native satırları kendi okuması ve kuralı kendi uygulamasıyla yeniden hesaplar (üretici fonksiyonu çağırmaz); anahtar tekilliği, pencere, grain ve değerler eşleşmezse tablo yayımlanmaz.
9. Dönüşüm ve kapsam daralmasının kullanıcıya önceden bildirimi İP-12'de bağlanır.

**Testler:** `tests/lakehouse/test_lakehouse_frequency_conversion.py` — B1 yeniden üretimi gerçek `run_lakehouse()` ile iki aylık satır ve 110/10.75, 120/12.75; haftalık faiz + aylık stok `target_frequency=monthly` ile başarılı, hedef yoksa açık ret; bitiş ayının son haftası dahil, sonraki ayın ilk yayını hariç; ayın son haftası eksik → ret (veya NULL + gerekçe, seçilen davranış); farklı veri kümelerinde kapsamı farklı iki aylık seri reddedilmez; üç veri kümesinden seriler tek tabloda; evidence dönüşüm kaydı. `tests/lakehouse/test_frequency_cumulative_conversion.py`, `test_frequency_stored_cumulation.py` — kümülatif seriler ikinci kez ayrıştırılmaz. `tests/lakehouse/test_multi_series_join.py` yeni motora uyarlanır.

**Bitti:** B1 bitti koşulu: her yayımlanan tablonun değerleri, frekansı ve penceresi birlikte doğrulanır.

### İP-4 — B4: SQL köken, sabit ve join kuralları

**Kaynak:** B4 (madde 1–3, 5, 6, 8'in koruma kısmı, 9). **Dosyalar:** `lakehouse/sql.py`, `verification/sql.py`, `tools/sql.py`, `agent/sql_bridge.py`, `agent/refusal.py`, `config/agent/runtime.v1.json` (`sql` bloğu artık okunur).

1. **Köken:** `lakehouse/sql.py`'ye `output_lineage(tree, tables) -> dict[str, frozenset[tuple[str, str]]]` ekle: `sqlglot.optimizer.qualify.qualify()` + `sqlglot.lineage.lineage()` ile her çıktı sütununun girdi `(ref, sütun)` kümesi. Şema Arrow tablolarından verilir. `sqlglot==26.33.0` API'si uygulama sırasında doğrulanır; çözümlenemeyen çıktı `sql_lineage_unresolved` ile reddedilir.
2. **Sabitler:** `_manufactured_number()` yerine rol tabanlı kural: argümanında sütun olmayan aggregate (`AVG/SUM/MIN/MAX(sabit)`; `COUNT(*)`/`COUNT(1)` hariç) → ret; string literal'in sayısal CAST'i → ret; toplamsal konumda (`+`/`-`) serbest sayısal sabit → ret; sıfırla çarpım → ret; çarpan/bölen sabitler yalnız `runtime.v1.json` `sql.allowed_scale_constants` (başlangıç `[100, 1000, 1000000, 1000000000]`) veya gösterge sabitleri (−1/0/1) ise kabul. Kural bütün `SELECT`'lere (CTE ve alt sorgular dahil) uygulanır.
3. **JOIN koşulu:** `_check_join_condition()` her eşitlikte iki tarafın da sütun içerdiğini ve bu sütunların join'in iki farklı tarafına ait olduğunu (`qualify()` sonrası kaynak adına göre) doğrulasın; `1=1`, sabit karşılaştırma, tek taraflı eşitlik → `sql_join_condition_invalid`.
4. **Kardinalite:** `verification/sql.py::_check_join_key_cardinality` yerine `lakehouse/sql.py::execute_sql()` içinde, tablolar kaydedildikten sonra ve ana sorgudan önce, her `JOIN` için probe sorgusu: sağ taraf (`join.this`: tablo, CTE veya alt sorgu) ve sol taraf (FROM + önceki join'ler, `WITH` bloğu eklenerek) için `SELECT <o tarafa ait anahtar ifadeleri> FROM (<taraf>) GROUP BY <aynı ifadeler> HAVING COUNT(*) > 1 LIMIT 1`. Satır dönerse `sql_join_many_to_many_unsupported`; probe kurulamazsa `sql_join_not_verifiable`. Probe'lar aynı kilitli bağlantıda ve aynı süre/bellek sınırıyla çalışır. Bileşik anahtar tuple olarak değerlendirilir.
5. **Tablo koruma:** `agent/sql_bridge.py::check_table_preserved()` sonuçta anahtar tekrarını reddetsin; anahtar bulunamazsa başarı vermesin (`table_preservation_unverifiable`).
6. **Ekstrapolasyon:** Geçmiş değer + fark gibi ileri dönük tahmin kalıpları sayısal claim üretemez; İP-4b'deki tipli alt küme dışında kalan sorgular yalnız keşif sonucu olur (`verified_answer_tr=None`, özet teslimini karşılamaz).
7. **Ret kodları:** Yeni kodlar (`sql_join_condition_invalid`, `sql_join_not_verifiable`, `sql_lineage_unresolved`, `table_preservation_unverifiable`) `refusal.py`'de açıklanır ve planner'ın yeniden planlaması için uyarı metni taşır.

**Testler:** `tests/lakehouse/test_sql_policy.py`, `test_sql_tool.py` — B4 tablosundaki sekiz güvensiz sorgu `OK` olamaz; doğrudan join reddi korunur; CTE/alias/CAST ile tekillik aşılamaz; tekil bileşik anahtar ve `GROUP BY` sonrası tekilleşen girdi kabul; `COUNT(*)`, sütun toplamı/ortalaması, kayıtlı ölçek (`* 100`) çalışır; mükerrer anahtarlı koruma sonucu reddedilir.

**Bitti:** SQL'in çalışması ile sonucun yayımlanabilirliği ayrışır; AST biçimi değiştirmek köken ve kardinalite kurallarını aşamaz.

### İP-5 — E1: seri çözümleyicinin yanlış `exact` üretmesini engelle

**Kaynak:** E1. **Dosyalar:** `catalog/matching.py`, `catalog/resolve.py`, `config/catalog/series_matching.v1.json`, `scripts/build_catalog_phrase_slice.py`, `scripts/evaluate_catalog_phrases.py`, `tests/fixtures/catalog_phrases_v1.json`, `tests/fixtures/catalog_phrase_slice_v1.json`, yeni `tests/fixtures/catalog_phrase_full_baseline_v1.json`, `agent/answer_composition.py` (seri adı cümlesi, İP-13 ile uyumlu).

1. Dilim üreticisi her etiketli ifade için tam katalogdaki ilk 25 `rank_series()` sonucunu dilime eklesin; dilim aktif bundle'a yeniden sabitlensin (yerel veri paketi gerekir; kullanıcıya bildir).
2. Etiket setine fiyat/ürün riskini temsil eden ifadeler eklensin ("benzin fiyatı", "motorin fiyatı", "elektrik fiyatı", "doğalgaz fiyatı"); hedefler katalogdaki gerçek seri adlarıyla elle belirlenir, yoksa `none`.
3. `series_matching.v1.json`'a `stem.inflectional_endings` ve `generic_terms` eklensin. `SeriesMatching.matches()` kesme eşleşmesinde fazla kısım çekim eki listesinde değilse eşleşmeyi reddetsin; yapım ekleri (`-li/-lı/-lu/-lü`, `-siz`, `-ci`, `-lik`, `-er/-ar`) hiçbir zaman gerekçe olmasın.
4. `resolve.py`: ad örtüşmesiyle kazanılan `exact` için E1 madde 3'teki üç koşul (bütün içerik kelimeleri karşılanmış; en az bir ayırt edici kelime; en az bir ayırt edici kelime birebir/alias eşleşmesi); sağlanmazsa `ambiguous`. Skor ve hüküm tek yerde kalır; `rank_series()` ile tutarlılık testi korunur.
5. `evaluate_catalog_phrases.py --check <taban>`: yanlış `exact` > 0 veya top-5 tabanın altına düşerse sıfırdan farklı çıkış. `tests/lakehouse/test_catalog_phrase_full_catalog.py`: aktif acquired bundle yoksa açık gerekçeyle skip; varsa kontrolü çalıştırır.
6. Temiz `exact`'te de cevap seçilen serinin adını, kaynağını ve frekansını söyler (deterministik cümle; İP-13'teki renderer ile).

**Testler:** `tests/lakehouse/test_series_morphology.py` (yapım eki çakışmaları eşleşmez; çekim ekleri eşleşir), `test_series_resolution.py` (genel kelime + kök kesmesi `exact` üretmez; alias `exact` kalır), `test_catalog_phrase_gate.py` (genişletilmiş dilimde `known_false_exact=[]`), uçtan uca "benzin fiyatı" sorusu yanlış seriyle `OK` olmaz.

**Bitti:** Tam katalogda yanlış `exact` 0, top-5 ≥ 32/42; kapı çevrimdışı çalışır; kullanılan seri cevapta adıyla görünür.

### İP-6 — E2: kanonik birim modeli ve birim bilinçli hesap

**Kaynak:** E2, B4 madde 8. **Dosyalar:** yeni `config/units/units.v1.json`, yeni `src/peanottsmor/policy/units.py`, `contracts` (`SeriesMeta.unit_canonical`, `TableColumn`), `catalog/loader.py`, `analytics/operators/measures.py`, `agent/sql_bridge.py`, `lakehouse/sql.py`/`tools/sql.py`, `tools/visualize.py`, `scripts/measure_coverage.py`.

1. Birim kaydını oluştur; katalogdaki bütün ham birim metinlerini (BDDK kodları, EVDS Türkçe metinleri) eşle; tanınmayanlar `unknown`. Kayıt yüklenirken yinelenen/çelişen eşleme hata verir.
2. `policy/units.py`: `canonical_unit()`, `same_quantity()`, `scale_factor()`; `catalog/loader.py` hem çekirdek hem oturum kataloğunda `unit_canonical` doldurur.
3. `measures.py`: türetilmiş sütun birimleri kanonik birimden; `ratio_output()`/`compare_columns()` kanonik karşılaştırma. Ölçek farkı için tek davranış seç ve testle sabitle (öneri: kayıtlı `unit_alignment` ile hesap; lineage'a `from/to/factor` yazılır).
4. SQL: İP-4'teki köken ile her aritmetik ifadenin girdi sütunları bilinir; farklı `quantity`/`currency` → `sql_unit_mismatch`; yalnız ölçek farkı → ret veya girdilerin kayıtlı ölçeğe normalleştirilmesi + evidence kaydı (İP-6'da seçilen davranışla aynı). SQL çıktı sütunlarının kanonik birimi türetilip yayımlanan tabloya yazılır.
5. `visualize.py` eksen gruplamasını kanonik birimle yapar; etiketler `label_tr`.
6. `measure_coverage.py` tanınmayan birimli hazır seri sayısını raporlar.

**Testler:** birim kaydı eşlemeleri ve `unknown`; `TRY_million`/`milyon TL` oranı kabul; `TRY_million`/`bin TL` seçilen davranış; E2 yeniden üretimindeki SQL sorgusu doğrulanmış claim üretmez (veya hizalanmış doğru sonucu verir); aynı kanonik birimin iki yazımı tek eksende.

**Bitti:** Hiçbir yol farklı birim/para birimi/ölçeği sessizce birleştirmez.

### İP-7 — B5: belge çıkarımında pasaj, tam değer ve alan kökeni

**Kaynak:** B5 (madde 1–8). **Dosyalar:** `tools/document.py`, `web/ocr.py` (`MiaDocumentExtractor` istemi), `contracts/document.py`, `agent/sql_bridge.py`, `agent/executor.py`, `tools/correlation.py`, `tools/describe.py`, `tools/visualize.py`, `analytics/compute.py`.

1. `_extract_model_fields()`: `locator → pasaj` haritası; alıntı yalnız belirtilen locator'ın pasaj metninde aranır; belge sha256, locator, karakter span'i ve kırpma sınırı hücre provenance'ına yazılır.
2. Değer: alıntı içindeki sayısal token'lar sınırlarıyla ayrıştırılır; model değeri ancak bir token'ın tam metniyle (boşluk normalizasyonu dışında) eşleşirse kabul edilir ve sayı deterministik parser'la token'dan üretilir (`20` ≠ `200`). Extractor istemi değer yerine alan eşlemesi + span istemeye güncellenir.
3. Alan–etiket ilişkisi: alan adı (Türkçe biçimbilimsel eşleşmeyle, `catalog/matching.py`) aynı pasajda değer token'ından önce geçmeli ve arada başka etiketli sayı olmamalı; tablo hücresinde satır/sütun başlığı kullanılır. Doğrulanamayan ilişki `unverified`.
4. `contracts/document.py`: `extraction_method` (`parsed | model`) ile `verification_status` (`verified | unverified | ambiguous | missing`) ayrı alanlar.
5. Ortak uygunluk kontrolü: `agent/sql_bridge.py::uncertain_source_columns()` `unverified`'ı da belirsiz sayar; correlation, describe, visualize ve compute aynı yardımcıyı kullanır; belirsiz sütunu okuyan sonuç kesin claim olamaz, ilgisiz doğrulanmış sütunla sınırlı analiz çalışır.
6. Belge artifact'ı veya pasaj metni değişirse eski hücre kanıtı yüklemede geçersiz sayılır.
7. Doğrulanamayan çıkarım `extraction_not_verifiable` + eksik locator/span/alan listesi ile planner'a döner.

**Testler:** `tests/web/test_document_tool.py` — B5 bileşik örnek ve üç tekil kusur doğrulanmış hücre üretemez; aynı sayı birden fazla pasajda geçerken yanlış locator reddi; alan yer değiştirmesi reddi; `-20`, `%20`, `1.234,56`, `1,234.56`, unicode boşluk, parantezli negatif; doğru eşleşmiş model çıkarımı çalışır; belirsiz hücreyi okuyan SQL/correlation/compute kesin claim olmaz; belge değişince eski kanıt geçersiz. Ajan düzeyi: çıkarım reddi replan veya gerekçeli duruş üretir.

**Bitti:** B5 bitti koşulu.

## 5. Faz 2 — Ortak altyapı

### İP-8 — E5: kalıcı kanıt kaydı ve korelasyonun bağımsız doğrulaması

**Kaynak:** E5, B3 madde 5–6, B4 madde 7, B2 madde 6. **Dosyalar:** `contracts/evidence.py`, `evidence/artifacts.py`, `agent/contracts.py` (`AgentObservation.evidence_ref`, `arguments_digest`; `VerifiedClaimRef`), `agent/executor.py`, `agent/loop.py`, yeni `verification/correlation.py`, `tools/correlation.py`, `tools/describe.py`, `ui/app.py`, `evidence/dashboard.py`.

1. S1'i uygula: `ToolCallEvidence` + `publish_tool_evidence()`; `ArtifactStore.load()` bu türü hash doğrulamasıyla yükler.
2. `verified_answer_tr` üreten her adım (sql, correlation, describe, document excerpt, analitik araçlar) kanıt yayımlar; `AgentObservation.evidence_ref` ve `arguments_digest` doldurulur; `VerifiedClaimRef` kanıta bağlanır (`artifact_role="evidence"`), İP-2'deki `input` geçici bağı kaldırılır.
3. Claim kaydı B2 madde 6'daki alanları taşır: kaynak/sürüm, özne (seri/sütun görünen adı), ölçü, işaretli değer, kanonik birim, dönem, yöntem, belirsizlik/ret niteliği. Renderer (İP-13) yalnız bu kayıttan metin üretir.
4. `verification/correlation.py`: Pearson (Decimal) ve Spearman (bağlı sıralarda ortalama sıra) bağımsız hesap; SciPy ile göreli tolerans karşılaştırması; uyuşmazlık `verification_failed`. Düzey serilerinde ortak trend uyarısı deterministik şablondan.
5. UI transkripti her adım için araç, temizlenmiş argümanlar (SQL metni kod bloğunda), girdi sürümleri, kanıt referansı ve doğrulama durumunu gösterir; dashboard kanıt referanslarını taşır; planner bağlamına yalnız digest girer.

**Testler:** SQL özet sorgusu kanıt yayımlar (sorgu metni, normalize hash, girdi sürümü/sha256); kanıt dosyası değişince yükleme hatası; korelasyon sonucu bozulduğunda doğrulayıcı yakalar; hiçbir claim `none`/ilgisiz tablo taşımaz; UI'da SQL metni görünür (AppTest).

**Bitti:** Cevaba giren her sayının araç, parametre, girdi sürümü ve doğrulama kaydı kalıcıdır ve kullanıcıya gösterilebilir.

### İP-4b — B4: sayısal SQL claim'leri için tipli alt küme ve bağımsız yeniden hesaplama

**Kaynak:** B4 madde 4, 7. **Bağımlılık:** İP-4, İP-6, İP-8. **Dosyalar:** `verification/sql.py`, yeni `verification/sql_claims.py`, `agent/executor.py`, `agent/refusal.py`, planner istemi.

1. Sayısal claim üretebilecek SQL biçimlerini tipli olarak tanımla (`SqlClaimShape`): (a) tek tablo üzerinde, girdi sütunlarını literal/sütunla karşılaştıran `WHERE` ve girdi sütunlarıyla `GROUP BY` içeren `COUNT/SUM/AVG/MIN/MAX`; (b) koşullu sayım (`COUNT(CASE WHEN … THEN 1 END)`); (c) aynı satırdaki sütunlar arası kayıtlı ölçekli aritmetik (oran/fark); (d) tekil ve artan zaman anahtarı üzerinde `LAG` farkı; (e) doğrulanmış 1:1 join'ler üzerinde bunların birleşimi.
2. Her biçim için Polars ile, AST'den çıkarılan parametrelerle bağımsız yeniden hesaplama; aynı sabitlenmiş Arrow girdileri üzerinde, tolerans ve null politikasıyla (COUNT ile SUM/AVG farkı, boş sonuç, sıfıra bölme, sonlu olmayan değer açıkça).
3. Tipli alt küme dışındaki sorgular çalışabilir ama yalnız keşif sonucu olur: önizleme döner, `verified_answer_tr=None`, özet teslimini karşılamaz; planner'a "bu hesap için compute/describe kullan veya sorguyu desteklenen biçime getir" uyarısı döner.
4. Doğrulama raporu S1 kanıtına yazılır.

**Testler:** G02 koşullu sayım fixture'ı (Goal_Uygulama_Plani §7 oracle'ı: faiz düşen dönem 4, faiz düşerken kredi artmayan 2) bağımsız doğrulanır; yürütücü sonucu testte bozulduğunda doğrulayıcı yakalar; desteklenmeyen biçim claim üretmez; COUNT/AVG null farkı, sıfıra bölme.

**Bitti:** SQL'den gelen her sayısal claim tipli bir biçime ve bağımsız yeniden hesaplamaya bağlıdır.

### İP-9 — E4: araç bütçesi, kalan süre ve bağlam sınırı

**Kaynak:** E4. **Dosyalar:** `agent/runtime.py`, `config/settings.py`, `config/agent/runtime.v1.json`, `config/agent/providers.v1.json`, `agent/loop.py`, `agent/planner.py`, `agent/executor.py`, `agent/catalogue.py`, `lakehouse/sql.py`, `web/fetch.py`, `web/ocr.py`, `catalog/embedding.py`, `tools/registry.py`.

1. Sınırların tek kaynağı: soru başı sınırlar `runtime.v1.json`'dan, model yetenekleri `providers.v1.json`'dan; yinelenen alanlar silinir; `load_agent_budget()`, `Settings.from_env()` ve `lakehouse/sql.py` sabitleri config'i okur.
2. `max_tool_calls` loop'ta `execute_action()` öncesinde denetlenir; `compute` işlem listesi ayrı ayrı sayılır; aşımda `budget_exhausted` + doğrulanmış kısmi sonuç.
3. S4: `AgentPlanner.plan()`'a isteğe bağlı `deadline_monotonic` (yalnız destekleyen planner'a); `MiaAgentPlanner` istek başına `timeout=min(ayar, kalan - pay)`; kalan < `min_planner_seconds` ise çağrı yok, `timeout`. Planner döndükten sonra süre yeniden denetlenir. `execute_action()` kalan süreyi SQL, fetch, OCR, belge çıkarımı ve embedding çağrılarına iletir.
4. `ToolSpec.default_timeout_seconds` araç başı üst sınır olur; kullanılmayan `requires_active_table`, `intent_tags`, `negative_intent_tags`, `mutates_table` bir tüketiciye bağlanır ya da silinir.
5. Bağlam: `max_planner_context_bytes` uygulanır — ilk turda kısa araç menüsü; ayrıntılı parametre açıklaması yalnız açık adımı olan araçlar için; tam JSON şeması menüyle aynı bilgiyi taşıyorsa kısaltılır (İP-19'daki canlı ölçümle teyit edilene kadar kısaltma bir config bayrağının arkasında kalır); aşımda sabit kırpma sırası (eski oturum turları → eski gözlem ayrıntıları → önizlemeler); her turun bayt sayısı loglanır.

**Testler:** `max_tool_calls` aşımı; sahte planner'a iletilen zaman aşımı kalan süreyi aşmaz; süre bittikten sonra araç çalışmaz (sahte saat); SQL/fetch/OCR zaman aşımları sınırlı; ilk tur ve en kötü durum sentetik orta tur istemleri sınırın altında; config tüketim testi.

**Bitti:** E4 bitti koşulu.

### İP-10 — E6: kanonik dönem anahtarı, belge tablosu ve dış seri biçimi

**Kaynak:** E6, S3. **Dosyalar:** yeni `normalization/periods.py`, `web/monthly_series.py`, `tools/document.py`, yeni `config/web/document_extraction.v1.json`, `tools/ingest_series.py`, `lakehouse/promotion.py`, `lakehouse/approval.py` (onay metni), testler.

1. S3 modülünü oluştur; `monthly_series.py` ve `document.py` onu kullanır; çeyrek ve hafta biçimleri eklenir; belirsiz gün/ay sırası tahmin edilmez.
2. `document.py::_extract()` sütun türünü önce belirler (başlık `period_headers` listesinde veya değerlerin ≥%80'i dönem); dönem sütunu asla sayıya çevrilmez; kanonik anahtar `period` (veya `period_<sütun>`) sütununda provenance ile yayımlanır.
3. Sayı ayrıştırıcısı: parantezli negatif, unicode eksi, yüzde işareti (değer + sütun birimi `percent`).
4. `MonthlySeriesExtractionRequest`'e `locale`; yerel ayarsız tek ayırıcı + üç hane her ölçü tipinde `ambiguous_number_format`; seçilen yerel ayar Silver manifestine.
5. `IngestSeriesRequest`'e politika ile doğrulanan `period_aggregation`; fiyat/endeks varsayılanı dönem sonu; seçim onay metninde ve cevapta görünür.
6. Ajan düzeyi uçtan uca test: belge tablosu ("Ocak 2024", "01.2024") + lakehouse aylık tablo → `sql` join (kanonik dönem) → bağımsız oracle; aynı akış `ingest_series` + `lakehouse(extend_active)` ile.

**Testler:** E6 kabul ölçütleri.

**Bitti:** Dış yapısal veri lakehouse verisiyle kanonik dönem anahtarında, biçim tahmini yapılmadan birleştirilebilir.

## 6. Faz 3 — Eksik yetenekler

### İP-11 — E3: netleştirme aksiyonu ve doğru ret açıklamaları

**Kaynak:** E3. **Bağımlılık:** İP-1. **Dosyalar:** `agent/contracts.py` (`ClarifyAgentAction`, `StopAgentAction.reason_code += speculative_question`, `AgentResumeState` genişletmesi), `agent/loop.py`, `agent/planner.py`, `agent/refusal.py`, `agent/series_provenance.py` (`user_selected`), `ui/app.py`, `config/assistant/persona.v1.json` (soru şablonları).

1. `ClarifyAgentAction`: `reason_code`, `options` (bu koşuda gösterilmiş seri id'leri/varlık adları), isteğe bağlı `missing`; soru metni şablondan üretilir.
2. Loop: geçersiz seçenek → `INVALID`; geçerli → `WAITING` + `clarification_required` + `pending_clarification` + resume durumu.
3. `run_agent(resume=…, clarification_choice=…)`: seçim `user_choice` gözlemi; seri seçimi `user_selected` provenance'ı ve cevapta deterministik cümle.
4. UI: seçenek düğmeleri; "Başka bir şey" yeni soru olarak oturum bağlamıyla.
5. Planner istemi `stop(missing_context) ile sor` talimatı yerine `clarify`; `tanim_farki=true` → `clarify(definition_difference)`.
6. Ret metinleri yeniden yazılır; `missing_context` yalnız aktif tablo yokluğu; `speculative_question` metni; üretilebilen her hata kodunun açıklaması ve "tarif" sözcüğünün yokluğu testle korunur.

**Testler:** E3 kabul ölçütleri.

**Bitti:** Kullanıcı kararı gerektiğinde sistem neyi sorduğunu seçenekleriyle gösterir; her durma gerekçesi doğru.

### İP-12 — E11: bilgilendirme ve onay politikası

**Kaynak:** E11, B1 madde 8. **Bağımlılık:** İP-11 (definition_difference → clarify). **Dosyalar:** yeni `config/policy/approval.v1.json`, `lakehouse/approval.py`, `contracts/approval.py`, `agent/executor.py`, `agent/loop.py`, `agent/contracts.py` (`AgentProgressEvent.stage="notice"`), `agent/completion.py` (Bilgilendirmeler bölümü), `ui/agent_progress.py`, `ui/app.py`.

1. Politika dosyası ve karar türleri (E11 madde 1'deki başlangıç değerleri).
2. Değerlendirme noktaları: `web_search`, `web_url`, `ingest_series` öncesi; lakehouse/sql sonrası dönüşüm, dönem düşmesi ve belirsiz hücre dışlaması; modelin aday seçtiği `lakehouse` çağrısı öncesi.
3. `notify` → çağrıdan önce `notice` olayı + cevapta "Bilgilendirmeler"; `confirm` → mevcut `WAITING`/resume.

**Testler:** E11 kabul ölçütleri.

**Bitti:** Goal.md §2'de sayılan işlemler için bilgilendirme/onay politikaya göre önceden gerçekleşir.

### İP-13 — E9 + B2 madde 5–7: güvenli renderer ve sunum standardı

**Kaynak:** E9, B2 madde 5–7, E1 madde 5. **Bağımlılık:** İP-6 (birim etiketleri), İP-8 (claim kaydı). **Dosyalar:** `evidence/artifacts.py` (sütun gösterim metadatası), `tools/lakehouse.py`, `analytics/compute.py`, `agent/executor.py` (`_render_sql_summary_tr`), `agent/answer_composition.py`, `tools/visualize.py`, `ui/app.py`, `evidence/dashboard.py`, yeni `config/assistant/answer_templates.v1.json` (bağlaç ve cümle şablonları).

1. Sütun gösterim metadatası (S5) bütün tablo üreticilerinde doldurulur.
2. Cevap renderer'ı yalnız claim kayıtlarından ve şablonlardan metin üretir; gerçek frekans sözcüğü; seri görünen adları ve kaynakları; Türkçe sayı biçimi ve birim; teknik kimlik yok. Aynı renderer son cevap, kısmi cevap, oturum geçmişi ve dashboard için kullanılır.
3. İsteğe bağlı akıcılık (B2 madde 5): model yalnız claim kimliklerinin sırasını ve şablon kimliklerini döndürebilir; renderer bunun var olan claim'lerin bir permütasyonu olduğunu doğrular; başka hiçbir şeyi kabul etmez. Bu mod varsayılan olarak kapalıdır.
4. UI tablosu görünen adlar + "Kaynak · Birim · Frekans · Dönem" satırı; CSV yanında `metadata.json`.
5. Grafik: başlık/alt başlık (kaynak, frekans, dönem), eksen birimleri, her serinin son değer etiketi, `annotate_breaks` ile kırılma dönemleri (değerler yalnız tablodan).
6. Pano: dashboard aynı metadata ve etiketleri kullanır; `report` teslimi, aynı çalıştırmanın bütün doğrulanmış grafik ve tablolarını tek HTML'de toplayabilir (yeni değer üretmez).

**Testler:** E9 kabul ölçütleri + B2 madde 5 permütasyon testi (ekleme/çıkarma/yer değiştirme reddi).

**Bitti:** E9 bitti koşulu ve B2 bitti koşulu birlikte sağlanır.

### İP-14 — E7: kullanıcı dosyası yükleme

**Kaynak:** E7. **Bağımlılık:** İP-7 (belge kökeni), İP-10 (dönem anahtarı). **Dosyalar:** `ui/app.py`, `web/artifacts.py` (`publish_uploaded_document`), `web/fetch.py` (`_sniff_media_type` yeniden kullanımı), `agent/loop.py` (yüklenen belge referansları ve "adı verilen kaynak" kuralı), `agent/planner.py` (bağlam alanı).

Adımlar E7 çözümündeki beş maddedir.

**Testler:** E7 kabul ölçütleri (ağ kapalıyken CSV/XLSX/PDF/PNG → extract → sql; tür/boyut reddi; "Yeni analiz" temizliği).

**Bitti:** İnternetsiz ortamda yüklenen belge aynı oturumda lakehouse verisiyle analiz edilebilir.

### İP-15 — E8: FinTürk panel tablosu

**Kaynak:** E8. **Bağımlılık:** İP-3. **Dosyalar:** `tools/lakehouse.py` (`layout`, `entities`), `lakehouse/tables.py`, `evidence/artifacts.py` (panel yayını), `agent/sql_bridge.py`, `tools/catalog.py` (`describe` varlık listesi), analitik araçların panel reddi, `tools/visualize.py`.

Adımlar E8 çözümündeki altı maddedir.

**Testler:** E8 kabul ölçütleri (ajan düzeyi "en yüksek 5 il" oracle ile; toplam satırı hariç; analitik araç reddi).

**Bitti:** FinTürk il dağılımı ve sıralaması ajan yolundan, çift sayım olmadan yapılabilir.

### İP-16 — E10: bağlamsal zenginleştirme

**Kaynak:** E10. **Bağımlılık:** İP-12 (bildirim). **Dosyalar:** yeni `config/domains/finance/related_indicators.v1.json` (ve boş sağlık örneği), `tools/catalog.py` (`operation="related"`), `agent/loop.py` (deterministik öneri çağrısı), `agent/completion.py` (öneri notu), `agent/plan_validation.py` (isteğe bağlı `enrichment` teslimleri), planner istemi.

Adımlar E10 çözümündeki dört maddedir.

**Testler:** E10 kabul ölçütleri.

**Bitti:** Tamamlayıcı göstergeler incelenmiş, alan bağımsız bir kayıttan önerilir ve kullanıcı bilgisiyle analize bağlanabilir.

### İP-17 — B3 Aşama B/C: adım rolleri ve tipli teslim gereksinimi

**Kaynak:** B3 madde 1–4, 7. **Bağımlılık:** İP-2, İP-8. **Dosyalar:** `agent/contracts.py` (`PlannedStep.role`, `inputs_for`/`produces`, `DeliverableSpec.requirement`), `agent/plan_validation.py`, `agent/deliverables.py`, `agent/planner.py`, `agent/catalogue.py`.

1. **Aşama B:** `PlannedStep`'e `produces` (teslimi oluşturan) ve `inputs_for` (hazırlık) ayrımı; varsayılan `all_of`, açık `any_of` alternatifleri. Geriye uyumluluk: eski `outputs_for` İP-2'deki `all_of` anlamıyla okunmaya devam eder.
2. **Aşama C:** `DeliverableSpec.requirement` isteğe bağlı tipli alan: `operation` (katalogdaki operatör/araç kümesinden enum), `target_ref` (sütun veya seri), `params` (ör. `base_period`), `period`, `frequency`, `output_kind`. Çözülmemiş alan `unresolved`; sunucu gözlemlerden doldurur. `CompletionGate`, `requirement.operation` belirtilmişse o işlemin ilgili parametrelerle gerçekten çalıştığını kanıt kaydından (S1) doğrular.
3. Yeniden planlamada zorunlu gereksinim silinemez, tablo isteği kanıta indirgenemez (mevcut kural genişler); başarılı retry eski hatayı yalnız aynı işin doğrulanmış yeni sonucuysa kapatır.
4. Qwen 27B üzerindeki etki İP-19'da ölçülür; JSON geçerliliği düşerse alanlar isteğe bağlı kalır ve sunucu tarafından türetilir.

**Testler:** B3 kabul ölçütlerinin kalanı (açık alternatif üretici; `requirement.operation=rebase_index` iken rebase çalışmadan tamamlanma yok; yanlış parametreyle çalışan işlem gereksinimi karşılamaz).

**Bitti:** B3 bitti koşulu tamamen sağlanır.

### İP-18 — E18: frekans bağımsız tablo genişletme

**Kaynak:** E18. **Bağımlılık:** İP-10. **Dosyalar:** `lakehouse/extend.py`, `tools/lakehouse.py` (`_parent_from_recipe`, pencere hesabı).

1. Genişletme anahtarı tablonun frekansındaki S3 kanonik anahtarıdır; frekans evidence'taki `runtime_frequency`'den okunur.
2. Eklenen seri gerekirse politika ile tablonun frekansına indirilir; upsampling reddi korunur.

**Testler:** haftalık tabloya haftalık seri; çeyreklik tabloya aylıktan indirilmiş seri; uyumsuz ve indirilemeyen seri reddi; mevcut aylık genişletme testleri geçer.

**Bitti:** Oturumdaki çalışma tablosu frekansından bağımsız olarak korunup genişletilebilir.

## 7. Faz 4 — Kabul

### İP-19 — E12: ürün ayarıyla ölçüm, doğruluk oracle'ı, veri paketi sabitleme, demo hazırlığı

**Kaynak:** E12. **Bağımlılık:** Faz 1–3. **Dosyalar:** `scripts/evaluate_agent_live.py`, `scripts/evaluate_agent.py`, `tests/fixtures/agentic/`, yeni `config/data/bundle.v1.json`, `scripts/data_bundle.py`, yeni `scripts/check_demo_ready.py`, `README.md`, `.env.example`, `deploy/searxng/settings.yml` (belgeleme/isteğe bağlı motor listesi).

1. `--settings-profile product|repair` (varsayılan `product`); her kayda ayar anlık görüntüsü, `git rev-parse HEAD` ve çalışma ağacı durumu; farklı commit kayıtları tek özetçe birleşmez.
2. Format onarımı varsayılanı iki profil ölçülerek `providers.v1.json`'da tek yerde belirlenir.
3. Sayısal senaryolar için bağımsız hesaplanmış beklenen değerler; `correct_ok | wrong_ok | honest_incomplete | crashed` sınıflaması; belge/OCR senaryolarında elle karşılaştırma sonucu aynı sınıflarla.
4. `config/data/bundle.v1.json` ve `data_bundle.py fetch` varsayılanı sabit etiket (`--latest` açık seçenek); açılışta/kontrol betiğinde katalog revizyonu eşleşmesi.
5. `check_demo_ready.py` kontrol listesi (anahtar yazdırılmaz; indirme/yayın yok).
6. README/.env.example: web arama için SearXNG gerekliliği ve sorgulanan motorlar.
7. Kullanıcının açık izniyle güncel HEAD'de T03, `catalog_binding` ve `demo_chain` gruplarının ürün profilinde canlı koşusu.

**Kabul hedefleri (canlı, ayrı yetkiyle):** `wrong_ok = 0`; `correct_ok` ≥ %90 (sabit grup); G01–G04 her biri en az bir kez tamamlanır; `catalog_binding` yanlış bağlama oranı raporlanır ve E1 sonrası tabana göre düşer; demo zinciri (konut kredisi + faiz → faiz düşüp kredinin artmadığı dönemler → dünya piyasaları → reel kredi → KFE sütunu → iki eksenli grafik) ve Borsa İstanbul Altın İşlemleri PDF/XLSX senaryosu elle kaynağa karşı kontrol edilir.

**Çevrimdışı testler:** kayıt biçimi, puanlama fonksiyonu, sabit paket kontrolü, `fetch` varsayılanı.

**Bitti:** E12 bitti koşulu.

## 8. Faz 5 — Hijyen ve sertleştirme

| İP | Bulgu | Adımlar | Kabul |
|---|---|---|---|
| İP-20 | E13 oturum temizliği | Arama aday deposunu oturum alanına taşı veya `clear_session`/`sweep_expired_sessions` içinde oturumun `run_id`'lerine ait ve süresi dolan satırları sil; süpürmeyi zaman damgalı kontrolle (en çok 10 dakikada bir) her render'da değerlendir; eski `data/artifacts` temizliğini kurulum talimatına ekle. | `clear_session` sonrası aday satırı yok; sahte saatle ikinci süpürme de çalışır. |
| İP-21 | E14 ölü/soruya özel kod | `rg` ile tüketici yokluğunu yeniden doğrula; `config/scripts/` ve `web/extractors/` (+ testleri) kaldır ya da gerekli fixture'ları genel parser testlerine taşı; ret metinleri İP-11 ile güncel. | Tam suite yeşil; soruya/kaynağa özel tarif runtime/config'te yok. |
| İP-22 | E15 alan bağımsızlığı | Planner istemindeki alan-özel kuralları `config/domains/<alan>/planner_hints.v1.json`'a taşı; etkin alanı config'ten oku; persona alan başına; sağlık fixture kökünde `ScriptedPlanner` ile uçtan uca `run_agent()` testi. | Sağlık alanında istemde finans terimi yok; uçtan uca test geçer. |
| İP-23 | E16 güvenilmeyen içerik | Planner bağlamında güvenilmeyen metni ayrı alanda taşı ve "doğrulanmış ifadeler"den ayır; `web_url` yalnız soru/arama adayı/okunmuş belge bağlantısı/`reviewed_official` kökenli URL'leri kabul etsin (`url_not_from_trusted_origin`); UI'da dış metni kaçışlı göster. | Belgedeki talimatla uydurulan URL çağrılamaz; alıntılar UI'da bağlantıya dönüşmez. |
| İP-24 | E17 EVDS kapsamı | İP-6 birim kaydıyla eksik birimleri çöz; kalan `needs_definition_check` serileri için semantik inceleme kuyruğunu tamamla ve kullanıcı izniyle yayımla; `priority_demo_gaps`'i yeniden ölç; `measure_coverage.py` ile raporla. | `needs_definition_check` ölçülerek azalır; demo öncelikli seriler `ready`. |

## 9. Goal.md izlenebilirlik matrisi

| Goal.md maddesi | İlgili bulgular | İş paketleri |
|---|---|---|
| §1 Plan → araç → gözlem → replan → yalnız doğrulanmış sonuçtan cevap | B2, B3, E3, E5 | İP-1, İP-2, İP-8, İP-11, İP-17 |
| §1 Sohbet istisnası planlama yapmaz, sayısal iddia üretmez | B2 | İP-1 |
| §1 Kapsam dışı/veri yok/spekülatif soruda gerekçeli durma | E3, B4 (ekstrapolasyon) | İP-11, İP-4, İP-4b |
| §2 Doğal dil ile veri analizi; ilişkili veriyi bağlama | E1 | İP-5 |
| §2 Reel dönüşüm, baz endeks, oran, yüzde değişim | E2 | İP-6 |
| §2 Anomali, korelasyon/nedensellik, kırılma | E5 (korelasyon doğrulaması), E9 (kırılma etiketi) | İP-8, İP-13 |
| §2 Web arama, URL/belge okuma, ortak dönem anahtarıyla join | B5, E6, E7 | İP-7, İP-10, İP-14 |
| §2 Bağlamsal zenginleştirme | E10 | İP-16 |
| §2 İzlenebilirlik ve doğrulama | B4, E5 | İP-4b, İP-8 |
| §2 Oturum bağlamı, tabloyu koruyarak sütun ekleme | E18 (ve mevcut aylık yol) | İP-18 |
| §2 Karar destek çıktıları, çift eksen, dönem sonu ve kırılma etiketleri | E9 | İP-13 |
| §2 Kullanıcı onayı ve şeffaflık | E11, B1 madde 8 | İP-12 |
| §2 Türkçe ve alan terminolojisi; kaynak/birim/dönem/frekans | E9, E2 | İP-13, İP-6 |
| §3 Bronze/Silver/Gold; Silver'da birim/frekans standardı | E2, E17 | İP-6, İP-24 |
| §3 BDDK kümülatif serilerin ayrıştırılması | — (yeniden doğrulandı: Kâr/Zarar YTD serileri Silver/Gold'da dönemsel akım) | — |
| §3 Upsampling yok; stok/akım kurallı downsampling | B1 | İP-3 |
| §3 FinTürk ve EVDS kapsamı | E8, E17 | İP-15, İP-24 |
| §3 Dış veri geçici alanda, oturum sonunda temizlenir | E13, E7 | İP-20, İP-14 |
| §3 Alan bağımsızlığı | E15 | İP-22 |
| §4 Yerel/kurum içi çalışma, açık kaynak | E7, E12, E16 | İP-14, İP-19, İP-23 |
| §4 Model ekosistemi (Qwen, embedding, OCR) | E12 | İP-19 |
| §4 Agent harness: model hesap yapmaz | B2, B4 | İP-1, İP-4, İP-4b |
| §4 Adım/araç bütçesi ve zaman aşımı | E4 | İP-9 |

## 10. Mevcut tasarım belgesinde güncellenecek kararlar

`AGENTS.md` gereği tasarım belgesi yalnız maddi bir karar değiştiğinde güncellenir. Bu planın uygulanması şu kararları değiştirir; ilgili iş paketinde `docs/Vision/Goal_Uygulama_Plani.md` buna göre düzeltilmelidir:

| Plan belgesindeki karar | Değişiklik | İş paketi |
|---|---|---|
| §2.3 "Model … kaynaklı nitel yorum ve ihtiyatlı hipotez sunabilir" | Kullanıcıya giden analitik metin yalnız doğrulanmış claim ve şablonlardan; model yalnız sıralama/şablon seçebilir. | İP-1, İP-13 |
| P02 madde 8 "`verification/sql.py` ikinci bir SQL motoru değildir" | Keyfi sorgular için geçerli kalır; sayısal claim üreten tipli alt küme bağımsız yeniden hesaplanır. | İP-4b |
| §4.1 `outputs_for` tek ilişki | `produces`/`inputs_for` ve varsayılan `all_of`. | İP-2, İP-17 |
| §4.3 `clarify` tanımı (uygulanmadı) | `ClarifyAgentAction` şablonlu soruyla uygulanır. | İP-11 |
| P01 madde 9 bütçe/bağlam sınırları | Sınırlar tek config kaynağından okunur ve uygulanır. | İP-9 |
| T04 ölçümleri | Tam katalog kapısı ve güncel taban. | İP-5 |

## 11. Önceki plan belgesiyle ilişki (`docs/Kritik_Eksikler_Plani.md`)

Bu depo, Git'te izlenmeyen `docs/Kritik_Eksikler_Plani.md` içinde daha önce "kapandı" olarak işaretlenmiş maddeler taşıyor. `26fcba3`'te durumları:

| Madde | O belgedeki durum | `26fcba3`'te doğrulanan durum |
|---|---|---|
| 0. Kırmızı test ("toplam kredi") | Kapandı | Doğrulandı: tam suite yeşil. |
| 4. Oturum alanı | Kapandı | Büyük ölçüde doğrulandı (`ingest_series` yalnız oturuma yazıyor; eski `data/artifacts` boş). Açık parçalar: arama aday deposu ve süreç başı tek süpürme → E13/İP-20. |
| 2. Seri keşfi | Kod kapandı, ölçüm açık | Tam katalogda yanlış `exact` 4 (gerileme) → E1/İP-5. Canlı `catalog_binding` güncel HEAD'de koşulmadı → İP-19. |
| 3. Oturum bağlamı | Kapandı | Doğrulandı (son dört tur, tablo/belge ref'leri); genişletme yalnız aylık → E18/İP-18. |
| 1. Dış kaynak yolu | Kod kapandı, canlı ölçüm açık | SearXNG kurulumu var ama varsayılan kapalı; dönem anahtarı ve dosya yükleme eksik → E6, E7, E12. |
| 5. Grafik ve pano | Kapandı | Çift eksen doğrulandı; kaynak/frekans/dönem, dönem sonu ve kırılma etiketleri eksik → E9/İP-13. |

## 12. Nihai kabul kontrol listesi

- [ ] B1–B5 ve E1–E11'deki bütün yeniden üretimler regresyon testine dönüştü ve geçiyor; E13–E18 kabul testleri geçiyor.
- [ ] Tam offline suite yeşil (`.venv/bin/python -m pytest -q -p no:cacheprovider`); yeni `skip`/`xfail` yok (yalnız veri paketi yokluğunda açık gerekçeli tam katalog testi hariç).
- [ ] Tam katalog çözümleme kontrolü: yanlış `exact` 0, top-5 ≥ taban.
- [ ] `config/` altındaki her yeni veya mevcut sınır/politika kod tarafından tüketiliyor (config tüketim testleri).
- [ ] Kullanıcıya giden cevaplarda model serbest metni, teknik sütun kimliği ve `"none"`'a bağlı claim yok; her sayı kalıcı kanıta bağlı.
- [ ] Ürün profilinde canlı kabul (ayrı yetkiyle): `wrong_ok = 0`, `correct_ok` ≥ %90; demo zinciri ve Borsa İstanbul PDF/XLSX senaryosu elle doğrulandı.
- [ ] Veri paketi etiketi `config/data/bundle.v1.json`'da sabit; `check_demo_ready.py` temiz.
- [ ] `docs/Vision/Goal_Uygulama_Plani.md` §10'daki kararlar doğrultusunda güncellendi; README iddiaları (bağımsız doğrulama, kalıcı artifact) gerçeği yansıtıyor.
- [ ] `docs/report.md` güncel: durum tablosunda her iş paketinin durumu gerçeği yansıtıyor; her `Tamamlandı` kaydında kabul ölçütleri tek tek kanıtlı; ölçüm geçmişi son tam suite, tam katalog ve (yapıldıysa) canlı ölçümü içeriyor; açık kalanlar listelenmiş.

## 13. Odak test komutları

```bash
# Faz 1
.venv/bin/python -m pytest tests/agent/test_agent_conversation.py tests/agent/test_agent_answer_narration.py tests/agent/test_agent_answer_composition.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/agent/test_completion_gate.py tests/agent/test_plan_validation.py tests/agent/test_agent_answer_gate.py tests/agent/test_agent_repair.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/lakehouse/test_lakehouse_frequency_conversion.py tests/lakehouse/test_frequency_cumulative_conversion.py tests/lakehouse/test_frequency_stored_cumulation.py tests/lakehouse/test_multi_series_join.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/lakehouse/test_sql_policy.py tests/lakehouse/test_sql_tool.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/lakehouse/test_series_morphology.py tests/lakehouse/test_series_resolution.py tests/lakehouse/test_catalog_phrase_gate.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/web/test_document_tool.py tests/web/test_web_ocr_extractor.py -q -p no:cacheprovider
# Tam katalog (yerel veri paketi gerekir, ağsız)
.venv/bin/python scripts/evaluate_catalog_phrases.py --check tests/fixtures/catalog_phrase_full_baseline_v1.json
# Her iş paketi sonunda
.venv/bin/python -m pytest -q -p no:cacheprovider
```

## 14. İlerleme raporu: `docs/report.md`

Kullanıcının açık isteğiyle, bu planın uygulanmasındaki ilerleme, yapılan işler ve ölçümler tek bir dosyada, `docs/report.md` içinde raporlanır. Dosya runtime veya test girdisi değildir; hiçbir kod ya da test onu okumaz. Rapor güncellemesi iş paketinin değişiklik setinin parçasıdır ve aynı commit kurallarına tabidir (§0 madde 5).

### 14.1 Ne zaman güncellenir

| An | Yapılacak |
|---|---|
| İP-0 | Dosya §14.3'teki şablonla başlatılır (yoksa oluşturulur; varsa mevcut içerik korunur, eksik bölümler eklenir); durum tablosu doldurulur; taban ölçümler "Ölçüm geçmişi"ne yazılır. |
| Bir iş paketine başlarken | Durum tablosunda `Devam ediyor`, başlangıç tarihi ve dal adı yazılır. |
| Kırmızı test yazıldığında | Kayıtta değişiklikten önce başarısız olan test(ler) ve kısa hata özeti yer alır. |
| Engel, plandan sapma veya yanlış çıkan bulgu | Hemen kayıt eklenir; durum `Engellendi` veya `Kısmen tamamlandı` olur; gerekiyorsa "Yeni ve düzeltilen bulgular" tablosuna satır eklenir. |
| Bir iş paketi bittiğinde | Kayıttaki bütün alanlar doldurulur, durum `Tamamlandı` olur, ölçüm geçmişine yeni satır eklenir. |
| Canlı ölçüm (yalnız kullanıcı izniyle) | Ölçüm geçmişine profil, commit ve sonuç; İP-19 kaydına ayrıntı yazılır. |

### 14.2 Kurallar

1. **`Tamamlandı` yalnız şu durumda yazılır:** planın o iş paketi için tanımladığı "Bitti" koşulu ve bütün kabul ölçütleri sağlandı ve tam suite yeşil. Aksi hâlde `Kısmen tamamlandı` yazılır ve eksik ölçütler tek tek listelenir.
2. **Dürüst ve kanıtlı:** Başarısız test, atlanan adım ve sağlanamayan ölçüt olduğu gibi yazılır. Her iddia bir komut ve sonuç özetiyle desteklenir (passed/skipped/failed, subtest sayısı, süre). Uzun log yapıştırılmaz; gerekiyorsa kısa hata satırı yeterlidir.
3. **Sır yok:** API anahtarı, `.env` değerleri, token, kişisel veri veya erişim bilgisi rapora yazılmaz.
4. **Canlı çağrılar:** Yalnız kullanıcı izniyle yapılır ve raporda profil ve commit ile kaydedilir; yapılmadıysa `canlı ölçüm: çalıştırılmadı` yazılır.
5. **Ekleme usulü:** Kayıtlar tarih sırasıyla eklenir; eski kayıt silinmez veya yeniden yazılmaz. Düzeltme yeni bir kayıtla yapılır ve eskisine atıf verir. Durum tablosu ve ölçüm geçmişi her zaman güncel tutulur.
6. **Plan ve bulgu belgeleri geriye dönük değiştirilmez:** Plandan sapma, yanlış çıkan bulgu veya yeni bulunan eksik önce `docs/report.md`'ye gerekçesiyle yazılır. Plan metninin değişmesi gerekiyorsa bu ayrıca yapılır ve raporda belirtilir.
7. **Kapsam:** Bu dosya yalnız bu planın uygulanmasını raporlar; genel geliştirme günlüğü veya başka belgelerin kopyası olmaz. Başka rapor, durum veya handoff dosyası oluşturulmaz (§0 madde 8).

### 14.3 Şablon

```markdown
# Uygulama ilerleme raporu

- Plan: `docs/Goal_Eksikler_Birlesik_Plan_2026-09-23.md`
- Bulgu belgeleri: `docs/Goal_Denetimi_Kritik_5_Bulgu_2026-09-23.md`, `docs/Goal_Denetimi_Ek_Kritik_Bulgular_2026-09-23.md`
- Taban: `main` @ `26fcba3`
- Son güncelleme: YYYY-MM-DD

## Durum tablosu

Durum değerleri: Başlamadı · Devam ediyor · Kısmen tamamlandı · Engellendi · Tamamlandı

| İP | Bulgu(lar) | Durum | Başlangıç | Bitiş | Dal / commit | Not |
|---|---|---|---|---|---|---|
| İP-0 | — (hazırlık) | Başlamadı | | | | |
| İP-1 | B2 | Başlamadı | | | | |
| İP-2 | B3 (Aşama A) | Başlamadı | | | | |
| İP-3 | B1 | Başlamadı | | | | |
| İP-4 | B4 | Başlamadı | | | | |
| İP-5 | E1 | Başlamadı | | | | |
| İP-6 | E2 | Başlamadı | | | | |
| İP-7 | B5 | Başlamadı | | | | |
| İP-8 | E5 | Başlamadı | | | | |
| İP-4b | B4 (tipli SQL claim) | Başlamadı | | | | |
| İP-9 | E4 | Başlamadı | | | | |
| İP-10 | E6 | Başlamadı | | | | |
| İP-11 | E3 | Başlamadı | | | | |
| İP-12 | E11 | Başlamadı | | | | |
| İP-13 | E9, B2 (renderer) | Başlamadı | | | | |
| İP-14 | E7 | Başlamadı | | | | |
| İP-15 | E8 | Başlamadı | | | | |
| İP-16 | E10 | Başlamadı | | | | |
| İP-17 | B3 (Aşama B/C) | Başlamadı | | | | |
| İP-18 | E18 | Başlamadı | | | | |
| İP-19 | E12 | Başlamadı | | | | |
| İP-20 | E13 | Başlamadı | | | | |
| İP-21 | E14 | Başlamadı | | | | |
| İP-22 | E15 | Başlamadı | | | | |
| İP-23 | E16 | Başlamadı | | | | |
| İP-24 | E17 | Başlamadı | | | | |

## Ölçüm geçmişi

| Tarih | Commit | Tam suite (passed / skipped / failed; subtest; süre) | Tam katalog (top-1/5/10; yanlış exact; none doğruluğu) | Canlı ölçüm (profil; correct_ok; wrong_ok) |
|---|---|---|---|---|
| 2026-09-23 | `26fcba3` (taban) | 1874 / 3 / 0; 217047; 163 sn | 27/32/34 (42 üzerinden); 4; 2/4 | çalıştırılmadı |

## Kayıtlar

### YYYY-MM-DD — İP-n: <kısa başlık>

- **Durum:** Devam ediyor | Kısmen tamamlandı | Engellendi | Tamamlandı
- **Kapsanan bulgular:** B?, E?
- **Dal / commit:** <dal> / <kısa hash> (commit yapılmadıysa: commit yok)
- **Yapılanlar:** değişen her dosya ve orada ne yapıldığı (kısa maddeler)
- **Config / şema / katalog değişiklikleri:** yeni veya değişen dosya, alan ve varsayılan değerler; yoksa "yok"
- **Kırmızı → yeşil kanıtı:** değişiklikten önce başarısız olan test(ler), kısa hata ve sonrasında geçtiği
- **Test sonuçları:** odak komut(lar)ı ve sonuçları; tam suite sonucu
- **Kabul ölçütleri:** planın her ölçütü → sağlandı / sağlanmadı + kanıt (test adı, komut veya gözlem)
- **Plandan sapmalar ve gerekçe:** yoksa "yok"
- **Açık kalanlar, riskler, sonraki adım:**
- **Canlı ölçüm:** çalıştırılmadı | <profil, commit, sonuç>

## Yeni ve düzeltilen bulgular

| Tarih | Kimlik | Açıklama | Kanıt | Plana etkisi |
|---|---|---|---|---|
```
