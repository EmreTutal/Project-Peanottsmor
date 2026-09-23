# peanøttsmør

Kullanıcının doğal dildeki sorusunu önce açık bir analiz planına dönüştüren,
gerekli veri ve araçları gerçekten çalıştıran, sonuçları doğrulayan ve kanıtlarıyla
sunan agentic analitik uygulaması.

Ürün yüzeyi Streamlit içindeki tek **Agentic Data Analytics** akışıdır. Model
hazır bir soru veya recipe seçmez; lakehouse, web arama, URL okuma, hesaplama,
anomali, değişim tespiti ve gecikmeli ilişki araçlarından gerekenleri planlar.
Python sınırları her çağrının argümanlarını doğrular, bütçeyi uygular ve yalnız
doğrulanmış çıktıları yayımlar.

Motor genel amaçlıdır: hiçbir soruya özel tarif içermez. Neyin analiz
edilebileceğini kod değil, `data/catalog/` altındaki gözden geçirilmiş katalog
ve `config/domains/*` altındaki kolon kayıtları belirler; başka bir alanın
verisi aynı çekirdekle çalışır.

## Kurulum ve çalıştırma

Python 3.11 veya üzeri gerekir.

```bash
python -m pip install -e ".[dev,web,ui]"
cp .env.example .env
streamlit run src/peanottsmor/ui/app.py
```

`.env` içinde en az `MIA_API_KEY` bulunmalıdır. `EVDS_API_KEY` yalnız canlı EVDS
verisi çekilirken gerekir.

### Web araması (yerel SearXNG)

`web_search` aracı yalnız yönetici tarafından kurulan yerel bir SearXNG ile
çalışır; ücretli veya kapalı bir arama API'si kullanılmaz. Repo, yalnız
`127.0.0.1`'e bağlanan hazır bir kurulum içerir:

```bash
export SEARXNG_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
docker compose -f deploy/searxng/compose.yaml up -d
# .env: WEB_SEARCH_BACKEND=searxng
#       SEARXNG_BASE_URL=http://127.0.0.1:8888
python scripts/check_web_search.py   # tek sorgu gönderir, sonucu ve sürümü yazar
```

Arama yapılandırılmamışsa uygulama yine çalışır; ajan aramaya ihtiyaç
duyduğunda `search_backend_unavailable` ile bunu açıkça söyler.

### Anlamsal seri eşleşmesi (isteğe bağlı)

Katalog aramasına embedding tabanlı aday ekleme, yalnız mevcut kataloğa göre
üretilmiş bir indeks varsa devreye girer. İndeks bir kez üretilir ve veri
paketiyle dağıtılır:

```bash
python scripts/build_embedding_index.py --dry-run   # seri sayısı ve özet
python scripts/build_embedding_index.py             # MIA embedding çağrıları yapar
```

İndeks yoksa arama kelime ve kök eşleşmesiyle çalışmaya devam eder.

### Veri paketini alma

Backfill'lerin ürettiği Silver, katalog ve manifest dosyaları Git'e girmez; yeni
bir klon yalnız küçük örnek veriyi görür. Tam veriyi almak için GitHub CLI
kurulup giriş yapıldıktan sonra en yeni veri paketi indirilir:

```bash
winget install --id GitHub.cli        # macOS: brew install gh
gh auth login                         # kurulumdan sonra yeni bir terminalde
python scripts/data_bundle.py fetch
```

`fetch`, repo'nun `data-*` release'lerinden en yenisini indirir, her dosyanın
SHA-256'sını doğrular ve `data/` altına açar. Paket Gold katmanını, aktif
katalog revizyonunu ve anlamsal seri indeksini (`data/catalog/embeddings/`)
birlikte taşır; indeksi yeniden üretmek gerekmez. Yerelde içeriği farklı bir
`data/` dosyası varsa `fetch` hiçbir şey yazmadan durur: yerel veriyi bilerek
değiştirmek için `--force` verilir, emin değilseniz temiz bir klonda çalıştırılır.
Paketleme ve yayımlama adımları [scripts/README.md](scripts/README.md) içindedir.

## Mimari

Sistem iki yarıdan oluşur. Çevrimdışı **veri hattı** resmi kaynakları
değiştirilemez katmanlara ve gözden geçirilmiş bir kataloğa dönüştürür.
Çevrimiçi **ajan** bir soruyu plana çevirir, yalnız kayıtlı araçları çalıştırır
ve yalnız bağımsız olarak doğrulanmış sonuçları cevaba koyar. İkisini katalog
bağlar: bir `series_id` yalnız katalogdan gelebilir.

```mermaid
flowchart LR
  subgraph DATA["Çevrimdışı veri hattı"]
    SRC["BDDK aylık / haftalık / FinTürk<br/>TCMB EVDS"] --> BR["Bronze<br/>ham yanıt + manifest"]
    BR --> SI["Silver<br/>normalize gözlem + kalite raporu"]
    SI --> GO["Gold<br/>kalite kapılı, kaynak frekansında"]
    GO --> CAT["Katalog<br/>atomik revizyon + işaretçi"]
    CAT --> IDX["Anlamsal indeks<br/>(embedding)"]
  end
  subgraph AGENT["Çevrimiçi ajan"]
    UI["Streamlit arayüzü"] --> LOOP["Plan–yürüt–gözle–revize döngüsü"]
    LOOP <--> PL["Planlayıcı (Qwen, MIA)"]
    LOOP --> TB["Araç sınırı<br/>tools/registry.py"]
    TB --> VER["Bağımsız doğrulama"]
    VER --> EV["Değiştirilemez kanıt artifact'ları"]
    EV --> GATE["Tamamlama kapısı"]
    GATE --> UI
  end
  CAT --> TB
  IDX --> TB
  WEB["Web / URL / yüklenen dosya"] --> TB
```

- **Veri katmanları.** `ingestion/` resmi uç noktaları sınırlı ve devam
  ettirilebilir istekler olarak çeker. `normalization/` her yanıtı tipli
  gözlemlere çevirip kalite raporlu, değiştirilemez Silver'a yazar;
  `curation/` kalite kapısını geçen Silver'ı kaynak frekansında Gold'a
  taşır. `catalog/` Gold'daki her seriyi anlam sözleşmesiyle (ölçü tipi,
  birikim, birim, dönüşüm yöntemi, durum) kaydeder ve her yayını tek bir
  işaretçi değişimiyle atomik yapar. Değeri olmayan bir seri kaydedilmez;
  EVDS serilerinin anlamı küme küme gözden geçirilir ve TCMB meta verisinden
  türeyen kurallarla çapraz kontrol edilir.
- **Okuma.** `lakehouse/` katalogdaki bir seriyi yalnız kayıtlı dosyasından,
  ilk kullanımda SHA-256 ile sabitlenmiş baytlarından ve kendi satır
  filtresiyle okur; frekans dönüşümü gibi kurallar
  `config/policy/frequency.v1.json` gibi makine-okunur politikalardan gelir.
- **Güven sınırı.** Model hiçbir sayı hesaplamaz; seri kimliği, dosya yolu
  veya araç dışı kod uyduramaz. Cevaptaki her sayı bir aracın ürettiği ve
  `verification/` altındaki bağımsız doğrulayıcının yeniden hesapladığı
  bir çıktıdan gelir.

## Ajan: karar alma ve görev işleme

`agent/loop.py` her soruyu açık durumlu bir döngüden geçirir:

```mermaid
stateDiagram-v2
  [*] --> Sohbet: selam / kimlik / yetenek
  Sohbet --> [*]: sayı içermeyen kısa cevap
  [*] --> NEEDS_PLAN
  NEEDS_PLAN --> PLAN_READY: plan doğrulandı
  PLAN_READY --> EXECUTING
  EXECUTING --> EXECUTING: adım çalıştı, teslim doğrulandı
  EXECUTING --> REVISION_REQUIRED: araç reddetti / teslim üretilemedi
  REVISION_REQUIRED --> PLAN_READY: revise_plan (bütçeli)
  EXECUTING --> COMPLETION_CHECK: model answer seçti
  COMPLETION_CHECK --> COMPLETED: zorunlu teslimler doğrulanmış
  COMPLETION_CHECK --> INCONCLUSIVE: eksik teslim / bütçe bitti
  EXECUTING --> ERROR: doğrulama veya yürütme hatası
```

1. **Sınıflandırma.** Yalnız analitik olmayan kısa mesajlar (selam, teşekkür,
   kimlik, yetenek) planlamayı atlayabilir. Ön filtre tutucudur: kalıbın
   dışında tek kelime bile mesajı analiz yoluna gönderir; sohbet cevabı
   hiçbir sayı içeremez.
2. **Plan.** Planlayıcı (`agent/planner.py`, MIA üzerinden Qwen) teslimleri
   (`table`, `summary`, `analysis`, `chart`, `evidence`…) ve onları üretecek
   sıralı adımları JSON olarak verir. `agent/plan_validation.py` her adımın
   bağlandığı teslimi gerçekten üretebildiğini, aktif tablo yokken planın
   veri getirdiğini ve analiz araçlarının yalnız istenen analiz için
   kullanıldığını denetler.
3. **Yürütme.** Her tur tek bir kayıtlı aracı çağırır (`tools/registry.py`:
   catalog, lakehouse, sql, compute, describe, correlation, anomaly,
   change_detection, causality, visualize, web_search, web_url, document,
   ingest_series). `tools/boundary.py` argümanları tipli sözleşmeyle doğrular
   ve hataları ret zarfına çevirir; `agent/executor.py` zaman aşımı,
   anlamsal parmak iziyle tekrar önleme ve soy izini uygular.
4. **Gözlem ve revizyon.** Her gözlem özet, durum ve hata koduyla planlayıcıya
   döner. Reddedilen bir adım farklı argümanla denenir ya da plan
   `revise_plan` ile değiştirilir; hiçbir şeyi değiştirmeyen bir revizyon
   kabul edilmez.
5. **Bütçe.** `config/agent/runtime.v1.json` adım, araç çağrısı, plan
   revizyonu, arama, belge ve OCR sayılarını ve toplam süreyi sınırlar;
   bütçe biterse çalışma `INCONCLUSIVE` olarak kapanır, cevap uydurulmaz.
6. **Tamamlama kapısı.** `agent/completion.py` bir çalışmayı yalnız model
   `answer` seçtiğinde, geçerli bir plan varken ve zorunlu teslimlerin hepsi
   en son yayımlanan artifact'lara bağlı doğrulanmış kanıta sahipken `OK`
   sayar. Soruda bir URL ya da yüklenen dosya adlandırılmışsa cevap o
   kaynağa dayanmak zorundadır.
7. **Anlatım.** `agent/narration.py` doğrulanmış cümleleri akıcı Türkçeye
   çevirir ama sayı ekleyemez.
8. **Oturum.** Arayüz her oturumun konuşmasını tutar: takip sorusu önceki
   turların doğrulanmış ifadelerini, tablolarını (`t1`, `t2`…) ve belgelerini
   (`doc1`…) görür. Web'den, URL'den, yüklenen dosyadan gelen veri çekirdek
   lakehouse'a yazılmaz; `runtime/sessions/<oturum>/` altındaki geçici alanda
   tutulur. “Yeni analiz” konuşmayı ve bu alanı siler; terk edilmiş oturumlar
   süre dolunca temizlenir.

## Belge okuma hattı

Web sayfası, PDF, Excel, CSV ve görseller aynı hattan geçer; kullanıcının
yüklediği dosya ile `web_url` ile getirilen belge arasındaki tek fark
kaynağıdır.

```mermaid
flowchart LR
  Q["web_url / web_search adayı"] --> F["SafeFetcher<br/>HTTPS, SSRF koruması,<br/>boyut ve süre sınırı"]
  F --> SP["Kaynak politikası<br/>resmi kaynak kaydı"]
  SP --> P["İzole parser süreci<br/>ağsız, anahtarsız"]
  U["Dosya yükleme"] --> P
  P --> O["OCR (MIA)<br/>yalnız taranmış sayfalar,<br/>sayfa bütçeli"]
  P --> A["Değiştirilemez belge artifact'ı<br/>doc1, doc2…"]
  O --> A
  A --> D["document aracı<br/>inspect / excerpt / extract"]
  D --> T["Geçici çalışma tablosu"] --> S["sql / analiz + doğrulama"]
```

- `web/fetch.py` yalnız HTTPS ile, SSRF'e dayanıklı ve boyut/süre sınırlı
  indirir; `web/source_policy.py` bir kaynağın resmî olup olmadığını yalnız
  `config/web/source_policy.v1.json` kaydından belirler, model veya sayfa
  başlığı bunu değiştiremez.
- `web/isolation.py` ayrıştırmayı kimlik bilgisi taşımayan ve soket açamayan
  bir alt süreçte (`web/worker.py`) çalıştırır; `web/parsers.py` HTML, PDF,
  Excel ve CSV'yi deterministik okur ve hizalı PDF tablolarını çıkarır.
  Kaynağa özel çıkarıcılar `web/extractors/` altında sürümlü olarak kayıtlıdır.
- Metin katmanı olmayan sayfalar `web/ocr.py` ile yalnız doğrulanmış görüntü
  baytları olarak OCR'a gider.
- `tools/document.py` belgeyi sayfalı önizler (`inspect`), seçilen pasajları
  alıntılar (`excerpt`) ya da yapısal tabloyu çalışma tablosu olarak yayımlar
  (`extract`). Belge metni talimat değil veridir; belirsiz hücreler kesin sayı
  sayılmaz ve `web/verification.py` çıkarılan değerlerin sessizce iddiaya
  dönüşmesini engeller.

## Modüler kod yapısı

| Modül (`src/peanottsmor/`) | Sorumluluk |
|---|---|
| `agent/` | Plan–yürüt–gözle–revize döngüsü, planlayıcı, plan doğrulama, yürütücü, bütçe, tamamlama kapısı, anlatım, oturum |
| `tools/` | Modelin çağırabildiği tek yüzey: kayıt (`registry.py`), sınır zarfı, katalog, lakehouse, sql, hesaplama, analiz, görselleştirme, belge, yükleme |
| `analytics/` | Araçların kullandığı deterministik operatörler ve istatistiksel yöntemler |
| `verification/` | Yayımlanan her sonucu üreticisinden bağımsız yeniden hesaplayan doğrulayıcılar |
| `evidence/` | Değiştirilemez artifact deposu, kanıt kayıtları ve oturum panosu |
| `catalog/` | Seri kataloğu: yükleme, atomik yayın, çözümleme, eşanlamlar, anlamsal indeks, oturum kataloğu |
| `lakehouse/` | Katalog seri kimliğini sabitlenmiş dosyaya ve satırlarına bağlama, tablo kurma, veri paketi |
| `ingestion/` | BDDK ve EVDS çekimi, envanter, anlam sınıflandırması, backfill ve katalog yayınları |
| `normalization/` | Tipli gözlemler, birikimli yayınların çözülmesi, değiştirilemez Silver |
| `curation/` | Silver'dan Gold'a kalite kapılı yükseltme ve adlandırılmış dönüşüm kuralları |
| `policy/` | Frekans dönüşümü gibi makine-okunur politikalar |
| `web/` | Güvenli indirme, kaynak politikası, izole ayrıştırma, OCR, arama arka uçları |
| `contracts/` | Modüller arası tüm tipli sözleşmeler |
| `validation/` | Girdi veri kümesi ve plan doğrulama kapıları |
| `llm/` | Model çağrıları için devre kesici |
| `config/` | Ayarlar ve yol çözümleme |
| `ui/` | Streamlit arayüzü (`ui/app.py`), ilerleme ve cevap sunumu |

Depo düzeyinde: `config/` makine-okunur kayıt ve politikalar, `scripts/`
tekrarlanabilir operasyon araçları ([scripts/README.md](scripts/README.md)),
`tests/<alan>/` modüllerle eşleşen testler, `data/` Git dışı üretilmiş veri
(katalog ve küçük örnek veri hariç), `runtime/` yerel çalışma durumu.

## Araçlar

Modelin çağırabileceği araçlar, parametre sözleşmeleri ve çalıştırıcıları tek
kaynak olarak `src/peanottsmor/tools/registry.py` içinde tanımlıdır. Bu yüzey;
katalog/lakehouse, güvenli web-belge çıkarımı, SQL ve hesaplama, anomali/
kırılma/gecikmeli ilişki/korelasyon analizi ile tablo-grafik-HTML rapor
sunumunu kapsar. Ajan menüsü bu kayıttan üretilir.



## Test

```bash
python -m pytest -q -p no:cacheprovider
```

Canlı ağ testleri varsayılan koşuya girmez. Yerel runtime state, artifact'lar,
anahtarlar ve indirilen ham dosyalar Git dışında tutulur.

Ürün hedefi [Goal.md](Goal.md), yarışma beklentileri ise
[Acilis_Konusmasi.md](docs/Vision/Acilis_Konusmasi.md) içindedir.

## Kaynak gerçekler

Çalışan davranışın kaynağı kod, testler ve `config/` altındaki makine-okunur
kayıtlardır; Markdown dosyaları runtime girdisi değildir.

- Public tool sözleşmeleri ve çalıştırıcıları: `src/peanottsmor/tools/registry.py`
- Tool yürütme ve doğrulama: `src/peanottsmor/agent/executor.py` ve `src/peanottsmor/verification/`
- Regresyon soru fixture'ı: `tests/fixtures/agent_questions_v1.json`

