# TASK-002 — Üç çekirdek seriyi normalize et

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-001; TASK-004.
- Mimari bağlantısı: A02, A03. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

İlk analizin kullanacağı güvenilir veri dilimini üretmek.

## Adımlar

1. Konut kredisi, faiz ve TÜFE için Ocak 2021–Haziran 2026 penceresini özgün frekansta edin. Kaynakta olmayan dönemleri ayrıca kaydet.
2. Raw dosyalara dokunmadan gözlemleri ortak şemaya çevir; tarih, Türkçe sayı biçimi, ölçek ve eksik değerleri kontrol et.
3. Tekrar çalıştırılabilir bir normalizasyon komutu ve Parquet çıktısı üret. Aylıklaştırmayı analitik görevinin sorumlusunun kuralına bırak.
4. Üç serinin baş/orta/son dönemlerinden örnek hücreleri kaynakla karşılaştır.

## Teslim ve bitti koşulu

Normalize Parquet, kısa seri kataloğu, raw bağlantıları ve çalıştırma komutu.

- [ ] Seri + dönem + boyut anahtarında açıklanmamış duplicate yok.
- [ ] Eksikler sıfıra çevrilmiyor; değer ve birim örnekleri kaynakla uyuşuyor.
- [ ] İkinci çalıştırma gözlemleri çoğaltmıyor; 2021–2025 örnek analizi için kapsam raporu var.

## Devir ve engel

**Devir:** İlk birkaç aylık normalize örneği erken analitik görevinin sorumlusuna ver; sonra tam pencereyle değiştir.

**Engel halinde:** 66 aylık pencere tamamlanamıyorsa eksik seriyi/dönemi belirt. Daha kısa gerçek veriyle entegrasyon sürer; 60 ay kabulü tamamlandı sayılmaz.

**Kapsam dışında:** Tüm verileri gold katmanına almak, kapsamı sessizce üç seriyle sınırlamak.
