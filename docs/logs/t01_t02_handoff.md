# T01 → T02 devir notu

Bu not, T01’de eklenen kodu devralıp T02’yi uygulayacak model içindir. Genel
ürün planının yerine geçmez; T02 gereksinimleri için
`docs/Vision/Goal_Uygulama_Plani.md` okunmalıdır.

## T01’in teslim ettiği şeyler

### Yeni raw-ingestion girişleri

`src/peanottsmor/ingestion/bddk.py`

- `fetch_monthly_raw(..., chunk_key=None)`: Eski aylık BDDK yolu korunuyor.
- `fetch_weekly_raw(...)`: Önce haftalık landing sayfasından anti-forgery token
  alır, aynı cookie jar ile POST eder, yalnız `TabloExcelGelismis2` taşıyan HTML
  cevabını Bronze’a yazar. Token manifestte **yoktur**.
- `fetch_finturk_raw(...)`: FinTürk JSON’unu `family="finturk"` altında saklar;
  şehir filtresi (`sehirList[0]`) manifestte korunur.

`src/peanottsmor/ingestion/evds.py`

- `fetch_series_raw(..., chunk_key=None)`: Eski EVDS serisi yolu korunuyor;
  `EVDS_API_KEY` yalnız HTTP header’dadır.
- `fetch_inventory_page_raw(...)`: `categories`, `datagroups` veya `serieList`
  metadata sayfasını değişmeden Bronze’a yazar.
- `sync_full_inventory(...)`: Önce data-group listesini, sonra her group’un
  `serieList` sayfalarını çeker. `totalCount` ya da açık `hasMore` varsa sonraki
  sayfayı alır. `InventorySyncResult.series`, kaynakta görülen kod/title/group
  listesidir; bu liste katalog onayı veya canlı kapsam kanıtı değildir.

`src/peanottsmor/ingestion/sync.py`

- `iter_month_chunks`, `iter_date_chunks` ve `completed_chunk_keys` T01’in
  resume sözleşmesidir. Yalnız aynı source/family/dataset için `status=complete`
  ve aynı `chunk_key` olan manifest tekrar atlanır. Başarısız ya da yarım istek
  hiçbir zaman hazır sayılmaz.

CLI karşılıkları `src/peanottsmor/ingestion/cli.py` içindedir:

```text
bddk-monthly [--chunk-months N --resume]
bddk-weekly [--chunk-days N --resume]
bddk-finturk
evds [--chunk-days N --resume]
evds-inventory [--show-series]
```

Var olan `bddk-monthly` ve `evds` komutlarını kaldırmayın veya yeniden
adlandırmayın.

### Bronze → Silver sözleşmesi

`src/peanottsmor/normalization/parsers/bddk.py` ve
`src/peanottsmor/normalization/materialize.py` şunları ekledi:

- `parse_weekly_report` / `materialize_bddk_weekly_silver`: native `weekly`.
- `parse_finturk_report` / `materialize_finturk_silver`: native `quarterly`.
  FinTürk row’unda `entity`, `entity_key`, `entity_kind`, `table_id`, `party`
  ve varsa `group` `Observation.dimensions` içinde kalır. Aynı
  `(period, entity, group)` iki kez gelirse parser reddeder.
- `SILVER_COLUMNS` içine `dimensions` eklendi. Bu alan sorted JSON metnidir;
  Silver tüketicileri onu silmemeli veya paneli düz seri gibi yorumlamamalıdır.
- Aylık materializer artık yalnız `family="monthly"`, haftalık yalnız
  `family="weekly"`, FinTürk yalnız `family="finturk"` Bronze manifestini
  kabul eder. Bu kasıtlı family kapısı yanlış parser kullanımını engeller.
- Her Silver yayın immutable, manifest/hash/provenance bağlıdır; parse hatası
  `data/quarantine/` altında kalır, `data/normalized/` yayımlanmaz.

`src/peanottsmor/lakehouse/adapters/bddk_adapter.py` artık
`extra_params["family"]` ile `monthly|weekly|finturk` seçer ve sırasıyla
`MONTHLY|WEEKLY|QUARTERLY` frekansını zorlar. Yeni family eklemek istenirse aynı
Bronze→Silver kapısından geçmeli; adapter dışından dosya okumamalıdır.

### Kapsamın gerçek durumu

`config/data/coverage.v1.json` T01 ile eklendi. Hedef pencere 2021-01…2026-06
ve 66 ay olarak yazılıdır; fakat `real_published_window` null,
`measurement_status=not_measured_live` ve analize hazır durumları
`not_run_live`dir. Offline fixture başarılı olsa da bu değerleri live/ready
durumuna çevirmeyin.

`data/handoff/agent_questions_full_v1/` ve diğer tarihsel CSV’ler T01 tarafından
yeniden çekilmedi. Bunları yeni Bronze indirmesi veya T01 canlı sonucu diye
göstermeyin.

## T02’nin doğrudan dokunacağı mevcut sınırlar

T01 farklı frekanslarda Silver üretir; T02 henüz bunları policy ile birleştirmiş
değildir. Başlıca açık noktalar:

- `lakehouse/tables.py::_require_single_grain` mixed-grain tabloyu reddeder.
  Bu doğru güvenlik davranışıdır; kaldırmak yerine dönüşümü ayrı bir policy’li
  artifact olarak ekleyin.
- `curation/monthly.py::curate_calendar_month_mean` mevcut haftalık→aylık
  `calendar_month_mean@1` davranışıdır. Haftayı `period_end` ayına atar, eksik
  değerleri reddeder ve weekly flow toplamı yapmaz. T02 bunu değiştirmeden
  makine-okunur frequency policy’ye bağlamalıdır.
- `analytics/_series.py`, `analytics/compute.py`, `analytics/anomaly.py`,
  `analytics/change_detection.py` ve `analytics/causality.py` hâlâ aylık
  period/start_month/end_month/lag veya seasonality varsayımları taşır.
  Özellikle `compute.lift_active_columns` frekansı `MONTHLY` yazar,
  `anomaly.SEASONAL_PERIOD` 12’dir. Public alanları topluca yeniden adlandırmak
  yerine yeni frekansın kullandığı sınırda frequency-aware çözümleme ekleyin.
- T02 için henüz bir dönüşüm-policy config’i veya sağlık-domain fixture’ı yok.
  Bunlar açık teslimlerdir. Policy’siz SQL `GROUP BY`, forward-fill veya
  interpolation eklemeyin.

## Korunacak kurallar

- Stock dönem sonunda alınır; toplanmaz.
- Non-overlapping flow yalnız açık policy ile toplanır; overlap eden haftalar
  körlemesine toplanmaz.
- Rate/index için policy’nin belirttiği mean veya end kullanılır.
- Düşük frekanstan yükseğe dönüşümde forward-fill/interpolation ve
  yayımlanmamış döneme sıfır yazmak yasaktır.
- FinTürk aggregate satırları gerçek entity gözlemidir; il/toplam çift sayımı
  yapmayın.
- Secret, token veya API key manifest/log/config içine yazılmamalıdır.

## T01 doğrulaması ve ilk testler

Yeni regresyon: `tests/test_t01_ingestion_pipeline.py`.

- BDDK weekly token’ın manifestte olmadığını,
- FinTürk entity/aggregate boyutlarını,
- EVDS inventory paging/resume ve key gizliliğini,
- completed-manifest resume davranışını,
- aylık/haftalık/FinTürk ile günlük/haftalık/aylık EVDS Bronze→Silver yolunu,
- deterministik tekrar ve karantina davranışını,
- BDDK adapter’ın weekly/FinTürk normalize dallarını sınar.

T01 sonunda çalıştırılan komut ve sonuç:

```text
.venv/bin/python -m pytest -q -p no:cacheprovider
1089 passed, 3 skipped, 225 subtests passed
```

Canlı istek yapılmadı. T02’ye başlarken önce aşağıdakileri okuyun:

1. `AGENTS.md`
2. Bu dosya
3. `config/data/coverage.v1.json`
4. `tests/test_t01_ingestion_pipeline.py`
5. Planın T02 bölümü

Çalışma ağacında T01 dosyaları uncommitted’tir. Ayrıca
`docs/logs/p03_p04_handoff.md` kullanıcıdan gelen silinmiş değişiklik olarak
durur; restore/revert etmeyin.
