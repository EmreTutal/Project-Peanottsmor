# Ekip deposu yükleme manifestosu

Paket tarihi: 13 Eylül 2026.

## Bu pakete dahil edilenler

- Üç günlük kişisel çalışma planı ve Day 2 ilerleme durumu.
- Önerilen ekip görevleri, ölçülebilir bitti koşulları ve açık sahiplik ihtiyaçları.
- Gün 2 karar defteri ve onaylı hibrit benchmark tasarımı.
- `housing-causal-analysis` Codex skill'i; `grill-me`, bilimsel kapılar, artifact contracts ve `to-ticket` kurallarıyla birlikte.
- Gün 1'in tüm işlenmiş tabloları: haftalık BDDK temiz verisi, aylık BDDK/EVDS tabloları ve birleşik P0 dataset.
- Seri kataloğu, üç kalite raporu, input manifesti ve SHA-256 listesi.
- Handoff paketini bağımlılıksız doğrulayan kontrol betiği.
- Gün 1 temizleme/birleştirme kaynak betikleri; repo pipeline'ına henüz entegre edilmemiş oldukları açıkça etiketlenmiştir.

## Bilinçli olarak dahil edilmeyenler

- EVDS API anahtarı veya başka kimlik bilgileri.
- BDDK/EVDS ham indirmeleri; kaynak yolları ve hash/provenance bilgisi kalite kayıtlarında korunur.
- Geçici PDF render'ları, Excel önizlemeleri, ekran görüntüleri, loglar, cache ve `__pycache__`.
- Henüz üretilmemiş feature mart, model sonuçları veya nedensel iddialar.
- Tasarım kilitlenmeden hazırlanmış sahte “Ready” ticket'ları.

## Açık derleme/entegrasyon işleri

1. Handoff dataset'ini repo lakehouse/normalized-curated sözleşmesine taşıyan tek entegrasyon yolu seçilmeli; aynı verinin ikinci bir sessiz kopyası üretilmemeli.
2. Gün 2 kararları tamamlanıp sürüm kilitlendikten sonra feature/model/robustness/report ticket'ları üretilecek.
3. Benchmark steward ve Kloudeks/model erişim sahibi ekip tarafından atanacak.
4. Resmî teslim saati ve zorunlu materyaller organizatörden doğrulanacak.
5. Repo ana dalına merge öncesi `python scripts/validate_day1_handoff.py` ve mevcut test paketi çalıştırılacak.
