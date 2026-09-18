# Veri alanı

## Sürümlü ekip devri istisnası

`data/handoff/day1/`, Kadir'in ve diğer ekip üyelerinin ilk temiz veri ürününe doğrudan erişebilmesi için sürümlenen küçük ve gözden geçirilmiş bir pakettir. `data/handoff/agent_questions_v1/` ise yalnız kilitli v1 kabul sorularının ihtiyaç duyduğu 60 aylık test kesitini ve deterministik türevlerini içerir. Ana tablolar, kalite/provenans kayıtları ve SHA-256 değerleri birlikte tutulur. Bu istisna ham indirmeleri, anahtarları, logları veya kapsam dışı sorular için toplu veri çekimini kapsamaz.

Bu klasör indirilen veriler ve kalıcı analiz çıktıları içindir. Repo çekim kodunu ve klasör iskeletini içerir; ayrıca 13 Eylül 2026 itibarıyla `handoff/day1/` altında ayrı bir akışta hazırlanmış ilk temiz veri paketi bulunur. Handoff dışındaki gerçek veri içerikleri varsayılan olarak Git'e eklenmez.

`handoff/agent_questions_full_v1/` daha geniş kabul soru seti için BDDK, EVDS, TCMB, BIST ve FinTürk dosyalarını, kaynak kayıtlarını ve checksum'larını içerir. Dosya hazırlığı ile katalog/script entegrasyonunun durumu paketin README'sinde ayrı belirtilir.

| Klasör | Durum | İçerik |
|---|---|---|
| `raw/` | kullanılıyor | Orijinal kaynak dosyaları; BDDK haftalık/aylık/FinTürk, EVDS ve yeni web kaynakları |
| `normalized/` | **kullanılmıyor** | Planlanmıştı (özgün frekansta normalize edilmiş gözlemler); hiçbir kod bu klasöre yazmıyor/okumuyor |
| `curated/` | **kullanılmıyor** | Planlanmıştı (onaylı hizalama/metrik tabloları); dönüşümler bunun yerine doğrudan recipe kodunda hesaplanıyor |
| `catalog/` | kullanılıyor | Seri kataloğu — **CSV** dosyaları (`series_registry_full_v1.csv`, `series_bindings.csv`, `series_aliases.csv`), Parquet değil |
| `manifests/` | kullanılıyor | İndirme ve snapshot kayıtları; kaynak, hash ve dosya ilişkileri |
| `quality/` | **kullanılmıyor** | Planlanmıştı, hiçbir kod bu klasöre yazmıyor/okumuyor |
| `quarantine/` | **kullanılmıyor** | Planlanmıştı, hiçbir kod bu klasöre yazmıyor/okumuyor |
| `handoff/` | kullanılıyor | Sürümlü, gözden geçirilmiş ekip devir paketleri (aşağıdaki "Sürümlü ekip devri istisnası") |
| `artifacts/` | kullanılıyor | Soruya özel tablo (`table.csv`), sonuç (`result.json`), metadata ve kanıt sürümleri |
| `runs/` | kullanılıyor | Analiz çalıştırmalarının durumu, deneme soyağacı ve context paketleri |

Tam gerekçe ve kod referansları: [`Reports/2026-09-18_data-docs-reconciliation.md`](../Reports/2026-09-18_data-docs-reconciliation.md).

Katman adları `raw` (bronze), `normalized` (silver) ve `curated` (gold) olarak planlanmıştı;
yukarıdaki tabloda görüldüğü gibi yalnız `raw` gerçekten dolduruluyor. Medallion adları yalnız
konuşma dilinde kullanılır; klasör adına parantez veya ikinci bir isim eklenmez.

`runs/<run_id>/` altında `state.json`, `attempts/<attempt_id>/` ve
`context/<context_package_id>.json` bulunur. Yeniden deneme önceki denemeyi
ezmez; yeni bir `attempt` olarak eklenir, böylece kanıt soyağacı bozulmaz.

Ham dosya üzerinde düzeltme yapılmaz. Önceki indirme yeni indirmeyle sessizce değiştirilmez — her çekim yeni bir manifestle kaydedilir. `artifacts/` kullanıcı analizine özel sonuçlar içindir (`curated/` planlandığı gibi kurulmadı, yukarıdaki tabloya bakın).

Ayrıntılı adlandırma ve devir kuralları, ve hangi klasörün gerçekten kullanıldığının güncel
işaretlemesi: [Veri ve dosya yapısı](../docs/VERI_DOSYA_YAPISI.md). Kısaca: `normalized/`,
`curated/`, `quality/`, `quarantine/` iskelet olarak duruyor, hiçbir kod onlara
yazmıyor/onlardan okumuyor — görev T18'de DuckDB katmanıyla birlikte bilinçli olarak atlandı.

**2026-09-18 düzeltmesi:** bu satır 13 Eylül'de yazılmıştı ve artık yanlış — ~~"Yerel DuckDB
dosyası `runtime/db/` altında tutulur"~~. DuckDB hiç kullanılmadı (T18); `runtime/db/` boş.
Kalıcı veri kaynağı CSV dosyaları (ham çekim + katalog registry'leri) ve manifestlerdir. Oturumların
geri yüklenmesi için gereken kalıcı tablo/kanıt kayıtları `data/artifacts/` içinde bulunur.
