# TASK-005 — DuckDB ile kredi ve faiz tablosunu üret

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: TASK-004; TASK-002 ilk örneği.
- Mimari bağlantısı: A02, A03, A05. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Kullanıcıya gösterilecek ilk gerçek veri tablosunu üretmek.

## Adımlar

1. Yalnız kayıtlı veri kimliklerini alan load_housing_table işlevini oluştur; serbest SQL girdisi kabul etme.
2. 2021–2025 için aylık takvim iskeleti oluştur; kaynak tanımına uygun faiz hizalamasını uygula.
3. Kredi ve faizi ay üzerinden birleştir; duplicate, join çoğalması ve kaybolan ay kontrolü koy.
4. Hesaplanmış tablo, birim, kullanılan gerçek gözlem tarihleri, dönüşüm ve kaynak referanslarını ToolResult ile döndür.

## Teslim ve bitti koşulu

DuckDB sorgu/fonksiyonu, 60 aylık takvim üzerinde gerçek veri tablosu ve çalıştırma örneği.

- [ ] 60 takvim satırı var; eksik gözlemler görünür ve 60 dolu gözlem iddiası yapılmıyor.
- [ ] Stok bakiyeler toplanmıyor; faiz toplulaştırma yöntemi açık.
- [ ] Veri görevinin sorumlusu en az üç ayı kaynakla karşılaştırmış; join satır sayısını artırmıyor.

## Devir ve engel

**Devir:** İlk çalışan işlevi agent/backend görevinin sorumlusuna, ToolResult örneğini arayüz/URL görevinin sorumlusuna aynı gün ver.

**Engel halinde:** Tam veri gelmediyse etiketli fixture ile bağlantıyı bitir; gerçek veriyle kabul ayrı ve zorunlu.

**Kapsam dışında:** Genel amaçlı SQL üretici, tüm serilere otomatik frekans çıkarımı.
