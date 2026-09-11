# TASK-010 — Bir URL çıkarımını çalıştır, dört formatı değerlendir

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-004 tool sonucu; ön inceleme paralel başlayabilir.
- Mimari bağlantısı: A07, A09. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Demo sırasında yeni URL beklentisini erkenden teknik olarak sınamak.

## Adımlar

1. Açık erişimli gerçek HTML, Excel, metin PDF ve resim için birer örnek URL belirle; biçim, erişim ve parser/OCR ihtiyacını kaydet.
2. En kolay gerçek tablo/metin içeren formatı seç ve URL → içerik → çıkarılmış alanlar → kaynak referansı yolunu çalıştır.
3. Sayfa/hücre/bölüm konumunu ve çekim zamanını koru; sonucu kaynağı açarak kontrol et.
4. Diğer üç format için denemenin sonucunu veya deneme yapılamama nedenini yaz. Vision erişimi bilinmiyorsa destek var sayma.

## Teslim ve bitti koşulu

Bir çalışan URL işlevi ve dört satırlık format/risk tablosu.

- [ ] Bir gerçek URL'den anlamlı alan/değer çıkarılıyor; kaynakta nereden alındığı gösteriliyor.
- [ ] Diğer formatlar için erişim/ayrıştırma/OCR durumu dürüstçe ayrı belirtilmiş.
- [ ] Timeout ve okunamayan içerik görünür hata; özel/yerel ağ URL'leri ve yönlendirmeler doğrulanıyor.

## Devir ve engel

**Devir:** Agent/backend görevinin sorumlusuna ToolResult ve sonraki OCR/vision ihtiyacını; TASK-012'ye URL demo örneğini ver.

**Engel halinde:** İlk kaynak erişilemiyorsa başka açık kaynakla dene ve engelli kaynağı kaydet.

**Kapsam dışında:** Dört formatın tümünde kusursuz çıkarım, genel web crawler veya kapsamlı web search.
