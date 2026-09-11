# İlk 48 saat — görev panosu

Durum: plan hazır; görevler henüz uygulanmadı. Başlangıç zamanı ekip tarafından belirlenecek. Sorumlu ve gözden geçiren atamalarını ekip belirleyecek.

## Ortak amaç

48 saat sonunda gerçek BDDK ve EVDS verileriyle konut kredisi/faiz tablosu üreten, devam sorusunda kredi tutarını reel hale getirirken tabloyu koruyan ve kaynağı gösteren ilk uçtan uca akış. Ek olarak bir gerçek URL çıkarımı çalışacak; HTML, Excel, PDF ve resim için kalan engeller bilinecek.

Bu ilk dilim, 20 Eylül tesliminin bütün kapsamı değildir. Genel veri penceresi Ocak 2021–Haziran 2026; ana örnek ekranı Ocak 2021–Aralık 2025 / 60 aylık takvimdir. Eksik veriyle 60 takvim satırı üretmek, 60 ay verinin tamamlandığı anlamına gelmez.

Görevlerde kişi başı çalışma saati, aktif süre tahmini veya sabit iş yükü sınırı yoktur. Ekip ilk 48 saat içinde mümkün olduğunca ilerlemeyi hedefler; çalışma dağılımını kendisi belirler. Öncelik sırası bağımlılıklara ve çalışan çıktılara göre yönetilir. Gerçek veri/model ve doğru hesap kabulü korunur; tamamlanmayan işler açıkça raporlanır.

## Sorumluluklar ve tek durum kaynağı

| ID | Sorumlu | Görev föyü | Ön koşul | Durum | Kanıt / engel |
|---|---|---|---|---|---|
| TASK-001 | — | [Gerçek kaynak erişimi](TASK-001.md) | Açılış | Hazır | — |
| TASK-002 | — | [Üç seri normalizasyonu](TASK-002.md) | 001 + 004 | Bekliyor | — |
| TASK-003 | — | [Veri kapsamı ve temin planı](TASK-003.md) | 001 + 002 bulguları | Bekliyor | — |
| TASK-004 | — | [Ortak sözleşme](TASK-004.md) | Açılış | Hazır | — |
| TASK-005 | — | [Kredi/faiz tablosu](TASK-005.md) | 004 + 002 örneği | Bekliyor | — |
| TASK-006 | — | [Reel dönüşüm ve kontrol](TASK-006.md) | 002 + 005 | Bekliyor | — |
| TASK-007 | — | [Proje iskeleti](TASK-007.md) | Açılış | Hazır | — |
| TASK-008 | — | [Kloudeks ve plan üretimi](TASK-008.md) | 007 + 004 | Bekliyor | — |
| TASK-009 | — | [Runner ve tablo sürümleri](TASK-009.md) | 004 + 005 + 008; sonra 006 | Bekliyor | — |
| TASK-010 | — | [URL çıkarımı ve format denemeleri](TASK-010.md) | Araştırma hemen; çıktı için 004 | Hazır | — |
| TASK-011 | — | [Sade ekran](TASK-011.md) | 007 + 004; sonra 009 | Bekliyor | — |
| TASK-012 | — | [Entegrasyon ve demo](TASK-012.md) | 005 + 006 + 009 + 010 + 011 | Bekliyor | — |

Durumlar: Bekliyor → Hazır → Çalışılıyor → İncelemede → Tamamlandı. Erişim/sözleşme engelinde Engelli yaz ve sahibi/sonraki adımı ekle. İnceleyen kabul kutularını kontrol etmeden Tamamlandı yapma. Sorumlu alanı ekip tarafından doldurulacaktır.

Görev durumunun tek kaynağı şimdilik bu tablodur. GitHub Issues/Project kurulunca durum oraya bir kez taşınır; bu tabloya issue bağlantıları eklenir ve çift durum takibi bırakılır. Ortak repo: [Project-Peanottsmor](https://github.com/EmreTutal/Project-Peanottsmor).

## Bağımlılığa göre uygulama sırası

| Aşama | Başlatılacak görevler | Devir / geçiş koşulu |
|---|---|---|
| Ortak başlangıç | Atamalar ve sözleşme taslağının gözden geçirilmesi | Ekip görevleri ve inceleyenleri belirler |
| Paralel ilk işler | 001 kaynak erişimi, 004 sözleşme, 007 iskelet, 010 URL incelemesi | Ortak biçim ve küçük gerçek örnek paylaşılır |
| Veri ve model yolu | 002 normalizasyon, 005 tablo, 008 model bağlantısı; 011 ekran | Tablo işlevi, doğrulanmış plan ve ekran giriş biçimi hazır |
| Devam sorusu ve entegrasyon | 006 reel dönüşüm, 009 runner; 003 kapsam raporu | Gerçek veri/modelle sürümlü sonuç üretilebilir |
| Birleşik ürün | 012 entegrasyon ve ortak prova | Kabul listesi kontrol edilir; eksikler raporlanır |

Bağımlılık gelmeden etiketli örneklerle geliştirme yapılabilir. Veri beklenirken takvim ve join kontrolleri; model beklenirken runner; runner beklenirken ToolResult ekranı hazırlanır. Gerçek verili kabul bunlardan sonra ayrıca yapılır. Görevler hazır oldukça sonraki aşamaya geçilir; takvim bloğunun bitmesi beklenmez.

## Devir noktaları

1. **İskelet ve sözleşme:** TASK-007 ve TASK-004 çıktıları bütün ekibe paylaşılır.
2. **İlk gerçek veri:** TASK-001/002 örnekleri TASK-005'e; beklenen tablo biçimi TASK-009/011'e verilir. Tam veri penceresi beklenmez.
3. **İlk çalışan hesap/model yolu:** TASK-005 ve TASK-008 çıktıları TASK-009'a bağlanır. TASK-011 ekranı bu arayüzü kullanır.
4. **Devam sorusu:** TASK-006 dönüşümü, TASK-009 sürümlemesi ve TASK-011 ekranı birlikte doğrulanır.
5. **Ortak prova:** Gerçek veri ve gerçek modelle çekirdek akış denenir; sonuçlar kabul listesine kaydedilir.

Kritik yol: kaynak örneği → normalize veri → doğru tablo → reel dönüşüm → gerçek model/runner bağlantısı → UI ve kabul. Model erişimi bununla paralel kritik yoldur. URL araştırması çekirdek akışı bekletmez.

## 48 saat kabul listesi

| Kontrol | Geçme koşulu | İlgili görevler |
|---|---|---|
| Gerçek veri | BDDK + EVDS kaynakları, üç seri kimliği ve birim/frekans bilgisi görünür | 001, 002 |
| İlk soru | “2021–2025 aylık konut kredisi tutarını ve konut kredisi faizini göster.” Gerçek model planı kayıtlı fonksiyonu çağırır; kaynaklı tablo oluşur | 005, 008, 009 |
| Devam sorusu | “Aynı tabloyu koru; yalnız kredi tutarını Ocak 2021 fiyatlarıyla reel hale getir.” Yeni sürüm, doğru baz ve değişmeyen faiz/tarih/sıra | 006, 009 |
| Genelleme örneği | “Yalnız 2023 yılını göster.” Tarih filtresi gerçekten uygulanır; sabit sonuç kullanılmaz | 008, 009 |
| Kaynak doğruluğu | En az üç ayın değeri ve reel hesabı ayrı kontrolle uyuşur; eksik aylar görünür | 002, 005, 006 |
| URL | Yeni URL'den bir gerçek alan/tablo çıkarılır; kaynaktaki konumu gösterilir | 010, 012 |
| Hata davranışı | Geçersiz plan veya olmayan tablo için tool çalışmaz/uygun hata verir; önceki başarılı tablo korunur | 009, 012 |
| Yeniden çalıştırma | İkinci ekip üyesi tarife göre akışı çalıştırır; anahtarlar tarifte bulunmaz | 007, 012 |

Bu liste, ana plandaki 12 senaryonun tamamı değildir; ilk 48 saat için daraltılmış kabul listesidir. Anomali, change detection, causality, kapsamlı web search ve dört formatın tam entegrasyonu sonraki iş paketlerinde kalır.

Gerçek model veya çekirdek veri erişimi yoksa sonuç **kısmi prototip** olarak kaydedilir. Fixture, sabit plan, örnek grafik veya manuel seçilmiş cevap gerçek uçtan uca başarı yerine geçmez. Sonraki görevlerde ilk öncelik bu engeldir.

## İlk 48 saat çalışma kuralları

- Her görevin tek sahibi var; inceleyen kişi ikinci kontroldür. Herkesin her şeyi öğrenmesi gerekmiyor.
- Öğrenme ihtiyacını hedefli okuma ve küçük çalışan örnekle karşılayın; ilerlemeyi çalışan çıktıyla değerlendirin.
- İlerlemeyi durduran engeli panoya yazın ve ilgili görevlerin sorumlularına bildirin; bağımsız işlere devam edin.
- Modül sınırları: ingestion/data, analytics/contracts, agent/runtime/project config ve url/ui. Sahipliği ekip belirler; ortak şema değişikliğini ilgili görevlerin sorumluları birlikte koordine eder.
- Küçük ve çalışan değişiklikler paylaşılır. Ortak repoda görev başına dal ve bir arkadaş incelemesi kullanılır.
- Sentetik fixture'lar açıkça etiketlenir. Raw veri ve anahtarlar kaynak kod deposuna eklenmez.
- Hesap, join ve tablo sürekliliği için anlamlı test yazılır; görsel detay için test yükü yaratılmaz.
- İlk 48 saatte model eğitimi, çoklu agent, vector DB, mikroservis veya genel SQL üreticisi eklenmez.

## 48 saat kapanış çıktısı

TASK-012 sorumlusu, ortak provanın ardından `48H_SONUC.md` oluşturur: çalışan senaryolar ve kanıtlar; geçmeyen kontroller; erişim engelleri; veri kapsamı; model/ortam bilgisi; seçilen veya değişen mimari kararlar; sonraki üç öncelik. Bu dosya şimdiden başarılı sonuçlarla doldurulmaz.

İlk 48 saatte A08 için basit dosya + manifest denemesi yeterli olabilir; SQLite gereksinimi deneme sonunda kararlaştırılır. Mimari kararlar görevleri hızlandırmak için sınanıyor, tümü kalıcı seçilmiş sayılmıyor.

Bağlam: [Mimari kararlar](../MIMARI_KARARLAR.md), [koordinasyon planı](../../HACKATHON_KOORDINASYON_PLANI.md), [ortak sözleşme taslağı](SOZLESME_V0.md).
