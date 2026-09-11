# Uygulama kodu

`peanottsmor/` tek Python uygulamasının paket iskeletidir. Şu anda yalnız paket sınırları oluşturuldu; veri çekme, analiz veya agent uygulaması henüz yoktur.

| Modül | Sorumluluk |
|---|---|
| `contracts/` | Veri, katalog, işlem planı, araç sonucu ve kanıt için ortak şemalar |
| `ingestion/` | BDDK/EVDS erişimi, ham dosya saklama, indirme manifestleri |
| `normalization/` | Ayrıştırılmış gözlemlerin tip, tarih, birim ve kalite normalizasyonu |
| `lakehouse/` | Katalog erişimi, snapshot/Parquet sorgulama, onaylı join ve veri görünümleri |
| `analytics/` | Reel dönüşüm, anomali, değişim ve ilişki analizleri; sayısal kontroller |
| `agent/` | Model bağlantısı, plan doğrulama, araç yürütme ve analiz sürümlerinin yönetimi |
| `web/` | URL indirme/format çıkarımı, OCR/vision adaptörleri ve web araması |
| `ui/` | Soru, tablo, grafik, kaynak, durum ve hata sunumu |

Bunlar ayrı servisler değildir. UI finansal hesaplama veya SQL içermez; agent modelden gelen kodu doğrudan çalıştırmaz. Ortak hesaplama kuralları tek modülde uygulanır.

Aynı yolun farklı modüllerde yeniden tanımlanmasını önlemek için veri/çalışma kökleri uygulama geliştirilirken ortak ayar katmanından geçirilecek. Mevcut klasör iskeleti henüz çalışan bir ayar yükleyicisi veya CLI içermez.
