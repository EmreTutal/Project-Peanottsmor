# Her istekte tek script seçen iki-recipe MVP planı

Durum: **kapsamı donduruldu, uygulama başladı** — 13 Eylül 2026. Yeni milestone eklenmez; bundan sonraki değişiklikler çalışan kod ve test üzerinden yapılır.

Bu aşamanın amacı bütün ürün mimarisini kurmak değil, şu borunun iki gerçek recipe, gerçek veri ve gerçek modelle kesintisiz aktığını kanıtlamaktır:

```text
Türkçe soru → LLM tek recipe seçer → şema doğrulanır → Python recipe çalışır
→ sonuç artifact'ı yazılır → kısa ve kaynaklı cevap döner
```

İlk boru testi `tests/fixtures/agent_questions_v1.json` içindeki **Q01 ve Q02'nin tablo ve hesap alt kümesidir**. Q01 ilk artifact sürümünü, Q02 aynı artifact'ın nominal kolonlarını koruyan reel kredi sürümünü üretir. Sistem bu iki recipe dışındaki bir soruyu yanlış recipe ile çalıştırmak yerine `unsupported` döndürür. Anlamsal retry, yeniden planlama, web arama ve ikinci bir anlatıcı LLM çağrısı bu aşamada yoktur.

M00 bağlantı ve format deneyi 13 Eylül 2026 itibarıyla **blokeli**: mevcut ortamda `MIA_API_KEY` veya alternatif bir model anahtarı tanımlı değildir. Anahtar ortama verildiği anda diğer işlerden bağımsız çalıştırılmalıdır. [Deney durum kaydı](analysis/MIA_SELECTOR_PROBE.md) henüz sıfır API isteği yapıldığını açıkça gösterir.

## 1. Bugünkü hazır olma durumu

### Hazır parçalar

- Python 3.11+ tek repo ve kurulabilir `peanottsmor` paketi.
- OpenAI uyumlu istemci bağımlılığı ve MIA endpoint/model bilgisi.
- Public tool ve iç script ad alanı ayrımı.
- Exact semver taşıyan `ScriptRef` ve iç çalıştırma için `ScriptResult`.
- Pydantic tabanlı plan, kanıt ve çalışma sözleşmelerinin başlangıcı.
- Q01–Q21 kabul fixture'ı.
- `data/handoff/day1/p0_monthly_dataset.csv`: 2021-01–2026-06 arasında 66 tam ay.
- Q01 için gereken BDDK konut kredisi stoku ile EVDS konut kredisi faizi.
- TÜFE ve KFE sütunları; TÜFE MVP'deki Q02'yi, KFE sonraki Q03 dilimini besler.
- Veri kalite raporu, seri registry'si ve paket checksum'ları.

### Eksik parçalar

- MIA anahtarını ve model ayarlarını okuyan uygulama config'i.
- MIA'ya tek tip çağrı yapan ve kolayca sahte istemciyle değiştirilebilen LLM adapter'ı.
- Modelin göreceği recipe descriptor derleyicisi.
- `ScriptSpec`/registry modelleri ve exact-version lookup.
- LLM seçim çıktısı sözleşmesi.
- Q01'i deterministik hesaplayan yüksek seviye recipe.
- Q02'yi deterministik hesaplayan `deflate_housing_credit` recipe'si.
- Script parametre ve veri önkoşulu doğrulaması.
- Küçük artifact yazıcısı ve kullanıcıya dönen cevap sözleşmesi.
- Uçtan uca runner ve CLI komutu.
- Sahte LLM ile çalışan entegrasyon testi ve isteğe bağlı canlı MIA smoke testi.

### 21 soru açısından veri ve yetenek açığı

| Kapsam | Durum | Eksik olan |
|---|---|---|
| Q01 | Veri hazır | Recipe, registry, LLM selector, runner ve çıktı artifact'ı |
| Q02 | Hesap verisi hazır | Önceki tabloyu referanslama, artifact sürümü ve `deflate_housing_credit` recipe'si |
| Q03 | KFE verisi hazır | Tablo devamı, ilişki yöntemi, varsayım kontrolleri ve kanıt sınıflama |
| Q04–Q10 | Büyük ölçüde veri yok | Mevduat, toplam kredi/aktif, NPL, KOBİ, kart, YP ve doğrulanmış politika faizi/kur serileri |
| Q11–Q12 | Kısmen haftalık kredi var | Mevduat, YP pozisyonu, kur, anomali recipe'si ve resmî web bağlamı |
| Q13–Q16 | Veri yok | FinTürk il/çeyrek verisi, nüfus ve altın fiyatı |
| Q17–Q20 | Çalışır kaynak hattı yok | URL indirme, Excel/PDF/görsel parser, OCR, sayfa-hücre kanıtı ve soru–URL uyuşmazlık kontrolü |

Sonuç olarak bugünkü veriyle Q01 ve Q02 aynı MVP içinde tamamlanabilir. Q03 veri temini beklemeden gelebilecek sonraki analitik dilimdir. Kalan soruların çoğu için yalnız kod değil, gözden geçirilmiş veri snapshot'ı da gerekir.

## 2. MVP mimari kararları

| Konu | MVP kararı | Gerekçe |
|---|---|---|
| Seçim birimi | LLM yalnız yüksek seviye, stable `RecipeSpec` seçer | Primitive seçimi çok adımlı planlama gerektirir |
| Model çağrısı | Normalde bir çağrı, `temperature=0`, küçük çıktı bütçesi | İki recipe arasında seçim ve yapılandırılmış çıktı kabiliyetini ölçmek |
| Model çıktısı | `execute` veya `unsupported` ayrıştırılmış union'ı | İlgisiz sorunun Q01 recipe'sine zorlanmasını önlemek |
| Script kimliği | Exact `ScriptRef(script_id, version)` | Dinamik `latest` ve replay belirsizliğini önlemek |
| Hesap | Tamamı Python recipe içinde | LLM sayı hesaplamaz ve kod/SQL üretmez |
| Anlatım | Recipe'nin kodla ürettiği Türkçe şablon | İkinci LLM çağrısı ve yeni hata yüzeyi eklememek |
| Veri okuma | MVP'de gözden geçirilmiş handoff CSV'si | İlk boru için Parquet/DuckDB kurulumunu kritik yoldan çıkarmak |
| Çıktı | CSV tablo + JSON sonuç/kanıt | 60 satırı model bağlamına veya terminal metnine doldurmamak |
| Orkestrasyon | Düz Python fonksiyonu | Tek adımda graph veya state machine gerekmiyor |
| Format onarımı | Yalnız M00 ölçümü gerektirirse tek JSON onarım çağrısı | Anlamsal replan eklemeden küçük model format hatasını azaltmak |
| Hata yönetimi | Sınırda yakala; anlamsal retry veya script retry yapma | Hata davranışını görünür ve küçük tutmak |
| Arayüz | CLI'dan hemen sonra sabit mini Streamlit UI | Jüriye soru, tablo, grafik, uyarı ve kaynağı görünür sunmak |

Bu geçici MVP, public `ToolName` yüzeyini kullanmaz. Selector stable recipe descriptor'larını görür ve recipe `ScriptResult` döndürür. Daha sonra aynı runner, public tool adapter'ının altında değişmeden kullanılabilir.

## 3. Uçtan uca akış

```mermaid
flowchart LR
    U[QuestionRequest<br/>optional active artifact] --> C[Descriptor compiler]
    C --> L[LLM selector<br/>one call]
    L --> P[SelectionDecision parse]
    P -. format invalid and M00 requires repair .-> F[One JSON-only repair]
    F --> P2[SelectionDecision parse once]
    P2 -->|execute| R
    P2 -->|unsupported| O
    P2 -->|invalid| O
    P -->|invalid and repair disabled| O
    P -->|unsupported| O[AnswerResponse]
    P -->|execute| R[Exact registry lookup]
    R --> V[Params + data preconditions]
    V --> E[One Python recipe]
    E --> A[Artifact writer]
    A --> S[ScriptResult]
    S --> O
```

Ana akışta hiçbir ok önceki adıma dönmez. Format onarımı M00 kararıyla etkinleşirse en fazla bir ek model çağrısı yapılır; bu çağrı recipe'yi veya argümanların anlamını yeniden planlayamaz. Her istek en fazla bir script çağrısı yapar.

## 4. Gerekli sözleşmeler

### Soru ve seçim

```python
class ActiveArtifactRef(BaseModel):
    artifact_id: str
    version: int = Field(ge=1)


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_tr: str = Field(min_length=5, max_length=4000)
    active_artifact: ActiveArtifactRef | None = None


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

İki recipe'nin parametreleri:

```python
class HousingCreditRateParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class DeflateHousingCreditParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_month: str | None = Field(
        default=None,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
    )
```

Kanonik kayıtlar:

```json
{
  "recipes": [
    {
      "script_ref": {
        "script_id": "analyze_housing_credit_rate",
        "version": "1.0.0"
      },
      "name_tr": "Konut kredisi ve faiz değişimi",
      "description_tr": "Aylık konut kredisi stoku ile konut kredisi faizini aynı dönemde gösterir; faiz düşüşlerini ve kredi stokunun artmadığı ayları işaretler.",
      "lifecycle": "stable",
      "audience": "planner"
    },
    {
      "script_ref": {
        "script_id": "deflate_housing_credit",
        "version": "1.0.0"
      },
      "name_tr": "Konut kredisini reel hale getirme",
      "description_tr": "Aktif Q01 tablosundaki nominal konut kredisi kolonunu korur ve seçilen baz ay TÜFE'siyle reel konut kredisi kolonu ekler.",
      "lifecycle": "stable",
      "audience": "planner",
      "requires_active_artifact": true
    }
  ]
}
```

Descriptor'a parametre JSON Schema'sı koddan eklenir. Handler veya dosya yolu descriptor'a girmez; bunlar yalnız Python registry kaydında bulunur.

### Kullanıcı cevabı

```python
class ArtifactRef(BaseModel):
    artifact_id: str
    version: int = Field(ge=1)
    kind: Literal["table", "evidence"]
    relative_path: str
    media_type: str
    sha256: str
    parent: ActiveArtifactRef | None = None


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

## 5. İki MVP recipe'sinin kesin davranışı

### Q01 — konut kredisi ve faiz

`analyze_housing_credit_rate@1.0.0` yalnız şu işi yapar:

1. `p0_monthly_dataset.csv` dosyasını uygulama tarafından çözülen sabit veri kökünden `encoding="utf-8-sig"` ile açar; BOM kolon adına sızmaz.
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
10. `warnings_tr` alanına zorunlu olarak şu anlamı taşıyan uyarıyı ekler: **“Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır.”**

Q01 için golden beklentiler:

- Dönem: `2021-01`–`2025-12`.
- Satır: `60`.
- Faizin bir önceki aya göre düştüğü ay: `32`.
- Faiz düşerken konut kredisi stokunun artmadığı ay: `4`.
- Bu dört ay: `2021-02`, `2021-05`, `2023-12`, `2024-01`.
- İlk konut kredisi stoku: `276870.67` milyon TL.
- Son konut kredisi stoku: `673903.45` milyon TL.

Bu sayılar kullanıcıya doğrudan hard-code edilmez; test fixture'ında beklenen değer olarak tutulur ve recipe her çalıştırmada veriden yeniden hesaplar.

### Q02 — reel konut kredisi

`deflate_housing_credit@1.0.0` yalnız Q01 tarafından üretilmiş aktif tablo üzerinde çalışır:

1. `QuestionRequest.active_artifact` zorunludur; LLM artifact kimliği veya yolu üretemez.
2. Artifact'ın producer kaydı `analyze_housing_credit_rate@1.0.0` olmalıdır.
3. Q01 tablosundaki satır anahtarları, sırası ve bütün mevcut kolonlar korunur.
4. Kanonik veri snapshot'ından aynı aylara ait `cpi_2025_100` alınır.
5. Kullanıcı açıkça `base_month` söylediyse bu ay aktif tablonun ve TÜFE serisinin kapsamında olmalıdır. Söylemediyse aktif tablonun son ayı deterministik varsayılandır.
6. Reel kolon şu formülle hesaplanır:

   ```text
   housing_loans_real_t = housing_loans_nominal_t × CPI_base_month / CPI_t
   ```

7. Çıktıya `housing_loans_real_<base_month>_try_million` kolonu eklenir; nominal kolon değiştirilmez.
8. Aynı `artifact_id` altında `version + 1` yazılır ve `parent` Q01 sürümünü gösterir.
9. Metadata; TÜFE seri kimliğini, baz ayı, formülü ve nominal/reel birimleri taşır.
10. Cevap, nominal kolonun korunduğunu ve reel kolonun hangi ay fiyatlarıyla ifade edildiğini açıkça söyler.

Q02 için golden kontroller sayı listesinden önce yapısaldır: Q01 ile aynı 60 ay, aynı satır sırası, Q01 kolonlarının birebir korunması, tek yeni reel kolon ve baz ayda reel=nominal eşitliği. Reel değerlerin golden özeti recipe uygulanırken ayrı fixture'a yazılır ve gözden geçirilir.

## 6. Veri önkoşulları

M04 genel katalog altyapısı değildir. Yalnız iki recipe'nin güvenli çalışması için dar bir `DatasetRequirement` uygular:

```python
class DatasetRequirement(BaseModel):
    dataset_id: Literal["housing_first_slice"]
    required_columns: tuple[str, ...] = Field(min_length=1)
    required_series: tuple[str, ...] = Field(min_length=1)
    require_quality_pass: bool = True
    require_checksum_match: bool = True
```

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
- Q02 için aktif artifact producer'ı, parent sürümü, TÜFE kapsamı ve baz ayı geçerli.

Önkoşul geçmezse recipe çalışmaz. Dönem/kapsam sorunu `invalid`, veri kalite veya bütünlük sorunu `error` olarak döner.

`SeriesMeta` şu an `series_registry.csv` içindeki bütün alanları taşımıyor. MVP bu tipi genişletmez; dar `DatasetRequirement` ile CSV registry satırlarını doğrudan doğrular. Genel `SeriesMeta.status`, `aggregation_rule` ve özgün/hedef frekans tasarımı MVP sonrasıdır. M04 bu sınırın dışına taşarsa durdurulur; genel katalog refactor'ına dönüşmez.

M04 için en fazla iki saatlik uygulama slotu ayrılır. Checksum, kalite ve tam CSV kontrolleri mevcut `scripts/validate_day1_handoff.py` mantığından yeniden kullanılır; uygulama açılışında bir kez çalışır ve hash değişene kadar tekrar edilmez. Her istekte yalnız parametre/kapsam ve Q02 aktif-artifact kontrolleri yapılır. Zorunlu veri güvenliği kontrolleri atlanmaz; yeni genel doğrulama altyapısı bu slota eklenmez.

## 7. LLM selector

Model yalnız şunları görür:

- Türkçe kullanıcı sorusu.
- Server'ın doğruladığı aktif tablo metadata'sı: var/yok, producer, dönem ve kolon adları; artifact kimliği veya yolu modele verilmez.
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

İlk prompt kuralları:

- Q01 biçimindeki tarihli konut kredisi/faiz sorusu `analyze_housing_credit_rate` seçer.
- Aktif Q01 artifact'ı varken “bu tabloyu” reel hale getirme sorusu `deflate_housing_credit` seçer.
- Q02 sorusu aktif artifact olmadan gelirse `missing_context` döner.
- Soru iki recipe açıklamasıyla açıkça eşleşmiyorsa `unsupported` döner.

MIA için kullanılacak varsayılanlar:

```text
MIA_BASE_URL=https://mia.csp.kloudeks.com/v1
MIA_MODEL=kkbhackathon2026/Qwen3.8-27B
MIA_API_KEY=<environment only>
```

MIA rehberi chat completions uyumluluğunu belgeliyor; `json_schema`/tool calling desteğini belgelemiyor. M00, config katmanını beklemeden küçük bağımsız bir scriptle bugün yapılır. Anahtar eksikliği şu an tek blokajdır.

M00 protokolü:

1. Şu sırayla dört yöntem dene: `response_format=json_schema` → tool calling → vLLM `extra_body={"guided_json": schema}` → yalnız-JSON prompt.
2. Çalışan en sıkı yöntemi seç.
3. Aynı sabit iki descriptor ile toplam 50 **farklı ifade** kullan: farklı tarih yazımları içeren 25 Q01 ve farklı reel/baz-ay ifadeleri içeren 25 Q02. Sıralamayı sabit seed ile karıştır.
4. Her çağrı için parse başarısı, doğru script, doğru exact version, doğru argümanlar ve süreyi kaydet.
5. Ham kullanıcı metni veya model cevabı yerine yalnız hash ve ölçümleri rapora yaz.
6. Normal çağrılar arasında 750 ms pacing uygula; yalnız probe içinde 429 yanıtlarını 1, 2, 4 ve 8 saniyelik exponential backoff ile en fazla dört kez yeniden dene. Ürün runner'ı bu backoff/retry kodunu kullanmaz.

Karar kapısı:

- 50/50 parse ve 50/50 doğru routing: tek çağrı kuralı korunur.
- En az bir format/parse hatası, fakat parse edilebilen cevapların tamamında semantik doğruluk: yalnız geçersiz cevabı JSON şemasına dönüştüren **tek deterministik format onarım çağrısı** etkinleştirilir.
- Yanlış recipe, yanlış sürüm veya yanlış anlamlı argüman: format onarımı uygulanmaz; prompt/descriptor düzeltilir ve M00 yeniden ölçülür.

Format onarımı seçilirse sadece geçersiz ham çıktı ile `SelectionDecision` şemasını alır; kullanıcı sorusunu veya recipe descriptor'larını almaz. Başarılı onarım diagnostics'e `selection_format_repaired`, `warnings_tr` içine “Modelin seçim çıktısı bir kez JSON biçimine onarıldı.” kaydı ekler. İkinci parse da geçmezse `selection_invalid` döner.

Ham model cevabı diske veya kullanıcı çıktısına yazılmaz. Onarım açıksa yalnız process belleğinde ikinci çağrıya aktarılır; ölçüm ve debug kaydı hash, hata sınıfı, süre ve token kullanımından oluşur. Gizli muhakeme veya anahtar loglanmaz.

## 8. Registry ve dispatch

Registry başlangıçta kod içinde küçük ve immutable bir haritadır:

```python
REGISTRY: dict[tuple[str, str], RegisteredScript] = {
    ("analyze_housing_credit_rate", "1.0.0"): RegisteredScript(
        spec=...,
        params_model=HousingCreditRateParams,
        handler=analyze_housing_credit_rate,
    ),
    ("deflate_housing_credit", "1.0.0"): RegisteredScript(
        spec=...,
        params_model=DeflateHousingCreditParams,
        handler=deflate_housing_credit,
    ),
}
```

Dispatch sırası değişmez:

1. `SelectionDecision` parse edilir.
2. Exact `(script_id, version)` aranır.
3. Kayıt `stable` ve planner-visible mı kontrol edilir.
4. `arguments`, kaydın `params_model` modeliyle parse edilir.
5. Recipe aktif artifact istiyorsa server tarafındaki `QuestionRequest` referansı bağlanır; modelden artifact kimliği alınmaz.
6. Dar veri önkoşulları çalışır.
7. Handler yalnız doğrulanmış Params ve execution context nesnesiyle çağrılır.
8. Dönüş `ScriptResult` olarak doğrulanır.

LLM'nin registry'de bulunmayan isim, `latest`, eski sürüm veya fazla parametre üretmesi çalıştırma başlatmaz.

## 9. Artifact ve cevap düzeni

Q01 yeni bir artifact oluşturur; Q02 aynı artifact'ın yeni immutable sürümünü üretir:

```text
data/artifacts/<artifact_id>/v0001/
  selection.json
  table.csv
  evidence.json
  result.json
data/artifacts/<artifact_id>/v0002/
  selection.json
  table.csv
  evidence.json
  result.json
```

- `selection.json`: parse edilmiş seçim ve argümanlar.
- `table.csv`: 60 satırlık tam sonuç.
- `evidence.json`: kaynak dosya hash'i, seri kimlikleri, semantik, kolon ve formüller.
- `result.json`: `AnswerResponse`.

Her soru yeni `run_id` alır. Q01'in oluşturduğu `artifact_id` Q02'de sabit kalır; yalnız sürüm artar. Böylece çalışma kimliği ile tablo kimliği birbirine karışmaz.

Yazımlar önce `runtime/tmp/` altında tamamlanır, sonra hedefe atomic taşınır. Başarısız koşuda yarım artifact yayımlanmaz. JSON UTF-8, LF, sıralı anahtar ve tek final newline ile yazılır.

Örnek başarılı CLI cevabı:

```text
Kullanılan script: analyze_housing_credit_rate@1.0.0
Durum: ok
2021-01–2025-12 döneminde 60 ay incelendi. Faiz 32 ayda düştü;
bu ayların 4'ünde konut kredisi stoku artmadı.
Uyarı: Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır.
Tablo: data/artifacts/<artifact_id>/v0001/table.csv
```

## 10. Minimal hata sözleşmesi

| Hata | `error_code` | Davranış |
|---|---|---|
| LLM timeout/erişim | `selector_unavailable` | Script çalışmaz, retry yok |
| LLM çıktısı parse edilemedi | `selection_invalid` | M00 etkinleştirdiyse bir format onarımı; aksi halde script çalışmaz |
| Eşleşen recipe yok | `unsupported_question` | Normal ve açıklanabilir cevap |
| Önceki tablo gerekiyor | `missing_context` | Q02 için aktif Q01 tablosu gerektiğini söyler |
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
    deflate_housing_credit.py
  validation/
    data_preconditions.py
  evidence/
    artifacts.py
  orchestration/
    single_pass.py
  cli.py
  ui.py

scripts/
  probe_mia_structured_output.py

config/scripts/
  registry.v1.json
  registry.v1.schema.json

tests/
  fixtures/
    q01_expected.json
    q02_expected.json
  test_script_registry.py
  test_housing_credit_rate_recipe.py
  test_deflate_housing_credit_recipe.py
  test_single_pass.py
  test_cli.py
```

`scripts/` burada import edilebilir uygulama modülüdür; repo kökündeki `scripts/` ise yalnız komut/operasyon yardımcıları olarak kalır.

Mini UI için Streamlit seçilir ve ayrı `ui` optional dependency grubunda tutulur. Ekran yalnız beş parça taşır: soru alanı, çalıştır düğmesi, kısa cevap/uyarı, sonuç tablosu ve aynı x eksenini kullanan iki ayrı çizgi grafik. Kredi stoku ile faiz farklı birimlerde olduğundan aynı y eksenine bindirilmez. Q01 tamamlanınca `ActiveArtifactRef` yalnız Streamlit session state'te tutulur; Q02 isteğine server tarafında eklenir. Kullanıcı veya LLM artifact yolu yazamaz.

## 12. Uygulama sırası ve bitti koşulları

| ID | İş | Çıktı | Bitti koşulu |
|---|---|---|---|
| M00 | MIA format/routing deneyi | `probe_mia_structured_output.py` + ölçüm JSON'u | 50 çağrıda parse, routing ve p50/p95 ölçülmüş; onarım kararı yazılmış; anahtar loglanmıyor |
| M01 | Config | `settings.py`, `.env.example` | Eksik `MIA_API_KEY` anlaşılır hata; varsayılan endpoint/model doğru |
| M02 | MVP sözleşmeleri | `QuestionRequest`, `SelectionDecision`, `ArtifactRef`, `AnswerResponse` | Extra alanlar ve geçersiz discriminator reddediliyor |
| M03 | Script spec/registry | İki `RegisteredScript`, deterministic descriptor/export | Exact lookup çalışıyor; duplicate, latest ve boş faz reddediliyor; MVP composition kontrolü iki gerekli recipe'yi arıyor |
| M04 | Dar veri precondition'ları | `DatasetRequirement` tabanlı Q01/Q02 doğrulayıcı | Checksum, quality, kolon/seri semantiği, dönem ve active-artifact kontrolleri var; genel catalog refactor'ı yok |
| M05 | Artifact writer | Atomic ve sürümlü CSV/JSON yazıcı | Q01 `v0001`, Q02 aynı artifact altında `v0002` üretir; başarısız koşu yarım artifact bırakmaz |
| M06 | Q01 recipe | `analyze_housing_credit_rate@1.0.0` | Golden 60 satır, 32 faiz düşüşü, 4 istisna, doğru ay listesi ve zorunlu nominal uyarı üretiliyor |
| M07 | Q02 recipe | `deflate_housing_credit@1.0.0` | Q01 kolonları korunuyor; tek reel kolon ekleniyor; baz ayda reel=nominal; parent/version doğru |
| M08 | LLM selector | Ölçüme göre tek çağrılı veya tek format-onarımlı adapter | Fake client ile iki doğru seçim, missing context, unsupported, invalid JSON, repair ve timeout yolları geçiyor |
| M09 | Single-pass runner | `answer_question()` | Bir istekte en fazla bir script; yalnız ölçüm izin verirse ikinci format çağrısı; bütün sonuçlar `AnswerResponse` |
| M10 | CLI | `peanottsmor ask --question ...` | Q01 ve aktif artifact ile Q02 terminalden gerçek veriye kadar çalışıyor |
| M11 | Zorunlu mini UI | Streamlit soru alanı, tablo, iki hizalı çizgi grafik, uyarı/kaynak alanı | Q01 sorulur; Q02 aktif tabloyla sürdürülür; nominal uyarı görünür; iki seri farklı birimleriyle yanıltmadan çizilir |
| M12 | Canlı smoke ve devir | Komut/UI örneği, ölçüm logu ve README | Gerçek MIA ile Q01→Q02 doğru seçilir; ekip clone/pull sonrası aynı demoyu çalıştırabilir |

Bağımlılık sırası: `M00 → M01 → M08`; `M02 → M03 → M04 → M05 → M06 → M07`; bu iki kol `M09`'da birleşir, ardından `M10 → M11 → M12` gelir. M11 için **backend kabulü M10'dan hemen sonra sabit yarım günlük slot** ayrılır; başka analitik özellik bu slotun önüne alınmaz.

## 13. Test planı

### Model gerektirmeyen testler

- Registry aynı koddan byte olarak aynı iki-descriptor JSON'unu üretir.
- MVP composition kontrolü iki gerekli stable planner recipe'den biri yoksa hata verir; bu generic registry tipinin evrensel bir kısıtı değildir.
- Q01/Q02 parametre şemaları tarih dışındaki veya fazla alanı reddeder.
- Q01 recipe golden sonucu üretir.
- Q01 sonucu zorunlu nominal TL uyarısını taşır.
- Q02 recipe Q01'in bütün hücrelerini korur, yalnız reel kolonu ekler ve yeni sürüm üretir.
- Q02 aktif artifact olmadan çalışmaz; LLM artifact kimliği üretemez.
- Girdi CSV'sinde eksik ay, duplicate, yanlış kolon, bozuk checksum ve yanlış seri statüsü ayrı ayrı reddedilir.
- Artifact yazımı atomic ve tekrarlanan run kimliğine karşı güvenlidir.
- Fake selector ile Q01 ve Q02 doğru scriptleri çalıştırır.
- Fake selector'ın uydurduğu script/version/parametre çalışmaz.
- `unsupported` kararında handler çağrı sayısı sıfırdır.
- Format onarımı kapalıyken bozuk JSON doğrudan `selection_invalid` döner.
- Format onarımı açıkken yalnız parse hatasında bir kez çalışır ve `warnings_tr` kaydı ekler.
- Yanlış recipe seçimi format onarımını tetiklemez.
- Handler exception'ında yalnız bir script çağrısı yapılır ve `execution_failed` döner.

### Canlı model testi

Canlı test varsayılan `pytest` paketinin parçası olmaz. `MIA_API_KEY` bulunan ortamda M00 için 50 kez, final smoke için Q01→Q02 akışıyla açıkça çağrılır ve şunları kaydeder:

- model kimliği;
- toplam süre;
- ilk-atış ve varsa onarım sonrası parse başarısı;
- seçilen exact script;
- çıkarılan tarihler;
- nihai durum.

Q01, aktif artifact'lı Q02, aktif artifact'sız Q02 ve ilgisiz bir kontrol sorusu kullanılır. Böylece iki recipe arasındaki seçim, devam bağlamı ve gereksiz çalıştırmayı reddetme ayrı ayrı görünür olur.

## 14. Borunun çalıştığını kabul etme ölçütü

MVP ancak aşağıdakilerin tamamı sağlanınca tamamdır:

1. Temiz clone/pull ve kurulumdan sonra tek komut çalışır.
2. Registry'de en az iki stable planner recipe vardır.
3. Gerçek MIA modeli Q01 için exact `analyze_housing_credit_rate@1.0.0`, aktif Q01 artifact'lı Q02 için exact `deflate_housing_credit@1.0.0` seçer.
4. LLM yalnız seçim ve tarih/baz ay argümanlarını üretir; hiçbir sayı veya artifact kimliği üretmez.
5. Q01 recipe gözden geçirilmiş gerçek CSV'den 60 satır üretir; golden sayaçlar ve dört istisna ayı eşleşir.
6. Q01 cevabı değerlerin nominal ve enflasyondan arındırılmamış olduğunu görünür söyler.
7. Q02, Q01 tablosunu değiştirmeden reel kolonlu `v0002` üretir ve baz ay kontrolü geçer.
8. Sonuç tablolar, kanıt ve kaynak hash'iyle birlikte yazılır.
9. CLI kısa Türkçe cevap ve artifact yolunu döndürür.
10. Mini UI soru, tablo, iki hizalı çizgi grafik, nominal uyarı ve kaynakları gösterir.
11. İlgisiz soru script çalıştırmadan `unsupported`; bağlamsız Q02 `missing_context` olur.
12. M00'ın 50 çağrılık ölçümü ve format-onarım kararı repoda kayıtlıdır.
13. Bozuk model çıktısı veya veri önkoşulu tek ve anlaşılır hata cevabı üretir.
14. Otomatik testlerin hiçbiri ağ veya gerçek API anahtarı gerektirmez.

Bu kabul Q01→Q02 demo akışını ve gerçek script seçimini kapsar. Gelişmiş grafik, serbest devam sorusu veya diğer soru ailelerinin bittiği anlamına gelmez.

## 15. MVP sonrasındaki en kısa genişleme yolu

1. Q03: KFE left join, kontrollü ilişki recipe'si ve kanıt sınıfları.
2. Handoff CSV girişini curated Parquet snapshot ve DuckDB görünümüyle değiştirmek.
3. Public `ToolName` adapter'ını runner'ın üstüne eklemek.
4. UI'ı kanıt kartı ve indirilebilir artifact'larla geliştirmek.
5. Q04–Q20 için veri ve recipe kapsamını kabul fixture sırasıyla genişletmek.

LangGraph, retry/replan döngüsü, genel oturum belleği, çoklu tool yürütme, web/OCR ve gelişmiş narrator ancak bu tek geçişli boru ölçülüp stabil olduktan sonra eklenir.
