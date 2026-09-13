# Tek script seçen uçtan uca MVP planı

Durum: **uygulamaya hazır plan** — 13 Eylül 2026.

Bu aşamanın amacı bütün ürün mimarisini kurmak değil, şu borunun gerçek veri ve gerçek modelle kesintisiz aktığını kanıtlamaktır:

```text
Türkçe soru → LLM tek recipe seçer → şema doğrulanır → Python recipe çalışır
→ sonuç artifact'ı yazılır → kısa ve kaynaklı cevap döner
```

İlk boru testi `tests/fixtures/agent_questions_v1.json` içindeki **Q01'in tablo ve hesap alt kümesidir**. Sistem Q01 dışındaki bir soruyu yanlış recipe ile çalıştırmak yerine `unsupported` döndürür. Döngü, retry, yeniden planlama, devam sorusu, web arama ve ikinci bir anlatıcı LLM çağrısı bu aşamada yoktur.

## 1. Bugünkü hazır olma durumu

### Hazır parçalar

- Python 3.11+ tek repo ve kurulabilir `peanottsmor` paketi.
- OpenAI uyumlu istemci bağımlılığı ve MIA endpoint/model bilgisi.
- Public tool ve iç script ad alanı ayrımı.
- Exact semver taşıyan `ScriptRef` ve iç çalıştırma için `ScriptResult`.
- Pydantic tabanlı plan, kanıt ve çalışma sözleşmelerinin başlangıcı.
- Q01–Q20 kabul fixture'ı.
- `data/handoff/day1/p0_monthly_dataset.csv`: 2021-01–2026-06 arasında 66 tam ay.
- Q01 için gereken BDDK konut kredisi stoku ile EVDS konut kredisi faizi.
- TÜFE ve KFE sütunları; bunlar sonraki Q02/Q03 dilimlerini besleyebilir.
- Veri kalite raporu, seri registry'si ve paket checksum'ları.

### Eksik parçalar

- MIA anahtarını ve model ayarlarını okuyan uygulama config'i.
- MIA'ya tek tip çağrı yapan ve kolayca sahte istemciyle değiştirilebilen LLM adapter'ı.
- Modelin göreceği recipe descriptor derleyicisi.
- `ScriptSpec`/registry modelleri ve exact-version lookup.
- LLM seçim çıktısı sözleşmesi.
- Q01'i deterministik hesaplayan yüksek seviye recipe.
- Script parametre ve veri önkoşulu doğrulaması.
- Küçük artifact yazıcısı ve kullanıcıya dönen cevap sözleşmesi.
- Uçtan uca runner ve CLI komutu.
- Sahte LLM ile çalışan entegrasyon testi ve isteğe bağlı canlı MIA smoke testi.

### 20 soru açısından veri ve yetenek açığı

| Kapsam | Durum | Eksik olan |
|---|---|---|
| Q01 | Veri hazır | Recipe, registry, LLM selector, runner ve çıktı artifact'ı |
| Q02 | Hesap verisi hazır | Önceki tabloyu referanslama, artifact sürümü ve `deflate` recipe'si |
| Q03 | KFE verisi hazır | Tablo devamı, ilişki yöntemi, varsayım kontrolleri ve kanıt sınıflama |
| Q04–Q10 | Büyük ölçüde veri yok | Mevduat, toplam kredi/aktif, NPL, KOBİ, kart, YP ve doğrulanmış politika faizi/kur serileri |
| Q11–Q12 | Kısmen haftalık kredi var | Mevduat, YP pozisyonu, kur, anomali recipe'si ve resmî web bağlamı |
| Q13–Q16 | Veri yok | FinTürk il/çeyrek verisi, nüfus ve altın fiyatı |
| Q17–Q20 | Çalışır kaynak hattı yok | URL indirme, Excel/PDF/görsel parser, OCR, sayfa-hücre kanıtı ve soru–URL uyuşmazlık kontrolü |

Sonuç olarak bugünkü veriyle Q01 tam bir boru testi olabilir. Q02 ve Q03 veri temini beklemeden sonraki mimari dilimlerdir. Kalan soruların çoğu için yalnız kod değil, gözden geçirilmiş veri snapshot'ı da gerekir.

## 2. MVP mimari kararları

| Konu | MVP kararı | Gerekçe |
|---|---|---|
| Seçim birimi | LLM yalnız yüksek seviye, stable `RecipeSpec` seçer | Primitive seçimi çok adımlı planlama gerektirir |
| Model çağrısı | Bir çağrı, `temperature=0`, küçük çıktı bütçesi | Boruyu ve yapılandırılmış seçim kabiliyetini ölçmek |
| Model çıktısı | `execute` veya `unsupported` ayrıştırılmış union'ı | İlgisiz sorunun Q01 recipe'sine zorlanmasını önlemek |
| Script kimliği | Exact `ScriptRef(script_id, version)` | Dinamik `latest` ve replay belirsizliğini önlemek |
| Hesap | Tamamı Python recipe içinde | LLM sayı hesaplamaz ve kod/SQL üretmez |
| Anlatım | Recipe'nin kodla ürettiği Türkçe şablon | İkinci LLM çağrısı ve yeni hata yüzeyi eklememek |
| Veri okuma | MVP'de gözden geçirilmiş handoff CSV'si | İlk boru için Parquet/DuckDB kurulumunu kritik yoldan çıkarmak |
| Çıktı | CSV tablo + JSON sonuç/kanıt | 60 satırı model bağlamına veya terminal metnine doldurmamak |
| Orkestrasyon | Düz Python fonksiyonu | Tek adımda graph veya state machine gerekmiyor |
| Hata yönetimi | Sınırda yakala, tek hata zarfı döndür, retry yapma | Hata davranışını görünür ve küçük tutmak |
| Arayüz | Önce CLI | Backend borusunu UI'dan bağımsız doğrulamak |

Bu geçici MVP, public `ToolName` yüzeyini kullanmaz. Selector stable recipe descriptor'larını görür ve recipe `ScriptResult` döndürür. Daha sonra aynı runner, public tool adapter'ının altında değişmeden kullanılabilir.

## 3. Uçtan uca akış

```mermaid
flowchart LR
    U[QuestionRequest] --> C[Descriptor compiler]
    C --> L[LLM selector<br/>one call]
    L --> P[SelectionDecision parse]
    P -->|unsupported| O[AnswerResponse]
    P -->|execute| R[Exact registry lookup]
    R --> V[Params + data preconditions]
    V --> E[One Python recipe]
    E --> A[Artifact writer]
    A --> S[ScriptResult]
    S --> O
```

Akışta hiçbir ok önceki adıma dönmez. Her çalıştırma en fazla bir model çağrısı ve bir script çağrısı yapar.

## 4. Gerekli sözleşmeler

### Soru ve seçim

```python
class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_tr: str = Field(min_length=5, max_length=4000)


class ExecuteSelection(BaseModel):
    decision: Literal["execute"]
    script_ref: ScriptRef
    arguments: dict[str, object]


class UnsupportedSelection(BaseModel):
    decision: Literal["unsupported"]
    reason_code: Literal[
        "no_matching_script",
        "missing_context",
        "unsupported_data",
    ]


SelectionDecision = Annotated[
    ExecuteSelection | UnsupportedSelection,
    Field(discriminator="decision"),
]
```

`reason_code` modelin serbest açıklaması değildir. Kullanıcı mesajı kod tarafındaki Türkçe sözlükten üretilir.

### Recipe parametresi

İlk recipe:

```python
class HousingCreditRateParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
```

Kanonik kayıt:

```json
{
  "script_ref": {
    "script_id": "analyze_housing_credit_rate",
    "version": "1.0.0"
  },
  "name_tr": "Konut kredisi ve faiz değişimi",
  "description_tr": "Aylık konut kredisi stoku ile konut kredisi faizini aynı dönemde gösterir; faiz düşüşlerini ve kredi stokunun artmadığı ayları işaretler.",
  "lifecycle": "stable",
  "audience": "planner"
}
```

Descriptor'a parametre JSON Schema'sı koddan eklenir. Handler veya dosya yolu descriptor'a girmez; bunlar yalnız Python registry kaydında bulunur.

### Kullanıcı cevabı

```python
class ArtifactRef(BaseModel):
    artifact_id: str
    kind: Literal["table", "evidence"]
    relative_path: str
    media_type: str
    sha256: str


class AnswerResponse(BaseModel):
    run_id: str
    status: ExecutionStatus
    selected_script: ScriptRef | None = None
    answer_tr: str
    artifacts: list[ArtifactRef] = []
    sources: list[str] = []
    warnings_tr: list[str] = []
    error_code: str | None = None
```

`ScriptResult` iç yürütme kaydıdır; `AnswerResponse` CLI veya daha sonraki HTTP/UI katmanına dönen uygulama cevabıdır.

## 5. İlk recipe'nin kesin davranışı

`analyze_housing_credit_rate@1.0.0` yalnız şu işi yapar:

1. `p0_monthly_dataset.csv` dosyasını uygulama tarafından çözülen sabit veri kökünden açar.
2. `start_month` ve `end_month` aralığını kapsayıcı filtreler.
3. Tarihleri artan sırada sıralar ve ay anahtarının benzersiz olduğunu doğrular.
4. `housing_loans_total_try_million` alanını **stok**, `housing_loan_rate_percent` alanını **yüzde oranı** olarak işler.
5. Her ay için aşağıdaki kolonları üretir:
   - `month_start`
   - `housing_loans_total_try_million`
   - `housing_loan_rate_percent`
   - `housing_credit_delta_try_million`
   - `housing_credit_change_percent`
   - `housing_rate_delta_percentage_point`
   - `rate_decreased`
   - `rate_down_credit_not_increased`
6. İlk ayın değişim kolonlarını `NULL` bırakır.
7. Faiz düşüşünü `< 0`, kredi artmamasını `<= 0` ile belirler. Eşitlik ve tolerans kuralı testte sabitlenir.
8. Tam sonucu artifact CSV'ye; kullanılan seri, birim, dönem, kaynak ve hesap tanımını evidence JSON'a yazar.
9. Kısa cevabı doğrulanmış sayaçlardan deterministik Türkçe şablonla üretir.

Q01 için golden beklentiler:

- Dönem: `2021-01`–`2025-12`.
- Satır: `60`.
- Faizin bir önceki aya göre düştüğü ay: `32`.
- Faiz düşerken konut kredisi stokunun artmadığı ay: `4`.
- Bu dört ay: `2021-02`, `2021-05`, `2023-12`, `2024-01`.
- İlk konut kredisi stoku: `276870.67` milyon TL.
- Son konut kredisi stoku: `673903.45` milyon TL.

Bu sayılar kullanıcıya doğrudan hard-code edilmez; test fixture'ında beklenen değer olarak tutulur ve recipe her çalıştırmada veriden yeniden hesaplar.

## 6. Veri önkoşulları

Handler çağrılmadan önce aşağıdakiler kontrol edilir:

- Handoff paketinin `CHECKSUMS.sha256` doğrulaması geçiyor.
- `quality/p0_monthly_dataset_quality.json.status == "pass"`.
- Gerekli iki seri registry'de `ready` durumunda.
- Konut kredisi serisi `stock`, `TRY_million`, aylık `last_observation` semantiğinde.
- Faiz serisi `rate`, `percent`, aylık `mean` semantiğinde.
- İstenen başlangıç ve bitiş veri kapsamı içinde.
- Dönemde eksik veya tekrar eden ay yok.
- Gerekli kolonlar sayısal ve eksiksiz.
- Başlangıç ayı bitiş ayından sonra değil.

Önkoşul geçmezse recipe çalışmaz. Dönem/kapsam sorunu `invalid`, veri kalite veya bütünlük sorunu `error` olarak döner.

`SeriesMeta` şu an `series_registry.csv` içindeki bütün alanları taşımıyor. MVP'den önce `status`, `aggregation_rule` ve özgün/hedef frekans ayrımı eklenmeli ya da dar bir `DatasetRequirement` modeliyle açıkça doğrulanmalıdır. CSV satırını kontrol etmeden yalnız kolon adına güvenmek kabul edilmez.

## 7. LLM selector

Model yalnız şunları görür:

- Türkçe kullanıcı sorusu.
- Stable recipe descriptor listesi.
- Her recipe için exact kimlik, ad, açıklama ve parametre JSON Schema'sı.
- `execute`/`unsupported` çıktı şeması.

Model şunları görmez ve üretemez:

- CSV veya mutlak dosya yolu.
- SQL/Python.
- Handler import yolu.
- Primitive listesi.
- API anahtarı.
- Veri satırları veya cevap sayıları.

İlk prompt kuralı: soru recipe açıklamasıyla açıkça eşleşmiyorsa `unsupported`; eksik tarih veya “bu tablo” gibi önceki bağlama ihtiyaç varsa `missing_context`.

MIA için kullanılacak varsayılanlar:

```text
MIA_BASE_URL=https://mia.csp.kloudeks.com/v1
MIA_MODEL=kkbhackathon2026/Qwen3.8-27B
MIA_API_KEY=<environment only>
```

MIA rehberi chat completions uyumluluğunu belgeliyor; `json_schema`/tool calling desteğini belgelemiyor. İlk teknik deneme bunu ölçer:

1. Destekleniyorsa native structured output kullanılır.
2. Desteklenmiyorsa modelden yalnız JSON istenir ve cevap bir kez Pydantic ile parse edilir.
3. Parse başarısızsa retry veya JSON düzeltme çağrısı yapılmaz; `selection_invalid` döner.

Ham model cevabı debug loguna yazılabilir ancak kullanıcıya gösterilmez; gizli muhakeme veya anahtar loglanmaz.

## 8. Registry ve dispatch

Registry başlangıçta kod içinde küçük ve immutable bir haritadır:

```python
REGISTRY: dict[tuple[str, str], RegisteredScript] = {
    ("analyze_housing_credit_rate", "1.0.0"): RegisteredScript(
        spec=...,
        params_model=HousingCreditRateParams,
        handler=analyze_housing_credit_rate,
    )
}
```

Dispatch sırası değişmez:

1. `SelectionDecision` parse edilir.
2. Exact `(script_id, version)` aranır.
3. Kayıt `stable` ve planner-visible mı kontrol edilir.
4. `arguments`, kaydın `params_model` modeliyle parse edilir.
5. Veri önkoşulları çalışır.
6. Handler yalnız doğrulanmış Params nesnesiyle çağrılır.
7. Dönüş `ScriptResult` olarak doğrulanır.

LLM'nin registry'de bulunmayan isim, `latest`, eski sürüm veya fazla parametre üretmesi çalıştırma başlatmaz.

## 9. Artifact ve cevap düzeni

Her başarılı çalışma yeni ve immutable bir dizin üretir:

```text
data/artifacts/<run_id>/v0001/
  selection.json
  table.csv
  evidence.json
  result.json
```

- `selection.json`: parse edilmiş seçim ve argümanlar.
- `table.csv`: 60 satırlık tam sonuç.
- `evidence.json`: kaynak dosya hash'i, seri kimlikleri, semantik, kolon ve formüller.
- `result.json`: `AnswerResponse`.

Yazımlar önce `runtime/tmp/` altında tamamlanır, sonra hedefe atomic taşınır. Başarısız koşuda yarım artifact yayımlanmaz. JSON UTF-8, LF, sıralı anahtar ve tek final newline ile yazılır.

Örnek başarılı CLI cevabı:

```text
Kullanılan script: analyze_housing_credit_rate@1.0.0
Durum: ok
2021-01–2025-12 döneminde 60 ay incelendi. Faiz 32 ayda düştü;
bu ayların 4'ünde konut kredisi stoku artmadı.
Tablo: data/artifacts/<run_id>/v0001/table.csv
```

## 10. Minimal hata sözleşmesi

| Hata | `error_code` | Davranış |
|---|---|---|
| LLM timeout/erişim | `selector_unavailable` | Script çalışmaz, retry yok |
| LLM çıktısı parse edilemedi | `selection_invalid` | Script çalışmaz, ham içerik kullanıcıya verilmez |
| Eşleşen recipe yok | `unsupported_question` | Normal ve açıklanabilir cevap |
| Önceki tablo gerekiyor | `missing_context` | Devam sorusu desteğinin henüz olmadığını söyler |
| Script/version registry'de yok | `script_not_registered` | Script çalışmaz |
| Parametre şeması geçersiz | `arguments_invalid` | Script çalışmaz |
| Veri dönemini kapsamıyor | `data_out_of_range` | Script çalışmaz |
| Checksum/kalite/semantik bozuk | `data_precondition_failed` | Script çalışmaz |
| Handler beklenmedik hata verdi | `execution_failed` | Tek hata zarfı, stack yalnız yerel logda |

Runner bütün beklenmeyen istisnaları en dış sınırda yakalar. `KeyboardInterrupt` ve sistem kapanması yutulmaz.

## 11. Önerilen dosya yerleşimi

```text
src/peanottsmor/
  config/settings.py
  contracts/mvp.py
  scripts/
    spec.py
    registry.py
  llm/
    client.py
    selector.py
    prompts.py
  analytics/recipes/
    housing_credit_rate.py
  validation/
    data_preconditions.py
  evidence/
    artifacts.py
  orchestration/
    single_pass.py
  cli.py

config/scripts/
  registry.v1.json
  registry.v1.schema.json

tests/
  fixtures/
    q01_expected.json
  test_script_registry.py
  test_housing_credit_rate_recipe.py
  test_single_pass.py
  test_cli.py
```

`scripts/` burada import edilebilir uygulama modülüdür; repo kökündeki `scripts/` ise yalnız komut/operasyon yardımcıları olarak kalır.

## 12. Uygulama sırası ve bitti koşulları

| ID | İş | Çıktı | Bitti koşulu |
|---|---|---|---|
| M00 | MIA bağlantı denemesi | Küçük yerel smoke komutu ve karar notu | Model kimliği çalışıyor; native schema desteği var/yok ölçülmüş; anahtar loglanmıyor |
| M01 | Config | `settings.py`, `.env.example` | Eksik `MIA_API_KEY` anlaşılır hata; varsayılan endpoint/model doğru |
| M02 | MVP sözleşmeleri | `QuestionRequest`, `SelectionDecision`, `ArtifactRef`, `AnswerResponse` | Extra alanlar ve geçersiz discriminator reddediliyor |
| M03 | Script spec/registry | `RegisteredScript`, deterministic descriptor/export | Exact lookup çalışıyor; duplicate, latest ve boş faz reddediliyor |
| M04 | Veri precondition'ları | Q01 dataset doğrulayıcısı | Checksum, quality, seri semantiği, kolon, dönem, duplicate ve null testleri var |
| M05 | Q01 recipe | `analyze_housing_credit_rate@1.0.0` | Golden 60 satır, 32 faiz düşüşü, 4 istisna ve doğru ay listesi üretiliyor |
| M06 | Artifact writer | Atomic CSV/JSON yazıcı | Başarılı koşu dört dosya üretir; başarısız koşu yarım artifact bırakmaz |
| M07 | LLM selector | Tek çağrılı seçim adapter'ı | Fake client ile execute, unsupported, invalid JSON ve timeout yolları geçiyor |
| M08 | Single-pass runner | `answer_question()` | Bir model ve en fazla bir script çağrısı; bütün sonuçlar `AnswerResponse` |
| M09 | CLI | `peanottsmor ask --question ...` | Q01 terminalden gerçek veriye kadar çalışıyor; exit code'lar tanımlı |
| M10 | Canlı smoke ve devir | Komut örneği, log ve README | Gerçek MIA çağrısıyla Q01 başarılı; ekip clone/pull sonrası aynı komutu çalıştırabiliyor |

Bağımlılık sırası: `M00 → M01 → M07`; `M02 → M03 → M04 → M05 → M06`; bu iki kol `M08`'de birleşir, ardından `M09 → M10` gelir.

## 13. Test planı

### Model gerektirmeyen testler

- Registry aynı koddan byte olarak aynı descriptor JSON'unu üretir.
- Q01 parametre şeması tarih dışındaki veya fazla alanı reddeder.
- Q01 recipe golden sonucu üretir.
- Girdi CSV'sinde eksik ay, duplicate, yanlış kolon, bozuk checksum ve yanlış seri statüsü ayrı ayrı reddedilir.
- Artifact yazımı atomic ve tekrarlanan run kimliğine karşı güvenlidir.
- Fake selector ile doğru script çalışır.
- Fake selector'ın uydurduğu script/version/parametre çalışmaz.
- `unsupported` kararında handler çağrı sayısı sıfırdır.
- Handler exception'ında yalnız bir çağrı yapılır ve `execution_failed` döner.

### Canlı model testi

Canlı test varsayılan `pytest` paketinin parçası olmaz. `MIA_API_KEY` bulunan ortamda açıkça çağrılır ve şunları kaydeder:

- model kimliği;
- toplam süre;
- parse başarısı;
- seçilen exact script;
- çıkarılan tarihler;
- nihai durum.

Q01'in yanı sıra ilgisiz bir kontrol sorusu gönderilir ve `unsupported` beklenir. Böylece yalnız tek descriptor bulunduğu için modelin her soruyu çalıştırma eğilimi görünür olur.

## 14. Borunun çalıştığını kabul etme ölçütü

MVP ancak aşağıdakilerin tamamı sağlanınca tamamdır:

1. Temiz clone/pull ve kurulumdan sonra tek komut çalışır.
2. Gerçek MIA modeli Q01 için exact `analyze_housing_credit_rate@1.0.0` seçer.
3. LLM yalnız seçim ve tarih argümanlarını üretir; hiçbir sayı hesaplamaz.
4. Recipe gözden geçirilmiş gerçek CSV'den 60 satır üretir.
5. Golden sayaçlar ve dört istisna ayı eşleşir.
6. Sonuç tablo, kanıt ve kaynak hash'iyle birlikte yazılır.
7. CLI kısa Türkçe cevap ve artifact yolunu döndürür.
8. İlgisiz soru script çalıştırmadan `unsupported` olur.
9. Bozuk model çıktısı veya veri önkoşulu tek ve anlaşılır hata cevabı üretir.
10. Otomatik testlerin hiçbiri ağ veya gerçek API anahtarı gerektirmez.

Bu kabul, Q01'in tablo/grafik/kanıt kartı dahil bütün ürün deneyiminin bittiği anlamına gelmez. Kanıtlanan şey modelden gerçek veriye ve tekrar kullanıcı cevabına giden temel borudur.

## 15. MVP sonrasındaki en kısa genişleme yolu

1. Q02: `deflate_housing_credit@1.0.0`, artifact referansı ve immutable `v0002`.
2. Q03: KFE left join, kontrollü ilişki recipe'si ve kanıt sınıfları.
3. İkinci bağımsız stable recipe: modelin gerçek çoklu-script seçim başarısını ölçmek.
4. Handoff CSV girişini curated Parquet snapshot ve DuckDB görünümüyle değiştirmek.
5. Public `ToolName` adapter'ını runner'ın üstüne eklemek.
6. UI ve grafik üretimi.
7. Q04–Q20 için veri ve recipe kapsamını kabul fixture sırasıyla genişletmek.

LangGraph, retry/replan döngüsü, oturum belleği, çoklu tool yürütme, web/OCR ve gelişmiş narrator ancak bu tek geçişli boru ölçülüp stabil olduktan sonra eklenir.
