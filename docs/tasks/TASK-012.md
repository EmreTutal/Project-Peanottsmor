# TASK-012 — Gerçek akışı birleştir ve kısa demo hazırla

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-005, TASK-006, TASK-009, TASK-010, TASK-011.
- Mimari bağlantısı: A01, A07, A08, A09, A10. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Parçaların aynı projede gerçek verilerle birlikte çalıştığını göstermek.

## Adımlar

1. Gerçek konut/faiz sorusunu UI'dan çalıştır; ardından tabloyu koruyarak reel dönüşüm iste.
2. Kaynak, birim, baz ay ve sürüm kayıtlarını aç. İki tablonun sayısal doğruluğunu analitik görevinin sorumlusuna kontrol ettir.
3. TASK-010'daki URL çıkarımını aynı uygulamada göster; ilk 48 saatte ayrı URL ekranı/işlevi yeterli.
4. Değişik tarih sorusu ve geçersiz tablo/eksik veri durumunu dene.
5. Kısa çalıştırma notu, 3 dakikalık demo akışı ve ortak 48 saat sonuç raporunu hazırla.

## Teslim ve bitti koşulu

Entegre uygulama, kabul kayıtları, demo akışı ve docs/tasks/48H_SONUC.md.

- [ ] Kabul listesi ekipçe gerçek veri/modelle gözden geçirilmiş.
- [ ] İkinci ekip üyesi çalıştırma tarifini uygulayabiliyor.
- [ ] Her eksik için durum, sebep, sahip ve sonraki adım var; fixture geçişi gerçek başarı sayılmıyor.

## Devir ve engel

**Devir:** Ortak kapanış provasında ekip üyeleri kendi kanıtlarını gösterir; sonuç raporu sonraki görevleri besler.

**Engel halinde:** Entegrasyon kırılırsa yeni özellik eklemeyi durdur; çalışan son akışa dön, eksik bileşeni izole et.

**Kapsam dışında:** Buluta canlı yayın, teslim videosunun son prodüksiyonu, ilk 48 saat dışındaki algoritmalar.
