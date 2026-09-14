# Veri alanı

## Sürümlü ekip devri istisnası

`data/handoff/day1/`, Kadir'in ve diğer ekip üyelerinin ilk temiz veri ürününe doğrudan erişebilmesi için sürümlenen küçük ve gözden geçirilmiş bir pakettir. `data/handoff/agent_questions_v1/` ise yalnız kilitli v1 kabul sorularının ihtiyaç duyduğu 60 aylık test kesitini ve deterministik türevlerini içerir. Ana tablolar, kalite/provenans kayıtları ve SHA-256 değerleri birlikte tutulur. Bu istisna ham indirmeleri, anahtarları, logları veya kapsam dışı sorular için toplu veri çekimini kapsamaz.

Bu klasör indirilen veriler ve kalıcı analiz çıktıları içindir. Repo çekim kodunu ve klasör iskeletini içerir; ayrıca 13 Eylül 2026 itibarıyla `handoff/day1/` altında ayrı bir akışta hazırlanmış ilk temiz veri paketi bulunur. Handoff dışındaki gerçek veri içerikleri varsayılan olarak Git'e eklenmez.

`handoff/agent_questions_full_v1/` daha geniş kabul soru seti için BDDK, EVDS, TCMB, BIST ve FinTürk dosyalarını, kaynak kayıtlarını ve checksum'larını içerir. Dosya hazırlığı ile katalog/script entegrasyonunun durumu paketin README'sinde ayrı belirtilir.

| Klasör | İçerik |
|---|---|
| `raw/` | Orijinal kaynak dosyaları; BDDK haftalık/aylık/FinTürk, EVDS ve yeni web kaynakları |
| `normalized/` | Kaynağın özgün frekansında normalize edilmiş Parquet gözlemleri |
| `curated/` | Onaylı hizalama ve metriklerle hazırlanmış, yeniden üretilebilir analiz tabloları |
| `catalog/` | Kaynaklardan derlenen ve gözden geçirilen seri kataloğunun sürümleri |
| `manifests/` | İndirme, normalizasyon ve snapshot kayıtları; kaynak, hash ve dosya ilişkileri |
| `quality/` | Veri kapsamı, eksiklik ve kalite kontrol raporları |
| `quarantine/` | Ayrıştırılamayan veya kalite kontrolünü geçemeyen kayıtlar ve hata açıklaması |
| `artifacts/` | Soruya özel tablo sürümleri, plan, grafik, rapor ve kanıtlar |
| `runs/` | Analiz çalıştırmalarının durumu, deneme soyağacı ve context paketleri |

Katman adları `raw` (bronze), `normalized` (silver) ve `curated` (gold) olarak
sabittir. Medallion adları yalnız konuşma dilinde kullanılır; klasör adına
parantez veya ikinci bir isim eklenmez — kabuk, glob ve URL'lerde sorun çıkarır.

`runs/<run_id>/` altında `state.json`, `attempts/<attempt_id>/` ve
`context/<context_package_id>.json` bulunur. Yeniden deneme önceki denemeyi
ezmez; yeni bir `attempt` olarak eklenir, böylece kanıt soyağacı bozulmaz.

Ham dosya üzerinde düzeltme yapılmaz. Önceki normalize/snapshot sürümü yeni indirmeyle sessizce değiştirilmez. `curated/` ortak veri ürünleri, `artifacts/` kullanıcı analizine özel sonuçlar içindir.

Ayrıntılı adlandırma ve devir kuralları: [Veri ve dosya yapısı](../docs/VERI_DOSYA_YAPISI.md).

Yerel DuckDB dosyası `runtime/db/` altında tutulur; kalıcı veri kaynağı Parquet ve manifestlerdir. Yerel veritabanı yeniden kurulabilecek şekilde tasarlanacaktır. Oturumların geri yüklenmesi için gereken kalıcı tablo/plan kayıtları `data/artifacts/` içinde bulunur.
