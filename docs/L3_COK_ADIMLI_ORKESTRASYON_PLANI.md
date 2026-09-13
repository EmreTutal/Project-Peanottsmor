# L3 çok adımlı orkestrasyon ve state/hafıza planı

Durum: **uygulama öncesi karar belgesi — 14 Eylül 2026**.

Bu aşama, çalışan Q01→Q02 tek geçişli boruyu kontrollü bir L3 analiz akışına dönüştürür. Hedef serbestçe araç çağıran bir agent yapmak değildir. Hedef; soruyu gereksinimlere ayıran, yalnız kayıtlı ve sürümlü script'leri çalıştıran, her adımın yeterliliğini makinece doğrulayan, gerekirse bir sonraki script'e geçen veya kullanıcıdan tek bir net bilgi isteyen, yeniden başlatılabilir bir orkestratör kurmaktır.

İlk L3 dikey dilimin kabul senaryoları şunlardır:

- Q01 tek script ile tamamlanır; gereksiz ikinci adım çalışmaz.
- Q02 yeni process açıldığında dahi session'daki aktif Q01 artifact'ını bulur ve doğru sürümü devam ettirir.
- Q03 birden fazla analitik adım kullanır; durağan olmayan seviye ilişkisi güvenli değilse dönüşüm/alternatif analiz adımına geçer ve nedensellik iddiası üretmez.
- Q20 soru ile URL'deki endeks uyuşmazlığını script çalıştırmadan önce saptar, netleştirici soru sorar ve cevaptan sonra aynı run'ı kaldığı yerden sürdürür.
- Q01–Q20 fixture'ının tamamında sistem ya kanıtlı cevap, ya netleştirme, ya da açık veri/yöntem kısıtı üretir; desteklenmeyen bir sonucu tamamlanmış göstermez.

## 1. Temel karar: LLM doğruluk otoritesi değildir

LLM'nin kendi seçtiği script'i ve o script'in ürettiği sayıları tekrar okuyup “doğru” demesi bağımsız doğrulama sayılmaz. Özellikle MIA üzerinde selector için düşünme modu kapalıdır; canlı ölçümde JSON parse başarısı 50/50 olsa da routing ve argüman doğruluğu 48/50'dir. Çok adımlı akışta her karar için aynı başarı oranına güvenmek bileşik hatayı büyütür. Örneğin bağımsız üç model kararının her biri %96 doğruysa üçünün birlikte doğru olma olasılığı yaklaşık %88,5'tir.

Bu nedenle yetki üçe ayrılır:

| Sorumluluk | Yetkili bileşen | LLM'nin rolü |
|---|---|---|
| Kullanıcının ne istediğini anlamak | Yapılandırılmış planner + sözleşme doğrulayıcı | Gereksinim ve aday plan önerir |
| Veri, hesap ve yöntem doğruluğunu denetlemek | Deterministik verifier'lar ve runtime politikası | Sonuç özetindeki eksikleri sınıflandırabilir; `passed` üretemez |
| Devam eylemini seçmek | Önce deterministik karar tablosu, gerekirse sınırlı recovery planner | Runtime'ın verdiği kapalı adaylar arasından seçim yapar |
| Cevapta hangi iddiaların bulunacağını belirlemek | Requirement→assertion→verified value→claim zinciri | Doğrulanmış claim kimliklerini sıralayabilir |
| Bir run'ın tamamlandığını ilan etmek | `completion_policy` | Tamamlandı diyemez; yalnız öneri verir |

Sistem gerçek dünyanın mutlak doğruluğunu kanıtlayamaz. Güvence sınırı açık olmalıdır: kullanılan snapshot'ın bütünlüğünü, katalog semantiğini, hesap sözleşmesini, yöntem varsayımlarını, gereksinim kapsamını ve kaynağa bağlanmayı doğrular. Kaynağın kendisindeki yanlışlık veya tanımlanamayan nedensel etki, uygun uyarı ve evidence grade ile sınırlandırılır.

## 2. Doğruluğun altı ayrı boyutu

“Script hata vermedi” tamamlanma ölçütü değildir. Her run aşağıdaki altı kapıdan geçer:

| Boyut | Örnek kontrol | Kontrol tipi | Başarısızlık sonucu |
|---|---|---|---|
| Niyet doğruluğu | Dönem, seri, coğrafya, nominal/reel tercih ve istenen çıktı açık mı? | Şema + domain çıkarımı + gerekirse LLM coverage review | Netleştirme veya plan reddi |
| Veri semantiği | Stok/akım, birim, frekans, fiyat bazı ve seri durumu uyumlu mu? | Katalog ve `input_requirements` | Alternatif dönüşüm, veri kısıtı veya netleştirme |
| Hesap doğruluğu | Formül, satır anahtarı, tolerans, referans ayı ve kolon koruma kuralları sağlanıyor mu? | Bağımsız verifier fonksiyonları | Adım başarısız; sonuç claim'e dönüşmez |
| Yöntem uygunluğu | Örneklem yeterli mi, seviye ilişkisi sahte regresyon riski taşıyor mu, gecikme aralığı geçerli mi? | Yöntem assertion'ları | Başka script, daha zayıf evidence grade veya inconclusive |
| Kapsam yeterliliği | Her zorunlu kullanıcı gereksinimi en az bir doğrulanmış claim ile karşılanmış mı? | Requirement ledger + completion policy | Replan, netleştirme veya inconclusive |
| Kanıt/provenance | Her sayı snapshot, kaynak konumu, dönüşüm zinciri ve script sürümüne bağlı mı? | Evidence binding ve hash kontrolü | Sentez bloke edilir |

Runtime kontrol sonucu yalnız `passed` veya `failed` değildir. `warning` cevapta zorunlu caveat üretir; `not_testable` hiçbir zaman `passed` kabul edilmez; `not_applicable` ise neden uygulanmadığıyla kaydedilir.

## 3. Önerilen kontrollü state graph

Mevcut `PHASE_ORDER` yalnız ileri giden tek çizgidir. Netleştirmeden devam etme ve doğrulama sonrası sınırlı replan için yeterli değildir. Yerine izinli komşulukları açıkça tanımlayan bir transition graph gelmelidir. Serbest geri dönüş yoktur; her geri besleme yeni bir plan revizyonu ve event üretir.

```mermaid
flowchart TD
    A[RECEIVE_TURN] --> B[CLASSIFY_AND_EXTRACT]
    B -->|material ambiguity| W[WAITING_FOR_USER]
    W -->|clarification reply| B
    B -->|intent grounded| G[CONTEXT_GROUNDING]
    G --> P[PLAN]
    P --> V[PLAN_VALIDATION]
    V -->|invalid and user can resolve| W
    V -->|invalid and no feasible route| I[INCONCLUSIVE]
    V -->|validated plan ref| E[EXECUTE_STEP]
    E --> R[VERIFY_STEP]
    R --> D{DECIDE}
    D -->|next validated step| E
    D -->|one eligible remediation| P2[REPLAN]
    D -->|several eligible routes| C[RECOVERY_DECISION]
    C --> P2
    P2 --> V
    D -->|user choice required| W
    D -->|mandatory gap cannot close| I
    D -->|all mandatory requirements covered| EB[EVIDENCE_BINDING]
    EB --> S[SYNTHESIS]
    S --> F[COMPLETED]
```

İzinli geçiş tablosu kodda tek kaynak olur. `phase` alanını doğrudan değiştiren hiçbir handler bulunmaz; orchestrator yalnız `transition(command, expected_revision)` üzerinden ilerler.

### Döngü bütçeleri

İlk L3 dilimi için sabit bütçe:

```text
max_script_executions = 4
max_plan_revisions = 2          # ilk plan + en fazla bir replan
max_planner_calls = 2           # ilk plan + koşullu recovery
max_clarification_rounds = 1
max_same_execution_fingerprint = 1
max_infrastructure_retries = 0  # ilk dilimde retry yok
max_runtime_seconds = 45        # kullanıcı bekleme süresi hariç
```

`execution_fingerprint = sha256(script_ref + canonical_arguments + input_artifact_hashes)` olur. Aynı fingerprint ikinci kez çalıştırılamaz. Böylece model aynı script'i aynı veriyle tekrar önererek görünmez döngü kuramaz. Bütçe dolduğunda sonuç `inconclusive` olur ve hangi kapının kapanmadığı kullanıcıya gösterilir.

## 4. Her adımdan sonra nasıl karar verilecek?

Script, kendi sonucuna başarı notu vermez. Script immutable artifact ve küçük bir execution digest üretir. Ayrı verifier registry'si, `ScriptSpec` içinde bildirilen kontrolleri çalıştırır. Verifier çıktıları bir `VerificationReport` altında toplanır.

Karar sırası değişmez:

1. Çıktı JSON Schema ve artifact hash kontrolü.
2. Script'e özgü hesap invariant'ları.
3. Veri/katalog semantik kontrolleri.
4. Yöntem varsayımı kontrolleri.
5. Requirement coverage kontrolü.
6. Evidence binding kontrolü.
7. Runtime karar tablosu.

Karar tablosu:

| Durum | Sonraki eylem |
|---|---|
| Bütün mandatory kontroller geçti, planda çalışmamış adım var | Sıradaki doğrulanmış adımı çalıştır |
| Bütün mandatory kontroller geçti, bütün gereksinimler claim'e bağlı | Senteze geç |
| Mandatory kontrol başarısız ve failure code için tek uygun remediation script'i var | Yeni plan revizyonuna bu adımı ekle, tekrar doğrula |
| Mandatory kontrol başarısız ve birden fazla uygun remediation var | LLM yalnız runtime'ın verdiği adaylar arasından birini seçer; seçim yeniden doğrulanır |
| Eksik bilgi kullanıcının tercihine bağlı ve sonucu maddi değiştiriyor | Tek, somut netleştirici soru sor |
| Veri/yöntem nedeniyle kontrol `not_testable` ve kayıtlı çözüm yok | `inconclusive` veya `data_limitation` |
| Yalnız warning var | Claim grade'i düşür, caveat ekle ve devam et |
| Script/LLM geçici teknik hata verdi | İlk dilimde hata ile bitir; semantic replan yapma |

Alternatif script seçimi serbest metinden yapılmaz. Verifier bir `failure_code` üretir; registry bu code için izinli remediation yeteneklerini listeler. Örnek:

```text
series_nonstationary
  -> transform_log_difference@1.0.0
  -> transform_first_difference@1.0.0

source_value_mismatch
  -> compare_source_values@1.0.0

missing_active_artifact
  -> kullanıcıdan hangi tabloyu kullanacağını sor
```

İki dönüşüm de teknik olarak uygunsa recovery planner'a yalnız bu iki exact `ScriptRef`, verifier özeti ve kalan requirement kimlikleri verilir. Model yeni script adı, sürüm, SQL, dosya yolu veya veri serisi üretemez.

## 5. Gerekli sözleşmeler

Mevcut `AnalysisRequirement`, `AnalysisAssertion`, `VerifiedValue`, `EvidenceBinding`, `Finding`, `ValidatedPlanRef` ve `ExecutionAttempt` iyi bir başlangıçtır. Aşağıdaki v2 sözleşmeleri bunları tamamlar.

### 5.1 Soru analizi ve requirement ledger

```python
class QuestionAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    intent_tr: str
    requirements: tuple[AnalysisRequirement, ...] = Field(min_length=1)
    requested_outputs: tuple[OutputKind, ...]
    referenced_artifact_role: Literal["none", "active", "explicit"]
    extracted_constraints: dict[str, JsonScalar]
    ambiguities: tuple[Ambiguity, ...] = ()


class Ambiguity(BaseModel):
    ambiguity_id: str
    field_name: str
    reason_code: Literal[
        "missing_period",
        "conflicting_entity",
        "unclear_measure",
        "missing_reference_month",
        "missing_active_artifact",
    ]
    material: bool
    choices: tuple[ClarificationChoice, ...] = ()
```

`AnalysisRequirement` içine `kind`, `expected_artifact_kind` ve `acceptance_check_ids` eklenir. Kullanıcının metninden çıkarılan zorunlu bir öğe sessizce plandan düşemez. Domain policy de bazı gereksinimleri ekleyebilir; örneğin nominal TL zaman karşılaştırmasına “fiyat bazı uyarısı” ve nedensellik sorusuna “identification kontrolü”.

### 5.2 Sürümlü plan

```python
class PlanStepV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str
    script_ref: ScriptRef
    input_bindings: tuple[InputBinding, ...]
    arguments: dict[str, JsonValue]
    satisfies_requirement_ids: tuple[str, ...] = Field(min_length=1)
    verifier_ids: tuple[str, ...] = Field(min_length=1)


class AnalysisPlanV2(BaseModel):
    run_id: str
    plan_version: int = Field(ge=1)
    parent_plan_version: int | None = None
    intent_tr: str
    requirement_ids: tuple[str, ...] = Field(min_length=1)
    steps: tuple[PlanStepV2, ...] = Field(min_length=1, max_length=4)
    assumptions: tuple[str, ...] = ()
```

Plan validator exact script sürümünü, argüman şemasını, input/output bağlarını, artifact lineage'ını, phase iznini, veri önkoşullarını, DAG sırasını ve bütün requirement referanslarını kontrol eder. Çalıştırıcı yalnız `ValidatedPlanRef` kabul eder. Replan önceki planı değiştirmez; `plan_version=2` ve `parent_plan_version=1` üretir.

### 5.3 Verification report

```python
class VerificationCheck(BaseModel):
    check_id: str
    requirement_id: str | None
    verifier_id: str
    status: AssertionStatus
    severity: Literal["blocking", "warning"]
    failure_code: str | None = None
    observed: JsonScalar | None = None
    expected_rule: str
    evidence_refs: tuple[str, ...] = ()


class VerificationReport(BaseModel):
    report_id: str
    run_id: str
    attempt_id: str
    checks: tuple[VerificationCheck, ...] = Field(min_length=1)
    covered_requirement_ids: tuple[str, ...]
    blocking_failure_codes: tuple[str, ...]
    eligible_remediations: tuple[ScriptRef, ...]
    safe_to_continue: bool
    safe_to_synthesize: bool
```

`safe_to_continue` ve `safe_to_synthesize` alanlarını LLM değil `VerificationReport` factory'si hesaplar. Modelden gelen bu alanlar kabul edilmez.

### 5.4 Sonraki eylem union'ı

```python
NextAction = Annotated[
    ExecutePlannedStep
    | RequestPlanRevision
    | AskClarification
    | SynthesizeVerifiedClaims
    | FinishInconclusive,
    Field(discriminator="action"),
]
```

Her varyant kapalı alanlara sahiptir. `RequestPlanRevision` yalnız `report_id`, kalan requirement kimlikleri ve runtime tarafından oluşturulmuş candidate `ScriptRef` listesini taşıyabilir. `AskClarification` tek bir `ClarificationRequest` üretir.

### 5.5 Netleştirme ve resume

```python
class ClarificationRequest(BaseModel):
    clarification_id: str
    run_id: str
    question_tr: str
    reason_code: str
    resolves_fields: tuple[str, ...] = Field(min_length=1)
    choices: tuple[ClarificationChoice, ...] = ()
    resume_token: str


class ClarificationAnswer(BaseModel):
    clarification_id: str
    resume_token: str
    selected_choice_id: str | None = None
    free_text_tr: str | None = None
```

Resume token tahmin edilebilir sıra numarası değildir. Token'ın hash'i state store'da tutulur; bir kez kullanılır. Yanıt aynı `run_id` altında event olarak eklenir. Yeni bir soru olarak yorumlanıp bütün bağlam baştan kurulmaz.

## 6. Script registry v2

Her `ScriptSpec` seçim açıklamasına ek olarak doğrulanabilir çalışma sözleşmesi taşımalıdır:

```python
class ScriptSpecV2(BaseModel):
    script_ref: ScriptRef
    name_tr: str
    description_tr: str
    lifecycle: Literal["experimental", "stable", "deprecated"]
    audience: Literal["planner", "internal"]
    allowed_phases: tuple[Phase, ...] = Field(min_length=1)

    parameters_schema: dict[str, object]
    input_requirements: tuple[InputRequirement, ...] = Field(min_length=1)
    output_contract: OutputContract
    verifier_ids: tuple[str, ...] = Field(min_length=1)
    satisfies_requirement_kinds: tuple[str, ...] = Field(min_length=1)
    failure_remediations: dict[str, tuple[ScriptRef, ...]] = {}
```

Kurallar:

- `kind` ve `audience` uyumu registry açılışında doğrulanır.
- Planner yalnız `stable + audience=planner` kayıtları görür.
- Eski sürümler replay için registry'de kalabilir; yeni planlara yalnız açıkça işaretlenmiş güncel stable sürüm gösterilir.
- `input_requirements` birim, frekans, measure type, price basis, kalite durumu, artifact producer ve gerekli kolonları makinece ifade eder.
- `output_contract` satır anahtarı, korunacak kolonlar, üretilen alanlar, birimler ve zorunlu evidence tiplerini tanımlar.
- Verifier kimliği olmayan script L3 planında çalışamaz.
- `failure_remediations` yalnız registry'de bulunan exact sürümlere işaret eder ve başlangıçta cycle kontrolünden geçer.

Script sonucu tam tabloyu state'e veya LLM prompt'una taşımaz. `ScriptResult` küçük digest, artifact/evidence kimlikleri ve typed error code taşır. Assertions ve verified values ayrı artifact'lardır.

## 7. State ve hafıza katmanları

Tek bir “memory” nesnesi yerine dört ayrı katman kullanılmalıdır.

### 7.1 Session state

Konuşmalar arası devamlılık için küçük ve kalıcı durum:

```python
class SessionState(BaseModel):
    session_id: str
    revision: int
    active_artifact: ActiveArtifactRef | None = None
    pending_run_id: str | None = None
    last_completed_run_id: str | None = None
    confirmed_facts: tuple[ConfirmedFact, ...] = ()
    updated_at_utc: str
```

`confirmed_facts` yalnız kullanıcının açıkça verdiği veya seçtiği değerleri içerir: örneğin “BIST 100 kullan” ya da “referans ay 2024-06”. LLM tahmini session gerçeği olarak kaydedilmez. Aktif artifact sadece yeni sonuç güvenli biçimde tamamlandığında güncellenir; inconclusive run son iyi artifact'ı ezmez.

### 7.2 Run state

Bir kullanıcı amacı için süreç durumu:

```python
class AnalysisRunStateV2(BaseModel):
    run_id: str
    session_id: str
    revision: int
    phase: Phase
    outcome: RunOutcome
    original_turn_id: str
    question_analysis_ref: str | None
    active_plan_ref: str | None
    current_step_id: str | None
    attempt_ids: tuple[str, ...]
    verification_report_ids: tuple[str, ...]
    pending_clarification_id: str | None
    catalog_revision: str | None
    registry_revision: str | None
    snapshot_ids: tuple[str, ...]
    budget: RunBudget
```

Burada mesaj geçmişi, büyük tablo veya serbest chain-of-thought tutulmaz. State LLM prompt'u değildir; `ContextCompiler` her model çağrısı için gereken dar görünümü üretir.

### 7.3 Artifact memory

Tablo, chart, evidence, plan, verification report ve verified claim paketleri immutable artifact olarak kalır. Run state yalnız ID/hash taşır. Her türe `producer`, `parent`, `schema_version`, `created_at`, `sha256`, `snapshot_ids` ve `registry_revision` eklenir. Q02/Q03 lineage'ı bu katmandan çözülür.

### 7.4 Event journal

Her geçiş append-only event üretir:

```text
RunCreated
QuestionAnalyzed
ClarificationRequested
ClarificationAnswered
ContextGrounded
PlanProposed
PlanValidated
StepStarted
StepCompleted
VerificationRecorded
PlanRevisionRequested
ClaimsBound
RunCompleted | RunInconclusive | RunFailed
SessionArtifactActivated
```

Event; `event_id`, `run_id`, `sequence`, `expected_revision`, `event_type`, typed payload, UTC zaman, actor (`runtime|model|user|script`) ve payload hash taşır. Aynı command/idempotency key yeniden gelirse ikinci artifact veya event üretilmez.

### Kalıcılık seçimi

Hackathon dilimi için metadata/state deposu **SQLite**, büyük artifact deposu mevcut filesystem olur:

```text
runtime/state/orchestrator.sqlite3
data/artifacts/<artifact_id>/vNNNN/...
```

SQLite tabloları: `sessions`, `runs`, `events`, `clarifications`, `idempotency_keys`. Plan ve verification payload'ları artifact store'da kanonik JSON olarak kalabilir. State güncellemesi `UPDATE ... WHERE revision = expected_revision` ile optimistic lock kullanır. Testler aynı repository arayüzünü in-memory SQLite ile çalıştırır. Daha sonra Postgres'e geçiş bu arayüzün arkasında yapılır.

## 8. LLM çağrı stratejisi

Model çağrısı sayısı az tutulur; script çıktısından sonra otomatik “bir daha düşün” çağrısı yapılmaz.

### Normal başarılı akış

1. **Planner çağrısı:** `QuestionAnalysis + AnalysisPlanV2` üretir.
2. Runtime planı ve bütün script sonuçlarını doğrular.
3. **Sentez:** İlk dilimde deterministic claim renderer kullanılır. İstenirse LLM yalnız claim kimliklerini sıralar; yeni sayı yazamaz.

### Yetersiz sonuç akışı

- Tek deterministik remediation varsa model çağrılmaz.
- Birden fazla geçerli remediation varsa bir **recovery decision** çağrısı yapılır.
- Kullanıcı tercihi gerekiyorsa model cevap uydurmaz; `ClarificationRequest` oluşturulur.

### Modelin göreceği doğrulama özeti

LLM tam tablo veya ham verifier log'u görmez:

```json
{
  "remaining_requirements": ["R3"],
  "blocking_failures": [
    {
      "code": "series_nonstationary",
      "rule": "level association cannot be reported",
      "evidence_ref": "verification:vr_12/check_4"
    }
  ],
  "allowed_candidates": [
    "transform_log_difference@1.0.0",
    "transform_first_difference@1.0.0"
  ],
  "budget_remaining": {"scripts": 2, "replans": 1}
}
```

Çıktı yalnız aday kimliği ve argümanlarıdır. Runtime exact schema, input compatibility ve cycle kontrolünü tekrar çalıştırır. MIA'nın `json_schema`, tool calling ve `guided_json` yöntemlerinin şema garantisi vermediği ölçüldüğü için bütün cevaplar Pydantic ile fail-closed doğrulanır. Parse hatası ile anlamsal hata aynı mekanizmayla onarılmaz.

### Semantik critic'in sınırı

İsteğe bağlı bir `CoverageReview` çağrısı şu soruya yardımcı olabilir: “Kullanıcının metninde requirement ledger'a hiç alınmamış bir talep var mı?” Bu reviewer yalnız `missing_requirement_candidate` üretebilir. Sayı, method pass veya completion onayı üretemez. Aynı model kullanıldığı için görüşü bağımsız kanıt sayılmaz; aday eksikliği runtime doğrulayıp plan revizyonuna veya netleştirmeye çevirir.

## 9. Claim-safe sentez

Kullanıcı cevabı doğrudan script'in serbest metninden veya LLM'nin yeniden hesapladığı sayılardan oluşmamalıdır.

1. Verifier geçen sayıları `VerifiedValue` olarak kaydeder.
2. Her `ReportedClaim`, bir requirement, evidence ve kullanılan verified value kimliklerine bağlanır.
3. `completion_policy`, zorunlu requirement kapsamını ve source/evidence bağlarını denetler.
4. Renderer değerleri ID üzerinden yerleştirir; LLM yalnız claim sırası ve önceden tanımlı caveat kodlarını seçebilir.
5. Warning ve `not_testable` bilgisi kullanıcı cevabından çıkarılamaz.

Örneğin Q03 için renderer “en yüksek ilişki X gecikmede” cümlesini yalnız `selected_lag` ve `association_value` verified values mevcutsa kurar. `evidence_grade=weak_association` ise “neden oldu” kalıbı sözlük düzeyinde yasaktır. Bu kontrol yalnız prompt talimatına bırakılmaz.

## 10. Dikey dilim akışları

### Q01 — gereksiz döngü yok

```text
planner -> analyze_housing_credit_rate@1.0.0
execute -> verifier(row count, dates, unit, formula, nominal warning, evidence)
all mandatory pass -> bind claims -> complete
```

Beklenti: bir planner çağrısı, bir script, sıfır replan, sıfır netleştirme.

### Q02 — session ve artifact hafızası

```text
new turn(session_id) -> active_artifact=v1 yüklenir
planner -> deflate_housing_credit@1.0.0
validator -> producer/parent/period/reference-month checks
execute -> v2
verifier -> old columns preserved, row keys equal, base month real=nominal
complete -> session.active_artifact=v2
```

Explicit baz ay soruda bulunup planner argümanında yoksa runtime bunu sessiz varsayım olarak kabul etmez. `explicit_constraint_unbound` kontrolü netleştirme veya plan düzeltmesi üretir. Bu, canlı MIA ölçümündeki Q02V16 hatasının warning ile geçmesinden daha güvenli L3 davranışıdır.

### Q03 — gerçek çok adımlı analiz

Önerilen ilk bilimsel zincir:

```text
diagnose_real_credit_hpi@1.0.0
  -> verify positivity, alignment, missing months, stationarity/trend risk
  -> level relation unsafe ise registered remediation

transform_real_credit_hpi@1.0.0
  -> log fark veya birinci fark; seçimin kuralı evidence'a yazılır
  -> verify finite values, expected row loss, transformed unit

lagged_association@1.0.0
  -> fixed lag window and sample-size rule
  -> verify assumption diagnostics and claim grade

bind claims -> “association, not causality” report
```

İlk verifier seviye analizini güvenli bulursa gereksiz transform çalışmaz; bulmazsa runtime kayıtlı remediation'a geçer. Her iki yol da test fixture'ında bulunur. Q03'ün başarısı belirli bir istatistiksel sonuç çıkarması değil, yöntem varsayımlarına göre doğru yolu seçmesi ve iddia seviyesini aşmamasıdır.

### Q20 — netleştirme ve resume

```text
question analysis -> requested=BIST100, URL entity=XTUMY
ambiguity/conflict check -> blocking
ClarificationRequest: “BIST 100'ü mü, URL'deki XTUMY endeksini mi kullanalım?”
WAITING_FOR_USER; zero script executions
user choice + resume token -> same run
plan revision -> validate -> execute or data limitation
```

User yanıtı gelmeden URL veya soru metni sessizce tercih edilmez.

## 11. 20 soruluk fixture'ın L3 rolü

Fixture yalnız nihai sayı testi değildir. Her soru için beklenen orchestration trace tanımlanmalıdır:

```json
{
  "id": "Q20",
  "expected_terminal_or_pause": "clarification_required",
  "required_script_ids": [],
  "forbidden_script_ids": ["query_index_series"],
  "max_script_executions": 0,
  "required_failure_or_question_codes": ["conflicting_entity"],
  "required_claim_policies": []
}
```

Test sınıfları:

- **Happy path:** Q01 tek adım, Q02 lineage devamı.
- **Multi-step:** Q03'te verifier sonucuna göre iki farklı branch.
- **Clarification:** Q20 ve aktif artifact'ı olmayan follow-up.
- **Data limitation:** Q14/Q17 gibi veri veya stok/akım tanımı sonucu desteklemiyorsa sayı üretmeme.
- **Cross-source:** Q19'da uyuşmazlığı saklamama.
- **Causal language:** Q03/Q04/Q10/Q11/Q16'da evidence grade'den güçlü iddia üretmeme.
- **Fault injection:** bozuk hash, eksik kolon, modelin kayıt dışı script'i, yanlış sürüm, duplicate event, restart ve bütçe aşımı.

Kabul metrikleri:

| Ölçüm | Kapı |
|---|---|
| Invalid plan veya failed mandatory assertion sonrası script/claim sızıntısı | 0 |
| Kaynaksız veya unknown verified value kullanan claim | 0 |
| Q20'de kullanıcı cevabı öncesi script çağrısı | 0 |
| Aynı execution fingerprint'in ikinci kez çalışması | 0 |
| Restart sonrası pending clarification ve aktif artifact kurtarma | %100 |
| Q01/Q02 mevcut regression testleri | Tamamı geçer |
| Q03 iki branch orchestration testleri | Tamamı geçer |
| Q01–Q20 için doğru disposition/trace class | 20/20 |
| Bütçe aşımında güvenli terminal durum | %100 `inconclusive`, hiçbir sonsuz döngü yok |

Model routing metriği ayrıca raporlanır, fakat ana güvenlik metriği “yanlış completion”dır. Routing yanlışı validator tarafından yakalanıp clarify/inconclusive'a dönerse kullanıcı deneyimi zayıflar; doğruluk kapısı yine korunur.

## 12. API ve UI davranışı

Tek endpoint/komut çağrısının mutlaka terminal cevap döndürmesi beklenmez:

```python
OrchestratorResponse = Annotated[
    CompletedAnswer
    | ClarificationNeeded
    | InconclusiveAnswer
    | FailedRun,
    Field(discriminator="status"),
]
```

Önerilen girişler:

```text
POST /sessions/{session_id}/turns
POST /runs/{run_id}/clarifications/{clarification_id}/answer
GET  /runs/{run_id}
GET  /runs/{run_id}/trace
```

Streamlit ilk dilimde aynı servis fonksiyonlarını çağırır. Ekranda şu bilgiler görünür:

- aktif artifact ve sürümü,
- çalışmakta olan/adımı tamamlayan script adı,
- netleştirme sorusu ve seçenekler,
- “neden başka adıma geçti?” açıklaması için failure code'un Türkçe karşılığı,
- verified sonuç, uyarılar, kaynaklar ve kısa lineage,
- debug modu açıksa plan/verification trace; normal kullanıcıya chain-of-thought gösterilmez.

## 13. Uygulama sırası ve kritik yol

Planın uygulama kapsamı beş iş paketidir. Genel graph framework veya dağıtık queue ilk dilime eklenmez.

### W1 — Contract ve transition kernel

- `SessionState`, `AnalysisRunStateV2`, `QuestionAnalysis`, `AnalysisPlanV2`, `VerificationReport`, `NextAction` ve clarification sözleşmeleri.
- Mevcut doğrusal `require_valid_transition` yerine adjacency tabanlı graph.
- Run budget ve execution fingerprint cycle guard.
- Contract/transition unit testleri.

**Bitti koşulu:** sahte event'lerle happy path, clarify-resume, one-replan ve inconclusive yolları deterministik geçer; yasak geçişler reddedilir.

### W2 — Durable state ve event journal

- `StateRepository` arayüzü ve SQLite adapter.
- Atomic event append + state snapshot + optimistic revision.
- Idempotency key, pending clarification ve session active artifact işlemleri.
- Process restart testleri.

**Bitti koşulu:** Q01 artifact pointer'ı ve bekleyen Q20 netleştirmesi yeni Python process'inde aynı kimliklerle yüklenir; duplicate komut ikinci event/artifact üretmez.

### W3 — Verification ve karar politikası

- Verifier registry, ortak schema/hash/evidence kontrolleri.
- Script-specific verifier manifest'i.
- Requirement coverage ve completion policy v2.
- Failure code→remediation resolver.
- Fake script'lerle fail→alternate script ve fail→clarify entegrasyon testleri.

**Bitti koşulu:** LLM `completed` dese bile failed mandatory assertion varken synthesis'e geçilemez.

### W4 — Gerçek L3 dikey dilim

- Q01/Q02'yi yeni orchestrator adapter'ı üzerinden geriye uyumlu çalıştırma.
- Q02 explicit constraint doğrulaması.
- Q03 diagnostic/transform/lagged association zinciri ve verifier'ları.
- Q20 entity conflict netleştirmesi ve resume.
- Claim-safe renderer.

**Bitti koşulu:** Q01, Q02, Q03 ve Q20 gerçek veri/fixture ile beklenen trace'i üretir; Q03 causal claim üretmez.

### W5 — Eval, UI ve ekip devri

- Q01–Q20 için `expected_trace` fixture alanları.
- Fault-injection ve restart suite.
- MIA planner/recovery paraphrase probe'u; model kararları ile runtime yakalama oranlarını ayrı raporlama.
- Streamlit session/resume/trace ekranı.
- Registry export ve schema drift kapısı.

**Bitti koşulu:** yukarıdaki kabul metrikleri CI'da geçer ve ekip `git pull` sonrası aynı eval komutuyla sonucu üretebilir.

### Önerilen takvim

| Tarih | Çıktı |
|---|---|
| 14–15 Eylül | W1 ve W2 |
| 16 Eylül | W3 |
| 17–18 Eylül | W4 |
| 19 Eylül | W5 ve demo provası |
| 20 Eylül | Yalnız hata düzeltme ve kanıt paketi |

Q04–Q19 için yeni veri ingestion bu kritik yola alınmaz. Bu soruların fixture trace'ları doğru `data_limitation`, `clarification` veya desteklenen branch davranışını test eder. Q03 tamamlandıktan sonra yeni yetenekler aynı verifier/remediation sözleşmesine eklenir.

## 14. Önerilen dosya yerleşimi

```text
src/peanottsmor/
  contracts/
    orchestration.py
    verification.py
    session.py
  orchestration/
    graph.py
    engine.py
    decisions.py
    completion.py
    context.py
  state/
    repository.py
    sqlite.py
    events.py
  verification/
    registry.py
    common.py
    housing.py
    time_series.py
  synthesis/
    claims.py
    renderer.py
  analytics/recipes/
    diagnose_real_credit_hpi.py
    transform_real_credit_hpi.py
    lagged_association.py

tests/
  fixtures/orchestration_traces_v1.json
  test_orchestration_graph.py
  test_state_repository.py
  test_verification_policy.py
  test_l3_q03.py
  test_l3_q20_clarification.py
```

`single_pass.py` ilk etapta silinmez. Yeni engine hazır olana kadar Q01/Q02 regression referansı olarak kalır; sonra bir compatibility adapter üzerinden yeni graph'a yönlendirilir.

## 15. Başlangıçta sabitlenecek kararlar

Uygulama sırasında yeniden plan tartışmasına dönmemek için ilk dilimde şu kararlar sabittir:

- Runtime completion otoritesidir; model yalnız öneri üretir.
- Session ve run state SQLite'ta, büyük sonuçlar filesystem artifact store'da tutulur.
- Event journal append-only, state snapshot revision kontrollüdür.
- İlk L3 kapsamı Q01/Q02 uyumluluğu + Q03 multi-step + Q20 clarification'dır.
- En fazla bir replan ve bir clarification round vardır.
- Aynı script+argüman+input fingerprint tekrar çalışmaz.
- Deterministik tek remediation varsa LLM çağrılmaz.
- Her L3 script'inin output contract'ı ve en az bir verifier'ı olmak zorundadır.
- `not_testable`, `passed` değildir; kaynak/claim bağı olmayan cevap tamamlanamaz.
- Kullanıcı cevabı beklenirken run aynı kimlikle saklanır ve resume edilir.
- Modelin gizli reasoning'ine, serbest SQL/Python üretimine veya kendi cevabını onaylamasına güvenilmez.

Bu sınırlar kurulduğunda L3 değeri “daha uzun agent döngüsü”nden gelmez. Değer; sistemin hangi noktada yeterli kanıtı olduğunu bilmesi, yetersizliği typed bir nedene çevirmesi, yalnız güvenli bir sonraki adımı atması ve konuşma durumunu kaybetmeden kullanıcıya dönebilmesidir.
