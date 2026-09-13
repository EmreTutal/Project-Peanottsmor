# Üç günlük kişisel çalışma planı

Durum tarihi: 13 Eylül 2026. Bu plan, veri sorumluluğundaki ilk üç günlük işi ekip deposuna devreder; tüm Hackathon takviminin yerine geçmez.

## Öncelik kararı

Teslim edilecek aktif iş, [tek-script MVP planındaki](TEK_SCRIPT_MVP_PLANI.md) Q01→Q02 tek geçişli ürün borusudur. Aşağıdaki bilimsel/nedensel benchmark çalışmasının tamamlanmış karar kayıtları korunur; kalan modelleme ve genelleme işleri MVP'nin M12 kapısı geçilene kadar **MVP sonrası** durumundadır. İki kol aynı anda aktif kritik yol sayılmaz.

## Gün 1 — Veri temini ve temizleme — tamamlandı

Amaç: konut finansmanı senaryosu için kaynak tanımları açık, aylık ve analiz edilebilir bir ilk veri ürünü hazırlamak.

Teslimler:

- TCMB EVDS'ten konut kredisi faizi, TÜFE, Konut Fiyat Endeksi, toplam ve ipotekli konut satışı serileri alındı.
- BDDK haftalık bülteninden kredi kartları hariç tüketici kredileri ile konut kredisi stokları temizlendi; aylık değer her ayın son mevcut haftasından üretildi.
- Seriler `month_start` üzerinden bire bir birleştirildi.
- `2021-01`–`2026-06` arasında 66 benzersiz ve eksiksiz aylık gözlem elde edildi.
- Satış tutarlılığı, pozitiflik, tekrar, eksik değer ve tarih kapsamı kontrolleri geçti.

Ana çıktı: `data/handoff/day1/p0_monthly_dataset.csv`.

## Gün 2 — Bilimsel tasarım ve doğrulanabilir analiz — MVP sonrası beklemede

Amaç: konut verisini, sonuç odaklı bir demo örneği olmanın yanında farklı tablosal veri setlerinde de çalışacak genel LLM analiz sisteminin bilimsel benchmark'ı haline getirmek.

Şu ana kadar:

- Global, cross-dataset hedef; Verified Task Success Rate; tipli plan + kontrollü durum grafiği; risk bazlı doğrulama; sınırlı geri kazanım; kanıt merdiveni ve yüksek release eşiği onaylandı.
- Üç domain, altı veri seti ve on beş vakalık hibrit Track A/Track B benchmark yapısı onaylandı.
- Konut benchmark'ının birincil sorusu, faiz değişimi ile sonraki ipotekli satışlar arasındaki gecikmeli ve düzeltilmiş ilişki olarak seçildi.

MVP sonrasında yeniden açılacak kapılar:

1. Etki ufku/estimand, dönüşümler ve lag kurallarını seçmek.
2. Nedensel grafik, değişken rolleri ve adjustment setini kilitlemek.
3. Birincil model, belirsizlik hesabı, robustness/placebo seti ve pratik etki eşiğini seçmek.
4. Karar setini açık kullanıcı onayıyla kilitlemek.
5. Feature mart, dönüşüm defteri, betimsel bulgular, model sonuçları, diagnostics, robustness ve claim audit'i üretmek.

İlerleme notu: karar tasarımı yaklaşık üçte iki düzeyinde; Day 2'nin tüm bilimsel çıktı paketi ise modelleme başlamadığı için yaklaşık üçte bir düzeyindedir. Bu oranlar tamamlanma taahhüdü değildir. Resmî `to-ticket` dönüşümü M12 sonrasında ve tasarım kilidinden sonra yapılacaktır.

## Gün 3 — Q01→Q02 ürün borusu ve ekip devri — aktif öncelik

Amaç: iki stable recipe arasında gerçek LLM seçimi yapan, gerçek veriyi çalıştıran ve tablo/grafik/uyarı gösteren dar fakat çalışır bir demo üretmek.

Planlanan teslimler:

- MIA structured-output/tool-calling deneyi ve 50 çağrılık parse/routing ölçümü.
- `analyze_housing_credit_rate@1.0.0` ve `deflate_housing_credit@1.0.0` recipe'leri.
- Exact-version registry, dar `DatasetRequirement`, tek geçişli selector/runner ve artifact sürümü.
- Q01'de zorunlu nominal TL uyarısı; Q02'de nominal kolon koruması ve 2025-12 bazlı reel kolon.
- CLI ardından sabit yarım günlük Streamlit ekranı: soru, tablo, iki hizalı grafik, uyarı ve kaynak.
- Fake LLM testleri, gerçek MIA smoke testi, kurulum/çalıştırma notları ve ekip devri.

## Değişmez çalışma kuralları

- Ham veri değiştirilmez; eksik değer sıfıra çevrilmez; aykırı değer sonuç zayıfladığı için silinmez.
- Rastgele zaman serisi bölmesi ve ileriye bakan özellik kullanılmaz.
- Korelasyon, regresyon adjustment'ı veya Granger testi tek başına nedensellik olarak sunulmaz.
- Her yayımlanan sayı kaynak, veri sürümü, dönüşüm ve hesap çıktısına bağlanır.
- EVDS anahtarı yalnız yerel ortamdan okunur; Git, belge, log veya URL içine yazılmaz.
