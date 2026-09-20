# Yerel çalışma alanı

Bu klasör uygulama çalışırken üretilecek geçici veya yeniden kurulabilir dosyalar içindir; içerikler Git'e girmez.

- `db/`: yeniden oluşturulabilir yerel sorgu dosyaları için ayrılmıştır.
- `state/`: web arama adaylarının yerel SQLite kaydıdır; Git'e girmez.
- `logs/`: çalışma günlükleridir; anahtar, parola ve erişim tokenı içermez ve sürümlenmez.
- `tmp/`: yarım indirmeler, geçici parse dosyaları ve tamamlanmamış işlemler.
- `evaluations/`: `tests/test_goal_scenarios.py` ve ilerideki `scripts/evaluate_agent.py`'nin ürettiği kabul/değerlendirme JSON'ları; runtime kararları bu dosyaları veya soru metinlerini okumaz, yalnız buraya yazılır.

Kalıcı veri veya analizin tek kopyası burada tutulmaz. Doğrulanmış agent
çıktıları `data/artifacts/` altında tutulur.
