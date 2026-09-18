# EVDS ve BDDK ilk ham veri çekimi

Tarih: 11 Eylül 2026; kapsam kararı 15 Eylül 2026'da güncellendi. Bu akış mevcut `raw → normalized → curated → artifact` mimarisinin ilk basamağını uygular. Sürümlenen veri dilimi 2021-01–2026-06 arasındaki 66 aylık konut kredisi tablosu ve haftalık konut kredi faizidir. Q01 kendi metni gereği bu verinin 2021-01–2025-12 arasındaki 60 ayını kullanır. TÜFE ve KFE ilk çekime dahil değildir; slayttaki devam sorularına geçildiğinde eklenir.

## Neden bu dört veri?

| İş ihtiyacı | Kaynak / seri | Raw frekans | Raw katmandan sonraki kural |
|---|---|---:|---|
| Konut kredisi bakiyesi | BDDK aylık, `kalemSutun=1534`, Sektör | Aylık | TP, YP ve Toplam korunur; stoktur |
| Yeni konut kredi faizi | EVDS `TP.KTF12` | Haftalık | Normalized'da haftalık kalır; curated tabloda takvim ayı ortalaması ayrı dönüşüm olarak üretilir |
| Sonraki adım: konut fiyatı | EVDS `TP.KFE.TR` | Aylık | İlk çekime dahil değil; KFE ekleme devam sorusunda left join edilir |
| Sonraki adım: fiyat düzeyi | EVDS `TP.FE25.OKTG01` ve tarihsel köprü adayı `TP.FE.OKTG01` | Aylık | İlk çekime dahil değil; reel dönüşüm devam sorusunda kapsam ve baz kontrolüyle alınır |

Seri adları ve kodları 11 Eylül 2026'da EVDS3 katalog sayfalarından doğrulandı. BDDK'nın `1534` sütun kimliği resmî aylık gelişmiş raporda 66 satır döndürerek 15 Eylül 2026'da tekrar kontrol edildi. BDDK web rapor ucu sürümlenmiş kamu API'si sayılmadığından bu kimlik için sözleşme testi ve kaynak değişikliği alarmı gerekir.

## Kurulum

Python 3.11 veya üzeri yeterlidir; ham çekim modülünün haricî paket bağımlılığı yoktur.

```powershell
cd Project-Peanottsmor
python -m pip install -e .
Copy-Item .env.example .env
```

`.env` otomatik okunmaz. En kolay ve güvenli yol, anahtarı hiçbir dosyaya veya komut satırına yazmadan `first-slice` komutunu çalıştırmaktır. Komut anahtarı ekranda göstermeyen bir istemle sorar. Otomasyon gerekiyorsa anahtarı çalışan kabuğun ortamında tanımlayın:

```powershell
$env:EVDS_API_KEY = "<yalnızca kendi yerel kabuğunuzda gerçek anahtar>"
```

Anahtar EVDS profilinden alınır. URL parametresine, config dosyasına, manifest'e veya loga yazılmaz; yalnız `key` HTTP request header'ında gider.

## İlk çekim

Yalnız doğrulanmış BDDK 66 aylık konut kredisi cevabı:

```powershell
peanottsmor-ingest bddk-monthly --start 2021-01 --end 2026-06
```

Slayttaki ilk konut örneği için BDDK bakiyesi ve EVDS faiz serisi birlikte:

```powershell
peanottsmor-ingest first-slice --start 2021-01 --end 2026-06
```

`EVDS_API_KEY` ortamda yoksa bu komut anahtarı sizden gizli olarak ister. Anahtarı bu sohbete yapıştırmayın.

Tek bir EVDS serisini yeniden çekmek:

```powershell
peanottsmor-ingest evds `
  --dataset-id housing_loan_rate_flow_weekly `
  --series TP.KTF12 `
  --start 01-01-2021 `
  --end 30-06-2026
```

Her başarılı istek yeni bir `ingest_id` üretir. Aynı tarih aralığı yeniden çekilse bile önceki raw dosya değişmez.

## Oluşan dosyalar

```text
data/raw/bddk/monthly/<ingest_id>/part-0001.json
data/raw/evds/<ingest_id>/part-0001.json
data/manifests/ingestion/<ingest_id>.json
```

Raw dosya HTTP yanıtının birebir byte'larıdır. Manifest; güvenli istek parametreleri, kaynak URL'si, UTC zamanları, HTTP metadata'sı, dosya yolu, boyut ve SHA-256 tutar. EVDS anahtarı tutulmaz. Raw/manifest içerikleri `.gitignore` kapsamındadır.

## İlk kalite kapısı

Normalize işine geçmeden önce:

1. BDDK yanıtı `success=true`, satır sayısı 66, ay anahtarı tekil, `TP + YP = Toplam` farkı yalnız kaynak yuvarlaması sınırında olmalı.
2. EVDS her seri için beklenen 2021-01–2026-06 tarih kapsamını vermeli; `TP.FE25.OKTG01` bu pencereyi kapsamıyorsa tarihsel seriyle örtüşme raporu üretilmeli.
3. Eksik değer sıfıra çevrilmemeli. Ham frekans değiştirilmemeli.
4. BDDK'dan ilk, orta ve son ay; EVDS'den en az iki gözlem kaynak ekranıyla elle karşılaştırılmalı.
5. Aynı hash tekrar geldiyse yeni çekim manifest'i korunur, downstream snapshot gereksiz yere yeniden yayımlanmaz.

## Sonraki adım — gerçekleşen (2026-09-18 itibarıyla düzeltildi)

Bu belge yazıldığında (11 Eylül) planlanan sonraki adım bir Parquet/DuckDB katalog katmanıydı.
Ekip bunu görev T18'de bilinçli olarak atladı
(`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md` §T18) — gerçekleşen mimari farklı:

- Ham çekimden sonra veri, ayrı bir "normalized"/"curated" Parquet katmanından geçmiyor. Katalog
  doğrudan CSV dosyaları: `data/handoff/day1/series_registry.csv`,
  `data/catalog/series_registry_full_v1.csv`, `series_bindings.csv`, `series_aliases.csv` —
  `src/peanottsmor/catalog/loader.py` ve `src/peanottsmor/analytics/column_semantics.py` bunları
  doğrudan okur.
- Reel kredi gibi dönüşümler ayrı bir "curated" katmanında değil, ilgili recipe kodunun içinde
  hesaplanır (`src/peanottsmor/analytics/recipes/`), her recipe kendi girdisini kataloğa bağlar ve
  kendi çıktısını yayımlar.
- `data/normalized/`, `data/curated/`, `data/quality/`, `data/quarantine/` klasörleri repoda
  duruyor ama hiçbir kod onlara yazmıyor/onlardan okumuyor — iskelet olarak kaldı, kullanılmadı.

Tam tarihsel karşılaştırma (11 Eylül planı vs. gerçekleşen): `Reports/2026-09-18_data-docs-reconciliation.md`.
Güncel dosya/klasör sözleşmesi için: [`docs/VERI_DOSYA_YAPISI.md`](VERI_DOSYA_YAPISI.md).

Faiz serisi reel dönüşümden etkilenmez; KFE veri dilimine eklenirken 66 BDDK satırı left join ile korunur. Daha dar bir soru penceresi seçildiyse yalnız o pencerenin satırları korunur.
