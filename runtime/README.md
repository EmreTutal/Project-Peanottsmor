# Yerel çalışma alanı

Bu klasör uygulama çalışırken üretilecek geçici veya yeniden kurulabilir dosyalar içindir; içerikler Git'e girmez.

- `db/`: Parquet ve manifestlerden yeniden kurulabilir DuckDB dosyası; gerekirse yeniden oluşturulabilir oturum indeksi.
- `state/`: orchestrator SQLite ve arama aday kaydı; süreç yeniden başlayınca oturum buradan okunur, Git'e girmez.
- `logs/`: çalışma günlükleri; anahtar, parola ve erişim tokenı içermez. M00 kabul ölçüm JSON'ları istisna olarak sürümlenir.
- `tmp/`: yarım indirmeler, geçici parse dosyaları ve tamamlanmamış işlemler.

Kalıcı veri veya analizin tek kopyası burada tutulmaz. Başarılı çıktılar ilgili `data/` katmanına, sorun kayıtları gerektiğinde `data/quarantine/` ve `data/quality/` alanlarına alınır. Oturum indeksinde yeniden üretilemeyen bilgi tutulması gerekirse bu bilgi için kalıcı depolama ayrıca kararlaştırılır.
