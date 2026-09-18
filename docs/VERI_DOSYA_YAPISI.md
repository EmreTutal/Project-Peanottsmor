# Veri mimarisine göre dosya yapısı

**2026-09-18 düzeltmesi:** bu belge 11 Eylül'de, aşağıdaki `raw → normalized → curated` üç
katmanlı ("medallion") mimari ve bir DuckDB katalog katmanı planlanırken yazıldı. Ekip bunu görev
T18'de bilinçli olarak atladı (`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` §T18) —
**`normalized/`, `curated/`, `quality/`, `quarantine/` klasörleri iskelet olarak repoda duruyor
ama hiçbir kod onlara yazmıyor/onlardan okumuyor; DuckDB hiçbir yerde kullanılmıyor.** Gerçekte
çalışan yol: ham çekim → CSV tabanlı seri kataloğu → recipe kodu doğrudan katalog-bağlı
kolonlardan tablo üretir ve `artifacts/` altına yayımlar. Tam tarihsel karşılaştırma:
`Reports/2026-09-18_data-docs-reconciliation.md`. Aşağıdaki ağaç ve tablo, hangi klasörün
gerçekten kullanıldığını [KULLANILIYOR]/[KULLANILMIYOR] etiketiyle işaretleyerek düzeltilmiştir.

Gerçek akış ham kaynak → CSV katalog → kanıtlı sonuç (`artifacts/`) şeklindedir; ayrı bir
normalize/curated adımı yoktur (yukarıdaki düzeltmeye bakın). Klasör iskeletleri hâlâ dururken
kod yolu bunlardan çok daha kısa.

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
│       ├── catalog/            # Seri kataloğu (CSV registry dosyalarından), arama, domain graph
│       ├── lakehouse/          # CSV tabanlı tablo kurucu, read-only executor (DuckDB yok, T18)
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
│   ├── raw/                     # [KULLANILIYOR] ham çekim, ingestion/ yazar
│   │   ├── bddk/
│   │   │   ├── weekly/
│   │   │   ├── monthly/
│   │   │   └── finturk/
│   │   ├── evds/
│   │   └── web/
│   ├── normalized/              # [KULLANILMIYOR] iskelet, hiçbir kod yazmaz/okumaz
│   │   ├── bddk/
│   │   ├── evds/
│   │   └── web/
│   ├── curated/                 # [KULLANILMIYOR] iskelet, hiçbir kod yazmaz/okumaz
│   ├── catalog/                 # [KULLANILIYOR] CSV seri registry'leri (Parquet değil)
│   ├── manifests/                # [KULLANILIYOR] ingestion/snapshot kayıtları
│   ├── quality/                 # [KULLANILMIYOR] iskelet, hiçbir kod yazmaz/okumaz
│   ├── quarantine/               # [KULLANILMIYOR] iskelet, hiçbir kod yazmaz/okumaz
│   ├── handoff/                 # [KULLANILIYOR] sürümlü, gözden geçirilmiş ekip devir paketleri
│   ├── artifacts/               # [KULLANILIYOR] soruya özel tablo/kanıt sürümleri
│   └── runs/                    # [KULLANILIYOR] analiz çalıştırma durumu
└── runtime/                    # İçerikler Git dışında
    ├── db/                      # [KULLANILMIYOR] DuckDB planlanmıştı (T18'de atlandı); boş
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
| ~~Normalize gözlem~~ | ~~`data/normalized/<source>/<dataset_id>/<snapshot_id>/part-0001.parquet`~~ | **[KULLANILMIYOR]** planlanmıştı, hiçbir kod bu yolu yazmıyor. Recipe'ler kataloğa bağlı kolonları doğrudan ham/handoff CSV'lerinden okur. |
| Veri sürümü kaydı | `data/manifests/snapshots/<snapshot_id>.json` | Girdi/çıktı dosyaları ve hash'leri, şema/parser/kural sürümleri, kalite sonucu |
| **Seri kataloğu (gerçek)** | `data/handoff/day1/series_registry.csv`, `data/catalog/series_registry_full_v1.csv`, `series_bindings.csv`, `series_aliases.csv` | Birim, frekans, stok/akım, kapsam ve kaynak metadata'sı — **CSV**, Parquet değil. Yükleyici: `src/peanottsmor/catalog/loader.py`, `src/peanottsmor/analytics/column_semantics.py`. |
| ~~Ortak analiz tablosu~~ | ~~`data/curated/<dataset_id>/<snapshot_id>/table.parquet`~~ | **[KULLANILMIYOR]** planlanmıştı. Dönüşümler (reel kredi vb.) doğrudan `src/peanottsmor/analytics/recipes/` kodunda hesaplanır, ayrı bir curated katmanı yok. |
| ~~Kalite ve kapsam~~ | ~~`data/quality/<run_id>/checks.json`~~ | **[KULLANILMIYOR]** planlanmıştı, hiçbir kod bu yolu yazmıyor. |
| ~~Karantina kaydı~~ | ~~`data/quarantine/<run_id>/issues.json`~~ | **[KULLANILMIYOR]** planlanmıştı, hiçbir kod bu yolu yazmıyor. |
| Soruya özel sonuç | `data/artifacts/<artifact_id>/v0001/` | `table.csv`, `result.json`, `metadata.json`, `evidence.json` birlikte saklanır (bkz. aşağıdaki "Analiz çıktısının iç yapısı") |
| ~~Yerel sorgu dosyası~~ | ~~`runtime/db/lakehouse.duckdb`~~ | **[KULLANILMIYOR]** — DuckDB görev T18'de bilinçli atlandı (`STATUS_AND_WORK_SPLIT.md` §T18). Lakehouse tablosu doğrudan CSV/registry'den bellekte kurulur, kalıcı bir sorgu dosyası yok. |

`source`: `bddk`, `evds` veya `web`. `dataset_id` katalogda kayıtlı, dosya adına uygun bir kimliktir; gerçek seri kodu ayrıca metadata'da tutulur. Tarih bilgisi dosya adından tahmin edilmez, veri ve manifest alanlarından okunur.

Ham ve handoff verisi **CSV** olarak tutulur (Parquet değil) — küçük veri hacmi için yeterli
görüldü ve öyle kaldı.

## Sürüm ve izlenebilirlik

- `ingest_id` bir çekim çalışmasını, `analysis_id`/`artifact_id` bir kullanıcı analizini tanımlar. Kimlikler çakışmayacak biçimde üretilir; UTC zaman ve rastgele kimlik birlikte kullanılabilir.
- Hash dosya bütünlüğü ve tekrar tespiti içindir; tek başına çekim veya analiz kimliğinin yerini almaz.
- Raw dosya üzerinde temizlik yapılmaz. Yeniden çekilen içerik yeni manifestle kaydedilir; aynı içeriğin tekrarını tespit etmek için hash kullanılır.
- Kaynak URL'sine ek olarak dosya, seri/gözlem, PDF sayfası veya Excel hücresi gibi kanıt konumu korunur. Anahtar/token içeren URL ve HTTP başlıkları manifest veya loga yazılmaz.
- ~~Normalize/curated çıktı önce tamamlanır...~~ **[KULLANILMIYOR]** — bu adım hiç uygulanmadı, T18 ile atlandı. Artifact yayımı doğrudan recipe çalıştırmasından sonra olur (aşağıya bakın).

## Analiz çıktısının iç yapısı (gerçek — `src/peanottsmor/evidence/artifacts.py`)

```text
data/artifacts/<artifact_id>/
├── v0001/
│   ├── table.csv           # Parquet değil, CSV
│   ├── result.json         # Bu sürümü üreten script/recipe'nin sonucu
│   ├── metadata.json       # Üst sürüm referansı, kolonlar, sha256'lar
│   └── evidence.json       # Kaynaklar, doğrulama kontrolleri, kanıt derecesi
└── v0002/
    └── ...
```

`plan.json`/`chart.json`/`report.md` planlanmıştı, kod tarafında yok — grafikler istekte
üretilip doğrudan UI'da gösterilir, ayrı bir dosya olarak saklanmaz. `metadata.json`: üst sürüm
referansı, kolonlar, hash'ler. `evidence.json`: kaynaklar, doğrulama kontrol listesi, kanıt
derecesi. `result.json`: hangi script'in hangi parametrelerle bu sürümü ürettiği.

“Bu tabloyu bozmadan” devam sorusu yeni sürüm üretir. Önceki tablo değiştirilmez; yeni sürümde korunacak satır/kolonlar kontrol edilir. Grafik, sonucu üreten soru cevaplanırken UI'da anlık kurulur, ayrı bir dosya olarak saklanmaz. Kurumlar arası ortak veri birleştirmesi planlanan `curated/` katmanı yerine, kullanıcıya özel her filtre/çıktı doğrudan `artifacts/` içinde, ilgili recipe'nin ürettiği sürüm olarak saklanır.

## Git ve paylaşım

Git'e girenler: kod, belgeler, gözden geçirilmiş gizli olmayan yapılandırma, küçük test örnekleri ve klasör yer tutucuları.

Git'e girmeyenler: indirilen raw dosyalar, normalize/curated veriler, otomatik katalog/manifest/kalite kayıtları, kullanıcı analizleri, yerel veritabanları, loglar, geçici dosyalar ve kimlik bilgileri. `.gitignore` varsayılan `data/` ve `runtime/` alanlarında bu ayrımı uygular; bu alanların dışına veri yazılması ayrıca gözden geçirilmelidir.

Ekip arasında büyük veri aktarımı Kloudeks'te sağlanan kalıcı alan veya başka onaylı paylaşım alanıyla yapılacak. Bu alanın gerçekten mevcut olduğu henüz doğrulanmadı; belirli bir bucket, mount veya GPU kaynağı varsayılmıyor. Aynı göreli dosya düzeni korunarak kaynak snapshot manifestiyle paylaşım yapılır. Yalnız Git clone yapmak gerçek veriyi getirmez.

Veri kökü farklı bir diske/buluta taşındığında yollar ortak ayar katmanından çözülecek. Kişiye özel mutlak yollar kodda tutulmayacak. Ayar yükleyicisi ve çalıştırma komutları henüz uygulama kapsamına alınmadı.

İlgili belgeler: [Mimari kararlar](MIMARI_KARARLAR.md), [veri alanı](../data/README.md), [kod modülleri](../src/README.md), [yapılandırma](../config/README.md).
