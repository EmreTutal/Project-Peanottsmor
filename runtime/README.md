# Yerel çalışma alanı

Bu klasör uygulama çalışırken üretilecek geçici veya yeniden kurulabilir dosyalar içindir; içerikler Git'e girmez.

- `db/`: yeniden oluşturulabilir oturum indeksi için ayrılmıştır; DuckDB dosyası yoktur ve bu teslimde olmayacaktır (bkz. `docs/ARCHITECTURE.md` §9, 17 Eylül kararı).
- `state/`: orchestrator SQLite ve arama aday kaydı; süreç yeniden başlayınca oturum buradan okunur, Git'e girmez.
- `logs/`: çalışma günlükleri; anahtar, parola ve erişim tokenı içermez. MIA probe ölçüm JSON'ları (selector, ret kolu, analitik yönlendirme, dar eval) istisna olarak sürümlenir.
- `tmp/`: yarım indirmeler, geçici parse dosyaları ve tamamlanmamış işlemler.

Kalıcı veri veya analizin tek kopyası burada tutulmaz. Başarılı çıktılar ilgili `data/` katmanına, sorun kayıtları gerektiğinde `data/quarantine/` ve `data/quality/` alanlarına alınır. Oturum indeksinde yeniden üretilemeyen bilgi tutulması gerekirse bu bilgi için kalıcı depolama ayrıca kararlaştırılır.
