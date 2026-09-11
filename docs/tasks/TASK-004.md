# TASK-004 — Ortak veri ve araç sözleşmesini sabitle

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: Ortak açılış; TASK-001 ile paralel.
- Mimari bağlantısı: A03, A05, A08, A09. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Dört kişinin birbirine bağlanmayan veri biçimleri üretmesini önlemek.

## Adımlar

1. SOZLESME_V0.md taslağındaki gözlem, katalog, işlem planı, sonuç tablosu ve tool sonucu alanlarını ilgili görevlerin sorumlularıyla kontrol et.
2. Üç serinin stok/akım/endeks, birim, özgün frekans ve aylıklaştırma kararlarını yaz; bilinmeyeni pending bırak.
3. Küçük, açıkça sentetik olarak etiketli örnek girdi/çıktı hazırla. Gerçek veri gelene kadar yalnız entegrasyon geliştirmesinde kullan.
4. Sözleşmeyi v0 olarak dondur ve agent/backend görevinin sorumlusuna bildir; sonrasında alan değişikliğini diğerlerine haber ver.

## Teslim ve bitti koşulu

Ortak sözleşme v0, örnek girdi/çıktı ve semantik karar tablosu.

- [ ] Veri görevinin sorumlusu aynı observation biçimini, ilgili görevlerin sorumluları aynı ToolResult biçimini kullanmayı teyit etmiş.
- [ ] Faiz için aylıklaştırma anlamı yazılı; haftalık basit ortalama ağırlıklı aylık oran diye etiketlenmiyor.
- [ ] Sentetik örnek test verisi olarak etiketli ve gerçek demo verisinden ayrı.

## Devir ve engel

**Devir:** Sözleşme ve örnek çıktı hazır olur olmaz ilgili görevlerin sorumlularına sözleşme ve fixture ver.

**Engel halinde:** Seri tanımı kesinleşmezse alanı pending bırak; diğer alanları teslim et, belirsiz seriye analitik onay verme.

**Kapsam dışında:** Kurumsal veri modeli veya bütün tool'ların ayrıntılı şeması.
