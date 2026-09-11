# İlk 48 saat ortak sözleşme taslağı

Durum: TASK-004 kapsamında analitik görevinin sorumlusu tarafından ilgili görevlerin sorumlularıyla gözden geçirilip v0 olarak sabitlenecek öneri. Bu belge uygulama kodu veya gerçek seri kataloğu değildir.

## Veri ve katalog

Normalize observation alanları: `series_id`, `period_start`, `period_end`, `value`, `dimensions`, `source_snapshot_id`, `quality_flags`.

- Seri kimliği kaynağın gerçek kodunu içeren tekil kimliktir. Gerçek kod henüz bulunmadan üretilmiş kod kaynak kodu gibi sunulmaz.
- Tarihler ISO biçiminde tutulur. Dönem anlamı ve özgün gözlem frekansı katalogda bulunur.
- Değer sayı veya null olabilir; eksik veri sıfır değildir.
- Anahtar: seri + dönem + boyutlar + snapshot. Aynı snapshot'ta açıklanmamış tekrar kabul edilmez.
- `dimensions`: coğrafya, para birimi, banka/ürün grubu gibi ayrımları taşır; ilk dilimde sabit olsa da anlamı kayıtlıdır.

Katalog alanları: `series_id`, `source`, `source_code`, `name`, `unit`, `scale`, `native_frequency`, `measure_type`, `cumulative_type`, `rate_basis`, `aggregation_rule`, `metadata_status`, `source_url`.

`metadata_status`: `pending` veya `reviewed`. İlk analitik işlev yalnız gözden geçirilmiş üç seri üzerinde çalışır. Faiz aylıklaştırması analitik görevinin sorumlusu tarafından kaynak tanımına göre seçilir; yaklaşık yöntem kullanılıyorsa adı ve sınırı çıktı metadata'sında görünür. Bütün seri türlerine tek toplulaştırma kuralı uygulanmaz.

Source manifest: `source_snapshot_id`, `source_url`, `retrieved_at`, `content_hash`, `local_path`, `parser_version`. Erişim anahtarı manifestin parçası değildir.

## İlk işlem kümesi

1. `load_housing_table(start_month, end_month)`: katalogdaki onaylı kredi/faiz serilerini kullanır. Aylık takvimi ve metadata'yı döndürür.
2. `deflate_credit(base_artifact_id, base_version, base_month)`: aktif tablodaki kredi tutarını onaylı TÜFE serisiyle dönüştürür; yeni sürüm üretir.

İzin verilen tarih aralığı mevcut veri penceresiyle doğrulanır. Faiz/kredi seri seçimi ilk dilimde katalogdaki bu onaylı kimliklerle sınırlıdır; daha geniş keşif sonraki kapsamdır. İlk dilimin sınırı ürün sunumunda gizlenmez.

Plan alanları: `operation`, `arguments`, `output_type`. Yeni tablo üretiminde tarih parametreleri, devam sorusunda tablo id/sürüm ve baz ay zorunludur. Ek işlemler, serbest SQL/Python veya tanımsız argument kabul edilmez. Tarih alanları değişebildiği için örnek soruya sabitlenmiş plan kullanılmaz.

Model şemaya uysa bile uygulama; tarih aralığını, artifact varlığını, izinli işlemi, metadata onayını ve uygun girdileri yeniden kontrol eder. Geçersiz plan otomatik çalıştırılmaz.

## Tool sonucu ve tablo sürümü

ToolResult alanları: `status`, `artifact_id`, `version`, `data_ref`, `metadata`, `sources`, `warnings`, `error`.

- `status`: `ok`, `partial` veya `error`.
- `metadata`: kolon etiketleri/birimleri, dönem, baz ay varsa baz ay, frekans yöntemi, satır/eksik sayıları.
- `sources`: snapshot/seri veya URL belge referansları. PDF için sayfa; Excel için sheet/hücre; HTML için ilgili bölüm; resim için bölge varsa konumu.
- `error`: hatada `code` ve kullanıcıya anlaşılır `message`; başarılı durumda null.
- Büyük veriler `data_ref` ile taşınır; UI tabloyu buradan okur. Gizli sistem yolu son kullanıcıya kaynak açıklaması yerine gösterilmez.

İlk tablo: ay anahtarı + kredi tutarı + faiz. Çekirdek 2021–2025 örneğinde 60 takvim satırı; kaynak eksikleri null ve uyarıyla korunur. Kredi ve faiz birimleri kolon metadata'sındadır.

Reel sürüm: aynı ay anahtarları ve sıra; yalnız kredi değerleri dönüşür. Faiz aynı kalır; kredi etiketi seçilen baz ay fiyatlarını belirtir. İlk nominal sürüm değişmez. Sayısal hesap tam hassasiyette yapılır; yuvarlama görünümde uygulanır.

İlk 48 saatte artifact dosyaları ve küçük JSON manifesti yeterlidir. Aynı modülün arkasından SQLite'a geçmek daha sonra değerlendirilebilir. Ekip içinde tek güncel artifact üreten uygulama süreci başlangıç varsayımıdır.

## UI sınırı ve fixture kullanımı

UI yalnız bir uygulama giriş işlevini çağırır: soru metni + aktif artifact referansı → ToolResult. UI SQL veya finansal hesap içermez. Kaynak, birim, aktif sürüm ve uyarıları gösterir.

Sözleşme geliştirmek için küçük sentetik girdi/çıktı kullanılabilir; `fixture` etiketi görünür olmalı. Nihai kabulde gerçek veri/model kayıtları gerekir. Test çıktısıyla canlı sonucu aynı isim ve konumda saklamayın.

Sözleşme değişikliği: ilgili görevlerin sorumluları alanı ve gerekçeyi kaydeder, ilgili görevlerin sorumlularına devirden önce haber verir. Değişen örnek ToolResult aynı anda paylaşılır. Uzun onay süreci gerekmez.
