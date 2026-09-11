# KKB Hackathon 2026 — Koordinasyon ve mimari karar planı

Hazırlanma: 11 Eylül 2026. Durum: sunum ve resmî teknik kaynaklar incelenerek hazırlanan öneri; çalışan sistem, ölçülmüş benchmark veya tamamlanmış veri temini değildir. Kullanıcının açıklamasına göre ekip, ayırt edici uzmanlığı henüz olmayan, öğrenmeye açık dört ortalama CS öğrencisinden oluşuyor. Günlük kapasite henüz bilinmiyor. İş paketlerinin sorumlu ve inceleyen atamalarını ekip belirleyecek; kişi harfleriyle atama ve aktif süre tahminleri kullanılmayacak.

Güncelleme: Kullanıcı ilk aşamada kusursuz ve tamamen ince ayarı yapılmış sistem beklenmediğini, Kloudeks bulut altyapısının sağlandığını ve son teslimin 20 Eylül gece 12 olduğunu bildirdi. Planlama karşılığı 21 Eylül 2026 00.00, Europe/Istanbul'dur. Önce amaç ve mimari kararları netleştireceğiz; ayrıntılı yol haritası, kişi görevleri, repo ve çalışma kuralları bu kararlardan türetilecek. Aşağıdaki iş paketleri ve tarihler bu yüzden henüz kesin görev ataması değildir. Güncel karar önerileri: [Mimari kararlar](docs/MIMARI_KARARLAR.md).

## 1. Kazanma tezi ve kapsam

Ürün vaadi: Kullanıcı finansal sorusunu sorar; sistem uygun serileri bulur, anlamlarını ve dönemlerini uyumlu hale getirir, hesaplar, devam sorularında tabloyu korur ve her bulguyu kaynak ile hesaplama izine bağlar. Veri yetersizse veya kaynak soruyla uyuşmuyorsa bunu açıklar.

Birinciliği destekleyen önerilen fark: yeni soruya genellenebilme + finansal veri doğruluğu + izlenebilir sonuç + kesintisiz canlı demo. Sunumda puan ağırlıkları bulunmuyor; bu öncelikler resmî jüri puanlaması değildir.

Sunumun 7–13. sayfalarından gereksinimler:

| Gereksinim | Teslim kanıtı |
|---|---|
| BDDK haftalık, aylık ve FinTürk verileri | Kaynak bazında veri envanteri, kapsama raporu, ham dosya manifesti |
| EVDS serilerindeki tüm veriler | Tüm seri kataloğu, temin durumu ve eksiklerin nedenleri; kapsamın mentorla yazılı teyidi |
| Ocak 2021–Haziran 2026 | Aylık seriler için en çok 66 aylık pencere; kaynakta bulunmayan dönemler ayrıca açıklanır |
| Frekans, birim ve kümülatif veri düzenlemesi | Seri bazlı semantik kurallar ve kontrol örnekleri |
| Doğal dil, tool seçimi, çok adımlı analiz | Plan, araç çağrıları, sonuç ve gerektiğinde yeniden planlama izi |
| Lakehouse, web search, URL, anomali, causality, change detection | Her aracın gerçek uçtan uca kabul senaryosu |
| PDF, Excel, resim, metin içeren yeni URL | Daha önce kullanılmamış kaynaklarla format bazlı testler |
| Tabloyu bozmadan devam soruları | Tablo kimliği, sürüm geçmişi, değişmeyen hücre kontrolleri |
| Kaynak, kanıt, doğrulama, grafik/tablo/rapor | Sonuçtan kaynağa ve dönüşüme açılabilen kanıt kaydı |

Sunumun 11. sayfasındaki 2021–2025 / 60 ay, örnek analiz penceresidir; genel veri kapsamının yerine geçmez. 12. sayfadaki örnek grafik ipotekli satışların toplam satışlara oranını da içerir. Grafik çıktısı referans görseldir; üzerindeki sayılar bağımsız doğrulanmış test cevabı değildir.

Sunum takvimi: online çalışma 7–20 Eylül; ilk 10 takım 5 Ekim; final 17 Ekim. Kullanıcının verdiği teslim sınırı 20 Eylül gün sonu / 21 Eylül 00.00 (Türkiye saati). Takım içi önerilen teslim hedefi 20 Eylül 20.00; kalan dört saat gönderim ve son sorunlar için tampon. Teslim formatı ve sonrasında izin verilen değişiklikler henüz bilinmiyor.

## 2. Başlangıç yaklaşımına eleştiriler

1. Ham veriyi temizlenmiş veriyle karıştırmayacağız. Ham katman orijinal yanıt/dosya ve kaynak metadata'sıdır; düzeltmeler yeni katmana yazılır.
2. Temizliği her soruda tekrar yapmayacağız. Temel normalizasyon bir kez ve sürümlü yapılır; soruya özgü filtre, birleştirme ve analitik dönüşümler sorgu zamanındadır.
3. SELECT ile başlamak güvenlik sınırı değildir. DuckDB sorguları dosya ve ağ yeteneklerine erişebilir. İzinli işlemlerden derlenen sorgu, kayıtlı veri kimlikleri, parametreli değerler, kaynak limitleri ve izole yürütme gerekir.
4. Intent/datasets/filters iyi başlangıçtır; çok adımlı sorular için işlemler, bağımlılıklar, frekans, birim, tablo sürümü ve çıktı şartları da gerekir.
5. Metadata ve LanceDB, veri keşfine yardım eder; sayısal doğruluğu veya nedenselliği kanıtlamaz. Benzerlik skoru doğruluk olasılığı değildir.
6. LLM maliyetini tek başına optimize etmeyeceğiz. Başarılı ve doğrulanmış yanıt başına maliyet, gecikme ve hata oranını birlikte ölçeceğiz.
7. Tüm verilerin tamamlanmasını bekleyip arayüz ve analize geçmeyeceğiz. Küçük bir gerçek veri dilimiyle uçtan uca akış kurulurken veri kapsamı büyüyecek.

## 3. Veri mimarisi ve sözleşmesi

### Önerilen katmanlar

| Katman | İçerik | Ana kural |
|---|---|---|
| Raw / bronze | Orijinal JSON, XLSX/XLS, PDF, HTML, görüntü; çekim manifesti | Üzerine yazma yok; içerik hash'i ve çekim zamanı var |
| Normalized / silver | Kaynağın özgün frekansında, tipleri ve birimleri açıklanmış gözlemler | Bilinmeyen semantik karantinaya alınır; eksik veri sıfır yapılmaz |
| Curated / gold | Onaylı metrikler ve hizalama kurallarıyla analiz görünümleri | Her türetilmiş alanın formülü ve girdileri izlenir |
| Analysis artifacts | Soruya özel tablo sürümleri, grafik verileri, rapor ve tool sonuçları | Aynı snapshot ve planla yeniden üretilebilir |
| Catalog / evidence | Seri sözlüğü, kaynaklar, kalite, dönüşüm ve kanıt ilişkileri | Veri seçimi ile doğrulama kayıtları ayrı tutulur |

İlk sürüm için öneri: Parquet + DuckDB + Python; oturum ve görev metadata'sı için SQLite. Pandas, kaynak tablolarını normalize etmek ve küçük analitik sonuçları işlemek için kullanılır. Büyük veri her soruda pandas'a yüklenmez. DuckDB filtreleme, birleştirme, toplulaştırma ve pencere işlemlerini yürütür. Parquet okuma ve sorgu optimizasyonu DuckDB'nin belgelenmiş yetenekleridir: [DuckDB Parquet](https://duckdb.org/docs/stable/data/parquet/overview).

Bu yapı, hackathon için hafif lakehouse yaklaşımıdır. Sadece Parquet dosyaları kurumsal lakehouse'un transaction, çoklu yazar veya time-travel özelliklerini otomatik sağlamaz. Değişmez snapshot manifestleri ve tek ingestion yazarıyla sürümleri yöneteceğiz. Analiz worker'ı yalnız onaylı snapshot'ı okuyacak. Mentor belirli bir tablo formatını zorunlu tutarsa veya ölçülen ihtiyaç doğarsa DuckLake/Iceberg/Delta kararı yeniden açılır.

Minimum kayıtlar:

- `series_catalog`: kaynak, gerçek seri kodu, ad/açıklama, konu, özgün frekans, birim, ölçek, para birimi, coğrafya, sektör/banka grubu, stok/akım/endeks/oran, kümülatif tür, mevsimsellik, kapsam başlangıç/bitişi, izinli dönüşümler, metadata sürümü.
- `observations`: seri ve boyut kimlikleri, dönem başlangıcı/bitişi, gözlem tarihi, değer, kaynak snapshot'ı, kalite işaretleri; varsa yayımlanma/revizyon tarihi.
- `source_manifest`: URL/istek parametreleri, çekim zamanı, HTTP sonucu, içerik hash'i, dosya konumu, parser sürümü, satır sayısı. API anahtarı loglanmaz.
- `coverage`: beklenen/yayımlanmış dönemler, alınan dönemler, başarısız çekimler, kaynakta olmayanlar, semantik onay durumu.
- `evidence`: sonuç id'si → seri/gözlem veya belge sayfa/hücre/bölgesi → dönüşüm → hesaplama ve doğrulama sonucu.

Seri kodları bu planda uydurulmamıştır. İsimden kod seçimi gerçek katalog ve kaynak metaverisiyle yapılacaktır.

### Temin stratejisi

1. BDDK üç veri ailesini ve EVDS tam seri kataloğunu envantere al. Kapsamı ve özgün frekansları ölç.
2. Her kaynaktan gerçek bir örnek çek: erişim, kimlik doğrulama, yanıt biçimi, satır sayısı ve ayrıştırma doğrulansın.
3. Kaynak/grup/tarih parçası bazlı sürdürülebilir indirme yap. Checkpoint, tekrar deneme, artan bekleme, hız sınırı ve hash ile idempotency sağla.
4. Ana demo serilerini önce uçtan uca kullanılabilir hale getir; tam kapsam indirmesi paralel ekip işi olarak sürsün.
5. Beklenen ile alınan kapsamı raporla. Başarısız çekim, henüz başlamamış seri ve gerçek eksik gözlem aynı etiket olmasın.
6. Normalizasyon sonrası şema, duplicate, birim, toplam ve örnek hücre kontrolleri uygula. Başarısız veri gold katmanına çıkmasın.

EVDS3 resmî açıklaması REST erişimini anlatıyor; bu incelemede kimlik doğrulamalı çekim yapılmadı. Eski EVDS2 servis adresleri EVDS3'e otomatik uyumlu varsayılmamalı. İlk günün çıkışı çalışan tek seri çekimi ve sonra katalog/grup çekimidir. [EVDS hakkında](https://evds3.tcmb.gov.tr/hakkinda), [TCMB servis kılavuzu — EVDS2 alan adında](https://evds2.tcmb.gov.tr/help/videos/EVDS_Web_Servis_Kullanim_Kilavuzu.pdf).

### Finansal doğrulukta kritik kurallar

| Veri anlamı | Yapılacak işlem | Kaçınılacak hata |
|---|---|---|
| Stok: dönem sonu bakiye | Uygun dönem sonu gözlemini kullan; gözlem tarihini göster | Aylık stokları toplayıp yıllık kredi hacmi demek |
| Akım: dönem boyunca gerçekleşen miktar | Çakışmayan dönemleri topla | Stok farkını yeni kullandırılmış kredi diye sunmak |
| Yıl içi kümülatif akım | Aynı yıl içinde ardışık fark; ilk dönem için kapsam kuralı | Aralık–ocak farkını normal aylık hareket saymak |
| Başlangıçtan kümülatif ölçü | Metadata onaylıysa ardışık fark ve reset/revizyon kontrolü | Sürekli artan her seriyi otomatik farklamak |
| Faiz/oran | Tanıma göre dönem sonu veya uygun ağırlıklandırma | Haftalık oranların basit ortalamasına aylık ağırlıklı oran demek |
| Endeks | Baz değişimi ve metodoloji sürekliliğini kontrol et | Farklı bazlı serileri doğrudan birleştirmek |
| Eksik gözlem | Eksikliği ve etkisini göster; gerekiyorsa analizi durdur | Sıfır doldurmak veya interpolasyonu gözlem gibi göstermek |

BDDK konut kredisi bakiyesi, seçilen serinin tanımına göre mevcut kredi stokunu gösterebilir; bunu o ay verilen yeni krediler gibi yorumlamamak gerekir. TCMB haftalık kredi faizleri akım ve ağırlıklı ortalama olarak yayımlanıyor; doğru seri ve aylıklaştırma yöntemi ayrıca seçilmeli. [TCMB kredi faizleri](https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB%2BTR/Main%2BMenu/Istatistikler/Faiz%2BIstatistikleri/Haftalik/Kredi%2BFaiz%2BOranlari/).

FinTürk'ün bütün tarihini baştan aylık varsaymayacağız. Resmî metaveride tanım ve dönemsellik alanları farklı frekans ifadeleri içeriyor. Seri/tarih bazında fiilî yayım takvimi kontrol edilecek; çeyreklik veriden sahte aylık gözlem üretilmeyecek. [BDDK FinTürk metaverisi](https://www.bddk.org.tr/BultenDosyalari/Home/Index/Finturk-MetaVeri).

Enflasyondan arındırma: `reel_t = nominal_t × TÜFE_baz / TÜFE_t`. Baz ay ve endeks açıkça belirtilir. Yıllık enflasyon yüzdesine bölünmez. Faiz sütunu ayrıca istenmedikçe değiştirilmez. TÜFE ile reel kredi, konut fiyatları karşısında satın alma gücüyle aynı kavram değildir.

Haftalık ve aylık serilerin hizalamasında gözlem dönemi ile yayımlanma tarihi ayrılır. Tarihsel bilgi setiyle yapılan analizlerde gelecekte açıklanan veriler geçmişte biliniyormuş gibi kullanılmaz. İlk ayın değişimini hesaplamak için önceki dönem gerekiyorsa pencere öncesi yardımcı veri açıkça etiketlenir; bulunamazsa ilk değişim boş bırakılır.

## 4. Agent ve araç mimarisi

Akış: kullanıcı + aktif tablo → katalogda aday keşfi → LLM yapılandırılmış plan → şema/semantik/yetki kontrolü → güvenli tool yürütme → sayısal ve kaynak doğrulaması → sınırlı yeniden planlama veya açıklama → sürümlü tablo, grafik, kanıtlı anlatım.

Agentic özellik, kaç ayrı LLM agent'ı çalıştırdığımızla ölçülmez. Araç sonucunu inceleyebilme, sonraki adımı seçme, birleştirme ve yetersiz kanıtta durabilme yeterince belirgin olmalı. İlk sürüm tek orchestrator ve adım/tekrar sınırları olan durum makinesiyle kurulabilir.

### Plan sözleşmesi

`intent`, `dataset_ids`, `filters` alanlarına ek olarak:

- `base_artifact_id`, `base_version`: hangi tabloyu sürdürüyoruz?
- `steps`: keşif, seçme, frekans dönüştürme, join, türetme, analiz, kanıt toplama, render; her adımın önceki çıktı referansları.
- `frequency_policy`, `unit_policy`, `date_range`, `join_keys`, `join_cardinality`.
- `preserve_columns`, `preserve_row_keys`, `output_spec`.
- `assumptions`, `required_checks`, `clarification_needed`.

LLM özgür SQL, Python, dosya yolu veya rastgele ifade göndermez. Dataset, kolon, operatör ve dönüşümler kayıtlı kimliklerden seçilir. Python doğrulanmış planı parametreli sorgu ve güvenilir fonksiyonlara derler. Böylece yalnız birkaç hazır soru destekleyen dar şablonlara da sıkışılmaz; izinli işlemler birleştirilebilir.

### Araçların sorumlulukları

| Araç | Girdi → çıktı | Kabul koşulu |
|---|---|---|
| Lakehouse | Katalog araması / yapılandırılmış işlemler → dataset veya tablo artifact'ı | Doğru semantik, kontrollü join, snapshot ve kaynak izi |
| Web Search | İddia, tarih aralığı, kaynak tercihi → aday kanıtlar | Tam kaynak okunur; arama özeti tek başına doğrulama değildir |
| Web URL | URL + beklenen içerik/alanlar → belge ve çıkarılmış veri | Format algılanır; sayfa, hücre veya görüntü bölgesi korunur |
| Anomaly | Dataset + yöntem parametreleri → aday anomaliler | Eksik veri ve mevsimsellik etkisi ayrılır; yöntem/eşik gösterilir |
| Change Detection | Dataset + minimum segment/ceza → kırılma adayları | Kırılma tarihi, yöntem ve hassasiyet açıklanır |
| Causality | Hizalanmış seriler + hipotez/gecikme → test ve sınırlar | Örneklem/varsayım kontrolleri geçmezse sonuç üretilmez |
| Verify | Plan + girdiler + sonuçlar + kanıtlar → kontrol raporu | Sayısal, semantik ve kaynak kontrolleri ayrı görünür |

Her tool sonucu ortak zarf taşır: `status`, `artifact_id`, `sources`, `warnings`, `metrics`, `error_code`, `retryable`. Büyük tablolar LLM bağlamına doldurulmaz; schema, kısa özet ve artifact referansı verilir.

### URL pipeline'ı

İndir → içerik tipini doğrula → gerekiyorsa ilgili dosya bağlantısını keşfet → parse et → şema/alan çıkar → kalite kontrolü → geçici kaynak kaydı → analiz.

- HTML: ilgili metin ve tablolar; JavaScript gerektiren sayfada sınırlandırılmış tarayıcı fallback'i.
- XLSX/XLS: sheet adı, hücre aralığı, çok satırlı başlık, birleşik hücre ve sayı biçimi.
- Metin PDF: tablo/metin çıkarımı, sayfa ve mümkünse hücre koordinatı.
- Taranmış PDF/resim: OCR; düşük kalite veya karmaşık yerleşimde vision modeli. Okunamayan değer eksik kalır.
- Grafikten çıkarılan yaklaşık değer, tablodan okunan kesin değer gibi sunulmaz.

Web içeriği veri olarak ele alınır; içindeki talimatlar çalıştırılmaz. URL worker'ı özel/yerel ağlara erişmez; redirect sonrası adres tekrar doğrulanır. Dosya boyutu, süre ve yönlendirme sınırı vardır. Makrolar çalıştırılmaz. Kaynak erişilemiyorsa canlı başarı iddia edilmez; kullanılan cache varsa zamanı görünür.

Sunumda BIST 100 denirken verilen URL XTUMY'ye aittir. [XTUMY](https://www.borsaistanbul.com/endeks/xtumy) ve [XU100](https://www.borsaistanbul.com/endeks/xu100) resmî sayfaları farklı endeksleri gösteriyor. Sistem bunu tespit etmeli, çelişkiyi göstermeli ve doğru hedef netleşmeden yanlış endeks sonucu üretmemelidir.

### LLM ve metadata politikası

LLM: Türkçe soruyu yorumlama, adaylar arasında semantik seçim, çok adımlı plan, gerektiğinde OCR/vision desteği, doğrulanmış bulguların anlatımı. Kod: sayılar, join, filtre, dönüşüm, istatistik ve sayısal denetim.

Katalog önce tam seri adı/kodu, eşanlamlılar ve metadata filtreleriyle aranır. LanceDB, katalog/paragraf keşfinin ölçülen başarısını artırırsa eklenir; observations tablosunun veya doğrulamanın yerine geçmez. [LanceDB metadata filtreleme](https://docs.lancedb.com/search/filtering).

Başlangıçta bir güvenilir modelle referans kalite ölçülür. Daha ucuz model aynı gizli testlerde karşılaştırılır. Sadece parse başarı oranına bakılmaz; doğru seri, doğru frekans, devam sorusu, URL çıkarımı ve açıklama hataları birlikte değerlendirilir. Gerektiğinde güçlü modele yükseltme, izinli adımlar ve sınırlı yeniden deneme uygulanır. Model adı, fiyat veya başarı iddiası bu aşamada sabitlenmez.

Sağlanan Kloudeks altyapısı öncelikli erişim yoludur. Kullanıcı bazı OpenAI modellerine ve hatırladığı kadarıyla Qwen 9B/27B modellere erişimden söz etti; tam model kimlikleri, API protokolü, kota, vision ve tool/JSON schema desteği doğrulanmadı. Bu adlar doğrulanmış model envanteri değildir. Hazır inference API'si varsa model sunucusu kurmak başlangıç kapsamına alınmaz. Yalnız GPU/VM sağlandıysa serving işi ayrı kapasite ve erişim kararı gerektirir. Model sağlayıcısı uygulamadan küçük bir adapter ile ayrılır; ilk sürümde tek ana model kullanımı önerilir. Otomatik çoklu model yönlendirme ihtiyaç kanıtlanırsa eklenir.

DuckDB worker'ında read-only bağlantı tek başına yeterli kabul edilmez. Güvenilir katalogla derlenmiş sorgular, gerekli dosyalara dar erişim, kapalı ağ, sınırlı CPU/RAM/süre ve uzantı kontrolü uygulanır. Parquet'e erişim ihtiyacı ile dış erişim ayarları birlikte tasarlanır. [DuckDB güvenlik modeli](https://duckdb.org/docs/current/operations_manual/securing_duckdb/overview).

## 5. Analiz ve doğrulama standardı

Başlangıç yöntem önerileri: anomali için trend/mevsimsellik sonrası robust sapma; değişim noktaları için PELT; ilişki için dönüşümü uygun serilerde korelasyon/gecikme, şartları uygunsa sınırlı Granger testi. Yöntem seçimi temsilî gerçek ve sentetik serilerle kontrol edilecek. [ruptures](https://centre-borelli.github.io/ruptures-docs/), [statsmodels Granger](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.grangercausalitytests.html).

Granger sonucu yapısal ekonomik nedensellik kanıtı değildir. 60 aylık veride çok değişken ve çok gecikmeli modelleri kontrolsüz denemeyeceğiz. Durağanlık, trend, örneklem, gecikme, çoklu karşılaştırma ve alternatif açıklamalar değerlendirilecek. Fiyat artışı ile kredi ilişkisi için sistem hipotez önerebilir; yalnız korelasyondan kesin sebep üretmez.

Üç ayrı doğrulama:

1. Veri: doğru seri/birim/dönem, unique anahtar, kaynakta örnek hücre mutabakatı, kapsam, yayımlanma/revizyon ve join satır sayısı.
2. Hesap: kontrol toplamları, formül invariants, dönüşüm öncesi/sonrası ilişkiler; kritik demo değerlerini ayrı referans hesapla karşılaştırma.
3. İddia: her sayısal cümle sonucu gösterir; bağlamsal açıklama kaynak ve tarih taşır; çıkarım ile doğrudan kanıt ayrılır. İkinci LLM görüşü tek doğrulama değildir.

Kanıt paneli önerisi: kullanılan seri tanımı, birim/frekans, snapshot, dönüşüm formülü, örneklem sayısı, kaynak sayfa/hücresi, geçen ve kalmış kontroller. Kalibre edilmemiş tek bir “%98 güven” göstergesi kullanılmaz.

### Tablo sürekliliği

v1: 60 aylık nominal konut kredisi + faiz. v2: aynı satır anahtarları ve sıra; sadece kredi değerleri seçilen baz ay fiyatlarına dönüştürülür, faiz değişmez. Görünür birim etiketi reel hale güncellenir, nominal v1 saklanır. v3: önceki hücreler korunur, KFE yeni sütun olarak left join ile eklenir; eksik ay satır düşürmez. Anlatıcı her adımda geçerli sürümü kullanır.

## 6. Dört kişilik ekip için geniş iş paketleri

İlk uygulama diliminin ayrıntılı görevleri: [İlk 48 saat panosu ve görev föyleri](docs/tasks/README.md). Kullanıcı bu planın hazırlanmasını istedi; uygulama henüz başlamadı. İlk dilim çalışan bir uçtan uca akışa odaklanır; aktif süre tahmini veya kişi başı çalışma sınırı içermez; aşağıdaki geniş iş paketlerinin tümünü 48 saatte bitirme hedefi değildir.

Her paket tek sorumlu ve ikinci bir gözden geçiren taşır. Her alt görev somut çıktı ve kabul koşulu taşımalı. Sorumlu ve inceleyen atamalarını ekip yapar.

| Paket | Sorumlu / gözden geçiren | Çıktı ve bitti koşulu | Bağımlılık |
|---|---|---|---|
| WP0 — Gereksinimler ve kabul seti | — | Sunum maddeleri testlerle eşleşir, mentor soruları ve karar kaydı hazır | Yok |
| WP1 — Temin ve kapsam | — | BDDK aileleri + EVDS kataloğu, devam edebilir ingestion, raw manifest, açık eksik listesi | Erişim bilgileri |
| WP2 — Semantik ve lakehouse | — | Seri sözlüğü, normalized Parquet, snapshot, izinli metrikler; stok/akım kontrolleri | WP1 örnek verisi |
| WP3 — Analitik ve doğrulama | — | Reel dönüşüm, hizalama, üç analiz aracı, referans hesaplar ve kanıt kontrolleri | WP2 sözleşmesi |
| WP4 — Agent ve tablo durumu | — | Plan şeması, compiler, tool registry, sınırlı retry, artifact sürümleri | WP0 ve örnek tool çıktıları |
| WP5 — URL ve web kanıtı | — | Dört formatlı extraction, sayfa/hücre izi, search, çelişki/erişim hataları | Tool çıktı sözleşmesi |
| WP6 — Ürün ve demo | — | Chat + tablo/grafik + kanıt paneli, indirme, canlı durum ve hata sunumu | WP4+WP5 |
| WP7 — Entegrasyon ve teslim | — | Gizli senaryolar, tekrarlanabilir kurulum, sürüm sabitleme, demo ve teslim paketi | Her gün artımlı |

Arayüz ilk aşamada minimum tutulur. Veri, analitik, agent ve URL/arayüz işlerinin sahipliğini ekip belirler. Bağımsız işler paralel ilerler; ortak sözleşme ve küçük örnekler erken paylaşılır. Ana kural: her gün çalışan birleşik ürün.

### Öğrenme ve uygulama düzeni

İkili çalışma ve gözden geçirme eşleşmelerini ekip belirler. Dört kişinin her teknolojiyi derinlemesine öğrenmesi beklenmez. Öğrenme, hedefli okuma ve küçük çalışan örnekle ilerler; engeller erken görünür edilir. Kişi başı çalışma süresi veya sabit zaman bütçesi atanmaz.

| Çalışma alanı | İlk öğrenme odağı | İlk çalışan çıktı | Kontrol |
|---|---|---|---|
| Veri | HTTP/API, dosya saklama, pandas temel temizliği | Resmî veri örneği + orijinal dosya + manifest | Kaynaktan örnek hücre mutabakatı |
| Analitik | Veri anlamı, DuckDB join, birim/frekans ve dönüşümler | İki serinin hizalandığı tablo ve reel dönüşüm | Tarih, birim ve hesap kontrolü |
| Agent/backend | Ortak şema, yapılandırılmış model çıktısı, tool çağrısı | Türkçe soru → izinli plan → gerçek tool | Bozuk plan ve devam sorusu kontrolü |
| URL/arayüz | Sade ekran ve belge çıkarımı | Kaynaklı sonuç ve format denemeleri | Tool sözleşmesi ve hata kontrolü |

Dört formatın tamamının ilk dilimde bitmesi beklenmiyor; her formatın zorluğu erken ölçülerek iş paylaştırılır. OCR/vision ihtiyacı ilgili görevlerde koordine edilir. İstatistik yorumları gerektiğinde mentorla kontrol edilir.

Öğrenci ekibi için varsayılan uygulama biçimi: tek Python deposu, ortak şemalar, sade Python arayüzü ve modüllere ayrılmış backend. Ayrı frontend framework veya çok servisli dağıtım ancak ekip zaten biliyorsa seçilir. UI öğrenimi, veri doğruluğunun önüne geçmez. Somut UI kütüphanesi ilk küçük prototipten sonra seçilir.

İlk 48 saatin başarı ölçüsü tüm platformun bitmesi değil: gerçek kaynak verisiyle bir soru-cevap akışı, bir devam sorusu, kaynağa dönülebilen bir sayı ve dört URL formatının bilinen engelleridir. Bu gerçekleşmezse görsel detaylar ve ek algoritmalar azaltılır; sunumun zorunlu veri/araç kapsamı sessizce düşürülmez. Kapasite yetmiyorsa durum erken mentorla paylaşılır.

## 7. Yol haritası ve karar kapıları

Tarihler önerilen iş sırasıdır; dört kişinin kapasitesi bilinmediği için süre garantisi değildir. Kesinleşecek mimari kararlara göre yeniden takvimlenecek; resmî teslim sınırı kullanıcının beyanıyla 21 Eylül 00.00, takım içi önerilen hedef 20 Eylül 20.00'dır.

| Tarih | Hedef | Geçiş koşulu |
|---|---|---|
| 11 Eylül | Kapsam/erişim riski, kaynak örnekleri, tool ve veri sözleşmesi | Gerçek BDDK ve EVDS örneği; mentor soruları hazır; seri seçimi kayıtlı |
| 12–13 Eylül | Konut senaryosu ilk uçtan uca dilim; tam temin sürer; dört URL formatının ilk örnekleri | Soru → plan → gerçek veri → tablo/grafik → kaynak; tablo devamı iskeleti |
| 14–15 Eylül | Üç aşamalı konut akışı, kapsam genişletme, URL verisinin analize girmesi | 60 satır ve değişmeyen kolon kontrolleri; dört formatın gerçek çıkarımı |
| 16–17 Eylül | Anomali, kırılma, causality ve bağımsız doğrulama entegrasyonu | Her tool'un anlamlı uçtan uca testi; varsayım bozulduğunda doğru durma |
| 18 Eylül | Görülmemiş soru/URL, hata senaryoları, kalite ve gecikme ölçümü | Kritik hatalar listesi; yeni özellik yerine düzeltme |
| 19 Eylül | Teslim sürümü dondurma, temiz kurulum, demo provası | Aynı veri snapshot'ıyla tekrar üretim; teslim materyalleri |
| 20 Eylül | Son kontroller; önerilen 20.00 takım içi hedefinde teslim | Bilinen kapsam eksikleri dürüstçe kayıtlı; paket açılıyor ve çalışıyor; son sınır 21 Eylül 00.00 |
| 21 Eylül–4 Ekim | İzin verilen ölçüde dayanıklılık ve genelleme geliştirmeleri | Yarışma kurallarıyla uyumlu sürüm takibi |
| 5–16 Ekim | Finale seçilirse final senaryoları ve jüri provası | Süreye uygun demo ve teknik sorulara kanıtlı yanıt |
| 17 Ekim | Final | Canlı çalışma + açıkça etiketli yedek kayıt/snapshot |

Günlük ritim: kısa engel toplantısı; gün sonunda entegre ürün demosu; başarısız kabul testleri önce çözülür. İlerleme dosya/satır sayısıyla değil geçen senaryoyla raporlanır. Her mimari karar: problem, alternatif, seçimin gerekçesi, ölçüm ve yeniden açma koşulu içerir.

İlk gün mentor yanıtı beklerken erişim örnekleri, şema ve konut akışı ilerler. Tam veri kapsamını azaltmak takımın sessiz kararı olamaz; değişiklik gerekiyorsa organizatör teyidi ve açık teslim notu gerekir.

## 8. Kalite kapıları ve demo tasarımı

Bunlar önerilen takım standartlarıdır; resmî jüri ölçütleri veya elde edilmiş sonuçlar değildir. Kullanıcının ilk aşama beklentisiyle, teslim için çekirdek kontroller ve sonraki olgunlaştırma hedefleri ayrılmıştır. Kusursuz genelleme, model eğitimi veya kurumsal ölçekte işletim ilk aşama koşulu değildir.

- Kritik konut akışında doğru seri, sayı, birim ve tablo koruma kontrollerinin tamamı geçmeli.
- Her yayımlanan sayısal bulgu kaynak + snapshot + dönüşüm + sonuç hücresine bağlanmalı.
- İlk kabul listesi 12 anlamlı senaryoyla başlayacak: 1 çok adımlı konut akışı, 2 farklı veri/semantik sorusu, 4 URL formatı, 3 analitik araç, 2 belirsizlik/erişim hatası. Kaynak kaydı, doğru hesap ve tablo koruma bu senaryoların iç kontrolleridir; web search bir analitik senaryoya bağlanır.
- Gösterilen kritik hesap ve değişmemesi gereken tablo alanları referansla uyuşmalı. Diğer başarısızlıklar gizlenmez; bilinen sınırlar olarak kaydedilir. Desteklenmeyen durumda geçerli ret veya açıklama isteme uygun davranıştır.
- Ayrı 40 senaryolu geniş test havuzu sonraki olgunlaştırma hedefidir; ilk aşama için zorunlu bürokrasi oluşturmaz. Görülmemiş soru ve kaynaklar küçük kabul listesine de katılır.
- İlk aşamada süreler ölçülüp kaydedilir, uzun işlemler görünür durum ve timeout taşır. Önceki p95 ve yüzde başarı hedefleri altyapı bilinmeden teslim kapısı yapılmaz. Kloudeks sınırları ve gerçek ölçümden sonra kullanıcı deneyimi hedefleri belirlenecek.
- Başarılı doğrulanmış yanıt başına maliyet; medyan/p95 gecikme; seri seçimi hatası; sayısal hata; ret/açıklama isteme oranı birlikte izlenir.

Önerilen demo sırası, ayrılan sunum süresi öğrenilince sıkıştırılacak:

1. İş sorusu: faiz düşüşleriyle kredi hareketini incele; doğru seri, birim ve 60 ayı göster.
2. Aynı tabloyu reel hale getir; sonra KFE ekle; değişmeyen alanları görünür biçimde koru.
3. Bir anomali veya kırılma bulgusunun hesap ve kaynak izini aç; sebeple ilişkiyi karıştırma.
4. Yeni URL'den veri çıkarıp analize ekle; kaynak sayfa/hücresine git.
5. Çelişkili endeks veya yetersiz veri örneğinde sistemin yanlış cevap üretmeden durduğunu göster.

Konuta ek olarak mevduat/kredi ve il bazlı FinTürk için görülmemiş varyantlar hazırlanır. Konut başarılı diye sadece bu soruya özel bir sistem kurulmaz.

Bu aşamada kapsam dışında: model eğitimi/fine-tuning, serbest Python/SQL agent'ı, kanıtsız ekonomik nedensellik iddiası, dağıtık altyapı, gereksiz mikroservisler ve doğruluk ölçülmeden model maliyet optimizasyonu. Bunlar ancak zorunlu kapsam geçildikten sonra yeniden değerlendirilir.

## 9. İlk netleştirilecek konular

Organizatör/mentor soruları; henüz kimseye gönderilmedi:

1. EVDS “tüm veriler” tüm katalogdaki seriler mi; fiziksel indirme ve analiz hazır olma bakımından kabul edilen kapsam nedir? Ortak veri veya kota desteği var mı?
2. FinTürk'ün farklı tarih/frekansları için özgün yayım frekansını korumak kabul ölçütü mü?
3. Belirli lakehouse motoru/tablo formatı veya belirli agent framework şartı var mı?
4. Resmî puan ağırlıkları, demo süresi ve beklenen çıktı/teslim formatı nedir? Son saat kullanıcı tarafından 20 Eylül gece 12 olarak bildirildi.
5. Finalde internet, model API'ları ve kimlik doğrulamalı veri erişimi nasıl sağlanacak?
6. 20 Eylül sonrası değişiklikler ve final sürümüne geçiş kuralları nedir?
7. BIST 100 örneğindeki XTUMY bağlantısında soru metni mi, verilen URL mi esas alınmalı?

Ekip içi eksikler: mevcut kod/veri, EVDS erişimi, Kloudeks teknik dokümanı ve kaynak sınırları, tam model kimlikleri ve kota. Bulut altyapısı sağlandığı kullanıcı tarafından bildirildi; GPU/VM ile hazır model API'si ayrımı henüz bilinmiyor. Ekip profili dört öğrenmeye açık CS öğrencisi olarak işlendi. Eksik bilgilerle öncelik ve bağımlılıklar güncellenir; sorumlu ve inceleyen atamalarını ekip belirler.

Kaynak sunum: `KKB Hackathon 2026 Kick Off Sunum_07092026_FİNAL-1-16.pdf`, özellikle s.7–13 ve s.16. Web kaynakları 11 Eylül 2026'da incelendi. Bu belge planlama çıktısıdır; ingest, test ve demo çalışmaları henüz yapılmamıştır.
