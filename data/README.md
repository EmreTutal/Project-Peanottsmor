# Data

`data/` ajan tarafından keşfedilen serilerin kaynaklarını, katalog bağlarını ve
çalışma sırasında üretilen artifact'ları taşır.

| Yol | İçerik | Git durumu |
|---|---|---|
| `catalog/` | Seri kimlikleri, alias'lar, dataset ve kolon bağları | sürümlü |
| `handoff/agent_questions_full_v1/` | BDDK, EVDS, TCMB, BIST ve FinTürk kaynak tabloları | sürümlü |
| `handoff/day1/` | İlk temiz aylık veri paketi ve kalite kayıtları | sürümlü |
| `raw/` | Bronze ham yanıtlar | yalnız referans EVDS dilimi sürümlü |
| `normalized/` | Silver normalize gözlemler | yalnız referans EVDS dilimi sürümlü |
| `curated/` | Gold analize hazır seriler | yalnız referans EVDS dilimi sürümlü |
| `artifacts/` | Ajanın doğrulanmış tablo ve kanıt sürümleri | yerel, Git dışı |

`agent_questions_full_v1` adı tarihsel veri toplama çalışmasından kalmıştır.
Runtime bu dizindeki soru listesini veya soru kimliklerini kullanmaz; katalog
yalnız CSV dosyalarını seri deposu olarak bağlar.

Kurallar:

- Ham yanıt değiştirilmez; yeni fetch yeni kimlik üretir.
- Eksik değer sıfıra çevrilmez.
- Frekans dönüşümü adlandırılmış ve doğrulanabilir bir kuralla yapılır.
- Anahtarlar, geçici dosyalar ve yerel artifact'lar Git'e girmez.
- Katalogda kayıtlı olmayan dosya ajan tarafından doğrudan okunamaz.
