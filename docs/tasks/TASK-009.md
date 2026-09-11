# TASK-009 — Planı çalıştır ve tablo sürümünü koru

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-004, TASK-005, TASK-008; dönüşüm için TASK-006.
- Mimari bağlantısı: A04, A05, A08, A09. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Soru → model planı → gerçek tool → devam sorusu zincirini kurmak.

## Adımlar

1. İlk işlem kümesini yalnız load_housing_table ve deflate_credit ile sınırla; runner kayıtlı fonksiyonlara çağrı yapsın.
2. Tablo çıktısına artifact_id/version ver; devam sorusu aktif tabloyu açık referansla kullansın.
3. İlk 48 saatte tabloları dosyada, küçük manifestleri JSON'da saklamak yeterli; depolamayı bir modül arkasında tut. SQLite zorunluluğu yok.
4. Geçersiz aralık, bulunmayan tablo ve başarısız tool sonucunu anlaşılır hata yap; eski başarılı tabloyu koru.
5. Soruya bağlı gerçek tool argümanlarını ve kaynak referanslarını UI'ya ver. Sonuç açıklaması hesaplanmış değerlerden türesin.

## Teslim ve bitti koşulu

İki adımlı çalışan runner, nominal/reel tablo sürümleri, UI giriş işlevi.

- [ ] Gerçek model ve gerçek veriyle ilk soru tablo, devam sorusu yeni sürüm üretiyor.
- [ ] Eski nominal tablo korunuyor; analitik görevinin sorumlusunun invariants kontrolleri geçiyor.
- [ ] Bozuk planda tool çağrısı yapılmıyor; hatada aktif başarılı tablo kaybolmuyor.

## Devir ve engel

**Devir:** Arayüz/URL görevinin sorumlusuna tek uygulama işlevi ve başarı/hata ToolResult örnekleri ver; finalden önce gerçek zinciri birlikte çalıştır.

**Engel halinde:** Model erişimi bekliyorsa fixture planla entegrasyonu doğrula ve kısmi olarak kaydet. Gerçek model kanıtı olmadan uçtan uca tamamlandı deme.

**Kapsam dışında:** Genel workflow motoru, serbest SQL/Python yürütme, çoklu kullanıcı altyapısı.
