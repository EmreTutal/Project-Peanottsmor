# Veri mimarisine göre dosya yapısı

Bu yapı ham kaynak → normalize gözlem → onaylı analiz verisi → kanıtlı sonuç akışını düzenler. Klasörler oluşturuldu; içlerindeki veri işleme ve agent işlevleri henüz uygulanmadı. Yeni görev planı bu yapının üzerine hazırlanabilir.

## Repo ağacı

```text
Project-Peanottsmor/
├── README.md
├── .gitignore
├── HACKATHON_KOORDINASYON_PLANI.md
├── docs/
│   ├── MIMARI_KARARLAR.md
│   └── VERI_DOSYA_YAPISI.md
├── config/
│   ├── sources/                # Gözden geçirilmiş kaynak tanımları
│   └── metrics/                # Seri eşleştirmeleri ve dönüşüm kuralları
├── src/
│   └── peanottsmor/
│       ├── contracts/          # Ortak veri/plan/tool/kanıt şemaları
│       ├── config/             # Ayar ve yol çözümü
│       ├── ingestion/          # Resmî kaynaklardan çekim
│       ├── normalization/      # Tip, tarih, birim, kalite
│       │   └── parsers/        # Kaynak bazlı ayrıştırıcılar
│       ├── catalog/            # Seri kataloğu, arama, domain graph
│       ├── lakehouse/          # Snapshot, DuckDB görünümleri, read-only executor
│       ├── analytics/
│       │   ├── primitives/     # İzinli deterministik işlemler
│       │   └── recipes/        # Sürümlü analiz recipe'leri
│       ├── validation/         # Semantik, plan, yöntem, sonuç doğrulayıcıları
│       ├── evidence/           # Kanıt defteri
│       ├── orchestration/      # Faz makinesi ve completion politikası
│       ├── llm/                # Sağlayıcı adapter'ı, planner, narrator
│       ├── tools/              # Tipli tool registry
│       ├── web/                # URL, format çıkarımı, web arama
│       └── ui/                 # Soru, tablo, grafik, kaynak ekranı
├── scripts/                    # Modülleri çağıran komut girişleri
├── tests/
│   └── fixtures/               # Küçük ve açıkça etiketli test örnekleri
├── data/                       # İçerikler Git dışında
│   ├── raw/
│   │   ├── bddk/
│   │   │   ├── weekly/
│   │   │   ├── monthly/
│   │   │   └── finturk/
│   │   ├── evds/
│   │   └── web/
│   ├── normalized/
│   │   ├── bddk/
│   │   ├── evds/
│   │   └── web/
│   ├── curated/
│   ├── catalog/
│   ├── manifests/
│   ├── quality/
│   ├── quarantine/
│   ├── artifacts/
│   └── runs/
└── runtime/                    # İçerikler Git dışında
    ├── db/
    ├── logs/
    └── tmp/
```

Boş klasörler Git'te `.gitkeep` ile tutulur. Klasör açıklamaları ilgili README dosyalarındadır. Bu yapı ayrı servis veya ayrı veritabanı sayısı anlamına gelmez; başlangıçta tek modüler Python uygulaması yeterlidir.

## Veri hangi dosyaya yazılacak?

Aşağıdaki yollar isimlendirme sözleşmesidir; gerçek veri veya hazır çıktı değildir. Köşeli yer tutucular uygulama tarafından üretilen güvenli kimliklerle değiştirilecek; kullanıcı URL'si veya serbest metni dosya yolu yapılmayacak.

| İçerik | Yol örneği | Kural |
|---|---|---|
| BDDK aylık ham dosya | `data/raw/bddk/monthly/<ingest_id>/part-0001.xlsx` | Orijinal dosya ve uzantı korunur |
| EVDS ham yanıt | `data/raw/evds/<ingest_id>/part-0001.json` | Yanıtın orijinal biçimi korunur; başka biçim gelirse zorla JSON yapılmaz |
| URL belgesi | `data/raw/web/<ingest_id>/document.pdf` | Algılanan gerçek biçim kullanılır |
| Çekim kaydı | `data/manifests/ingestion/<ingest_id>.json` | URL, güvenli istek parametreleri, zaman, hash, dosya yolu ve kaynak kimliği |
| Normalize gözlem | `data/normalized/<source>/<dataset_id>/<snapshot_id>/part-0001.parquet` | Özgün gözlem frekansı; temizlenmiş şema ve kalite işaretleri |
| Veri sürümü kaydı | `data/manifests/snapshots/<snapshot_id>.json` | Girdi/çıktı dosyaları ve hash'leri, şema/parser/kural sürümleri, kalite sonucu |
| Seri kataloğu | `data/catalog/<catalog_version>/series.parquet` | Birim, frekans, stok/akım, kapsam ve kaynak metadata'sı |
| Ortak analiz tablosu | `data/curated/<dataset_id>/<snapshot_id>/table.parquet` | Onaylı birleştirme/hizalama ve dönüşüm sonucu; ihtiyaç varsa üretilir |
| Kalite ve kapsam | `data/quality/<run_id>/checks.json` | Beklenen/alınan kapsam, duplicate, eksik, birim ve örnek hücre kontrolleri |
| Karantina kaydı | `data/quarantine/<run_id>/issues.json` | Sorunlu raw veya normalize dosyaya referans; orijinal dosya değiştirilmez |
| Soruya özel sonuç | `data/artifacts/<analysis_id>/v0001/` | Tablo, plan, kaynak/kanıt ve çıktı sürümü birlikte saklanır |
| Yerel sorgu dosyası | `runtime/db/lakehouse.duckdb` | Parquet ve manifestlerden yeniden kurulabilir |

`source`: `bddk`, `evds` veya `web`. `dataset_id` katalogda kayıtlı, dosya adına uygun bir kimliktir; gerçek seri kodu ayrıca metadata'da tutulur. Tarih bilgisi dosya adından tahmin edilmez, veri ve manifest alanlarından okunur.

Başlangıçta küçük bir veri grubuna bir/birkaç Parquet dosyası yeterlidir. Her seri veya gün için ayrı dosya açmak zorunlu değildir. Kaynak/veri grubu bazlı dosyalama kullanılır; yıl gibi ek bölümlendirme ölçülen hacim veya sorgu ihtiyacıyla eklenir.

## Sürüm ve izlenebilirlik

- `ingest_id` bir çekim çalışmasını, `snapshot_id` yayımlanmış veri sürümünü, `analysis_id` kullanıcı analizini tanımlar. Kimlikler çakışmayacak biçimde üretilir; UTC zaman ve rastgele kimlik birlikte kullanılabilir.
- Hash dosya bütünlüğü ve tekrar tespiti içindir; tek başına çekim veya analiz kimliğinin yerini almaz.
- Raw dosya üzerinde temizlik yapılmaz. Yeniden çekilen içerik yeni manifestle kaydedilir; aynı içeriğin tekrarını tespit etmek için hash kullanılır.
- Normalize/curated çıktı önce tamamlanır ve kontrol edilir; sonra tamamlanmış snapshot manifesti yayımlanır. Tamamlanmamış çıktı analize açılmaz. Geçici dosyalar `runtime/tmp/` alanındadır.
- Yeniden normalize etme yeni snapshot üretir. Manifest girdilerin yanı sıra kullanılan katalog sürümünü, kural dosyalarını ve kod sürümünü de belirtir. Başarılı snapshot tek ingestion yazarıyla yayımlanır.
- Kaynak URL'sine ek olarak dosya, seri/gözlem, PDF sayfası veya Excel hücresi gibi kanıt konumu korunur. Anahtar/token içeren URL ve HTTP başlıkları manifest veya loga yazılmaz.
- Kalite kontrolünü geçemeyen kayıt için sorun ve kaynak referansı tutulur. Eksik gözlem sıfıra çevrilmez; bilinmeyen semantik otomatik onaylanmaz.

Manifest yayımlama ve yazıcı kısıtları henüz uygulanmış özellikler değil, uygulanacak davranış kurallarıdır.

## Analiz çıktısının iç yapısı

```text
data/artifacts/<analysis_id>/
├── v0001/
│   ├── table.parquet
│   ├── plan.json
│   ├── metadata.json
│   ├── evidence.json
│   ├── chart.json             # Grafik istendiyse
│   └── report.md              # Rapor istendiyse
└── v0002/
    └── ...
```

`metadata.json`: üst sürüm referansı, giriş snapshot/katalog sürümleri, kolon/birimler, baz ay, frekans dönüşümü ve kontroller. `evidence.json`: sonuç hücresi/iddia → kaynak ve hesaplama ilişkisi. `plan.json`: yürütülen izinli işlemler; modelin gizli muhakemesi değil uygulama işlem planı.

“Bu tabloyu bozmadan” devam sorusu yeni sürüm üretir. Önceki tablo değiştirilmez; yeni sürümde korunacak satır/kolonlar kontrol edilir. Grafik ve rapor aynı tablo sürümünden üretilir. Kurumlar arası ortak veri birleştirmesi `curated/`, bu veriden kullanıcıya özel filtre/çıktı `artifacts/` içindedir.

## Git ve paylaşım

Git'e girenler: kod, belgeler, gözden geçirilmiş gizli olmayan yapılandırma, küçük test örnekleri ve klasör yer tutucuları.

Git'e girmeyenler: indirilen raw dosyalar, normalize/curated veriler, otomatik katalog/manifest/kalite kayıtları, kullanıcı analizleri, yerel veritabanları, loglar, geçici dosyalar ve kimlik bilgileri. `.gitignore` varsayılan `data/` ve `runtime/` alanlarında bu ayrımı uygular; bu alanların dışına veri yazılması ayrıca gözden geçirilmelidir.

Ekip arasında büyük veri aktarımı Kloudeks'te sağlanan kalıcı alan veya başka onaylı paylaşım alanıyla yapılacak. Bu alanın gerçekten mevcut olduğu henüz doğrulanmadı; belirli bir bucket, mount veya GPU kaynağı varsayılmıyor. Aynı göreli dosya düzeni korunarak kaynak snapshot manifestiyle paylaşım yapılır. Yalnız Git clone yapmak gerçek veriyi getirmez.

Veri kökü farklı bir diske/buluta taşındığında yollar ortak ayar katmanından çözülecek. Kişiye özel mutlak yollar kodda tutulmayacak. Ayar yükleyicisi ve çalıştırma komutları henüz uygulama kapsamına alınmadı.

İlgili belgeler: [Mimari kararlar](MIMARI_KARARLAR.md), [veri alanı](../data/README.md), [kod modülleri](../src/README.md), [yapılandırma](../config/README.md).
