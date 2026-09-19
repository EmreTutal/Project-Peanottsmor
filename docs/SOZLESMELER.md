# Sözleşme indeksi

Durum: **uygulanan sınırlar için bağlayıcı**
Güncelleme: 15 Eylül 2026; registry bölümü 19 Eylül 2026'da koda göre düzeltildi

Modüller arası taşınan veri `src/peanottsmor/contracts/` içindeki Pydantic
tiplerinden biri olmalıdır. Yeni bir dict/JSON biçimi eklemek yerine uygun tip
genişletilir; değişiklik şema, registry exportu, test ve ilgili insan tarafından
okunabilir sözleşmeyle aynı PR'da güncellenir.

## Kimlik ve sonuç zarfları

| Sınır | Kanonik tip | Değişmez kural |
|---|---|---|
| Agent'a açık yetenek | `ToolName`, `ToolRequest`, `ToolResult` (`tool.py`) | `ToolName` yalnız altı public yetenektir. İç script adı bu alana girmez. |
| İç çalıştırılabilir | `ScriptRef`, `ScriptResult` (`script.py`) | Her referans `script_id` ve tam semver taşır; `latest` veya örtük sürüm yoktur. |
| Ortak sonuç | `ExecutionResult` (`execution.py`) | Büyük tablo `summary` içine girmez; beklenen retler makine okunabilir `status/error_code` ile döner. |
| Kullanıcı cevabı | `QuestionRequest`, `AnswerResponse` (`mvp.py`) | Yalnız doğrulanmış ve renderer tarafından üretilmiş iddialar yayımlanır; devam isteği aktif artifact ve session revision taşır. |

Public tool ile iç script ayrımının ayrıntılı kaynağı
[`TOOL_CONTRACT.md`](TOOL_CONTRACT.md), registry ve şema üretim kurallarının
kaynağı [`SCRIPT_REGISTRY_PLANI.md`](SCRIPT_REGISTRY_PLANI.md) dosyasıdır. Web sınırının
tipleri (`ExtractedValue`, `WebDataset`, `SearchCandidateRecord`) `contracts/web.py` içindedir.

## Veri, tablo ve artifact

| Alan | Kanonik tip | Değişmez kural |
|---|---|---|
| Ham normalize gözlem | `Observation` (`observation.py`) | Kaynak seri, dönem, özgün frekans/birim ve provenance kaybolmaz; eksik değer sıfıra çevrilmez. |
| Seri anlamı | `SeriesMeta`, `CatalogStatus`, `SeriesResolution` (`catalog.py`) | Yalnız `ready` seri yayımlanmış sayıyı destekler; model seri kimliği üretemez. |
| Kayıtlı tablo | `DatasetSnapshot`, `SeriesBinding`, `TableColumn`, `SeriesTable`, `PanelTable` (`lakehouse.py`) | Seri dosya/kolon eşlemesi katalogdan gelir; panel sorgusu varlık belirtir; frekans dönüşümü kayıtlı kurala bağlıdır. |
| Türetilmiş tablo | `DerivedColumn`, `OperatorStep`, `DerivedTable` (`operators.py`) | Her türetilmiş kolon exact operator sürümü, girdiler ve parametrelerle yeniden hesaplanabilir; kaynak kolonlar ve lineage korunur. |
| Yayımlanmış çıktı | `ArtifactRef`, `ActiveArtifactRef` (`mvp.py`), `TableArtifactMetadata` (`artifacts.py`) | `(artifact_id, version)` değişmezdir; yeni işlem yeni sürüm üretir, parent ve SHA-256 kaydedilir. |

## Plan, state, doğrulama ve iddia

| Alan | Kanonik tip | Değişmez kural |
|---|---|---|
| Plan | `AnalysisPlan`, `PlanStep`, `ValidatedPlanRef` (`plan.py`) | Her adım exact `ScriptRef` taşır; doğrulanmamış plan çalışmaz. |
| Run state | `AnalysisRunState`, `ExecutionAttempt`, `Phase` (`run.py`) | Tamamlanma kararı runtime'a aittir; terminal faza yalnız muhafızlardan geçerek ulaşılır. |
| Oturum/L3 | `SessionState`, `RunBudget`, `ClarificationRequest`, `NextAction` (`orchestration.py`) | Bütçeler ve execution fingerprint döngüyü sınırlar; netleştirme cevabı aynı run'a tek kullanımlık token ile bağlanır. |
| Kanıt ve iddia | `AnalysisRequirement`, `EvidenceBinding`, `VerifiedValue`, `ReportedClaim` (`evidence.py`) | Her yayımlanan sayı doğrulanmış değere bağlıdır; nedensel dil yalnız uygun evidence grade ile kullanılabilir. |
| Doğrulama | `VerificationCheck`, `VerificationReport` (`orchestration.py`) | `passed` modelden alınmaz; blocking `failed/not_testable` sentezi kapatır. Verifier üretici hesabını çağırmak yerine bağımsız özellik hesaplar. |

LangGraph checkpoint'i yalnız graph state'in taşınmasını sağlar. Domain revision,
idempotency, bütçe, doğrulama hükmü ve artifact değişmezliği yukarıdaki proje
sözleşmelerinde kalır.

## Registry ve JSON Schema

Çalışan registry bugün `ScriptSpec(kind="recipe" | "operator" | "workflow")` kullanır
(19 Eylül: 23 recipe, 6 operator, 1 workflow) ve her
kayıtta şunları zorunlu tutar: `script_ref`, Türkçe ad/açıklama, lifecycle,
audience, sonuç sözleşmesi, en az bir izinli faz ve Pydantic modelinden üretilen
`parameters_schema`. Parametre şeması elle kopyalanmaz;
`Params.model_json_schema(mode="validation")` çıktısı kullanılır.

`config/scripts/registry.v1.json` ve şeması kanonik, `sort_keys=True`, UTF-8 ve
LF ile üretilir. Kayıt ekleyen veya değiştiren PR, exportun çalışma ağacında diff
üretmediğini `tests/test_mvp_recipes.py` ile kanıtlar.

13 Eylül planındaki `primitive/command/tool` spec türleri kurulmadı; uygulama genişlemeden bu
türler varmış gibi descriptor yayımlanmaz (bkz. `SCRIPT_REGISTRY_PLANI.md` §6).

## Değişiklik kontrolü

Bir sözleşme alanı veya enum değeri değişiyorsa aynı PR'da:

1. Pydantic tipi ve dışa aktarımı güncellenir.
2. Producer ve consumer'lar birlikte taşınır; sessiz fallback eklenmez.
3. Eski/geçersiz biçimin reddedildiği ve yeni biçimin kabul edildiği test yazılır.
4. Registry JSON/şeması etkileniyorsa deterministik olarak yeniden üretilir.
5. Bu indeks ile ilgili ayrıntılı sözleşme/karar kaydı güncellenir.
