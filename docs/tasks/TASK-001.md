# TASK-001 — BDDK ve EVDS erişimini gerçek örnekle doğrula

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: Ortak açılış; TASK-004 taslağıyla paralel.
- Mimari bağlantısı: A02, A03. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Veri erişiminin ekibi durdurmasını erken önlemek.

## Adımlar

1. BDDK konut kredisi, EVDS konut kredisi faizi ve TÜFE için kaynak/seri adaylarını bul. Kodları gerçek katalogdan kaydet.
2. Her iki kaynaktan küçük bir gerçek örnek al; orijinal yanıtı/dosyayı sakla. API erişimi yoksa resmî manuel indirmeyi geçici yol olarak dene.
3. Kaynak URL, çekim zamanı, seri adı/kodu, birim, özgün frekans ve stok/akım anlamını kaydet. Bir faiz serisini sırf adı benziyor diye seçme.

## Teslim ve bitti koşulu

Kaynak manifesti, iki kurumdan gerçek örnek ve üç seri için kaynak/erişim tablosu.

- [ ] İki kurumun örneği analitik görevinin sorumlusu tarafından kaynağa bakılarak açılabiliyor.
- [ ] Eksik erişim veya belirsiz seri açıkça işaretli; anahtar/parola çıktı ve loglarda yok.

## Devir ve engel

**Devir:** İlk gerçek örnek hazır olur olmaz analitik görevinin sorumlusuna raw örnek ve alan açıklaması ver; tam veri setini bekletme.

**Engel halinde:** Erişim sorunu ilerlemeyi durdurursa agent/backend görevinin sorumlusuna bildir. Resmî export ile ilerle; otomatik çekim başarılmış sayılmaz.

**Kapsam dışında:** Bütün EVDS kataloğunu indirmek, genel crawler yazmak.
