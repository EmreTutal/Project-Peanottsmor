# W3 aktivasyon — DQ11 (haftalık toplam kredi, aykırı haftalar)

Tarih: **20 Eylül 2026**. Commit: `cfeff58` (`main`) üzerinde Emir'in commit edilmemiş çalışma ağacı
(haftalık analitik modu). Sonuç: **PASS — DQ11 uçtan uca çalıştı: Lakehouse haftalık tabloyu
katalogdan kurdu, `anomaly` aynı artifact'in v2'sini yayımladı, 5/5 doğrulayıcı geçti, hash'ler
diskten okunarak eşleşti. Canlı MIA seçimi ilk denemede doğru yönlendi.**

Soru (`docs/TEST_SORULARI.md` DQ11): *Haftalık toplam kredi serisinde bir önceki ve sonraki dört
haftanın medyanından belirgin biçimde ayrışan haftaları tespit et. Tatil haftalarını ayrı işaretle.*

Bu kayıt `ANALYTICS_LIVE_SMOKE.md` (18 Eylül, aylık) ile aynı biçimdedir. `CAPABILITY_MATRIX.json`
satırlarını değiştirmez: DQ11 kanonik Q01–Q21 kümesinde değildir.

## Ortam

```text
model          : kkbhackathon2026/Qwen3.8-27B            (yalnız 3. bölümde çağrıldı)
endpoint       : https://mia.csp.kloudeks.com/v1
mod            : json_prompt, format onarımı kapalı
giriş          : tools.run_lakehouse / orchestration.materialise_series, tools.run_anomaly,
                 python -m peanottsmor.cli ask --json
artifact kökü  : data/artifacts (gerçek depo)
veri kümesi    : full_v1.bddk_weekly  snapshot full_v1.bddk_weekly@f0f820ebb55d
                 (data/handoff/agent_questions_full_v1/bddk_weekly.csv)
seri           : bddk.total_credit.weekly   stock, TRY_million, ready, 2021-01..2026-06
```

API anahtarı, authorization başlığı, tam prompt ve ham model cevabı bu kayda girmedi.

## Tasarım kuralı: frekans tablodan okunur

Üç analitik araç frekansı bir parametreden değil, tablonun anahtar sütunundan okur
(`analytics/recipes/_common.period_keys`; doğrulayıcı tarafında bağımsız yazılmış
`verification/anomaly.period_labels`). Aylık: her anahtar `YYYY-MM` veya ayın ilk günü. Haftalık:
her anahtar tam tarih ve takvim haftaları tipik olarak birer birer ilerliyor. Özet ve kanıt
`frequency` alanını taşır; doğrulayıcı tablodan yeniden okur ve uyuşmazlıkta `frequency_mismatch` verir.

**Katalogdaki gerçek durum, varsayım değil:** 286 haftalık gözlemin 272'si Cuma; 14'ü tatil nedeniyle
başka güne kaymış (9 Perşembe, 3 Salı, 1 Çarşamba, 1 Pazartesi). Gün aralığı 3 ile 11 arasında
değişiyor; katı "7 gün" kuralı gerçek veriyi reddederdi. Takvim haftası (Pazartesi başlangıçlı)
adımlarının 285'i de tam 7 gün, yani seri haftalık olarak boşluksuz. Eksik bir hafta
`missing_observation` ile haftası adlandırılarak reddedilir; aylık/haftalık olmayan tablo
(`günlük`, ay sonu tarihli, karışık anahtar) `invalid / frequency_unsupported` döner.

| Eşik | Aylık | Haftalık |
|---|---|---|
| anomaly asgari gözlem | 24 | 52 |
| anomaly mevsimsel periyot / STL için asgari | 12 / 24 | 52 / 104 (kısaysa uyarıyla atlanır) |
| anomaly özet listesi | 14 | 8 (tarihli etiket 1 KB bütçesini zorlar) |
| change_point asgari gözlem / varsayılan asgari dönem | 24 / 6 ay | 52 / 26 hafta |
| lagged_association asgari ortak gözlem / varsayılan `max_lag` | 36 / 6 | 156 / 12 |

Parametre adları, varsayılanları ve aralıkları değişmedi. Haftalık tabloda `min_segment_months`
ve `max_lag` dönem (hafta) olarak okunur; model bunları yazmazsa **veya aylık varsayılanı aynen
yazarsa** haftalık varsayılan uygulanır, istenen değer kanıta yazılır ve sayısız bir uyarı eklenir
(18 Eylül'de MIA'nın sorulmamış `max_lag: 6` yazdığı ölçüldü).

## 1. Lakehouse — haftalık tablo (model çağrısı yok)

```text
run_id          : run_dq11_lakehouse
status          : ok      grain weekly      row_count 286
period          : 2021-01-08 .. 2026-06-26     units TRY_million
artifact        : artifact_3dc8180806e946d9b802587c9f47dc1c v1   producer tool/lakehouse
table.csv       : 6415d927284e9a84e3eea5d3a18800d900c86fbbc45d043b1cde40a8a0db2a2b
sütunlar        : period, bddk_total_credit_weekly
```

Lakehouse tarafında hiçbir değişiklik gerekmedi; haftalık seri katalogda `ready` ve bağlıydı.

## 2. anomaly — public handler, yeni Python süreci

`tools.run_anomaly({"column": "bddk_total_credit_weekly"}, ..., store=ArtifactStore(ROOT))`;
aktif tablo `ArtifactStore.load` ile diskten yüklendi (tool tablosu, `metadata.json`).

```text
run_id          : run_dq11_anomaly
tool_name       : anomaly            script anomaly@1.0.0
status          : ok
arguments       : {"column":"bddk_total_credit_weekly"}
frequency       : weekly   (tablodan okundu)
transform       : pct_change   requested auto   origin registry (stok → haftalık yüzde değişim)
deseasonalized  : false   (stok serisi; akım değil)
n_observations  : 285      n_anomalies 10      threshold 3.5      summary 754 bayt
artifact        : artifact_3dc8180806e946d9b802587c9f47dc1c v2   (parent v1)
table.csv       : 76539335eee95d4369c3c74cbfaacaa789a65610406ad16e633953341af3680f
evidence.json   : e42d5f08a81ca9dcb36d0e5a54882f9288df7fc00aa94122397f991097293133
input_table_sha256 (kanıt) : 6415d927… = Lakehouse v1 table.csv (diskten yeniden hash'lendi)
```

| Verifier | Sonuç |
|---|---|
| anomaly.recompute | passed |
| anomaly.parent_columns_unchanged | passed |
| anomaly.flag_column_wellformed | passed |
| common.evidence_binding | passed |
| common.series_binding | passed |

Aykırı haftalar (|puan| sırasıyla): 2021-12-24 (−24.259), 2021-12-17 (13.022), 2021-12-31 (8.798),
2021-12-03 (8.082), 2021-11-26 (7.826), 2021-11-19 (6.111), 2023-06-09 (5.913), 2021-03-26 (4.753),
2022-03-11 (3.733), 2021-02-05 (−3.534). Altısı Kasım–Aralık 2021 kur şokuna denk geliyor; araç
nedeni söylemez.

**Tatil haftaları:** kanıt dosyası olağan yayın günü dışındaki 14 haftayı `off_schedule_periods`
olarak listeler ve her aykırı haftaya `off_schedule` işareti koyar. Bu koşuda işaretlenen 10 haftanın
**hiçbiri** olağan gün dışı değil; bu yüzden cevapta ayrıca bir işaret yok. İşaret, listelenen bir
hafta olağan gün dışına düştüğünde cümlede "olağan yayın günü dışında" olarak görünür
(`tests/test_weekly_analytics.py` bunu sentetik tatil haftasıyla kanıtlar).

Aynı süreçte aylık zincir de koştu (Q01 → `change_detection`, faiz kolonu): `run_fresh_change_point`,
`artifact_f08a19943e314c90a9bea8490d019088` v2, kırılma 2023-07, 5/5 passed, hash'ler diskle eşleşti.

## 3. Canlı seçici — CLI, tek çağrı

Taze bir Lakehouse v1 (`artifact_928359eb4b224de8bd7f33c38b41d0a7`, aynı `6415d927…` içerik) aktif
tablo olarak verildi. Soru: `Haftalık toplam kredi serisinde olağandışı haftaları tespit et.`

```text
run_id          : run_2d8391a1d2d04ef9bcfd7820ef7f1d52
status          : ok
selected_script : anomaly@1.0.0        (ilk denemede; yeniden deneme gerekmedi, 429 yok)
arguments       : {"column":"bddk_total_credit_weekly"}
artifact        : artifact_928359eb4b224de8bd7f33c38b41d0a7 v2   (parent v1)
table.csv       : 76539335eee95d4369c3c74cbfaacaa789a65610406ad16e633953341af3680f  (= 2. bölümdeki v2)
evidence.json   : 7d48641be0b3ab155d2e2d0dfb799b42d4cfe8060fd8ba3891fb776239e2d1e4
doğrulayıcılar  : 5/5 passed
```

Üretilen cümle (yalnız doğrulanmış değerlerden):

> bddk_total_credit_weekly serisinde 285 gözlem üzerinde 10 aykırı hafta bulundu; en belirgin
> olanlar: 2021-12-24 (aşağı, -24.259), 2021-12-17 (yukarı, 13.022), 2021-12-31 (yukarı, 8.798),
> 2021-12-03 (yukarı, 8.082), 2021-11-26 (yukarı, 7.826), 2021-11-19 (yukarı, 6.111), 2023-06-09
> (yukarı, 5.913), 2021-03-26 (yukarı, 4.753). Aykırı değer tek başına hata veya neden anlamına gelmez.

Model aktif tablonun bir tool tablosu olduğunu (`producer: {"tool":"lakehouse"}`) ve dönem aralığını
gördü; frekansı söylemesi gerekmedi, söyleyebileceği bir parametre de yok.

## Sınırlar

- DQ11 metni "önceki ve sonraki dört haftanın medyanı" der; araç kayan pencere değil, serinin
  tamamı (veya varsa `change_point` rejimi) üzerinde medyan/MAD puanı kullanır. Yerel pencereli
  puan ayrı bir yöntemdir ve eklenmedi.
- Mevsimsellik ayrıştırması sonrası işaretlenen dönem sayısı yüksektir (sentetik 260 haftada 19;
  18 Eylül aylık konut satışında 59'da 12). Yaklaşık beş mevsimle STL gürültünün bir kısmını
  mevsimsel bileşene alır, kalıntının MAD'ı küçülür. Aylık modda da aynıdır; mevcut yöntemin
  özelliğidir, haftalık modun değil. Bu koşuda seri stok olduğu için ayrıştırma yapılmadı.
- `lagged_association` sağlamlık yeniden çalıştırması haftalıkta da ilk 6 dönemi atar (6 hafta
  zayıf bir pertürbasyondur; kanıt anahtarı hâlâ `drop_first_months`).
- `frequency_unsupported` için `orchestration/refusal.py` içinde özel cümle yok; kullanıcı genel
  ret cümlesini görür. Tek sözlük satırıdır, bu işin izinli dosyaları dışındaydı.
- Üç descriptor "Aylık veya haftalık …" olarak değişti; canlı yönlendirme probe'u (pozitif/negatif
  kollar) bu metinlerle yeniden koşulmadı. Probe betikleri yalnız Q01/Q02 biçimli aktif tablo
  tarif edebildiği için haftalık bir yönlendirme vakası bugün fixture'a yazılamıyor.
- `docs/ARCHITECTURE.md` §10 ve `docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` §11 hâlâ haftalık
  analitiğin kapsam dışı olduğunu söylüyor; bu kayıtla birlikte eskidi.

## Testler

`tests/test_weekly_analytics.py` (18): frekans okuma (iki taraf), haftalık pencere, eksik hafta,
aylık/haftalık olmayan dört tablo biçiminin `invalid` reddi, 52 haftalık mevsim altında dikilen
haftanın bulunması ve tatil işareti, haftalık eşikler, 260 gözlemde ≤ 1 KB özet, 26 haftalık
varsayılan ve yankılanan aylık varsayılan, 3 haftalık öncülük ve 156 hafta koruması, üç aracın
doğrulayıcılarının kendi çıktısını geçirip kurcalanmış tabloyu ve yanlış `frequency` iddiasını
reddetmesi, DQ11'in graph üzerinden uçtan uca koşusu. Tam paket: 1537 geçti, 6 atlandı.
