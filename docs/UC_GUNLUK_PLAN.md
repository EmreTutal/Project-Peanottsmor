# Üç günlük kişisel çalışma planı

Durum tarihi: 13 Eylül 2026. Bu plan, veri sorumluluğundaki ilk üç günlük işi ekip deposuna devreder; tüm Hackathon takviminin yerine geçmez.

## Gün 1 — Veri temini ve temizleme — tamamlandı

Amaç: konut finansmanı senaryosu için kaynak tanımları açık, aylık ve analiz edilebilir bir ilk veri ürünü hazırlamak.

Teslimler:

- TCMB EVDS'ten konut kredisi faizi, TÜFE, Konut Fiyat Endeksi, toplam ve ipotekli konut satışı serileri alındı.
- BDDK haftalık bülteninden kredi kartları hariç tüketici kredileri ile konut kredisi stokları temizlendi; aylık değer her ayın son mevcut haftasından üretildi.
- Seriler `month_start` üzerinden bire bir birleştirildi.
- `2021-01`–`2026-06` arasında 66 benzersiz ve eksiksiz aylık gözlem elde edildi.
- Satış tutarlılığı, pozitiflik, tekrar, eksik değer ve tarih kapsamı kontrolleri geçti.

Ana çıktı: `data/handoff/day1/p0_monthly_dataset.csv`.

## Gün 2 — Bilimsel tasarım ve doğrulanabilir analiz — devam ediyor

Amaç: konut verisini, sonuç odaklı bir demo örneği olmanın yanında farklı tablosal veri setlerinde de çalışacak genel LLM analiz sisteminin bilimsel benchmark'ı haline getirmek.

Şu ana kadar:

- Global, cross-dataset hedef; Verified Task Success Rate; tipli plan + kontrollü durum grafiği; risk bazlı doğrulama; sınırlı geri kazanım; kanıt merdiveni ve yüksek release eşiği onaylandı.
- Üç domain, altı veri seti ve on beş vakalık hibrit Track A/Track B benchmark yapısı onaylandı.
- Konut benchmark'ının birincil sorusu, faiz değişimi ile sonraki ipotekli satışlar arasındaki gecikmeli ve düzeltilmiş ilişki olarak seçildi.

Kalan kapılar:

1. Etki ufku/estimand, dönüşümler ve lag kurallarını seçmek.
2. Nedensel grafik, değişken rolleri ve adjustment setini kilitlemek.
3. Birincil model, belirsizlik hesabı, robustness/placebo seti ve pratik etki eşiğini seçmek.
4. Karar setini açık kullanıcı onayıyla kilitlemek.
5. Feature mart, dönüşüm defteri, betimsel bulgular, model sonuçları, diagnostics, robustness ve claim audit'i üretmek.

İlerleme notu: karar tasarımı yaklaşık üçte iki düzeyinde; Day 2'nin tüm bilimsel çıktı paketi ise modelleme başlamadığı için yaklaşık üçte bir düzeyindedir. Resmî `to-ticket` dönüşümü tasarım kilidinden sonra yapılacaktır.

## Gün 3 — Sistem entegrasyonu, benchmark ve ekip devri — planlandı

Amaç: kilitli bilimsel sözleşmeyi genel LLM akışına bağlamak ve doğruluk kanıtı olan çalışır bir demo üretmek.

Planlanan teslimler:

- Tipli tool sözleşmeleri, kontrollü Python fallback ve evidence ledger bağlantısı.
- Konut vakasının development smoke testi; kaynaktan hesaplamaya ve iddiaya kadar izlenebilir sonuç.
- Retail/commerce ve energy/public-services veri adaylarıyla domain bağımsızlığı kontrolü.
- Benchmark steward tarafından mühürlenmiş vakalar, altın cevaplar ve hash manifesti.
- Hata kategorileri, kritik-sıfır release kapısı, gecikme ölçümü ve ilk demo provası.
- Repo kurulum/çalıştırma notları, bilinen sınırlamalar ve ekip gözden geçirme kaydı.

## Değişmez çalışma kuralları

- Ham veri değiştirilmez; eksik değer sıfıra çevrilmez; aykırı değer sonuç zayıfladığı için silinmez.
- Rastgele zaman serisi bölmesi ve ileriye bakan özellik kullanılmaz.
- Korelasyon, regresyon adjustment'ı veya Granger testi tek başına nedensellik olarak sunulmaz.
- Her yayımlanan sayı kaynak, veri sürümü, dönüşüm ve hesap çıktısına bağlanır.
- EVDS anahtarı yalnız yerel ortamdan okunur; Git, belge, log veya URL içine yazılmaz.
