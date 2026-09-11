# TASK-011 — Soru, tablo ve kaynak için sade ekran oluştur

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-007; TASK-004 ToolResult; TASK-009 gerçek bağlantısı sonra gelir.
- Mimari bağlantısı: A10, A08, A09. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Ekibin gerçek akışı ilk günden görmesini ve hataları fark etmesini sağlamak.

## Adımlar

1. Ekipte hızlı çalıştırılabilen tek Python UI yolunu seç; seçimi çalışan küçük bir örnekle doğrula.
2. Soru alanı, gönderme, durum/hata mesajı, sonuç tablosu, basit grafik ve kaynak alanı yap.
3. Önce etiketli fixture ToolResult göster; UI içinde hesaplama yazma.
4. agent/backend görevinin sorumlusunun tek uygulama işlevine bağla. Aktif tablo sürümü ve reel baz ayı görünür olsun; kaynağı açılabilir göster.

## Teslim ve bitti koşulu

Başarı, bekleme ve hata durumlarını gösterebilen sade ekran.

- [ ] Bir başka ekip üyesi soru gönderip sonucu görebiliyor.
- [ ] Birim ve kaynak görünür; işlem hatası başarılı sonuç gibi sunulmuyor.
- [ ] Fixture ile canlı veri ayrımı açık; gerçek bağlantıdan sonra fixture canlı çıktı olarak kalmıyor.

## Devir ve engel

**Devir:** Çalışan UI'yı agent/backend görevinin sorumlusuna ver; gerçek veri ve model bağlanmasını TASK-012'de denetle.

**Engel halinde:** UI kütüphanesi kurulumu uzarsa sade terminal gösterimiyle entegrasyonu sürdür; ekran kabulü ayrı açık kalsın.

**Kapsam dışında:** Tasarım sistemi, login, ayrı frontend/backend dağıtımı, detaylı grafik tasarımı.
