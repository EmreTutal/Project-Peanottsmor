# Project-Peanottsmor

BDDK ve EVDS verileri üzerinde kaynakları izlenebilir finansal analiz geliştirmek için proje iskeleti. Şu anda mimari belgeler, klasörler ve boş Python paketleri mevcut; veri çekimi ve çalışan uygulama henüz yoktur.

## Dosya yapısı

- [`data/`](data/README.md): ham, normalize ve onaylı veri; katalog, manifest, kalite ve analiz çıktıları.
- [`src/`](src/README.md): veri çekme, normalizasyon, lakehouse, analiz, agent, web ve arayüz modülleri.
- [`config/`](config/README.md): sürümlenen kaynak tanımları ve dönüşüm kuralları.
- [`runtime/`](runtime/README.md): yerel veritabanı, log ve geçici dosyalar.
- [`scripts/`](scripts/README.md): uygulanacak komut girişleri.
- [`tests/`](tests/README.md): kritik doğruluk kontrolleri ve küçük test örnekleri.

Ayrıntılı klasör ağacı, dosya isimleri ve veri sürümü kuralları: [Veri ve dosya yapısı](docs/VERI_DOSYA_YAPISI.md).

Veri ve çalışma dosyaları `.gitignore` ile repo dışında tutulur. Git clone yalnız kod/belge iskeletini getirir; gerçek veri ayrıca temin edilir.

## Proje planları

- [Mimari karar taslağı](docs/MIMARI_KARARLAR.md)
- [Koordinasyon planı](HACKATHON_KOORDINASYON_PLANI.md)

Ayrıntılı görev planı yeniden hazırlanacak. Görev sorumlularını ve gözden geçirenleri ekip belirler.
