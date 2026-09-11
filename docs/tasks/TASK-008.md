# TASK-008 — Kloudeks erişimi ve yapılandırılmış plan denemesi

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-007; TASK-004 çıktı şeması.
- Mimari bağlantısı: A04, A06. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Model erişimini ve agent'ın plan üretme yeteneğini gerçek ortamda doğrulamak.

## Adımlar

1. Doküman/panelden tam model adı, hazır API/GPU ayrımı, desteklenen protokol, kota ve JSON/vision özelliklerini kaydet.
2. Hazır API varsa küçük adapter ile tek gerçek istek yap. API anahtarını ortamdan oku ve loglama.
3. Üç farklı Türkçe istekle izinli plan üret: kredi/faiz tablosu, belirli tarih aralığı, mevcut tabloyu reel hale getirme.
4. Şemayı uygulamada doğrula; gerekirse bir biçim düzeltme denemesi yap. Hâlâ bozuksa tool çalıştırma. Modelden gelen serbest kodu yürütme.

## Teslim ve bitti koşulu

Model yetenek notu, çalışan adapter, üç plan örneği ve gözlenen süreler.

- [ ] En az bir gerçek model çağrısının sonucu ve tam model kimliği kayıtlı; secret yok.
- [ ] Plan şeması dışındaki veya izinsiz işlem reddediliyor.
- [ ] Değişik tarih isteği planda gerçekten değişiyor; tek soruya sabit cevap yok.

## Devir ve engel

**Devir:** Adapter ve doğrulanmış Plan nesnesini TASK-009'a bağla; vision erişim bilgisini arayüz/URL görevinin sorumlusuna ilet.

**Engel halinde:** Erişim engeli sürerse engel sahibini belirle ve fixture planla runner geliştirmeye geç. Yalnız GPU varsa serving işi ayrı risk; model çağrısı başarıldı sayılmaz.

**Kapsam dışında:** Model benchmark platformu, fine-tuning, otomatik çoklu model yönlendirme.
