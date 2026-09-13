# Project-Peanottsmor

BDDK ve EVDS verileri üzerinde kaynakları izlenebilir finansal analiz geliştirmek için proje. Mimari ve klasör iskeletine ek olarak BDDK aylık raporu ile EVDS3 serilerini değiştirmeden raw katmana yazan, SHA-256 ve gizli bilgiden arındırılmış manifest üreten ilk ingestion dilimi bulunur. Normalizasyon, Parquet/DuckDB ve uygulama katmanları henüz uygulanmamıştır.

## Dosya yapısı

- [`data/`](data/README.md): ham, normalize ve onaylı veri; katalog, manifest, kalite ve analiz çıktıları.
- [`src/`](src/README.md): veri çekme, normalizasyon, lakehouse, analiz, agent, web ve arayüz modülleri.
- [`config/`](config/README.md): sürümlenen kaynak tanımları ve dönüşüm kuralları.
- [`runtime/`](runtime/README.md): yerel veritabanı, log ve geçici dosyalar.
- [`scripts/`](scripts/README.md): uygulanacak komut girişleri.
- [`tests/`](tests/README.md): kritik doğruluk kontrolleri ve küçük test örnekleri.

İlk veri çekiminin seri seçimleri, güvenli anahtar kullanımı ve komutları: [EVDS ve BDDK ilk ham veri çekimi](docs/ILK_VERI_CEKIMI.md).

```powershell
python -m pip install -e .
peanottsmor-ingest bddk-monthly --start 2021-08 --end 2026-07
# EVDS_API_KEY ortamda yoksa komut anahtarı gizli olarak sorar.
peanottsmor-ingest first-slice --start 2021-08 --end 2026-07
```

Ayrıntılı klasör ağacı, dosya isimleri ve veri sürümü kuralları: [Veri ve dosya yapısı](docs/VERI_DOSYA_YAPISI.md).

Veri ve çalışma dosyaları `.gitignore` ile repo dışında tutulur. Git clone yalnız kod/belge iskeletini getirir; gerçek veri ayrıca temin edilir.

## Proje planları

- [Mimari karar taslağı](docs/MIMARI_KARARLAR.md)
- [Koordinasyon planı](HACKATHON_KOORDINASYON_PLANI.md)
- [20 soruluk agent test seti](docs/ORNEK_AGENT_SORULARI.md)
- [Script registry ve JSON Schema planı](docs/SCRIPT_REGISTRY_PLANI.md)

Ayrıntılı görev planı yeniden hazırlanacak. Görev sorumlularını ve gözden geçirenleri ekip belirler.
