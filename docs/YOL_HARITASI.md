# Yol haritası — görev bazlı

Bu belge takvim değil **bağımlılık sırası**dır. Tarih yerine görev, görev yerine
çıktı ve bitti koşulu esastır. Bir görev "başlandı" diye değil, bitti koşulu
gösterilebildiği için kapanır. Dayandığı kararlar:
[mimari kararlar](MIMARI_KARARLAR.md), [çıkarılan dersler](DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md),
[veri ve dosya yapısı](VERI_DOSYA_YAPISI.md). Uygulamaya başlanacak dar kritik
yol [tek script seçen uçtan uca MVP planında](TEK_SCRIPT_MVP_PLANI.md) M00–M12
olarak tanımlanmıştır. Bu dar Q01→Q02 borusu ve mini UI geçmeden bilimsel
benchmark kolunun kalan işleri aktif kritik yola alınmaz.

Teslim sınırı değişmedi (21 Eylül 00.00 TSİ); bu belge o sınırı günlere bölmez,
işleri sıraya koyar. Hangi görevin hangi gün yapılacağı ekibin günlük kararıdır.

## Durum tespiti

Repoda gerçekten çalışan: raw ingestion (BDDK aylık + EVDS), kaynak parser'ları,
SHA-256'lı ve anahtarsız manifest, `contracts/` şemaları, faz muhafızı
(`orchestration/phases.py`), 39 geçen test ve `data/handoff/day1/` altında 66 aylık
gözden geçirilmiş konut veri paketi.

Henüz ürün borusu olarak yazılmamış: snapshot publisher, çalışan katalog,
lakehouse, primitives/recipes, veri precondition doğrulayıcısı, evidence/artifact
yazıcısı, LLM selector, registry dispatch, web ve UI. Handoff dışındaki yerel
`data/raw/` içeriği Git'e girmez; temiz clone ilk MVP'de sürümlü handoff paketini
kullanacaktır.

Bu tablo planı tek bir şeye zorlar: önce bir soruyu uçtan uca çalıştır, sonra
genişlet. Katman katman tamamlamak (önce tüm normalization, sonra tüm lakehouse)
demo üretmez.

## Görev sözleşmesi

Her görev satırı dört şey taşır: **çıktı** (repoda görülebilen dosya veya davranış),
**bitti koşulu** (başkasının doğrulayabileceği kontrol), **bağımlılık**, ve üstünde
çalışan tek sahip + bir gözden geçiren. Sahip atamalarını ekip yapar.

Bitti koşulu "kod yazıldı" olamaz. En az bir gerçek girdi üzerinde gösterilen
sonuç olmalıdır.

## Kritik yol

```text
D01 D02  →  V03 V04  →  V05  →  V06 V07  →  A01  →  A02  →  A03 A04
                                                               │
                                          P01 P02 P03 P04 P05 ◄┘
                                                     │
                                              K01 K02 K03
                                                     │
                                              U02 U03  →  T01 T02
```

Bu zincir dışındaki her şey (W şeridi, A06-A08, V08-V09) paralel ilerler ve
zinciri bekletmez. Kritik yol tek kişiye bırakılmaz; ikili çalışılır.

## D — Doğrulama ve açma kapıları

Bu görevler ucuzdur ve neredeyse her şeyin önündedir. Çoğu kodla değil bir
belgeyle kapanır.

Kapıların kanıta bağlı güncel durumu [`D_GATE_STATUS.md`](D_GATE_STATUS.md)
dosyasında tutulur.

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| D01 | BDDK aylık gerçek çekim | `data/raw/bddk/monthly/<ingest_id>/` + manifest + `docs/analysis/D01_BDDK_ACCEPTANCE.json` | `success=true`, beklenen ay sayısı, tekil ay anahtarı, `TP+YP=Toplam` farkı yalnız yuvarlama sınırında; ilk/orta/son ay değişmez raw yanıtla bağımsız ve tekrar üretilebilir biçimde karşılaştırıldı | — |
| D02 | EVDS erişim doğrulama | `TP.KTF12` ham yanıtı + manifest + `docs/analysis/D02_EVDS_ACCEPTANCE.json` | Anahtar yalnız header'da gitti, beklenen tarih kapsaması geldi; `evds.py` içindeki URL biçimi gerçek yanıtla doğrulandı | — |
| D03 | MIA yetenek ölçümü | `docs/MIA_YETENEK.md` + makine okunabilir ölçüm kayıtları | Şu maddeler ölçülmüş yanıtla kayıtlı: JSON/şema zorlama var mı, tool calling var mı, görsel girişi, OCR çıktı biçimi, embedding boyutu, gecikme, kota ve eşzamanlılık sınırı; sağlayıcı kesin sınır yayımlamadıysa bilinmiyor diye yazılır ve kapı açık kalır | — |
| D04 | Kapsam ve pencere mutabakatı | [`docs/analysis/D04_SCOPE_ACCEPTANCE.md`](analysis/D04_SCOPE_ACCEPTANCE.md) | Veri kapsamı **2021-01–2026-06 / 66 ay** olarak config, CLI ve dokümanda tekilleştirildi; "EVDS tüm seriler"in kabul tanımı (metadata envanteri mi, indirilmiş gözlem mi) mentordan yazılı alındı | — |
| D05 | Sözleşme ve çalışma kuralları | [`docs/SOZLESMELER.md`](SOZLESMELER.md), [`CONTRIBUTING.md`](../CONTRIBUTING.md) | `contracts/` içindeki tipler tek sayfada özetli; branch/PR/inceleme kuralı yazılı; kimse kendi JSON biçimini icat etmiyor | — |

D04 kapanmadan V02 ve T03 kapsam iddiası üretmesin. D03 kapanmadan P01'de şema
zorlama varsayımı yapılmasın.

## V — Veri ve semantik

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| V01 | Çekim dayanıklılığı | `ingestion/` içinde retry, artan bekleme, hız sınırı, checkpoint, hash ile idempotency | Kesilen toplu çekim baştan başlamadan devam ediyor; aynı içerik ikinci kez downstream snapshot yayımlatmıyor | D01, D02 |
| V02 | EVDS seri kataloğu envanteri | `data/catalog/<rev>/series.parquet` ham metadata | Katalogdaki seri kimliği, ad, frekans, birim ve kapsam alanları çekildi; alınamayanlar nedeniyle birlikte listeli | D02, D04 |
| V03 | BDDK parser | `normalization/parsers/bddk.py` | Aylık yanıt `Observation` listesine dönüyor; TP/YP/Toplam `dimensions` içinde, stok olarak etiketli; eksik ay sıfırlanmıyor | D01 |
| V04 | EVDS parser | `normalization/parsers/evds.py` | Haftalık seri haftalık kalıyor; tarih, birim ve boş gözlem ayrımı korunuyor | D02 |
| V05 | Snapshot yayıncısı | Parquet yazıcı + `data/manifests/snapshots/<id>.json` + kalite kapısı | Kalite kontrolünü geçmeyen çıktı yayımlanmıyor, karantinaya gidiyor; manifest girdi hash'lerini, parser ve kural sürümünü taşıyor; tamamlanmamış snapshot analize kapalı | V03, V04 |
| V06 | Seri sözlüğü | `catalog/` + 10-20 seri için elle doldurulmuş `SeriesMeta` | Her satırda frekans, birim, ölçek, stok/akım, kümülasyon ve izinli dönüşümler dolu; `catalog_revision` sabit | V05 |
| V07 | Deterministik katalog araması | `catalog/search.py` → `SeriesCandidate` | Kod, tam ad, alias ve metadata filtresiyle arama LLM'siz çalışıyor; bir soruya en fazla 3-5 aday dönüyor; skor "doğruluk olasılığı" diye sunulmuyor | V06 |
| V08 | BDDK haftalık ve FinTürk erişimi | Her biri için bir gerçek örnek + manifest | Erişim biçimi, gerçek yayım frekansı ve kapsam kaydedildi; çeyreklik veriden sahte aylık gözlem üretilmiyor | D01 |
| V09 | Devam sorusu serileri | `TP.KFE.TR`, `TP.FE25.OKTG01` (gerekirse `TP.FE.OKTG01`) raw + normalized | TÜFE serisinin pencereyi kapsadığı doğrulandı; kapsamıyorsa örtüşme raporu üretildi ve katsayısız birleştirme yapılmadı | V05 |

## A — Analitik çekirdek

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| A01 | Tool/script kayıt defteri sözleşmesi | Public `ToolName`; exact `ScriptRef`; ayrı `ToolResult`/`ScriptResult`; Pydantic parametre şemaları ve tipli `input_requirements` | Ad alanları ayrılmış; boş faz ve geçersiz kind/audience reddediliyor; katalog durumu, birim, stok/akım, frekans, toplulaştırma, fiyat bazı ve lineage yürütmeden önce doğrulanıyor; `PlanStep.script_ref` yalnız exact kayıtlı sürüme gidebiliyor | V06 |
| A02 | Primitives v1 | `filter_period`, `align`, `resample`, `deflate`, `growth`, `join_left` | Her primitive birim testli; `deflate` baz ayını ve endeksi çıktıda taşıyor; `resample` haftalık→aylık politikayı (takvim ayı ortalaması) açıkça kaydediyor | A01, V05 |
| A03 | Seri tablosu kurucu | `lakehouse/` kayıtlı seri kimliklerinden CSV snapshot okuyucu (DuckDB kapsam dışı; bkz. MIMARI_KARARLAR 17 Eylül kararı) | Yalnız kayıtlı kimliklerden tablo kuruluyor; serbest SQL yolu yok; okunan dosya `datasets.csv` ile pinli ve hash'i doğrulanıyor | A02 |
| A04 | Artifact ve tablo sürümü | `contracts/` içine artifact/tablo sürüm tipi + `data/artifacts/<id>/vNNNN/` yazıcısı | `table.parquet`, `plan.json`, `metadata.json`, `evidence.json` birlikte yazılıyor; yayımlanan v1 bir daha değişmiyor | A03 |
| A05 | Tablo koruma kontrolü | `validation/preserve.py` | `preserve_columns` / `preserve_row_keys` v1→v2→v3 zincirinde hücre bazında kontrol ediliyor; ihlal sonucu `invalid`, sessiz geçiş değil | A04 |
| A06 | Anomali aracı | `analytics/recipes/anomaly_v1` | Yöntem, eşik ve eksik veri etkisi çıktıda görünür; anomali otomatik olarak "hata" veya "sebep" sayılmıyor | A02 |
| A07 | Change detection aracı | `analytics/recipes/change_point_v1` | Kırılma tarihi, yöntem ve hassasiyet raporlanıyor; aynı tarihli olay kendiliğinden neden sayılmıyor | A02 |
| A08 | Tek onaylı L3 recipe | `lagged_association` + assumption guard | Örneklem, durağanlık, gecikme ve çoklu karşılaştırma kontrolleri geçmezse sonuç üretilmiyor; hüküm yalnız `EvidenceGrade` değerlerinden çıkıyor; `causal_claim_proven` yok | A02, A06, A07 |

**A01 donması P şeridinin ön koşuludur.** Primitive adları donmadan planner
yazılırsa iki paket birbirini bekler.

## P — Plan ve orkestrasyon

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| P01 | MIA adapter | `llm/mia.py` (OpenAI uyumlu istemci, tek model, düşük temperature) | Anahtar yalnız ortamdan okunuyor; şema doğrulama + en fazla bir düzeltme turu; geçersiz çıktıda araç çalışmıyor | D03 |
| P02 | Planner | `llm/planner.py` → `AnalysisPlan` | Model yalnız katalog kimliği, izinli işlem adı ve tipli parametre üretiyor; SQL, dosya yolu veya Python üretemiyor; belirsizlikte `clarification_needed` dolduruyor | P01, A01, V07 |
| P03 | Plan doğrulayıcı | `validation/plan.py` → `ValidatedPlanRef` | Yapısal, semantik (stok/akım, birim, frekans, izinli dönüşüm) ve yetki kontrolleri ayrı raporlanıyor; doğrulanan nesne hash'li referansla yürütülüyor | P02, A03 |
| P04 | LangGraph orkestrasyon döngüsü | `orchestration/graph.py` + mevcut faz politikası | LangGraph `StateGraph`, conditional edge, checkpoint ve interrupt ile akışı yürütüyor; mevcut faz muhafızı node/tool yetkilerini uyguluyor; **doğrulama başarısızlığında geri dönüş / yeniden planlama yolu var**; tekrar sayısı sınırlı; her deneme yeni `ExecutionAttempt` | P03 |
| P05 | Tool/script registry | `tools/` tipli kayıt + exact-version dispatch; `docs/SCRIPT_REGISTRY_PLANI.md` standardı | Agent yalnız altı public tool'u görüyor; iç scriptler `ScriptResult` döndürüyor; parametre ve veri precondition'ları handler öncesi doğrulanıyor; kanonik JSON exportu Windows/Linux'ta byte olarak aynı | P04 |
| P06 | Anlatıcı | `llm/narrator.py` | Yalnız `ReportedClaim` ve `VerifiedValue` referanslarıyla metin üretiyor; kendi sayısını yazamıyor; tolerans dışı sayı metinde geçerse çıktı reddediliyor | K01 |

## K — Doğrulama ve kanıt

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| K01 | Verify aracı | `validation/verify.py` → `AnalysisAssertion` listesi | Veri, hesap ve iddia kontrolleri ayrı görünüyor; çalıştırılamayan kontrol `not_testable` diyor, `passed` uydurmuyor | A04, P05 |
| K02 | Kanıt defteri | `evidence/` → `EvidenceBinding`, `Finding` | Recipe sonrası **otomatik** çalışıyor, modelin hatırlamasına bırakılmıyor; her bulgu seri/snapshot/kaynak referansı taşıyor | K01 |
| K03 | Tamamlanma politikası | `completion_blockers` gerçek akışa bağlı | Boş olmayan blocker listesiyle hiçbir run "tamamlandı" diyemiyor; çıkış `inconclusive`, `clarification_required` veya `degraded` olarak görünüyor | K02, P04 |

## W — URL, web ve dış kanıt (paralel şerit)

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| W01 | Güvenli indirici | `web/fetch.py` | Özel/yerel ağ engelli, redirect sonrası adres yeniden doğrulanıyor, boyut/süre/redirect sınırı var, içerik tipi gerçek biçimden tespit ediliyor | D05 |
| W02 | HTML ve Excel çıkarımı | `web/extract/` | Sheet adı, hücre aralığı, çok satırlı başlık ve sayı biçimi korunuyor; kaynak konumu kaydediliyor | W01 |
| W03 | Metin PDF çıkarımı | `web/extract/pdf.py` | Sayfa numarası ve mümkünse hücre konumu kanıta giriyor | W01 |
| W04 | Görsel/taranmış çıkarım | MIA OCR yolu | Okunamayan değer eksik kalıyor; grafikten okunan yaklaşık değer tablodan okunan kesin değer gibi sunulmuyor | W01, D03 |
| W05 | Web search aracı | `web/search.py` | Arama özeti tek başına doğrulama sayılmıyor; kaynak açılıp okunuyor; web kanıtı sayısal veriyle aynı seviyeye konmuyor | W01 |
| W06 | Çelişki senaryosu | XTUMY / XU100 kabul testi | Sistem soru metni ile URL'nin farklı endeksi gösterdiğini tespit ediyor ve yanlış endeksle sonuç üretmeden duruyor | W02, K03 |

Dış kaynaktan çıkan veri doğrulanmadan curated katmana girmez; geçici kaynak
olarak kaydedilir ve aynı kanıt zincirinden geçer.

## U — Arayüz

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| U01 | Arayüz seçimi | Küçük prototip + bir paragraflık karar kaydı | Seçim denemeyle yapıldı; ayrı API/frontend katmanı ihtiyaç kanıtlanmadan eklenmedi | — |
| U02 | Ana ekran | Soru girişi, tablo sürümleri, grafik | v1→v2→v3 sürümleri karşılaştırılabiliyor; grafik tabloyla aynı sürümden üretiliyor | U01, A04 |
| U03 | Plan ve kanıt paneli | "Model ne seçti" / "Python ne hesapladı" ayrımı | Bir grafik noktasından seri, snapshot, dönüşüm ve kaynak dosyaya/sayfaya gidilebiliyor; geçen ve kalan kontroller listeleniyor; tek bir uydurma güven yüzdesi yok | U02, K02 |

## T — Entegrasyon ve teslim

| ID | Görev | Çıktı | Bitti koşulu | Bağımlılık |
|---|---|---|---|---|
| T01 | Kabul seti | 21 soruluk v1 seti + kapsam kilidi + çalıştırıcı | `tests/fixtures/agent_questions_v1.json` içindeki sorular BDDK aylık/haftalık/FinTürk, EVDS, çok turlu konut akışı, 4 URL formatı, analitik araçlar ve belirsizlik sınırlarını kapsıyor; `scope_lock` teslim kapsamını sabitliyor; kaynak, hesap ve tablo koruma her senaryonun iç kontrolü | K03, U03 |
| T02 | Temiz kurulum | Sıfırdan kurulum yolu + sürüm dondurma | Boş makinede aynı snapshot ile aynı sonuç üretiliyor | T01 |
| T03 | Kapsam raporu | `docs/KAPSAM.md` | Alınan / alınamayan / kaynakta olmayan veri ayrı etiketlerle; eksikler gizlenmiyor | V02, V08, D04 |
| T04 | Demo provası | Demo akışı notu + yedek snapshot | Canlı akış internetsiz de gösterilebilecek biçimde açıkça etiketli yedeğe sahip | T02, T03 |

## Kapılar

Kapı = "buradan sonrası anlamlı" noktası. Tarih değil, koşul.

| Kapı | Anlamı | Koşul |
|---|---|---|
| **G1 Gerçek veri** | Artık varsayımla çalışmıyoruz | D01, D02 |
| **G2 Sorgulanabilir veri** | Bir seri kayıtlı CSV snapshot'ından `lakehouse/` ile geliyor ve katalogdan çözülüyor | V05, V06, V07 |
| **G3 Koddan tablo** | 60 aylık tablo doğru birimle koddan üretiliyor | A02, A03, A04 |
| **G4 İlk uçtan uca** | Türkçe soru → plan → doğrulama → araç → tablo | P02–P05 + G3 |
| **G5 Kanıtlı** | Hiçbir sayı kanıtsız ekrana çıkamıyor | K01–K03, P06 |
| **G6 Devam sorusu** | v1→v2→v3 korunarak ilerliyor | A05, V09 + G5 |
| **G7 Tool yüzeyi** | Sunumdaki altı araç birer anlamlı kullanım gösteriyor | A06–A08, W01–W05 |
| **G8 Teslim** | Paket açılıyor ve çalışıyor | T01–T04 |

G4 en geç ulaşılması gereken kapıdır. G4'e varılmadan G7 görevlerine kapasite
kaydırılırsa demo çıkmaz.

## Paralel şeritler ve çakışma kuralı

Dört kişi için dört şerit; kritik yol ikili çalışılır.

| Şerit | Görevler | Kritik yolu bekletir mi? |
|---|---|---|
| Veri ve semantik | D01, D02, D04, V01–V09 | Evet, G2'ye kadar |
| Analitik çekirdek | A01–A08 | Evet, G3'te |
| Plan ve kanıt | D03, P01–P06, K01–K03 | Evet, G4'ten sonra |
| Web ve arayüz | W01–W06, U01–U03 | Hayır |

Çakışma kuralı: `contracts/` donduruldu; değişiklik ekibe duyurulmadan yapılmaz.
A01 (primitive adları) ikinci dondurma noktasıdır.

## Sözleşmedeki bilinen boşluklar

Bunlar yeni görev değil, yukarıdaki görevlerin içinde kapanacak eksiklerdir:

- Artifact/tablo sürümü için tip yok; `AnalysisRunState` yalnız `active_artifact_id`
  taşıyor. Tablo sürekliliği zorunlu gereksinim olduğuna göre bu tip A04'te eklenir.
- Public tool ile iç script ad alanı ve exact `ScriptRef` ayrıldı; discriminated
  spec union, `input_requirements`, registry dispatch ve kanonik export A01/P05
  içinde hâlâ uygulanmalıdır.
- URL'den çıkarılan kayıt için tip yok; W02–W04 ortak bir çıkarım tipi üretmeli,
  aksi halde üç ayrı biçim çıkar.
- `phases.py` yalnız ileri tek adım geçişe izin veriyor; mimari karar ise sınırlı
  yeniden planlamayı öngörüyor. P04 bu çelişkiyi çözmeden retry gerçekçi değil.
- `config/metrics/housing_first_slice.json` ve ingestion varsayılanları
  2021-01–2026-06 / 66 ay olarak tekilleştirildi. D04 yalnız "EVDS tüm seriler"
  kabul tanımının mentordan yazılı gelmesini bekliyor.
- Toplu çekim için retry/backoff/checkpoint yok; "EVDS tüm seriler" gereksinimi
  V01 olmadan karşılanamaz.

## Kapsam dışı

LangGraph'ın çekirdek graph runtime'ı ilk sürümde orkestrasyon için kullanılır.
Mevcut `phases.py` bir yürütme motoru olarak büyütülmez; node ve tool yetkilerini
uygulayan domain politikası olarak korunur. DeepAgents, LangChain'in hazır agent
döngüsü, LangSmith/yönetilen deployment, fine-tuning, çoklu model routing,
mikroservis, serbest Python/SQL agent'ı ve kanıtsız nedensellik iddiası kapsam
dışıdır. Serbest metodoloji tasarlayan açık uçlu L3 kapsam dışıdır; A08 tek
onaylı yoldur.

## Taviz verilmeyecekler

Kapsam daralırsa şunlar daralmaz:

- Gösterilen sayının anlamı ve hesabı doğru olacak (stok/akım, birim, frekans).
- Kaynak dürüstçe gösterilecek; veri eksikliği gizlenmeyecek.
- Model çıktısı kontrolsüz kod olarak çalıştırılmayacak.
- Yetersiz veride sistem `inconclusive` diyebilecek.

Ana konut senaryosunda yanlış seri veya birim varsa, yeni özellikten önce o hata
çözülür.

## Açık riskler

| Risk | Etki | Azaltma |
|---|---|---|
| D01/D02 tıkanırsa | Tüm zincir durur | Elle indirilmiş dosyayla aynı raw sözleşmesine gir; erişim sorununu ayrı görev yap |
| MIA şema zorlaması yoksa (D03) | Planner güvenilirliği düşer | JSON isteme + şema doğrulama + tek düzeltme turu; geçersiz planda araç çalışmaz |
| "EVDS tüm seriler" kapsamı büyükse | Gereksinim eksik kalır | V02 metadata envanterini gözlem indiriminden ayır; T03'te dürüst kapsam raporu |
| A01 geç donarsa | P ve A şeritleri birbirini bekler | A01'i G3'ten önce bitir ve ilan et |
| Kanıt zinciri elle bırakılırsa | G5 hiç kapanmaz | K02 recipe sonrası otomatik çalışır, ayrı adım değildir |

## Mentora sorulacaklar (hâlâ açık)

1. EVDS "tüm veriler" kabul kapsamı nedir: metadata envanteri mi, indirilmiş gözlem mi?
2. `Causality Tool` beklentisi ilişki taraması mı, Granger mı, nedensel etki mi?
3. Demo günü internet ve URL indirme serbest mi?
4. Yetersiz veride kalibre edilmiş `inconclusive` başarılı davranış sayılıyor mu?
5. BIST 100 örneğindeki XTUMY bağlantısında soru metni mi, URL mi esas?

Veri penceresi ekip kararıyla 2021-01–2026-06 / 66 ay olarak kapatıldı; Q01'in
kendi 2021-01–2025-12 / 60 ay filtresi ayrı tutulur.
