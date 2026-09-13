# MIA selector deneyi — M00

Durum: **probe kodu hazır, canlı ölçüm blokeli** — 13 Eylül 2026.

Bu ortamda `MIA_API_KEY` ve `OPENAI_API_KEY` tanımlı değil; yerel `.env` dosyası da yok. Anahtar değerleri okunmadı veya loglanmadı. Gerçek API isteği sayısı: **0**. Structured output, tool calling, parse başarısı veya gecikme için henüz ölçüm yoktur.

Anahtar ortama verildiğinde [MVP planının M00 protokolü](../TEK_SCRIPT_MVP_PLANI.md) config veya recipe uygulaması beklenmeden çalıştırılacaktır:

- `json_schema`, tool calling, vLLM `guided_json` ve yalnız-JSON prompt bu sırayla denenecek.
- Sabit iki descriptor ile 25 farklı Q01 ve 25 farklı aktif-artifact'lı Q02 ifadesi kullanılacak.
- Çağrılar 750 ms aralıklı yapılacak; yalnız probe'da 429 için 1/2/4/8 saniye backoff uygulanacak.
- İlk-atış parse başarısı, doğru script/version/arguments, p50/p95 süre ve hata sınıfları kaydedilecek.
- 50/50 geçerli ve doğru çıktı varsa tek çağrı korunacak.
- Yalnız format hatası varsa tek JSON onarım çağrısı ölçülüp etkinleştirilebilecek.
- Yanlış recipe veya anlamlı argüman format onarımıyla gizlenmeyecek.

Sonuç raporu bu dosyada güncellenecek. Ham model cevabı, API anahtarı ve HTTP authorization başlığı rapora girmeyecek.
