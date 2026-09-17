# L3 çok adımlı orkestrasyon ve state/hafıza planı

Durum: **LangGraph spike ile uzlaştırılmış uygulama kararı — 14 Eylül 2026, revizyon 3**.

Bu plan çalışan kod, ölçülmüş model sınırları ve teslim süresi üzerine kuruludur. Q01/Q02 backend'i ve M00 selector probe'u bulunur; bunlar M11 arayüz kabulü ile M12 canlı uçtan uca smoke'un tamamlandığı anlamına gelmez. [LangGraph Q20 spike'ı](analysis/LANGGRAPH_Q20_SPIKE.md) process restart/resume yolunu geçtiği için graph runtime kararı artık deneyseldir, varsayım değildir. Bu belge [kardeş repo dersleri ve LangGraph kararıyla](DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md#langgraph-mimari-yaklaşımı-kontrol-düzlemi-domain-çekirdeği-değil) birlikte okunur.

İlk teslimin zorunlu kapsamı Q01/Q02 uyumluluğu, kalıcı session/run state, küçük domain command audit'i, property verifier'lar ve Q20 netleştirme/resume'dur. Q03 gerçek çok script'li analitik dilimdir; ayrı bir süre ve kesme kapısına tabidir. Q03 kesilirse teslim “state ve netleştirme katmanı tamamlandı” olarak adlandırılır; analitik çok adımlı L3 tamamlandı denmez.

## 1. Değişmeyen temel karar: runtime doğruluk otoritesidir

LLM'nin kendi seçtiği script'in sayılarını okuyup “doğru” demesi bağımsız doğrulama değildir. M00'da parse 50/50, routing ve argüman doğruluğu 48/50 ölçüldü. Üç bağımsız kararın her biri %96 doğru olsa birlikte doğru olma olasılığı yaklaşık %88,5'tir. Gerçek hatalar korelasyonlu olabilir; bu hesap bir güvenilirlik tahmini değil, karar sayısını azaltma gerekçesidir.

| Sorumluluk | Yetkili bileşen | LLM'nin sınırı |
|---|---|---|
| Soruyu kayıtlı recipe ile eşlemek | Mevcut selector + parametre/constraint doğrulayıcı | Bir recipe ve argüman önerir |
| Çok adımlı planı kurmak | Kodda kayıtlı recipe plan şablonu | Serbest DAG, script adı veya sürüm üretemez |
| Veri, hesap ve yöntem kontrolü | Property verifier'lar + katalog politikası | `passed` üretemez |
| Başka script'e geçmek | Failure code→tek remediation eşlemesi | Recovery LLM çağrısı yok |
| Netleştirme yanıtını bağlamak | Typed choice + saklanan pending state | Tercih uyduramaz |
| Sayıları ve iddiaları yayımlamak | Verified value/claim renderer + completion policy | Yeni sayı veya daha güçlü evidence grade üretemez |
| Run'ı tamamlamak | Runtime | Modelin “bitti” demesi etkisizdir |

Sistem kaynak verisinin mutlak doğruluğunu veya nedensel bir iddianın gerçekliğini kanıtlamaz. Doğrulama sınırı snapshot bütünlüğü, gözden geçirilmiş veri semantiği, bağımsız sonuç özellikleri, gereksinim kapsamı ve evidence bağıdır.

## 2. W0 — önce mevcut MVP'yi kapat

[Tek script MVP planındaki M11/M12](TEK_SCRIPT_MVP_PLANI.md#12-uygulama-sırası-ve-bitti-koşulları) bu aşamanın önkoşuludur. M00 probe'u model seçimini ölçer; artifact yazımı, UI gösterimi ve Q01→Q02 devamını kanıtlamaz.

W0, 14 Eylül'de `8c92bb6` tabanı üzerinde tamamlandı. [Canlı smoke kaydı](analysis/MVP_LIVE_SMOKE.md) şu kabul kanıtlarını içerir:

- UI giriş noktası, tablo, iki ayrı birimli grafik, uyarı, kaynak ve aktif artifact devamı elle gözlendi.
- Gerçek MIA ile Q01→Q02 exact script ve argümanları doğru seçildi; Q02 açık `2024-06` kısıtını korudu.
- Golden 60 satır/32 faiz düşüşü/4 istisna ve Q02 kolon/baz ay/lineage kontrolleri artifact çıktılarından doğrulandı.
- Aktif artifact'sız Q02 ile ilgisiz soru hiçbir script veya artifact üretmeden reddedildi.

Tamamlanan W0 kontrol listesi:

1. Mevcut UI düzeltmesini gözden geçir, commit edilen sürümün boş sayfa açmadığını görsel olarak doğrula.
2. Gerçek MIA ile CLI ve UI üzerinden Q01→Q02 çalıştır; Q02'de açıkça `2024-06` iste.
3. Q01'in 60 satır/32 faiz düşüşü/4 istisna sonucunu, nominal uyarısını, tabloyu, iki ayrı birimli grafiği ve kaynakları kontrol et.
4. Q02'nin seçilen ayını, nominal kolon korunumunu, parent/v2 lineage'ını kontrol et. Model ayı yanlış çıkarırsa smoke'u başarılı sayma; bilinen Q02V16 hatasını kaydet.
5. Aktif artifact'sız Q02 ve ilgisiz soru için script çalışmadığını doğrula.
6. `docs/analysis/MVP_LIVE_SMOKE.md` içine commit, tarih, model/mode, seçilen exact script, argümanlar, artifact hash'leri ve kabul sonuçlarını yaz; anahtar ve ham model cevabı yazma.

**Bitti koşulu: geçti.** M11/M12 kabul tablosunun bütün mandatory maddeleri gözlendi ve smoke kaydına yazıldı. W1 başlayabilir.

## 3. Doğruluk kapıları ve verifier bağımsızlığı

| Kapı | Kontrol | Başarısızlık |
|---|---|---|
| Niyet/constraint | Dönem, seri, açık referans ayı, istenen çıktı ve URL entity'si | Netleştirme veya plan reddi |
| Veri semantiği | Birim, stok/akım, frekans, nominal/reel, seri status ve coverage | Remediation veya veri kısıtı |
| Sonuç özellikleri | Satır anahtarı, kolon korunumu, sınır değer, işaret ve ölçek invariant'ları | Sonuç claim'e dönüşmez |
| Yöntem politikası | İzinli dönüşüm, sabit gecikme aralığı, örneklem ve claim grade | Daha zayıf sonuç veya inconclusive |
| Kapsam | Her mandatory requirement claim veya açık limitation ile bağlanmış mı? | Completion bloke edilir |
| Evidence | Snapshot, kaynak, dönüşüm, sürüm ve hash bağları | Sentez bloke edilir |

### Verifier yazma kuralı

**Runtime verifier hesabı tekrarlamaz; sonucun sağlaması gereken bağımsız özellikleri kontrol eder.** Recipe'nin hesap helper'ını import edip aynı formülle beklenen sonucu üretmek bağımsız kontrol sayılmaz. Ayrı dosya veya ayrı yazar olmak tek başına bağımsızlık garantisi değildir.

Q02 property kontrolleri:

- **Runtime:** aynı satır anahtarları, sıra ve bütün eski kolon/hücreler korunur.
- **Runtime:** referans ayda reel=nominal olur; bütün nominal/TÜFE girdileri pozitifse çıktı pozitif ve finite olur.
- **Runtime:** `index_base` ile `deflation_reference_month` farklı metadata alanlarıdır ve kullanılan ay istekle eşleşir.
- **Sentetik/metamorphic test:** sabit nominal tutarda daha yüksek dönem fiyat endeksi daha düşük reel tutar üretir.
- **Sentetik/metamorphic test:** aynı fiyat endeksi tüm aylarda varsa reel ve nominal eşittir.
- **Sentetik/metamorphic test:** TÜFE endeksinin bütün değerlerini aynı pozitif katsayıyla ölçeklemek reel sonucu değiştirmez.

Property'ler tek başına ekonomik formülün doğruluğunu kanıtlamaz. Kavramsal kontrol için production kodundan üretilmeyen, elde hesaplanmış küçük bir **reference fixture** ve gözden geçirilmiş matematik tanımı zorunludur. Örnek: nominal=100, dönem TÜFE=50, referans TÜFE=100 için reel=200. Bu oracle recipe'nin helper'ını kullanmaz. Ters TÜFE oranı, nominal kolonun ezilmesi ve yanlış referans ayı gibi kasıtlı hatalar testte yakalanmalıdır.

`AssertionStatus.NOT_TESTABLE` hiçbir zaman passed kabul edilmez. Warning mandatory caveat üretir. Assertion'ı hangi property/reference kuralının desteklediği `verifier_id`, `method_version` ve evidence içinde kayıtlıdır.

## 4. Dar LangGraph state graph ve bütçeler

Mevcut doğrusal `PHASE_ORDER`, domain action/completion politikası olarak korunup açık adjacency tablosuna genişletilir. Node, edge, checkpoint ve interrupt yürütmesini pinlenmiş LangGraph `StateGraph` üstlenir. Graph edge'leri yine bizim Python karar fonksiyonlarımızdan çıkar; script ve model `phase` değiştiremez.

```mermaid
flowchart TD
    A[RECEIVE_TURN] --> C[CONSTRAINT_AND_CONTEXT_CHECK]
    C -->|user choice required| W[WAITING_FOR_USER]
    W -->|typed reply, same run| C
    C -->|grounded| L[SELECT_RECIPE_ONCE]
    L --> P[COMPILE_REGISTERED_PLAN]
    P --> V[VALIDATE_PLAN]
    V -->|valid| E[EXECUTE_STEP]
    V -->|cannot validate| I[INCONCLUSIVE]
    E --> R[VERIFY_STEP]
    R --> D{DECIDE_IN_CODE}
    D -->|next validated step| E
    D -->|one registered remediation| M[APPLY_REMEDIATION]
    M --> V
    D -->|user choice required| W
    D -->|mandatory gap cannot close| I
    D -->|requirements and evidence complete| S[RENDER_VERIFIED_CLAIMS]
    S --> F[COMPLETED]
```

Q20 conflict kontrolü selector'dan önce yapılabilir. Netleştirme seçeneği saklanan constraint'i çözer; resume sırasında yeni model çağrısı gerekmez. İlk dilimde desteklenen soru tiplerine ait constraint kuralları dardır; genel doğal dil parser'ı yazılmaz. Çıkarım güvenilir değilse netleştirme sorulur.

```text
max_script_executions = 4
max_plan_revisions = 2             # ilk plan + kodla tek remediation revizyonu
max_selector_logical_calls = 1
max_selector_transport_attempts = 2 # aşağıdaki allowlist için ilk + tek retry
max_clarification_rounds = 1
max_same_execution_fingerprint = 1
max_script_retries = 0
max_runtime_seconds = 45           # kullanıcı bekleme süresi hariç
```

`execution_fingerprint = sha256(script_ref + canonical_arguments + input_artifact_hashes)`. Aynı fingerprint **aynı run içinde** ikinci kez script çalıştıramaz; başka bir kullanıcının veya daha sonraki bağımsız run'ın aynı analizi çalıştırmasını engellemez. Transport retry script yürütmeden önce olur ve bu muhafızı gevşetmez. Bütçe dolunca typed `inconclusive` ve kapanmayan kapı gösterilir.

### Selector için tek transport retry

Retry allowlist'i bağlantı hatası, timeout ve HTTP `502/503/504` ile sınırlıdır. İstemci `max_retries=0` kalır; tek retry adapter tarafından görünür biçimde uygulanır. Her attempt için 15 saniye timeout, retry öncesi 500 ms bekleme ve toplam run deadline kullanılır. Aynı prompt/schema/settings ile ikinci transport attempt yapılır; `SelectorTransportRetried` event'i ve warning kaydedilir.

Şunlar retry değildir: yanlış recipe, yanlış tarih/baz ayı, invalid JSON/schema, HTTP 200 boş choices, `unsupported`, 400/401/403 veya veri önkoşulu hatası. `selector_unavailable` genel error code'u tek başına retry izni vermez; alttaki typed neden allowlist'te olmalıdır. İkinci attempt de başarısızsa run hata ile biter.

**Q01V21 anlamsal non-determinizm örneğidir; transport retry bunun çözümü değildir.** Bu risk constraint doğrulaması, fail-closed davranış ve demo öncesi ifade varyantı testleriyle görünür kalır. Yanlış cevabı tekrar sorup doğru çıkana kadar çalıştırmak yasaktır.

## 5. Failure code→tek remediation

İlk dilimde recovery decision LLM, ikinci planner prompt'u ve semantik critic yoktur. Decision tablosu kodda:

| Durum | Eylem |
|---|---|
| Mandatory kontroller geçti, planın sıradaki adımı var | Sıradaki adım |
| Mandatory kontroller geçti, kapsam/evidence tamam | Render ve complete |
| Remediable policy failure, tek uygun kayıt var | Kodla plan v2 oluştur, validate et |
| Maddi kullanıcı tercihi eksik/çelişkili | Tek somut clarification |
| Blocking failed/not_testable, kayıtlı çözüm yok | Inconclusive/data limitation |
| Yalnız warning | Caveat ve daha zayıf grade ile devam |

İlk analitik remediation kaydı:

```text
level_analysis_requires_growth_transform
  -> transform_real_credit_hpi@1.0.0
     method = log_difference
```

İlk dilimde her failure code için **en fazla bir** otomatik remediation vardır. Çoklu aday kaydı açılışta reddedilir. Registry exact `ScriptRef`, input compatibility, cycle ve lifecycle kontrollerini yapar. Birinci fark, çoklu recovery seçimi ve modelle replan MVP sonrasıdır.

`series_nonstationary` adı yalnız gerçek bir istatistiksel test varsa kullanılmalıdır. Sabit domain politikasını test sonucu gibi göstermemek için ilk dilimin code'u `level_analysis_requires_growth_transform` olur.

Remediation geçmişteki failed assertion'ı silmez. Yeni `VerificationReport`, hangi eski `report_id/check_id` blocker'ını hangi script ve assertion ile çözdüğünü `resolves` alanında taşır. Completion policy bütün tarihsel failure'ları değil, **çözülmemiş blocking assertion** kümesini değerlendirir. Bir blocker ancak kayıtlı remediation başarıyla çalışıp aynı requirement için gerekli property'leri passed yaptığında kapanır; warning veya model yorumu blocker kapatamaz.

## 6. Sözleşmeler: mevcut tipleri genişlet, yeni plan dili kurma

Mevcut `AnalysisPlan`, `ValidatedPlanRef`, `AnalysisRequirement`, `AnalysisAssertion`, `VerifiedValue`, `Finding` ve `ExecutionAttempt` yeniden kullanılır. Selector mevcut `execute|unsupported` sözleşmesini sürdürür. Seçilen recipe'nin kodda kayıtlı plan şablonu `AnalysisPlan` üretir; LLM serbest step listesi yazmaz. Q01/Q02 birer adımlı, Q03 ise remediation ile üç adıma çıkan kontrollü bir iskelettir; iç devam script'leri planner'a açılmaz.

Ayrı bir `WorkflowName` ad alanı eklenmez. Q03 için modelin seçtiği başlangıç kaydı `diagnose_real_credit_hpi@1.0.0` olur. Plan template registry bu exact başlangıç `ScriptRef`'ini `diagnose -> lagged_association` iskeletine bağlar. Diagnostic policy blocker üretince tek remediation transformer araya girer ve plan v2, association input'unu transformer artifact'ına yeniden bağlar. Q01/Q02 başlangıç kayıtları tek adımlı identity template kullanır. Çalışan her adım gerçek `ScriptResult` döndürür; public `ToolName` alanına iç script adı girmez.

### Plan ve verification ekleri

```python
class PlanStepV2(BaseModel):
    step_id: str
    script_ref: ScriptRef
    input_bindings: tuple[InputBinding, ...]
    arguments: dict[str, JsonValue]
    requirement_ids: tuple[str, ...] = Field(min_length=1)
    verifier_ids: tuple[str, ...] = Field(min_length=1)


class VerificationReport(BaseModel):
    report_id: str
    run_id: str
    attempt_id: str
    assertions: tuple[AnalysisAssertion, ...] = Field(min_length=1)
    resolves: tuple[ResolvedBlocker, ...] = ()
    covered_requirement_ids: tuple[str, ...]
    blocking_failure_codes: tuple[str, ...]
    remediation_ref: ScriptRef | None
    safe_to_continue: bool
    safe_to_synthesize: bool
```

Bool alanları factory/policy hesaplar; modelden alınmaz. Plan v2 `plan_version`, `parent_plan_version`, snapshot/registry/policy revision taşır. Validation capability token'ı yalnız doğrulanan exact plan için geçerlidir.

Registry'ye dar `input_requirements`, `output_contract`, `verifier_ids` ve tek `failure_remediation` eklenir. Empty phase/verifier listesi reddedilir; kind↔audience uyumu ve yalnız güncel stable sürümü planner'a gösterme kuralı korunur.

### Clarification

```python
class ClarificationRequest(BaseModel):
    clarification_id: str
    run_id: str
    reason_code: str
    question_tr: str
    resolves_field: str
    choices: tuple[ClarificationChoice, ...] = Field(min_length=2, max_length=3)
    resume_token: str


class ClarificationAnswer(BaseModel):
    clarification_id: str
    resume_token: str
    selected_choice_id: str
```

İlk UI typed seçenekler kullanır. Serbest metin yanıtını yeniden LLM ile yorumlama bu dilimde yoktur. Token rastgele, hash olarak saklanan ve tek kullanımlı bir capability'dir. Yanıt aynı run'a eklenir; yeni run yaratılmaz. “Yeni soru başlat” pending run'ı açıkça superseded olarak kapatır.

## 7. LangGraph checkpoint ve küçük domain state

[İki-process Q20 spike'ı](analysis/LANGGRAPH_Q20_SPIKE.md) şu kararı kapattı:

- `StateGraph + SqliteSaver`, `interrupt()` sonrasında process tamamen kapansa bile aynı run'ı `Command(resume=...)` ile sürdürüyor.
- `thread_id = run_id` doğal eşlemedir. Bir session birden fazla run taşıyabilir; `session_id` küçük graph state içinde tutulur.
- Aktif artifact, pending clarification, phase ve revision yalnız ID/küçük metadata olarak checkpoint'te korunabiliyor.
- Interrupt node'u resume'da baştan çalışıyor. Interrupt öncesi yan etki yasaktır; artifact/event yazımı ayrı idempotent node'da yapılır.
- Terminal checkpoint'e ikinci resume mevcut sürümde no-op'tur; bu domain idempotency/audit garantisi değildir.

Dört bellek katmanı kalır, fakat run checkpoint'i özel kodla yeniden yazılmaz:

| Katman | Sahibi | İçerik |
|---|---|---|
| Session | Küçük proje tablosu | Aktif artifact ref, pending run, son run ve açık kullanıcı seçimi |
| Run checkpoint | LangGraph `SqliteSaver` | Phase/outcome, plan/step/report ID'leri, revision, budget ve interrupt |
| Artifact | Mevcut filesystem store | Büyük tablo, evidence, plan/verification JSON ve immutable lineage |
| Domain command audit | Küçük proje tablosu + checkpoint metadata | Command ID, expected/applied revision, olay tipi ve payload hash |

Tek yerel dosya `runtime/state/orchestrator.sqlite3` olur. `SqliteSaver` kendi checkpoint/write tablolarını yönetir. Proje yalnız iki küçük tablo ekler:

```text
sessions(session_id, revision, active_artifact_json, pending_run_id, last_run_id)
domain_commands(command_id, run_id, expected_revision, applied_revision,
                status, event_type, payload_hash, created_at_utc)
```

`command_id` UNIQUE olur. Servis önce command'i reserve eder ve expected domain revision'ı doğrular; idempotent graph/node çalışması ardından command'i `applied|failed` kapatır. Crash recovery ve iki eşzamanlı resume W2 testinde ölçülür. SqliteSaver var diye kullanıcı double-submit'i veya stale UI state'i sessizce kabul edilmez.

Graph state `TypedDict` ile yalnız JSON-compatible primitive/ID/hash taşır. Mevcut Pydantic domain modeli her node giriş ve çıkışında adapter tarafından ayrıca doğrulanır; yalnız `StateGraph(PydanticModel)` kullanımına güvenilmez. Pinlenen sürümlerde graph'ın Pydantic doğrulaması sonraki bütün node output'larını kapsamadığından bu sınır test edilir. Checkpoint deserialize için `langgraph_adapter` herhangi bir LangGraph importundan önce `LANGGRAPH_STRICT_MSGPACK=true` değerini koşulsuz zorlar. Bu bir `.env` tercihi değildir; spike aynı ürün bootstrap'ını kullanır.

LangGraph checkpoint history node yürütme izidir; ayrı genel event sourcing/replay framework'ü kurulmaz. Domain audit yalnız kullanıcı komutları, artifact aktivasyonu, clarification, retry ve terminal karar gibi ürün olaylarını tutar. Inconclusive run son iyi session artifact'ını ezmez.

## 8. ContextCompiler: modelin gördüğü context manifesti

Context mesaj yığını olarak elle biriktirilmez. `ContextCompiler`, selector çağrısından hemen önce aktif soru, küçük run/session state, aktif artifact metadata'sı, stable recipe descriptor'ları ve output schema'yı sabit sırada derler. Exact serialized payload yalnız çağrı sırasında bellekte bulunur; ham soru, tam prompt ve ham model cevabı diske yazılmaz.

Kalıcı `ContextPackageManifest`:

```text
context_package_id
run_id / node_name / state_revision
model + model_profile_version
registry_revision / catalog_revision
items[]:
  kind, source_ref, content_hash, included, exclusion_reason,
  order, character_count
exact_payload_sha256
output_schema_sha256
budget + truncation_reason
compiler_version
```

Manifest checkpoint metadata'sına ve selection artifact'ına `context_package_id` ile bağlanır. Hash tek başına metni geri üretmez; hangi kaynak/projeksiyonun hangi sırayla kullanıldığını, iki koşunun aynı context'i görüp görmediğini ve hangi değişikliğin routing sonucunu etkilediğini denetlenebilir kılar. Gizlilik kararı korunur.

W1 kabulü: aynı girdiler byte-identical canonical payload ve aynı hash üretir; tek descriptor/state değişimi hash'i değiştirir; mandatory context bütçe nedeniyle atılmaz; atılan her parçada reason bulunur. Q02V16 benzeri probe kayıtları `question_sha256 + context_package_id + selection hash` ile karşılaştırılır.

## 9. Q03: deterministik yöntem politikası ve pinlenmiş demo yolu

Q03'ün canonical sorusu Q02 tablosunu koruma, KFE ekleme ve konut fiyatlarının rolünü kontrollü inceleme ister. İlk dilim bu sorunun **betimsel ilişki alt kümesini** karşılar; nedensel identification, web enrichment, change-point ve p-değeriyle hipotez kanıtı kapsam dışıdır. Cevap “nedensellik tanımlanamadı” demelidir; genel Q03 hedefi tamamen karşılandı diye raporlanmaz.

ADF/KPSS ile branch seçimi ilk dilimde yoktur. Küçük örneklemde test gücü düşüktür; aynı input ve aynı implementation ile test normalde deterministiktir, fakat sınırda sonucu yöntem/versiyon seçimine bağlamak demo ve yorum açısından kırılgandır.

Sabit politika `housing_growth_policy@1.0.0`:

1. Aktif Q02 artifact'ının 2021-01–2025-12 kapsamı, real kolon metadata'sı ve lineage'ı doğrulanır.
2. Aynı 60 aylık KFE eklenir; nominal/reel kredi ve bütün eski kolonlar korunur. Seviye tablosu betimsel gösterilebilir.
3. Reel kredi stoku ile KFE seviyeleri üzerinden ilişki claim'i yayımlanmaz. Bunlar trend riski taşıyan stock/index serileri olduğundan `level_analysis_requires_growth_transform` politikası tetiklenir. Bu bir durağanlık testi sonucu değildir.
4. İki seri pozitif ve finite ise tek remediation `100 * (log(x_t) - log(x_t-1))` uygulanır. Pozitiflik sağlanmıyorsa birinci fark otomatik seçilmez; inconclusive olur.
5. İlk ayın dönüşüm değeri NULL olur; orijinal 60 satırlı tablo korunur, analitik örneklem 59 satırdır.
6. Sabit gecikmeler `0,1,2,3` raporlanır; sonuç güçlü olsun diye gecikme aralığı değiştirilmez. Minimum paired observation 48'dir.
7. Tanım açık olur: lag `k`, KFE büyümesi `t-k` ile reel kredi büyümesi `t` ilişkisini ölçer. İzinli çıktı Pearson ilişki katsayısı, n ve tarih aralığıdır; p-değeri, Granger ve causal coefficient yoktur.
8. D2-D064 bu eski `weak_association`-only tavanını değiştirir. Q03
   `claim_level="causal"` kullanır: uygunluk koruması geçmezse `not_testable`, tutarlı sinyal
   yoksa `inconclusive`, zayıf veya sağlam olmayan sinyalde `weak_association`, dikkat çekici,
   anlamlı ve sağlam ilişkide `causal_claim_not_identified` üretir. `hypothesis_supported` ve
   pozitif nedensellik iddiası yasaktır.

Üç iç script, tek yeni modülde bulunabilir:

```text
diagnose_real_credit_hpi@1.0.0
  -> append KFE + validate + policy failure
transform_real_credit_hpi@1.0.0
  -> log_difference only
lagged_association@1.0.0
  -> fixed 0..3 lag table
```

Bağımlılık: mevcut Polars ve Python `math` yeterlidir. `statsmodels/scipy` kurulumu bu yolun önkoşulu değildir. `statsmodels`, `scipy` ve `ruptures` artık çekirdek bağımlılıktır (`pip install -e .` yeterlidir; eski `[analysis]` extra kaldırıldı). İstatistiksel testler eklendiğinde yeni method version ayrı iş olacaktır.

### Gerçek veri fixture pin'i

14 Eylül doğrudan dosya kontrolü:

```json
{
  "dataset_sha256": "27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5",
  "period": ["2021-01", "2025-12"],
  "rows": 60,
  "positive_credit_cpi_hpi": true,
  "policy_version": "housing_growth_policy@1.0.0",
  "expected_failure_code": "level_analysis_requires_growth_transform",
  "expected_remediation": "transform_real_credit_hpi@1.0.0",
  "expected_method": "log_difference",
  "transformed_observations": 59,
  "paired_observations_by_lag": {"0": 59, "1": 58, "2": 57, "3": 56}
}
```

Fixture gerçek recipe sayıları üretildiğinde bağımsız review ile katsayı özetlerini de pinler. Dataset/policy hash değişirse fixture otomatik regenerate edilmez; bilinçli review gerekir. Demo script'i özel sonuç hard-code etmez; aynı production politika ve pinlenmiş snapshot kullanılır.

## 10. Q20 ve Q02 netleştirme/resume

### Q20

```text
requested=BIST100, URL entity=XTUMY
-> blocking conflicting_entity
-> “BIST 100'ü mü, URL'deki XTUMY endeksini mi kullanalım?”
-> WAITING_FOR_USER, zero scripts
-> process restart
-> typed choice + token -> same run, confirmed entity
-> validate available capability
-> first slice: index data fetch yoksa explicit data_limitation
```

Netleştirme sonrası veri hattı yokken başarılı endeks hesabı varmış gibi davranılmaz. En güçlü demo anı conflict'in doğru saptanması, session kaybolmadan seçim alınması ve aynı run'ın doğru kısıtla devam etmesidir.

### Q02 explicit constraint

Ay çıkarıcısı yalnız `str | None` döndürmez; constraint'in varlığı ile çözülebilirliğini ayırır:

```python
class ReferenceMonthExtraction(BaseModel):
    status: Literal["absent", "exact", "unresolved", "multiple"]
    month: str | None = None
    matched_spans: tuple[str, ...] = ()
    rule_id: str | None = None
```

Karar tablosu:

| Çıkarıcı | Model `base_month` | Eylem |
|---|---|---|
| `absent` | `null` | Aktif tablonun son ayı default; cevap/evidence'ta açıkça göster |
| `absent` | bir ay | `unexpected_constraint`; model kullanıcı adına ay seçemez |
| `exact` | aynı ay | Çalıştır |
| `exact` | `null` veya farklı ay | `explicit_constraint_unbound`; completion bloke |
| `unresolved` | herhangi | Netleştir; modelin tahminini kullanma |
| `multiple` | herhangi | Adayları gösterip netleştir |

Böylece sessiz default yalnız gerçekten referans-zaman niyeti bulunmayan soruda çalışır. Yüksek recall'lü ayrı sinyal katmanı ay adı, ay-yıl biçimi, `fiyatlarıyla`, `baz/referans ay`, `geçen/son`, `yıl ortası/sonu/başı` ve çeyrek ifadelerini işaretler. Sinyal bulunup kesin `YYYY-MM` üretilemiyorsa durum `unresolved` olur. Dar kapsam dışındaki ifadeler model exact ay üretse bile kabul edilmez.

Ay adı tek başına sinyal sayılmaz; ayırt edici kural yazılıdır. Bir ay adı ancak
referans-zaman bağlamında geçtiğinde sinyal üretir: `fiyatlarıyla`, `fiyatlarına göre`,
`baz/referans ay`, `bazlı` ve `deflate` gibi ifadelerle aynı cümlecikte bulunmalıdır.
Satır filtresi veya başka bir anlamda geçen ay adı (`Haziran ayındaki satırı koru`)
sinyal üretmez ve durum `absent` olur. Aynı ay adı fiyat bağlamında geçip yıl
taşımıyorsa (`Haziran fiyatlarıyla`) durum `absent` değil `unresolved` olur. Bu iki
yönün ikisi de fixture'da karşı örnekle sabitlenir; eşik ayarlayarak testleri geçirmek
kabul edilmez.

Türkçe büyük/küçük harf normalizasyonu ayrı bir kuraldır. `"HAZİRAN".lower()` Python'da
`"hazi̇ran"` üretir (araya U+0307 birleşen nokta girer) ve naif küçültme eşleşmez;
`"HAZIRAN".lower()` ise tesadüfen doğru sonuç verir. Normalizasyon İ→i ve I→ı eşlemesini
açıkça uygulamalı, iki varyant da fixture'da bulunmalıdır.

Çıkarıcı `exact` üretse bile ay aktif tablonun kapsamı dışında olabilir. Bu durum
netleştirme değildir: kullanıcıya `data_out_of_range` ile net bir veri sınırı bildirilir.
Kapsam kontrolü çıkarımdan sonra, karar tablosundan bağımsız çalışır.

Çıkarıcı saf metin fonksiyonu değildir; `aktif tablonun son ayı` gibi artifact'a bağlı
ifadeler için aktif artifact metadata'sını da alır.

İlk dilimde desteklenen `exact` biçimleri:

| İfade sınıfı | Örnek | Sonuç |
|---|---|---|
| Türkçe ay + dört haneli yıl | `Haziran 2024 fiyatlarıyla` | `2024-06` |
| Dört haneli yıl + Türkçe ay | `2024 Haziran baz ayı` | `2024-06` |
| ISO ay | `2024-06 fiyatlarıyla` | `2024-06` |
| Yıl/ay veya yıl.nokta.ay | `2024/06`, `2024.06` | `2024-06` |
| Artifact'a bağlı son ay | `aktif tablonun son ayı fiyatlarıyla` | aktif artifact'ın `end_month` değeri |

İlk dilimde kasıtlı olarak `unresolved` sayılanlar: `geçen yılın haziranı`, `geçen haziran`, `2024 ortası`, `2024 yılı fiyatlarıyla`, `2024 ikinci çeyrek` ve ay belirtmeyen benzer göreli/dönemsel ifadeler. `2024 Haziran veya Temmuz` gibi birden fazla ay `multiple` olur. `TÜFE 2025=100 endeksiyle` ise reference month değil `index_base` metadata'sıdır ve tek başına `absent` sayılır; endeks bazı ile deflation referans ayı karıştırılmaz.

Bu sınır [`tests/fixtures/reference_month_expressions_v1.json`](../tests/fixtures/reference_month_expressions_v1.json) içinde sabitlenmiştir. Her ifade `expected_status`, `expected_month`, `expected_action`, `rule_id` ve açıklama taşır. Fixture şu grupları içerir:

- desteklenen her exact biçim için olumlu örnekler ve büyük/küçük harf varyantları;
- reference month içermeyen gerçek default örnekleri;
- göreli/belirsiz ifadeler;
- birden fazla aday;
- `2025=100` index-base karşı örneği;
- ay adı içeren ama başka anlamda kullanılan olumsuz örnekler.

Kabul kapısı fixture kapsamındaki `exact` ve `absent` sınıflarında %100 doğru status/ay, `unresolved|multiple` sınıflarında %100 netleştirme ve hiçbir sessiz default sızıntısıdır. Yeni bir ifade biçimi ancak fixture ve `rule_id` birlikte eklenerek desteklenir. Production log'u ham soruyu değil extraction status/rule ve soru hash'ini kaydeder.

Typed netleştirme seçimi parametreye server tarafından bağlanır; ikinci selector çağrısı yapılmaz.

## 11. Sentez ve UI; REST yok

`submit_turn(session_id, request, command_id)` ve `answer_clarification(run_id, answer, command_id)` doğrudan Python servis fonksiyonlarıdır. Streamlit bunları çağırır. İlk teslimde HTTP server veya REST endpoint yazılmaz.

Response union: completed, clarification_required, inconclusive veya failed. Render için mevcut deterministik recipe metinleri/claim şablonları genişletilir; ikinci anlatıcı LLM ve CoverageReview yoktur.

Claim kapısı: mandatory property'ler geçti, claim requirement'e bağlı, değerler `VerifiedValue` içinde, source/snapshot/transform/script version evidence'a bağlı. Warning/caveat renderer tarafından zorunlu eklenir. Grade'den güçlü nedensellik dili şablonda bulunamaz. UI mevcut form/tablo/grafiklerini korur; yalnız persistent session ID, clarification seçenekleri ve kısa step trace eklenir. Genel sohbet arayüzü yeniden yazılmaz.

## 12. Test kapsamı ve dürüst kabul ölçütleri

Canonical Q01–Q21 fixture'ı ürünün hedefidir; kapsam dışı 16 soruyu limitation'a döndürmek onların tam kabul testini geçmiş sayılmaz. Fixture içindeki `scope_lock`, v1 teslimini Q01/Q02/Q20/Q21'e kilitler ve Q03'ü zaman kapısında tutar. Ayrı orchestration fixture'ı mevcut implementation coverage'ını taşır.

İlk detailed trace'lar Q01, Q02, Q20, Q21 ve kapı açılırsa Q03 için yazılır. Kalan sorular için tek bir capability/disposition smoke tablosu bulunur; eksik veri/yetenek görünürdür. Q03 kesilirse Q03 satırı `not_implemented` kalır, test atlanarak başarı ilan edilmez.

Zorunlu küçük test seti:

- Q01 tek script; Q02 aynı artifact lineage ve kalıcı session.
- Q02 açık ay uyuşmazlığı completion'ı bloke eder.
- Q02 reference-month fixture'ındaki exact/absent/unresolved/multiple sınıfları karar tablosunu eksiksiz uygular.
- Q20 clarification, restart, aynı run'a resume; önce sıfır script.
- Failed/not_testable assertion completion'ı bloke eder.
- Bozuk artifact hash ve kayıt dışı/yanlış sürüm çalışmaz.
- Aynı command ikinci event/artifact üretmez; revision conflict reddedilir.
- Aynı execution fingerprint ve budget aşımı güvenli kapanır.
- Transport ilk hata→başarı, iki hata→failed; semantic error→sıfır retry.
- LangGraph Q20 interrupt'ı ayrı process'te aynı `run_id` ile resume olur; node re-entry yan etki üretmez.
- ContextCompiler aynı girdiden aynı payload/manifest hash'ini üretir ve mandatory parçayı truncate etmez.

Q03 açılırsa ayrıca pinned gerçek veri yolu, positive olmayan input→inconclusive, preservation ve lag sample-size property testleri zorunludur. Q02 reference/property testleri ters deflation gibi kontrollü hataları yakalamalıdır.

Kabul: sıfır unsafe completion, sıfır kaynaksız claim, sıfır kullanıcı cevabı öncesi Q20 script'i, %100 pending clarification/active artifact restart recovery ve bütün Q01/Q02 regression'ları. Model parse/routing başarısı ayrı ölçülür; transport retry semantik başarı oranıymış gibi raporlanmaz.

## 13. İş paketleri, süre payı ve kesme kuralları

Takvim bir teslim garantisi değildir. LangGraph spike'ı W2'deki özel checkpoint/state-machine işini adapter seviyesine indirdi. Tek geliştirici için W0 sonrasında yaklaşık **3,5–4 net kişi-gün** zorunlu çekirdek, Q03 için ek **1–1,5 kişi-gün** öngörülür. Gerçek W0 sonucuna göre scope kesilir; 20 Eylül yeni özellik günü değildir.

| Paket | İçerik | Süre sınırı | Bitti koşulu |
|---|---|---|---|
| W0 | M11 UI ve M12 gerçek Q01→Q02 smoke | 0,5 gün, **tamamlandı** | [Canlı smoke PASS](analysis/MVP_LIVE_SMOKE.md) ve commit edilen UI |
| W-1 | LangGraph+SqliteSaver Q20 interrupt/restart/resume spike | 2 saat, **tamamlandı** | [Spike PASS](analysis/LANGGRAPH_Q20_SPIKE.md), exact sürümler pinli |
| W1 | Contracts/phase guard, plan şablonları, budget/fingerprint + ContextCompiler | 1 gün | Graph fake yolları ve deterministic context manifest/hash |
| W2 | İnce LangGraph adapter, SqliteSaver, iki küçük domain tablosu ve ilk dikey entegrasyon | 0,5 gün, **tamamlandı** | [Graph acceptance PASS](analysis/W2_GRAPH_ACCEPTANCE.md): public `answer_question()` Q01/Q02'yi yeni adapter üzerinden çalıştırır; Q01 checkpoint trace'i kanıtlanır; mevcut Q01/Q02 testleri geçer; temiz clone'da `.[ui,orchestration]` kurulumu ile UI açılır; restart, duplicate command, revision conflict ve node re-entry testleri geçer |
| W3 | Q01/Q02 property verifier, ay-expression fixture/constraint gate, Q20 seçenek/resume, renderer ve UI revision bağı | 1–1,5 gün, **tamamlandı — mevcut ürün dilimi kabul edildi** | [W3 kabul kaydı](analysis/W3_ACCEPTANCE.md): bütün ay sınıfları kısıt kapısında ayrılır; Q02 belirsiz ayda hesap durur ve kesin ay istenir; Q20 typed seçimle aynı run'a resume olur. `AnswerResponse` session revision'ını taşır, UI sonraki komutta `expected_revision` gönderir ve bayat sekme `revision_conflict` alır. Kalıcı Q02 ay netleştirme/resume genişletmesi ve demo smoke sonraki aşamalarda izlenir |
| W4 | Tek engine'e geçiş; Q03 yalnız zaman kapısı açıksa | 0,5 gün + Q03 1–1,5 gün | Eski execution yolu silinmiş; açılan Q03 testleri geçer |
| Dar MVP kabulü (tarihsel plan W5) | Dar eval, UI trace ve canlı prova | 0,5 gün | Kullanıcıya gösterilen sonuç ile kayıtlar aynı |

Kesme kuralları:

- W0 başarısızken W1 başlamaz.
- W-1 PASS kararı değiştirilirse W1 başlamadan spike aynı kabul setiyle tekrarlanır; belge yorumu karar sayılmaz.
- 17 Eylül sonunda W1–W3 kabulü yoksa Q03 kapsamdan çıkar.
- 18 Eylül 18:00'de Q03 pinned data/property/trace kabulü yoksa Q03 demo menüsünden çıkar; Q20 ve domain command audit'i korunur.
- 19–20 Eylül yalnız canlı prova, hata düzeltme ve devirdir; recovery LLM, REST, genel critic veya ek veri hattı eklenmez.
- Minimum demo Q01→Q02 ve Q20 restart/resume'dur. Gerçek analitik multi-script demo yalnız Q03 kabulü geçerse eklenir.

## 14. Dosyalar ve single_pass kaldırma tetiği

Yeni modül sayısını düşük tut:

```text
contracts/orchestration.py       # session, clarification, verification ekleri
orchestration/engine.py          # domain karar tablosu ve plan derleme
orchestration/langgraph_adapter.py # StateGraph node/edge/interrupt kabuğu
orchestration/state.py           # sessions + domain_commands tabloları
orchestration/context.py         # canonical ContextCompiler + manifest
orchestration/phases.py          # mevcut dosya; adjacency/budget guard
validation/results.py           # ortak ve Q01/Q02 property verifier'lar
evidence/claims.py               # verified claim renderer
analytics/recipes/housing_hypothesis.py  # Q03 açılırsa üç handler
tests/fixtures/reference_month_expressions_v1.json
```

Mevcut selector/registry/artifact store genişletilir; ikinci provider adapter'ı, recovery planner, REST ve özel checkpoint/replay sistemi yoktur. LangGraph bağımlılığı `orchestration` optional grubunda exact pinlidir; graph adapter'ı dışında domain modüllerine sızamaz.

**Erken entegrasyon ve silme tetiği:** W2'de public `answer_question()` LangGraph adapter'a yönlendirilir; mevcut single-pass handler geçici olarak tek, sınırlı execution node'unun arkasında çalışır. Böylece Q01/Q02 gerçek CLI/UI girişinden graph runtime ve checkpoint yoluna girer; paralel public execution yolu oluşmaz. W4 commit'inde handler gövdesi yeni engine node'larına taşınır ve `single_pass.py` aynı commit'te silinir. Q03 kesilse bile bu geçiş yapılır. CLI/UI yalnız public `answer_question()` girişini kullanır; feature flag ile iki execution yolu taşınmaz. W4 kabulü `src` ve test import'larında `single_pass` referansı kalmamasını ve tek executor olmasını içerir. Önceki davranışın referansı Git geçmişi ve regression fixture'larıdır.

## 15. İlk teslimden açıkça çıkarılanlar

- Recovery decision LLM ve ikinci planner prompt'u.
- CoverageReview/semantik critic.
- REST server/endpoint'leri.
- ADF/KPSS, Granger, p-değeri, change-point ve nedensel identification.
- Çoklu remediation, otomatik birinci fark alternatifi, script retry.
- Q04–Q19 yeni ingestion/parser/web hatları ve bütün 21 sorunun tam analitik kabulü.
- Özel event sourcing/checkpoint/replay framework'ü, dağıtık locking/queue ve yeni sohbet UI'si. LangGraph checkpoint history bu madde kapsamında değildir; kabul edilmiş runtime yüzeyidir.

Korunan çekirdek: runtime completion otoritesi, property/reference doğrulama, exact ScriptRef, tek remediation, fingerprint guard, `not_testable` davranışı, LangGraph checkpoint'i, küçük domain command audit'i ve netleştirme/resume.
