# TASK-006 — Reel dönüşümü ve kritik doğruluk kontrollerini ekle

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-002; TASK-005; TASK-009 ile entegrasyon.
- Mimari bağlantısı: A05, A08, A09. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

İlk devam sorusunun hesap ve tablo koruma doğruluğunu kanıtlamak.

## Adımlar

1. Baz ayı açık parametre olan reel dönüşüm işlevi yaz: nominal_t × TÜFE_baz / TÜFE_t.
2. Varsayılan demo bazını 2021-01 olarak açıkça göster; TÜFE eksikse sonucu boş/uyarı yap, faiz değerine dokunma.
3. Kaynak değerleriyle elle veya ayrı basit hesapla kontrol edilmiş üç ayı referans olarak kaydet.
4. Faiz hücreleri, ay anahtarları ve sıra korunuyor mu; nominal ilk sürüm duruyor mu kontrol et. Serbest ifadeyi çalıştırma.

## Teslim ve bitti koşulu

deflate_credit işlevi, referans hesap notu ve kritik testler.

- [ ] Referans hesapla belgelenmiş sayısal tolerans içinde uyuşuyor.
- [ ] Faiz, satır sayısı, tarih anahtarları ve sıra değişmiyor; kredi birim etiketi reel hale geliyor.
- [ ] Baz ayda reel değer nominal değere eşit; eksik TÜFE sıfır/bölme hatasına dönüşmüyor.
- [ ] Agent/backend görevinin sorumlusunun ürettiği yeni sürüm, eski tabloyu değiştirmiyor.

## Devir ve engel

**Devir:** Arayüz/URL görevinin sorumlusuna nominal/reel iki ToolResult; agent/backend görevinin sorumlusuna dönüşüm imzası ve hata koşulları ver.

**Engel halinde:** TÜFE erişimi yoksa doğruluk testini sentetik veride geliştirebilirsin; gerçek reel demo tamamlandı sayılmaz.

**Kapsam dışında:** KFE entegrasyonu, nedensellik, anomali ve change detection algoritmaları.
