# TASK-003 — Veri kapsamı ve sonraki temin planını çıkar

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-001 ve TASK-002 bulguları.
- Mimari bağlantısı: A02, A03. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Konut örneğini geliştirirken hackathonun geniş veri kapsamını kaybetmemek.

## Adımlar

1. BDDK haftalık, aylık, FinTürk ve EVDS için erişim yolunu, frekansı, alınan ve henüz alınmayan kapsamı listele.
2. EVDS katalog erişimini dene; başarılıysa katalog snapshot'ını kaydet. Başarısızsa nedenini ve alternatif yolu yaz.
3. Sonraki toplu temin için bölümlendirme, checkpoint, tekrar deneme ve kapasite belirsizliklerini kısa not et.
4. analitik görevinin sorumlusunun seri tanımı ve hizalama geri bildirimini kataloğa işle.

## Teslim ve bitti koşulu

docs/data/COVERAGE.md ve elde edilebildiyse katalog snapshot referansı.

- [ ] İndirilen veri ile yalnız keşfedilen seri ayrılmış.
- [ ] Her veri ailesinin bir sonraki somut adımı ve engeli var.
- [ ] Üç seriyle biten ilk denemenin tüm yarışma kapsamını tamamlamadığı açık.

## Devir ve engel

**Devir:** 48 saat değerlendirmesinde sonraki veri görevlerini bu tablodan çıkar.

**Engel halinde:** Katalog çekimi uzarsa veri ailesi düzeyinde dürüst envanter teslim et; sayısal seri sayısı uydurma.

**Kapsam dışında:** İlk 48 saatte tüm verilerin eksiksiz teminini garanti etmek.
