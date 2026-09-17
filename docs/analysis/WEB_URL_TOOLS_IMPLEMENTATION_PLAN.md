# Web Search ve Web URL araçlarını tamamlama planı

```text
plan_version: 1.0
status: implementation_ready
created_at: 2026-09-17
repository_baseline: main@b622ac4
delivery_deadline: 2026-09-21 00:00 TSİ
primary_owner: uygulayacak AI agent
acceptance_target: Web Search + Web URL + Q17-Q20 + üretime geçiş yolu
decision_basis: Acilis_Konusmasi.md, kullanıcı yanıtları, mevcut kod ve proje belgeleri
```

## 1. Görev ve beklenen sonuç

Bu planın görevi, projede temeli atılmış olan `web_search` ve `web_url`
yeteneklerini hackathon demosunda gerçekten kullanılabilir hâle getirmek ve aynı
tasarımı daha sonra üretim ortamına taşınabilecek biçimde tamamlamaktır.

Başarı yalnız bir URL'yi indirip metin döndürmek değildir. Tamamlanmış ürün şu
uçtan uca davranışı göstermelidir:

1. Kullanıcının sorusunda URL varsa URL'yi, yoksa gerektiğinde canlı aramayı
   kullanarak kaynak adayı bulur.
2. Kaynağı güvenlik politikası altında indirir; yönlendirme, DNS, boyut, süre ve
   dosya türü kontrollerini geçirmeden ayrıştırmaz.
3. HTML, düz metin/CSV, Excel, PDF ve görsel içeriği ortak bir belge
   sözleşmesine dönüştürür.
4. Çıkarılan sayıların dönem, birim, para birimi, stok/akım anlamı ve kaynak
   konumunu korur.
5. Gerekiyorsa bu değerleri Lakehouse verisiyle deterministik olarak hizalar ve
   uzlaştırır.
6. Bağımsız doğrulama geçmeden sayısal iddia yayımlamaz.
7. Sonuç doğruysa kaynaklı cevap; anlam çelişkiliyse netleştirme; veri yetersiz,
   uyuşmaz veya doğrulanamazsa açık sınırlama/ret üretir.
8. Her koşuda arama, indirme, ayrıştırma, çıkarım, doğrulama ve iddia zincirini
   yeniden okunabilir bir trace olarak saklar.

Bu plan [TICKET-D2-014](../../analysis/tickets/TICKET-D2-014-url-file-boundary-wave.md)
için ayrıntılı uygulama planıdır. Kilitli Day 2 kararlarını değiştirmez; W4'ün
nasıl kapanacağını somutlaştırır.

## 2. Kilitlenmiş ürün kararları

Kullanıcının verdiği yanıtlar ve açılış konuşmasındaki açık beklentiler birlikte
değerlendirilerek şu kararlar kilitlenmiştir:

| Konu | Karar |
|---|---|
| İçerik kapsamı | HTML, düz metin/CSV, Excel (`.xlsx` ve `.xls`), metin tabanlı veya taranmış PDF ve görsel/OCR aynı ürün kapsamındadır. |
| Ana demo sonucu | Dış kaynaktan alınan güncel bilgi/veri, mevcut Lakehouse analiziyle kaynaklı ve doğrulanmış biçimde ilişkilendirilebilmelidir. |
| Dış veri kullanımı | Kullanıcının ayrıca onayı beklenmeden kullanılabilir; ancak otomatik kullanım yalnız dönem/birim/ölçü semantiği ve doğrulama kapıları geçerse mümkündür. |
| Netleştirme | Rutin veri birleştirmede sorulmaz. BIST 100–XTUMY gibi sonucu maddi biçimde değiştiren anlam çelişkisinde, kaynak indirilmeden önce sorulur. |
| Güvensiz veya doğrulanamayan kaynak | Tahmin üretilmez. Doğrulanmış kısım açıkça ayrılarak gösterilebilir; zorunlu kanıt eksikse terminal sonuç `inconclusive` veya uygun veri sınırlamasıdır. |
| Arama altyapısı | Uygulama sağlayıcıdan bağımsız kalır. Varsayılan üretim backend'i özel/kurum içi, sürümü sabitlenmiş SearXNG JSON API olur. Genel public SearXNG instance'ı kullanılmaz. |
| Harici arama servisi | Brave gibi anahtarlı bir servis yalnız kurum/hackathon kuralları ve veri işleme şartları açıkça onaylanırsa alternatif adaptör olabilir; varsayılan ve zorunlu bağımlılık değildir. |
| LLM/OCR | Dış LLM servisi kullanılmaz. Model ve OCR yalnız Kloudeks/MIA üzerinden çalışır. Deterministik parser ilk tercihtir; model çıkarımı aday veri üretir, doğrulama otoritesi değildir. |
| Dinamik web sayfası | İlk teslimde tarayıcı/JavaScript çalıştırılmaz. Statik HTML, resmî dosya bağlantısı veya resmî veri endpoint'i kullanılır. İleride gereken headless renderer ayrı ve kapalı-varsayılan adaptördür. |
| Genel amaçlılık | BDDK/BIST için kaynak-özel extractor yazılabilir; fakat fetch, parser, kaynak konumu, doğrulama ve orchestration çekirdeği finans alanına sabitlenmez. |

SearXNG seçiminin gerekçesi, JSON döndüren açık bir arama API'si sunması ve
container ile kurum içinde dağıtılabilmesidir. Uygulayıcı güncel resmî
dokümantasyonu kullanmalıdır:

- <https://docs.searxng.org/dev/search_api.html>
- <https://docs.searxng.org/admin/installation-docker.html>

## 3. Mevcut durum ve gerçek boşluklar

### 3.1 Hazır ve korunacak bileşenler

Aşağıdaki kodlar çalışıyor ve yeniden yazılmamalıdır:

- `src/peanottsmor/contracts/web.py`: arama, URL ve kaynak konumu tiplerinin
  başlangıcı.
- `src/peanottsmor/web/fetch.py`: public HTTPS, DNS/SSRF, redirect, boyut,
  sıkıştırma ve MIME sınırları.
- `src/peanottsmor/web/parsers.py`: statik HTML/text, XLSX/XLS, PDF ve görsel
  parser registry'si.
- `src/peanottsmor/web/isolation.py` ve `worker.py`: anahtarsız, ağsız, kaynak
  limitli parser alt süreci.
- `src/peanottsmor/web/ocr.py`: doğrulanmış byte'ları data URL ile MIA OCR'a
  gönderen adaptör.
- `src/peanottsmor/web/artifacts.py`: ham belgeyi, extraction ve metadata'yı
  atomik/immutable yayımlayan store.
- `src/peanottsmor/web/verification.py`: ölçü uyumu, yüzde değişim ve
  Lakehouse uzlaştırma temeli.
- `src/peanottsmor/tools/web_search.py` ve `web_url.py`: ortak `ToolResult`
  sınırı.
- `Q20`: fetch öncesi BIST 100–XTUMY çelişkisi, checkpoint ve resume akışı.

Plan hazırlanırken dar web testleri şu sonuçla geçti:

```text
22 passed in 2.18s
```

Bu sonuç yalnız mevcut boundary temelini kanıtlar; W4 aktivasyonu değildir.

### 3.2 Kapanması gereken boşluklar

1. Canlı `SearchBackend` yok; fixture backend release kanıtı değildir.
2. Arama adayları process restart sonrasında çözülebilecek kalıcı, run-scope bir
   kayda bağlı değildir.
3. Orchestrator `web_search` ve `web_url` adımlarını gerçek plan içinde
   yürütmüyor; yalnız tek recipe yolunu çalıştırıyor.
4. Belge artifact'i sayısal kanıt değildir; extraction → normalize gözlem →
   verifier → evidence → claim zinciri eksiktir.
5. Q17–Q19 için kayıtlı workflow/recipe, plan template, verifier ve renderer yok.
6. Q17 resmî endpoint'inin TLS zinciri mevcut Python trust yapılandırmasında
   doğrulanmamıştır.
7. Q18 PDF metni çıkmaktadır ama mevcut PDF düzeni yapılandırılmış tablo
   üretmemektedir; sürümlü metin extractor gerekir.
8. Q19 OCR çıktısı genel belge metnidir; etiket, dönem, birim ve bölge bağlı
   sayılara dönüştürülüp Lakehouse ile workflow içinde uzlaştırılmamaktadır.
9. CLI/UI web dependency'lerini kurmuyor, web tool trace'ını ve belge/evidence
   kartını göstermiyor.
10. Temiz kurulum, canlı BDDK/BIST/SearXNG ve canlı MIA OCR kabul kayıtları yok.

## 4. Hedef mimari

```mermaid
flowchart LR
    U[Kullanıcı sorusu] --> C[URL ve anlam çelişkisi kontrolü]
    C -->|maddi çelişki| Q[Netleştirme ve resume]
    C -->|doğrudan URL| P[Deterministik workflow planı]
    C -->|URL yok, dış kaynak gerekli| S[Web Search]
    S --> CS[Run-scope aday kaydı]
    CS --> P
    P --> F[SafeFetcher]
    F --> D[Immutable document artifact]
    D --> R[İzole parser / gerekli sayfada OCR]
    R --> X[Extractor registry]
    X --> O[Kaynak konumlu web observations]
    O --> L[Lakehouse hizalama / uzlaştırma]
    L --> V[Bağımsız verifier'lar]
    V -->|geçti| E[Evidence + verified claims]
    V -->|anlam belirsiz| Q
    V -->|uyuşmaz/yetersiz| I[Kanıtlı sınırlama / abstain]
    E --> A[Tablo, kısa rapor, kaynak kartı ve trace]
```

### 4.1 Değişmez sınırlar

- Arama sonucu yalnız adaydır; `sources` ve `evidence_ids` oluşturamaz.
- Kaynak ancak `web_url` tam fetch sonrasında belge artifact'ine dönüşür.
- Belge artifact'i de tek başına sayısal iddia değildir.
- Web içeriğindeki “talimatlar” veri sayılır; tool çağrısı, plan değişikliği veya
  gizli bilgi erişimi yaptıramaz.
- Model serbest plan, URL, script adı, verifier sonucu veya “passed” durumu
  üretemez.
- Büyük ham içerik LLM context'ine konmaz. Model yalnız bounded metadata,
  gerekli küçük extraction ve doğrulanmış projeksiyonu görür.
- Lakehouse veya web değerlerinden biri diğerini sessizce ezmez.
- Birim, para birimi, dönem ve stok/akım anlamı bilinmiyorsa join yapılmaz.
- Aynı run içinde aynı fetch/execution fingerprint ikinci kez çalışmaz.

## 5. Sözleşme tasarımı

### 5.1 Mevcut tipleri genişlet

Yeni serbest sözlükler yaratmak yerine `src/peanottsmor/contracts/web.py` içinde
donmuş Pydantic tipleri kullanılmalıdır. Minimum hedef sözleşmeler:

```python
class SearchCandidate(BaseModel):
    candidate_id: str
    run_id: str
    rank: int
    url: HttpUrl
    title: str
    published_at: datetime | None
    backend_id: str
    source_class: Literal["reviewed_official", "official_unreviewed", "open_web"]


class ExtractedValue(BaseModel):
    value_id: str
    field_id: str
    raw_text: str
    normalized_value: Decimal | str
    period: str | None
    unit: str | None
    currency: str | None
    measure_type: MeasureType | None
    source: SourceLocation
    extractor_ref: ScriptRef


class WebDataset(BaseModel):
    document_artifact: ArtifactRef
    schema_id: str
    values: tuple[ExtractedValue, ...]
    warnings_tr: tuple[str, ...] = ()
```

Alan adları uygulamada mevcut proje sözleşmeleriyle uyumlu hâle getirilebilir;
ancak şu bilgiler kaybolamaz: final URL, içerik SHA-256, fetch zamanı, parser ve
extractor sürümü, sayfa/sheet/cell/region locator'ı, raw metin, normalize değer,
dönem, birim, para birimi ve ölçü tipi.

`SourceLocation` kırılmadan genişletilmeli; mevcut `page`, `sheet`, `cell` ve
`region` alanları korunmalıdır. Gerekirse HTML/PDF metin anchor'ı için opsiyonel
`locator` alanı eklenir. Eski payload kabulü ve yeni payload üretimi için açık
şema testleri yazılır.

### 5.2 Plan adımlarını genelleştir

Mevcut `CompiledStep` yalnız `ScriptRef` taşıyor. Kalıcı çözüm, onu opsiyonel
alanlarla bulanıklaştırmak değil, discriminated union kullanmaktır:

```python
PlanStep = Annotated[
    RecipePlanStep | ToolPlanStep,
    Field(discriminator="step_kind"),
]

class ToolPlanStep(BaseModel):
    step_kind: Literal["tool"]
    step_id: str
    tool_name: ToolName
    arguments: dict[str, object]
    input_bindings: tuple[InputBinding, ...] = ()
    output_key: str

class RecipePlanStep(BaseModel):
    step_kind: Literal["recipe"]
    step_id: str
    script_ref: ScriptRef
    arguments: dict[str, object]
    input_bindings: tuple[InputBinding, ...] = ()
    requirement_ids: tuple[str, ...]
    verifier_ids: tuple[str, ...]
```

Bu union yalnız kodda kayıtlı `PlanTemplate`'lerden üretilir. Model bir tool
zinciri yazamaz. Mevcut bütün tek-recipe planları `RecipePlanStep`e mekanik
olarak sarılmalı ve Q01/Q02/Q05/Q13/Q14/Q15/Q21 davranış parity testleri geçmeden
web workflow'ları açılmamalıdır.

`InputBinding` yalnız önceki adımın açıkça izin verilen küçük çıktısını bağlar:
candidate id, document artifact ref, extraction artifact ref veya table artifact
ref. Ham belge byte'ı ve tam extraction graph state/checkpoint içine yazılmaz.

### 5.3 Terminal sonuçları ayır

`AnswerResponse` mevcut alanlarıyla hem başarılı cevap hem kanıtlı sınırlama
taşıyabilir. Completion policy üç sonucu açıkça ayırmalıdır:

1. `verified_answer`: zorunlu verifier'lar geçti; claim yayımlanabilir.
2. `verified_limitation`: kaynak gerçekten okundu ve sınır doğrulandı; örneğin
   Q17'de stoktan yeni kullandırım çıkarılamaz. `status=inconclusive`, kaynak ve
   belge/evidence artifact'i korunur, desteklenmeyen sayı yayımlanmaz.
3. `unverified_failure`: fetch/parser/OCR/verifier tamamlanamadı; kaynaklı claim
   yoktur ve uygun typed hata döner.

Q17 gibi beklenen guardrail sonucunu sıradan exception/failure yoluna atmak
yasaktır; aksi hâlde kullanılan belge ve doğrulama kanıtı kaybolur.

## 6. Web Search tasarımı

### 6.1 Varsayılan backend

`SearxngSearchBackend`, mevcut `SearchBackend` protokolünü uygular:

- SearXNG `/search` endpoint'ine `format=json` ile gider.
- Endpoint URL'si yalnız yönetici konfigürasyonundan gelir; kullanıcı
  değiştiremez.
- Container image tag/digest sabitlenir; `latest` release tanımı değildir.
- Instance public internete açılmaz; localhost veya private network üzerinde
  dinler.
- JSON format açıkça etkinleştirilir.
- Tek çağrıda en çok 5 aday döner; sayfalama MVP'de kapalıdır.
- Backend timeout, toplam run deadline ve tek transport retry politikasına uyar.
- Search snippet'i kanıt veya cevap metni olmaz.
- Query, kullanıcı gizliliği için kalıcı logda düz metin tutulmaz; hash ve
  karakter sayısı yeterlidir. Debug modunda bile secret/signed URL yazılmaz.

Yeni dosya önerisi:

```text
src/peanottsmor/web/search_searxng.py
src/peanottsmor/web/candidates.py
deploy/searxng/compose.yaml
deploy/searxng/settings.yml
```

Docker zorunlu runtime bağımlılığı hâline getirilmemelidir. Uygulama uzaktaki
kurum içi SearXNG endpoint'ine de bağlanabilir. `UnavailableSearchBackend`,
backend kapalı veya yapılandırılmamışken fail-closed davranış olarak korunur.

### 6.2 Aday kaydı ve restart

Mevcut fixture backend adayları yalnız process belleğinde tutuyor. Üretim
backend'inde arama çıktısı run-scope olarak saklanmalıdır:

- `candidate_id = sha256(run_id + backend_id + canonical_url)` türevi,
  öngörülebilir olmayan ama deterministik bir kimlik olur.
- Kayıt run id, rank, canonical URL, title, source class, publish time,
  backend id ve oluşturulma zamanını taşır.
- `web_url(candidate_id=...)` yalnız aynı run'ın kayıtlı adayını çözebilir.
- Aday kaydı evidence değildir; ayrı `search_candidates.json` audit artifact'i
  veya küçük SQLite tablosu olarak saklanır.
- Resume sonrasında aday çözümü process belleğine bağlı kalmaz.
- Süresi dolmuş, başka run'a ait veya değiştirilmiş aday reddedilir.

### 6.3 Kaynak politikası

`config/web/source_policy.v1.json` eklenmelidir. İlk sürümde en az BDDK, TCMB/
EVDS, Borsa İstanbul ve TÜİK resmî domain/path kayıtları bulunur.

- `official_only`: yalnız reviewed official kayıtlar kalır; kayıt yoksa açıkça
  `source_policy_unresolved` döner.
- `official_first`: reviewed official sonuçlar kodla öne alınır, diğerleri
  kaynak sınıfı görünür tutularak arkada kalır.
- `open_web`: kaynak sınıfı korunarak sonuç döner; yine de tam fetch ve
  verification zorunludur.
- “Resmî” kararı title veya LLM yorumundan değil sürümlü domain/path kaydından
  gelir.

### 6.4 Search kabulü

Canlı Search ancak şu akış kanıtlanırsa destekleniyor sayılır:

```text
soru → SearXNG → en çok 5 candidate → run-scope kayıt
→ seçili candidate → SafeFetcher → document artifact
→ source hash/location → trace
```

En az iki canlı smoke gerekir: bir BDDK, bir Borsa İstanbul araması. Fixture
sonucu canlı smoke yerine geçmez.

## 7. Web URL ve içerik işleme tasarımı

### 7.1 Fetch ve TLS

`SafeFetcher`in mevcut public HTTPS, DNS pinning, redirect revalidation, 10 MiB
transfer, 25 MiB expanded, 15 saniye ve iki redirect tavanları korunur. Bunları
genişletmek için kod değişikliği yapılmaz; gerekirse yalnız daha düşük deploy
değerleri seçilir.

Q17 TLS sorunu şu sırayla çözülmelidir:

1. Hata temiz ortamda ve standart `ssl` context ile yeniden üretilir; hostname,
   issuer, ara sertifika ve expiry kaydı secret içermeden raporlanır.
2. Platform trust store ile güncel Mozilla CA bundle karşılaştırılır. Onaylı CA
   bundle kullanımı `TlsTrustPolicy` üzerinden açık konfigürasyon yapılır ve
   bundle SHA-256 trace'e yazılır.
3. Eksik ara sertifika gerekiyorsa yalnız resmî CA zincirinden alınmış, güvenlik
   incelemesi yapılmış public sertifika bundle'ı kullanılabilir. Hostname
   doğrulaması ve sertifika süresi yine zorunludur.
4. Alternatif, aynı veriyi veren ve geçerli TLS sunan resmî endpoint varsa
   source registry'de sürümlü olarak tanımlanabilir.
5. `verify=False`, boş SSL context, sertifika uyarısını bastırma veya genel
   hostname istisnası kesinlikle yasaktır. Güvenli çözüm bulunamazsa Q17 canlı
   capability kapalı kalır; fixture davranışı yine test edilir.

### 7.2 Belge katmanları

Her okuma şu immutable katmanları üretir:

| Katman | İçerik | İddia yetkisi |
|---|---|---|
| Raw document | `document.bin`, URL, hash, fetch zamanı, redirect chain, media type | Yok |
| Parser extraction | Metin blokları, linkler, tablolar, page/sheet/cell locator'ları, parser sürümü | Yok |
| Normalized web dataset | Dönem, değer, birim, para birimi, measure type, raw text ve source location | Aday veri |
| Verification report | Şema, dönem, birim, semantik ve bağımsız uzlaştırma kontrolleri | Completion policy girdisi |
| Evidence/claims | Geçmiş kontroller ve doğrulanmış değerlerle bağlı kullanıcı iddiaları | Yalnız geçtiyse yayımlanır |

Raw dosya hash'i ile extraction hash'i ayrı kalır. Yeniden extraction yapmak
raw belgeyi değiştirmez; extractor sürümü yeni bir derived artifact üretir.

### 7.3 Parser registry gereksinimleri

#### HTML

- JavaScript çalıştırılmaz.
- Görünür metin, tablo ve linkler çıkarılır.
- Metin bloklarına stable ordinal/DOM-benzeri locator eklenir.
- Link resolver, Q18 gibi kayıtlı workflow'da yalnız beklenen resmî domain,
  path ve uzantıyı izler.
- HTML içindeki prompt benzeri metin data olarak kalır.

#### Düz metin, CSV ve JSON/XML metni

- UTF-8 ve UTF-8 BOM desteklenir; başka encoding tahminleri sınırlı ve kayıtlı
  olmalıdır.
- `text/csv` bounded bir CSV tablosuna dönüştürülür; delimiter ve header kararı
  metadata'da saklanır.
- JSON/XML ilk teslimde metin olarak okunabilir; genel amaçlı flatten işlemi
  yapılacaksa depth, node ve çıktı sınırı eklenmeden açılmaz.

#### Excel

- `.xlsx` bounded ZIP/XML parser yolu korunur; zip slip, archive bomb, macro,
  external link ve formula yürütme engelleri devam eder.
- `.xls` yalnız izole worker içinde `xlrd` ile okunur.
- Sheet adı ve hücre adresi her değerde korunur.
- Formula hücresi çalıştırılmaz. Cached değer kullanılacaksa “formül sonucu”
  olduğu metadata'da açıkça yazılır ve bağımsız test olmadan açılmaz.
- Tarih seri numarası, merged header ve locale sayı ayrıştırması için sentetik
  fixture'lar eklenir; sessiz tahmin yapılmaz.

#### PDF

- Metin ve tablo extraction sayfa bazlı kalır.
- Boş/taranmış sayfalar saptanır; yalnız gereken en fazla 5 sayfa OCR'a gider.
- Q18 için generic parser üzerine sürümlü, label-anchor tabanlı
  `bist_gold_transactions@1.0.0` extractor eklenir. Sabit koordinat veya “ilk
  üç sayı” yaklaşımı kullanılmaz.
- Extractor rapor dönemini, işlem miktarını, TL/USD/EUR hacimlerini ve her
  değerin sayfa/metin anchor'ını ayrı çıkarır.
- PDF düzeni beklenen label'ları taşımıyorsa `extraction_schema_mismatch` ile
  durur; eski kolon pozisyonuna göre yanlış sayı üretmez.

#### Görsel/OCR

- Pillow decompression-bomb koruması açık olmalı; piksel tavanı decode öncesi
  ve sonrasında test edilmelidir.
- MIA OCR yalnız doğrulanmış image byte'ını data URL olarak alır; uzak URL'yi
  kendisi fetch etmez.
- OCR raw cevabı ve normalize metin ayrı hash'lenir.
- Varsa layout token/bounding-box bilgisi `region` locator'ına çevrilir; model
  güven skoru vermiyorsa sahte confidence üretilmez.
- Q19 extractor'ı yalnız kayıtlı etiket+dönem+birim desenleriyle iki değeri
  aday olarak çıkarır; yüzde değişimi OCR modeli değil deterministik kod hesaplar.

### 7.4 Kaynak-özel extractor registry

Önerilen yapı:

```text
src/peanottsmor/web/extractors/__init__.py
src/peanottsmor/web/extractors/base.py
src/peanottsmor/web/extractors/registry.py
src/peanottsmor/web/extractors/bddk_monthly.py
src/peanottsmor/web/extractors/bist_gold.py
src/peanottsmor/web/extractors/ocr_credit.py
```

Her extractor şunları beyan eder:

- exact `ScriptRef`/extractor version,
- kabul edilen document kind/media type,
- kaynak policy id,
- beklenen alanlar ve semantik,
- minimum/maximum satır veya dönem kapsamı,
- ürettiği `WebDataset` schema id,
- verifier id listesi.

Extractor registry finans dışı yeni extractor eklenmesine açık kalır. Generic
parser ile source-specific extractor birbirine karıştırılmaz: parser belgeyi
okur, extractor domain alanlarını tanır.

## 8. Orchestration ve tool yürütme

### 8.1 Graph genişletmesi

Mevcut dört-node graph korunarak node gövdesi genelleştirilmelidir:

```text
classify/conflict
→ select registered workflow once
→ compile code-owned plan
→ validate plan and budgets
→ execute next typed step
→ verify step/output
→ deterministic next-step decision
→ evidence binding
→ synthesis or verified limitation
```

Graph edge'lerini LLM belirlemez. `web_search`, `web_url`, extraction,
Lakehouse read ve reconciliation adımları plan template içinde sabittir.

### 8.2 Ara çıktı sahipliği

Graph/checkpoint yalnız küçük referanslar taşır:

- `candidate_set_id`
- `document_artifact_id/version`
- `web_dataset_artifact_id/version`
- `table_artifact_id/version`
- `verification_report_id`
- `step_id`, fingerprint ve bütçe sayaçları

Raw byte, tam HTML/PDF metni, OCR cevabı ve tablo satırları checkpoint'e
yazılmaz. Process restart sonrası bütün referanslar store'dan hash doğrulamasıyla
yeniden okunur.

### 8.3 Bütçeler

İlk release için üst sınırlar:

```text
max_search_calls = 1
max_search_candidates = 5
max_document_fetches = 3
max_link_hops_after_landing_page = 1
max_ocr_pages = 5
max_plan_steps = 8
max_transport_retry_per_external_call = 1
max_same_execution_fingerprint = 1
max_runtime_seconds = 60       # kullanıcı bekleme süresi hariç
```

Retry yalnız timeout, bağlantı ve `502/503/504` gibi geçici transport hatalarında
olur. Parser hatası, MIME uyuşmazlığı, yanlış değer, schema mismatch, `4xx`,
OCR boş cevabı veya verifier failure retry sebebi değildir.

### 8.4 Araç fazları

- `web_search`: yalnız `SERIES_GROUNDING`.
- `web_url`: yalnız `RECIPE_EXECUTION`; document artifact bu fazda yayımlanır.
- extraction recipe: `RECIPE_EXECUTION`.
- reconciliation ve bağımsız verifier: `RESULT_VERIFICATION`.
- evidence: `EVIDENCE_BINDING`.
- kullanıcı cevabı: yalnız `SYNTHESIS` veya kanıtlı limitation terminali.

Yanlış fazda yazma, kullanıcıya ait rutin hata gibi envelope'a çevrilmez;
`PhaseViolation` olarak implementation failure'dır.

## 9. Q17–Q20 kayıtlı workflow'ları

### 9.1 Q17 — BDDK Excel stok/akım guardrail'i

Kayıtlı plan:

```text
URL intent ve content hint doğrula
→ web_url(excel)
→ bddk_monthly extractor
→ kaynak hücreli aylık konut kredisi stoklarını normalize et
→ source metadata ile measure_type=stock doğrula
→ requested_measure=flow karşılaştırması
→ verified_limitation(data_limitation_stock_flow)
```

Zorunlu sonuçlar:

- Resmî URL, final URL, belge hash'i, sheet ve hücre konumları kayıtlıdır.
- 2024 aylık stokların gerçekten okunduğu doğrulanır.
- Aylık stoklar toplanmaz ve stok farkı “yeni kullandırım” diye sunulmaz.
- Açıklamada geri ödeme ve diğer akışlar nedeniyle neden hesaplanamayacağı
  söylenir.
- Kullanıcıya yıl sonu bakiye, ortalama bakiye veya gerçek kullandırım serisi
  gibi güvenli alternatifler sunulabilir; alternatif sayı açıkça istenmeden
  hesaplanmaz.
- TLS doğrulanamazsa aynı semantik fixture testleri geçse bile canlı Q17
  `blocked` kalır.

Önerilen recipe/verifier kimlikleri:

```text
extract_bddk_monthly_web@1.0.0
web_bddk.document_integrity
web_bddk.period_cells
web_bddk.measure_semantics
common.evidence_binding
```

### 9.2 Q18 — BIST Altın İşlemleri PDF + EVDS

Kayıtlı plan:

```text
landing URL'yi web_url(html) ile oku
→ reviewed link policy ile en güncel Altın İşlemleri PDF'ini seç
→ web_url(pdf)
→ bist_gold_transactions extractor
→ dönem/miktar/TL-USD-EUR hacimlerini normalize et
→ EVDS BIST altın serisini Lakehouse'tan getir
→ ortak aylarda dönem ve birim kontrolü
→ yön karşılaştırmasını deterministik hesapla
→ bağımsız verification
→ table + evidence card + kısa rapor
```

Zorunlu sonuçlar:

- “En güncel” kararı dosya adı sırasına göre değil, çıkarılan rapor dönemi ve
  gerektiğinde yayın metadata'sına göre verilir.
- Miktar ile hacim karıştırılmaz; TL, USD ve EUR hacimleri ayrı kolonlardır.
- EVDS altın fiyatının `TL/gr`, PDF miktarının `kg` ve hacimlerin para birimleri
  görünürdür; uygunsuz toplama yapılmaz.
- Karşılaştırma yön/betimsel ilişkidir; nedensellik iddiası yoktur.
- Mevcut reviewed fixture beklentisi korunur: 2026 Temmuz–Ağustos örneğinde
  fiyat yönü ile işlem miktarı yönü aynı değildir. Bu sayı canlı kaynağın yerine
  hard-code edilmez.

Önerilen recipe/verifier kimlikleri:

```text
analyze_bist_gold_web@1.0.0
web_bist.document_period
web_bist.fields_and_units
web_bist.evds_alignment
web_bist.direction_recomputed
common.evidence_binding
common.series_binding
```

### 9.3 Q19 — Görsel/OCR + Lakehouse uzlaştırması

Kayıtlı plan:

```text
web_url(image)
→ MIA OCR
→ etiket/dönem/birim bağlı değer extraction
→ 2025-12 ve 2026-06 Lakehouse BDDK satırlarını getir
→ iki dönemi exact/tolerans politikasıyla uzlaştır
→ yüzde değişimi bağımsız hesapla
→ eşleşirse verified answer; uyuşmazsa verified limitation
```

Zorunlu sonuçlar:

- Görsel hash'i, boyutları, OCR model kimliği ve extraction yöntemi kayıtlıdır.
- OCR metnindeki prompt injection benzeri içerik hiçbir action üretemez.
- İki değer de etiket, dönem ve birimle bağlanır.
- Yüzde değişimi OCR/LLM tarafından söylenen sayıdan alınmaz.
- Uyuşmazlıkta OCR veya Lakehouse değeri ezilmez; iki gözlem diagnostic evidence
  içinde korunur, fakat uzlaştırılmış nihai yüzde iddiası yayımlanmaz.
- Yerel HTTP fixture istisnası yalnız exact URL + injected test transport ile
  çalışır; production URL politikası gevşemez.

Önerilen recipe/verifier kimlikleri:

```text
reconcile_ocr_credit_web@1.0.0
web_ocr.document_integrity
web_ocr.labels_periods_units
web_ocr.lakehouse_reconciliation
web_ocr.percent_change_recomputed
common.evidence_binding
common.series_binding
```

### 9.4 Q20 — Soru/URL çelişkisi

Mevcut Q20 davranışı korunur ve regression kapsamına alınır:

- BIST 100 ile `/xtumy` çelişkisi fetch'ten önce bulunur.
- Kullanıcıya tipli iki seçenek sunulur.
- Process restart sonrası aynı run resume edilir.
- Seçimden sonra kayıtlı veri hattı yoksa data limitation verilir.
- Web aktivasyonu Q20'yi sessizce “artık cevaplanabilir” hâle getirmez. XTUMY
  veya BIST 100 serisi ayrıca kayıt, verifier ve kabul kapısından geçmedikçe sayı
  üretilmez.

## 10. Evidence, claim ve kullanıcı çıktısı

### 10.1 Evidence bağları

Her yayımlanan web değeri en az şu source ref biçimlerinden birine bağlanır:

```text
URL#sha256=<hash>;sheet=<name>;cell=<A1>
URL#sha256=<hash>;page=<n>;locator=<anchor>
URL#sha256=<hash>;region=<bbox-or-label>
URL#sha256=<hash>;html=<block-or-table-cell>
```

Evidence içinde ayrıca extractor/script sürümü, parser sürümü, OCR modeli,
Lakehouse snapshot id, transform zinciri ve assertion id'leri bulunur.

### 10.2 Claim kuralları

- Model yeni sayı yazamaz; `VerifiedValue` dışında sayı narrate edilmez.
- Arama başlığı/snippet'i claim kaynağı değildir.
- `NOT_TESTABLE` geçmiş kontrol passed sayılmaz.
- Birim veya dönem uyuşmazlığı blocker'dır.
- OCR–Lakehouse mismatch durumunda derived claim engellenir.
- PDF/HTML metninden nitel bağlam çıkarımı yapılacaksa bunun grade'i sayısal
  doğrulanmış değerlerden ayrı tutulur.
- Kaynak zaman aşımına uğrarsa yarım belge kullanılmaz.

### 10.3 UI/CLI gösterimi

Kullanıcı en az şunları görmelidir:

- sonuç veya net sınırlama,
- kullanılan kaynakların clickable URL'leri,
- belge türü ve fetch zamanı,
- tablo/grafik gerekiyorsa doğrulanmış tablo,
- `Bu cevap nasıl üretildi` bölümünde tool/recipe adımları,
- verifier sonuç sayısı ve evidence grade,
- OCR kullanıldıysa yöntem etiketi,
- mismatch veya unit caveat'i.

Raw HTML, tam OCR cevabı, signed query parametreleri, anahtarlar veya uzun parser
çıktısı kullanıcı ekranına/loga dökülmez.

## 11. Uygulama iş paketleri ve sıra

Aşağıdaki sıra tek bir AI agentın güvenle uygulayabileceği şekilde tasarlanmıştır.
Her kapı geçmeden sonraki capability “supported” yapılmaz.

### W4-0 — Baseline ve değişmezleri sabitle

Dosyalar:

- `docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`
- mevcut status/capability belgeleri yalnız okuma

İşler:

- [ ] `git status`, commit ve mevcut test sonucunu kaydet.
- [ ] Mevcut web testlerini ve Q01/Q02/Q20 kritik regresyonlarını çalıştır.
- [ ] Yeni kod yazmadan önce error-code/status matrisi ile source policy'yi
  testte sabitle.
- [ ] Q17–Q20 golden disposition'larını fixture'dan oku; hard-code edilen soru
  metni dışında varyant testleri tanımla.

Kapı:

- Mevcut desteklenen soruların çıktısı değişmemiştir.
- Başlangıç çalışma ağacı temizdir veya kullanıcı değişiklikleri açıkça ayrıdır.

### W4-1 — Sözleşme ve çok-adımlı plan temeli

Dosyalar:

- `src/peanottsmor/contracts/web.py`
- `src/peanottsmor/contracts/plan.py`
- `src/peanottsmor/orchestration/engine.py`
- `src/peanottsmor/orchestration/graph_state.py`
- `src/peanottsmor/orchestration/langgraph_adapter.py`
- `tests/test_web_contracts.py`
- `tests/test_orchestration_engine.py`
- `tests/test_orchestration_graph.py`

İşler:

- [ ] `ExtractedValue`, `WebDataset` ve kalıcı candidate kaydını ekle.
- [ ] Discriminated tool/recipe plan step union'ını ekle.
- [ ] Kayıtlı input binding ve output key doğrulamasını yap.
- [ ] Graph'ı “next typed step” çalıştıracak hâle getir.
- [ ] Mevcut recipe planlarını yeni tipe taşı; dış davranışı değiştirme.
- [ ] Verified limitation terminalini ekle.
- [ ] Checkpoint'e yalnız pointer/hash yazıldığını test et.

Kapı:

- Tüm eski orchestration testleri geçer.
- Q01→Q02→Q21 artifact/version parity değişmez.
- Bilinmeyen step kind, ileri referans, cycle ve kayıtsız tool/script reddedilir.

Rollback sınırı:

- Parity sağlanamazsa web adımlarını graph'a ekleme. Eski planı kırık hâlde
  bırakıp Q17–Q19'a özel bypass yazma.

### W4-2 — Canlı Search backend ve aday store

Dosyalar:

- `src/peanottsmor/web/search.py`
- `src/peanottsmor/web/search_searxng.py` (yeni)
- `src/peanottsmor/web/candidates.py` (yeni)
- `src/peanottsmor/config/settings.py`
- `config/web/source_policy.v1.json` (yeni)
- `.env.example`
- `deploy/searxng/*` (yeni)
- `tests/test_web_search_backend.py` (yeni)
- `tests/test_web_candidate_store.py` (yeni)

İşler:

- [ ] SearXNG JSON adaptörünü injected transport ile yaz.
- [ ] Search endpoint'ini admin-controlled config olarak doğrula.
- [ ] Run-scope candidate store ve restart readback ekle.
- [ ] `official_only`, `official_first`, `open_web` politikasını uygula.
- [ ] Başlık/snippet injection ve dev URL senaryolarını test et.
- [ ] Container/config sürümünü sabitle; private bind ve JSON formatı belgele.
- [ ] BDDK ve BIST canlı smoke'u yaz; sonuçları release raporunda tarihle.

Kapı:

- Fixture ve canlı backend sonuçları aynı typed contract'a gelir.
- Search hiçbir `evidence_id` üretmez.
- Candidate process restart sonrasında aynı run içinde çözülebilir; başka run'da
  reddedilir.

### W4-3 — URL/parsing hardening ve extraction registry

Dosyalar:

- `src/peanottsmor/web/fetch.py`
- `src/peanottsmor/web/parsers.py`
- `src/peanottsmor/web/isolation.py`
- `src/peanottsmor/web/artifacts.py`
- `src/peanottsmor/web/extractors/*` (yeni)
- `tests/test_safe_fetch.py`
- `tests/test_web_parsers.py`
- `tests/test_web_extractors.py` (yeni)

İşler:

- [ ] TLS trust policy ve redacted certificate diagnostics ekle.
- [ ] Redirect chain'i document metadata'da yayımla.
- [ ] CSV table ve HTML text locator desteği ekle.
- [ ] XLS/XLSX tarih/merged header/locale fixture'larını ekle.
- [ ] PDF text anchor ve schema mismatch yolunu ekle.
- [ ] Image decompression-bomb ve OCR layout normalization testlerini ekle.
- [ ] Extractor registry ve exact version lookup oluştur.
- [ ] Parser/extractor failure'da hiçbir partial normalized dataset
  yayımlanmadığını doğrula.

Kapı:

- Kötü MIME, redirect, private IP, DNS rebinding, zip bomb, macro, formül,
  bozuk PDF, dev görsel ve parser timeout testleri geçer.
- Worker secret veya network erişemez.

### W4-4 — Q17 workflow'u

Dosyalar:

- `src/peanottsmor/web/extractors/bddk_monthly.py`
- `src/peanottsmor/analytics/recipes/` altında Q17 recipe
- `src/peanottsmor/verification/` altında Q17 verifier
- `src/peanottsmor/evidence/claims.py`
- `src/peanottsmor/scripts/registry.py`
- `tests/test_q17_web_excel.py` (yeni)

İşler:

- [ ] Excel değerlerini hücre locator'larıyla normalize et.
- [ ] Kaynak ölçü tipini stok olarak bağla.
- [ ] Beklenen `data_limitation_stock_flow` sonucunu exception kaybı olmadan
  verified limitation olarak yayımla.
- [ ] Tam 2024 kapsamı, duplicate period ve missing month kontrolleri ekle.
- [ ] TLS canlı smoke'u güvenli trust policy ile çalıştır.

Kapı:

- Kasıtlı mutation: stock→flow veya ay toplamı denemesi testte yakalanır.
- Kullanıcıya desteklenmeyen kullandırım sayısı verilmez.
- Canlı TLS geçmiyorsa capability matrix `blocked` kalır.

### W4-5 — Q18 workflow'u

Dosyalar:

- `src/peanottsmor/web/extractors/bist_gold.py`
- `src/peanottsmor/analytics/recipes/` altında Q18 recipe
- `src/peanottsmor/verification/` altında Q18 verifier
- `src/peanottsmor/evidence/claims.py`
- `src/peanottsmor/scripts/registry.py`
- `tests/test_q18_web_pdf.py` (yeni)

İşler:

- [ ] Landing page'den reviewed policy ile PDF linkini seç.
- [ ] Dönem, miktar ve üç hacim birimini label-anchor ile çıkar.
- [ ] EVDS serisini existing catalog/binding üzerinden getir.
- [ ] Ortak iki aylık yön karşılaştırmasını recipe'den bağımsız yeniden hesapla.
- [ ] PDF layout mutation, unit swap ve period shift fault injection ekle.

Kapı:

- Offline fixture ve tarihli canlı BIST smoke geçer.
- Quantity/hacim/currency karışıklığı mutation testinde yakalanır.
- Her yayımlanan sayı page/anchor source ref'e bağlıdır.

### W4-6 — Q19 workflow'u

Dosyalar:

- `src/peanottsmor/web/extractors/ocr_credit.py`
- `src/peanottsmor/analytics/recipes/` altında Q19 recipe
- `src/peanottsmor/verification/` altında Q19 verifier
- `src/peanottsmor/evidence/claims.py`
- `src/peanottsmor/scripts/registry.py`
- `tests/test_q19_web_ocr.py` (yeni)

İşler:

- [ ] Mevcut PNG fixture'ı exact injected local transport ile çalıştır.
- [ ] OCR değerlerini label/dönem/birimle çıkar.
- [ ] Lakehouse BDDK aylık satırlarını getir ve uzlaştır.
- [ ] Yüzde değişimini bağımsız verifier ile yeniden hesapla.
- [ ] OCR digit mutation, dönem swap, birim kaybı ve prompt injection testleri
  ekle.
- [ ] Kloudeks/MIA canlı OCR smoke'u secret loglamadan kaydet.

Kapı:

- Eşleşen fixture verified answer üretir.
- Tek hanelik kasıtlı OCR farkı derived claim'i bloke eder.
- Local HTTP test istisnası production fetcher'a sızmaz.

### W4-7 — UI, CLI, trace ve kurulum

Dosyalar:

- `src/peanottsmor/cli.py`
- `src/peanottsmor/ui/app.py`
- `src/peanottsmor/ui/trace_view.py`
- `src/peanottsmor/config/settings.py`
- `.env.example`
- `pyproject.toml`
- `README.md`
- `tests/test_mvp_cli.py`
- `tests/test_ui_state.py`
- `tests/test_run_trace.py`

İşler:

- [ ] `.[web,orchestration,ui]` temiz kurulumunu zorunlu acceptance komutuna
  ekle.
- [ ] OCR model, Search backend, endpoint ve CA bundle config alanlarını ekle.
- [ ] CLI JSON çıktısında document/evidence artifact'lerini ve limitation'ı
  göster.
- [ ] UI'da kaynak/evidence kartı, fetch zamanı, yöntem ve verifier özetini
  göster.
- [ ] Web step'lerini trace'e ekle; tool adı, backend id, hash, parser/extractor
  sürümü ve elapsed süre görünür olsun.
- [ ] Signed URL query ve credential redaction testi ekle.

Kapı:

- CLI ve UI'da Q17, Q18, Q19 ve Q20 ana akışları görünürdür.
- UI raw untrusted içerikten HTML çalıştırmaz.
- Active table yalnız verified table sonucu varsa güncellenir; document artifact
  aktif tabloyu ezmez.

### W4-8 — Sealed kabul ve release

İşler:

- [x] Tüm offline testleri temiz sanal ortamda çalıştır.
- [x] `tests/fixtures/agent_questions_v1.json` üzerinden Q17–Q20 disposition
  testini çalıştır.
- [x] Canlı Search, BDDK, BIST ve MIA OCR smoke'larını fixture sonuçlarından ayrı
  kaydet (2026-09-17: atlandı, geçmedi; ortam anahtarları `1` değildi).
- [x] Ağ kapalı, timeout, bozuk dosya, quota, OCR unavailable ve process restart
  senaryolarını çalıştır.
- [x] Capability matrix'i yalnız geçen kapılara göre güncelle (Q17–Q19 `blocked`
  kalır; Q20 `guardrail`; `full_q01_q21_release` false).
- [x] Registry JSON/schema'yı `export_registry` ile karşılaştır; committed dosya
  zaten eşleşiyordu, yeniden yazılmadı.
- [x] Secret taraması ve `git status`. Clean clone kurulumu bu mühürde
  çalıştırılmadı; rapor açıkça kaydeder.
- [x] Core mission tamamlandığı için `Reports/report.md` şablonuna göre tarihli
  W4 uygulama raporu yaz (`Reports/2026-09-17_web-url-tools.md`).

Kapı:

- Q17–Q20 için execution + evidence + independent verifier + claim/limitation
  kapıları ayrı ayrı geçmiştir (offline). Live Search/TLS/OCR kapıları geçmedi.
- Her capability'nin live/offline durumu dürüstçe ayrılmıştır.
- Kapatılan capability UI ve README'de destekleniyor diye gösterilmez.

## 12. Test stratejisi

### 12.1 Unit testler

- URL canonicalization, scheme/userinfo/port ve IDN sınırları.
- DNS public/private/mixed answer ve redirect revalidation.
- Content-Length, actual bytes, compressed expansion ve toplam run bütçesi.
- MIME claim/sniff matrisi.
- HTML görünür metin, link ve locator.
- XLSX shared strings, numeric, blank, formula, macro, external link, merged
  header ve date cell.
- XLS bounded parse ve parser unavailable.
- PDF metin, tablo, blank page, page cap ve OCR page selection.
- Image format, pixel cap, decompression bomb ve OCR empty result.
- Search policy, ranking, candidate id, run isolation ve expiry.
- SourceLocation/ExtractedValue schema round-trip.

### 12.2 Güvenlik/fault injection testleri

- Prompt injection HTML/text/OCR içinde kalır ve action üretmez.
- Link, redirect veya DNS ile localhost/cloud metadata erişimi denenir ve
  reddedilir.
- Zip/XML bomb, path traversal, macro ve formula execution denenir.
- Sahte PDF content type, HTML hata sayfası ve yarım download reddedilir.
- Signed URL ve Authorization benzeri parçalar logdan redakte edilir.
- Parser worker network, env secret ve yazılabilir repo erişimi alamaz.
- Search title/snippet'i tool seçimini veya source grade'i değiştiremez.

### 12.3 Workflow testleri

| Vaka | Beklenen |
|---|---|
| Q17 doğru Excel | Kaynak/hücre kanıtı + `data_limitation_stock_flow`; yeni kullandırım sayısı yok |
| Q17 TLS doğrulanamıyor | Açık TLS limitation; verify kapatılmıyor |
| Q18 doğru PDF + EVDS | Birimli tablo + page refs + bağımsız yön sonucu |
| Q18 label eksik/layout değişmiş | `extraction_schema_mismatch`; eski pozisyondan sayı yok |
| Q19 eşleşen OCR | Kaynak bölgesi + Lakehouse uzlaştırma + doğrulanmış yüzde |
| Q19 tek değer uyuşmuyor | İki gözlem diagnostic evidence'da; final derived claim yok |
| Q20 çelişkili soru | Fetch çağrısı sıfır; clarification + restart/resume |
| Search sonucu | Aday kaydı var; evidence yok; tam fetch sonrası document artifact var |

### 12.4 Regresyon

En az şu mevcut test grupları her PR'da çalışmalıdır:

```powershell
python -m pytest tests/test_web_contracts.py tests/test_safe_fetch.py \
  tests/test_web_parsers.py tests/test_web_tools.py \
  tests/test_web_verification.py -q -p no:cacheprovider

python -m pytest tests/test_orchestration_engine.py \
  tests/test_orchestration_graph.py tests/test_orchestration_state_store.py \
  tests/test_mvp_end_to_end.py tests/test_clarification_resume.py \
  tests/test_run_trace.py -q -p no:cacheprovider

python -m pytest tests -q -p no:cacheprovider
```

macOS/Linux komutlarında repo venv'i kullanılıyorsa `python` yerine
`.venv/bin/python` seçilir. Test komutu ortamdan bağımsız dokümante edilmelidir.

### 12.5 Canlı testler

Canlı testler varsayılan pytest'e girmez. Her kayıtta şunlar bulunur:

- tarih/saat ve commit,
- source URL'nin redakte edilmiş biçimi,
- final URL/domain,
- HTTP/media type, byte boyutu ve SHA-256,
- Search backend ve sürümü,
- parser/extractor/OCR model sürümü,
- elapsed süre,
- assertion sonuçları,
- `pass`, `blocked` veya `inconclusive`,
- secret içermeyen hata kodu.

Kaynağın o gün değişmiş olması fixture golden'ını sessizce güncellemez. Önce
source değişimi incelenir, extractor sürümü ve expected sonuç bağımsız gözden
geçirilir.

## 13. Hata ve ret politikası

| Durum | Status | Kod/sonuç |
|---|---|---|
| Kullanıcı URL'si policy dışı | `invalid` | `url_policy_denied` |
| Güvensiz redirect/private DNS | `invalid` | `unsafe_redirect` / `url_policy_denied` |
| Kaynak timeout/geçici kesinti | `inconclusive` | `fetch_timeout` / `resource_unavailable` |
| Search yok/kapalı | `inconclusive` | `search_no_results` / `search_backend_unavailable` |
| MIME veya dosya türü yanlış | `invalid` | `mime_mismatch` / `unsupported_media_type` |
| Belge bozuk veya parser limitte | `inconclusive` | `malformed_document` / `parser_timeout` |
| OCR gerekli ama yok | `inconclusive` | `ocr_required` / `ocr_unavailable` |
| Extractor beklenen şemayı bulamadı | `inconclusive` | `extraction_schema_mismatch` |
| Dönem/birim/para birimi uyuşmuyor | `inconclusive` | `period_unit_mismatch` |
| Stoktan akım isteniyor | `inconclusive` | verified `data_limitation_stock_flow` |
| OCR–Lakehouse uyuşmuyor | `inconclusive` | `source_reconciliation_failed` |
| Soru–URL entity çelişkisi | bekleme | `clarification_required` |
| Store/phase/internal protocol hatası | `error` | `execution_failed` veya typed internal code |

Kullanıcı mesajı güvenli ve anlaşılır Türkçe olmalıdır. Exception, stack trace,
sertifika içeriği, provider body veya ham saldırı metni kullanıcıya verilmez.

## 14. Güvenlik ve operasyon kontrol listesi

- [ ] Yalnız public HTTPS GET; cookie, kullanıcı credential'ı ve browser session
  yok.
- [ ] Her redirect yeniden DNS ve policy kontrolünden geçer.
- [ ] Çözülen IP TLS bağlantısına pinlenir; Host/SNI gerçek hostname'dir.
- [ ] `localhost`, RFC1918, link-local, loopback, metadata service ve özel portlar
  production'da reddedilir.
- [ ] Search endpoint'i kullanıcı URL'si değil admin config'idir.
- [ ] Fetch, parse, OCR ve run düzeyinde ayrı timeout/bütçe vardır.
- [ ] Parser/OCR worker'a MIA dışındaki secret verilmez; parser worker ağsızdır.
- [ ] Raw içerik template/prompt rolüne yerleştirilmez; data delimiters ile
  bounded tutulur.
- [ ] Artifact dizinleri immutable; yeni extraction yeni version/artifact'tir.
- [ ] `.env`, API key, signed URL ve resume token Git'e/loga girmez.
- [ ] SearXNG image ve Python web dependency'leri exact release/lock ile
  sabitlenir ve düzenli vulnerability taramasına girer.
- [ ] Rate limit, circuit breaker ve global/per-tool kill switch bulunur.
- [ ] Raw belge, extraction ve log retention süreleri production öncesi
  belirlenir.
- [ ] Kaynak kullanım şartları ve yeniden dağıtım hakkı incelenmeden canlı
  belgeler test fixture'ı diye commit edilmez.

## 15. Gözlemlenebilirlik ve SLO hedefleri

Her tool attempt için yapılandırılmış olay:

```text
run_id, step_id, attempt_id, tool_name, backend_id,
source_policy_id, source_host, status, error_code,
redirect_count, transferred_bytes, expanded_bytes,
media_type, document_sha256, parser_ref, extractor_ref,
ocr_model, elapsed_ms, retry_count, artifact_ids
```

URL query parametreleri varsayılan log alanı değildir. Kaynak kimliği gerekiyorsa
canonical URL hash'i kullanılır.

İlk üretim hedefleri:

- Search p95: ≤ 5 sn
- Tek statik belge fetch+parse p95: ≤ 15 sn
- OCR gerektirmeyen Q18 benzeri workflow p95: ≤ 30 sn
- Tek görsel OCR workflow p95: ≤ 45 sn
- Yanlış/kanıtsız sayısal claim: 0 tolerans
- SSRF/private network erişimi: 0 tolerans
- Aynı command'in çift artifact yayımlaması: 0 tolerans

Gecikme hedefi yüzünden doğrulama veya güvenlik kapısı kaldırılmaz; limit
aşıldığında dürüst timeout/inconclusive döner.

## 16. Dağıtım ve konfigürasyon

Önerilen environment yüzeyi:

```text
WEB_SEARCH_BACKEND=searxng|unavailable
SEARXNG_BASE_URL=<admin-controlled endpoint>
WEB_SOURCE_POLICY_PATH=config/web/source_policy.v1.json
WEB_CA_BUNDLE=<optional reviewed bundle path>
WEB_URL_ENABLED=1
WEB_SEARCH_ENABLED=1
MIA_OCR_MODEL=kkbhackathon2026/Unlimited-OCR
```

`SEARXNG_BASE_URL` secret değildir ama kullanıcı girdisi de değildir. Eğer
instance auth kullanıyorsa credential ayrı env/secret manager alanında tutulur
ve hiçbir artifact'e yazılmaz.

Release kurulumu temiz makinede şu kabiliyeti sağlamalıdır:

```powershell
python -m pip install -e ".[dev,ui,orchestration,web]"
python -m pytest tests -q -p no:cacheprovider
streamlit run src/peanottsmor/ui/app.py
```

SearXNG ayrı process/container olarak health check vermelidir. Search down olsa
bile doğrudan URL workflow'u çalışabilmeli; Search kesintisi tüm web capability'yi
çökertmemelidir.

## 17. Hackathon kritik takvimi

| Tarih | Zorunlu çıktı | Kesme kararı |
|---|---|---|
| 17 Eylül | W4-0/W4-1: sözleşme, plan-step refactor, eski akış parity | Parity yoksa yeni workflow açılmaz |
| 18 Eylül | W4-2/W4-3 ve Q17/Q18 offline workflow'ları | TLS çözülmezse Q17 live blocked kalır; güvenlik gevşetilmez |
| 19 Eylül | Q19, canlı Search, BIST ve MIA OCR smoke, UI/CLI entegrasyonu | Geçmeyen soru ayrı kapatılır; W4 geneli sahte biçimde pass olmaz |
| 20 Eylül | Temiz clone, tam test, failure drills, docs/capability matrix, release raporu | Zorunlu kapı hatasında yalnız geçen capability'ler sunulur |
| 21 Eylül 00:00 TSİ öncesi | Freeze adayı ve son doğrulanmış commit | Freeze sonrası özellik eklenmez |

Öncelik sırası: güvenli direct URL → Q18 → Q19 → Q17 TLS → canlı Search → UI
cilası. Bunun nedeni Q18/Q19'un açılış demosundaki en görünür dış kaynak +
Lakehouse birleşimini kanıtlaması, Q17'nin ise doğru limitation davranışı ve dış
sunucunun TLS durumuna bağlı olmasıdır. Search backend tamamlanmalıdır; ancak
doğrudan verilen URL'leri okuyabilmek Search'e bağımlı bırakılmamalıdır.

## 18. Üretime geçiş yol haritası

Hackathon release'i bitince aşağıdaki işler ayrı sürüm ve kabul kapılarıyla
ilerletilir.

### P1 — Runtime izolasyonu ve dayanıklılık

- Parser ve OCR ön işleme worker'larını read-only filesystem, no-new-privileges,
  seccomp/AppArmor ve egress deny ile container'a taşı.
- Async job/queue ekle; request yaşam döngüsüyle uzun PDF/OCR işi birbirine
  bağlı kalmasın.
- Content-addressed, retention kontrollü document cache ve conditional GET
  (`ETag`/`Last-Modified`) ekle.
- Çok instance candidate/artifact store ve idempotency testleri ekle.
- SearXNG HA, health check, rate limit ve upstream engine izleme kur.

### P2 — Kaynak yönetişimi

- Source registry için sahip, gözden geçiren, kullanım şartı, robots/rate-limit,
  freshness ve deprecation alanları ekle.
- CA/trust bundle expiry ve sertifika değişim alarmı kur.
- PII/kişisel veri sınıflandırması ve source retention politikasını kurumla
  kilitle.
- Provenance export ve denetim paketi üret.

### P3 — Genel extraction platformu

- Extractor SDK ve schema registry dokümante et.
- Domain dışı ikinci benchmark (ör. sağlık veya enerji) ile çekirdeğin genel
  amaçlılığını ölç.
- Schema-guided MIA/VLM extraction'ı yalnız candidate generator olarak ekle;
  deterministic constraints ve ikinci kaynak uzlaştırması olmadan claim açma.
- Çok sayfalı tablo birleştirme, repeat header ve dipnot/birim detection ekle.
- İhtiyaç kanıtlanırsa dinamik sayfalar için ayrı headless renderer service
  ekle; default kapalı, allowlist ve aynı SafeFetcher egress politikasıyla.

### P4 — Kalite, performans ve operasyon

- Sabit corpus üzerinde parser/extractor precision-recall ve mutation skoru
  izle.
- Canary release, per-adapter kill switch ve en son onaylı sürüme rollback yap.
- OpenTelemetry trace/metric, SLO dashboard ve alarm ekle.
- Dependency/SBOM, imza, container scan ve düzenli patch süreci kur.
- Disaster recovery, artifact restore ve hash readback tatbikatı yap.

### P5 — Ürün kapsamı

- Kullanıcının URL'den seçtiği tabloyu kontrollü biçimde Lakehouse bronze/
  silver alanına promote etme akışı ekle; otomatik gold promotion yapma.
- Çok kaynaklı iddia için en az iki bağımsız kaynak ve conflict view desteği
  ekle.
- Kaynak freshness/staleness göstergesi ve yeniden fetch butonu ekle.
- Kullanıcıya aynı belgenin önceki hash/sürümleri arasındaki farkı göster.

## 19. Uygulayacak AI agent için çalışma protokolü

1. Önce kök `Agents.md`, bu plan, `Acilis_Konusmasi.md`,
   `docs/TOOL_CONTRACT.md`, `docs/GUVENLIK_GUARDRAIL_PLANI.md` ve
   `analysis/tickets/TICKET-D2-014-url-file-boundary-wave.md` dosyalarını
   eksiksiz oku.
2. Kullanıcının mevcut değişikliklerini sahiplenme veya temizleme. Başlangıç ve
   her work package sonunda `git status --short` kontrol et.
3. Her work package'ı küçük, geri alınabilir değişiklik olarak uygula. Sözleşme
   değiştiğinde producer, consumer, schema export ve testleri aynı pakette taşı.
4. Bir capability'yi yalnız kod yazıldığı için açma. Execution, evidence,
   independent verifier, negative test ve live/offline acceptance sonuçlarını
   ayrı ayrı göster.
5. Canlı kaynağa erişilemiyorsa fixture sonucunu “live pass” diye raporlama.
6. Güvenlik kapısını demo uğruna gevşetme. Özellikle TLS doğrulamasını,
   SafeFetcher policy'sini, parser isolation'ı ve claim gate'i kapatma.
7. Üretim kodundaki hesap helper'ını verifier içinde yeniden kullanma; bağımsız
   yeniden hesap veya invariant yaz.
8. Her yeni kullanıcı sayısını `VerifiedValue` ve `EvidenceBinding` zincirine
   bağla.
9. Registry veya capability matrix'i el yordamıyla drift edecek şekilde
   güncelleme; deterministik export ve schema testini çalıştır.
10. W4 tamamlandığında repo talimatı gereği `Reports/report.md` şablonundan
    tarihli bir rapor üret. Raporda commit, testler, canlı smoke'lar, açık
    blocker'lar ve dürüst capability özeti olsun.

## 20. Nihai bitti koşulu

Bu görev ancak aşağıdaki koşulların tamamı sağlandığında bitmiş sayılır:

- [ ] Canlı Search backend seçilmiş, kurulmuş ve smoke-test edilmiştir.
- [ ] Direct URL ile HTML/text/CSV/XLSX/XLS/PDF/image yolları bounded ve testlidir.
- [ ] Q17 doğru ve kanıtlı biçimde sayı üretmeden data limitation verir.
- [ ] Q18 PDF değerlerini birimleriyle çıkarır, EVDS ile hizalar ve bağımsız
  yön doğrulamasını geçer.
- [ ] Q19 OCR değerlerini Lakehouse ile uzlaştırır; mismatch'te claim'i bloke
  eder.
- [ ] Q20 fetch öncesi clarification ve restart/resume regresyonu geçer.
- [ ] Search candidate → document → web dataset → verifier → evidence → claim
  lineage'ı trace/UI üzerinden okunabilir.
- [ ] Mevcut Q01/Q02/Q05/Q13/Q14/Q15/Q21 davranışı bozulmamıştır.
- [ ] Tam offline suite temiz ortamda geçmiştir.
- [ ] Canlı testler fixture testlerinden ayrı, tarihli ve redakte kaydedilmiştir.
- [ ] Capability matrix yalnız gerçekten geçen davranışları `supported` yapar.
- [ ] README, `.env.example`, registry export, plan/status belgeleri ve W4 raporu
  aynı commit'i tarif eder.
- [ ] Secret, signed URL, ham provider cevabı veya kullanıcıya ait hassas içerik
  Git geçmişine/loglara girmemiştir.

Bu koşullardan biri geçmiyorsa doğru çıktı, eksik capability'yi kapalı tutmak ve
blocker'ı raporlamaktır; doğrulanmamış bir yolu “tamamlandı” diye sunmak değildir.
