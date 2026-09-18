# W3 ilk aktivasyon denemesi — Q09 (takipteki alacak oranı ve kırılma)

Tarih: **16 Eylül 2026**. Commit: `d7563ee` (`main`, PR #3 birleşimi) üzerinde çalışma ağacı;
bu kaydın kendisi ve `tools/` altındaki üç analitik handler henüz commit edilmemiş değişikliklerdir.
İlk deneme sonucu: **BLOKE — Q09 uçtan uca çalışmadı. Q04 aynı eksikle bloke oldu.**

17 Eylül çözümü: T01 iki sabit recipe ile uygulandı. `analyze_nonperforming_loan_ratio@1.0.0`
takipteki alacak oranını, aylık yüzde-puan farkını ve farkın pay/payda katkılarını yayımlar;
`analyze_credit_deposit_ratio@1.0.0` kredi/mevduat oranını, aylık farkını ve en hızlı
artış/düşüş dönemlerini yayımlar. İki tabloda da ham kaynak kolonları korunur, ratio ve delta
bağımsız yeniden hesaplanır ve oran kolonu sonraki turda `change_point` tarafından
`transform="none"` ile kabul edilir. Canlı MIA yönlendirme ölçümü EMIR'e devredilmiştir; aşağıdaki
bölümler çözümden önceki başarısız denemenin kaydı olarak korunur.

Bu kayıt `CAPABILITY_MATRIX.json` ve `TICKET-D2-013` satırlarını değiştirmez; hiçbir soru
uçtan uca doğrulanmadı.

## Ortam

```text
selector       : fixture (model çağrısı yok)
katalog        : data/catalog/series_registry_full_v1.csv + day1 series_registry.csv (40 seri)
veri kümesi    : full_v1.bddk_monthly  snapshot full_v1.bddk_monthly@23641bdd6730
pinli handoff  : data/handoff/day1/p0_monthly_dataset.csv
                 sha256 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
artifact kökü  : geçici dizin (kalıcı artifact yazılmadı)
```

## Planlanan adımlar ve durumları

| Adım | Ne yapar | Durum |
|---|---|---|
| 1 | `lakehouse`: `bddk.nonperforming_loans.month_end` + `bddk.total_credit.month_end`, 2021-01..2026-06 | **çalıştı** (v1) |
| 2 | `ratio`: takipteki alacak / toplam kredi (yüzde) | **eksik** — çalıştırma yolu yok |
| 3 | `change_detection`: oran sütununda kırılma | **oran sütunu olmadığı için çalışmadı**; NPL seviye sütununda kanıt amaçlı çalıştırıldı (v2) |

## 1. Lakehouse tablosu

```text
run_id          : run_q09_lakehouse
status          : ok
row_count       : 66     start 2021-01  end 2026-06   grain monthly
units           : TRY_million
artifact        : artifact_09c31725e57247318a571795ec9347de v1   producer tool/lakehouse
table.csv       : ec8683f76d436733aae306b22683ff2bc76fdbf9e1f9d4dd40128399f3c9e694
sütunlar        : period, bddk_nonperforming_loans_month_end, bddk_total_credit_month_end
```

## 2. Oran adımı — neden çalışmadı

- `ratio@1.0.0` registry'de `RegisteredOperator` olarak kayıtlı. `execute_recipe` üzerinden çağrıldığında
  registry şunu döndürür: `ratio@1.0.0 bir operatör; recipe olarak çağrılamaz`. Operatörler yalnız sabit
  bileşimli pipeline recipe'lerinin (`housing_credit_share`, `real_housing_credit_index`) gövdesinde çalışır;
  aktif tablo üzerinde devam adımı olarak çalıştıran bir yol yoktur.
- Q09 için `npl / toplam kredi` bileşimini taşıyan bir pipeline recipe de yoktur.

**Eksik olan ve sahibi:** ya `analytics/recipes/` altında `[lakehouse(npl, kredi) -> ratio]` gövdeli yeni bir
pipeline recipe (recipe/operatör kütüphanesi sahibi), ya da `orchestration/execution.py` içinde operatörü
aktif tablo üzerinde devam adımı olarak çalıştıran bir yol (orkestrasyon sahibi). Bu çalışmanın izinli dosya
kümesi ikisini de kapsamadığı için etrafından dolaşılmadı.

**İkinci boşluk (orkestrasyon/evidence):** `ArtifactStore.load` bir tool'un yayımladığı tabloyu aktif
artifact olarak yükleyemiyor (`missing_context: Active artifact does not exist`, çünkü tool tabloları
`result.json` değil `metadata.json` yazar; `load_table` okuyabiliyor). Graph bir Lakehouse tablosundan
devam edemez; aşağıdaki 3. adımda aktif tablo `load_table` çıktısından elle kuruldu.

> **Güncelleme, 17 Eylül 2026:** ikinci boşluk kapatıldı. `ArtifactStore.load` artık `metadata.json`
> kaydını da okur; üretici tool ise `producer=None, tool="lakehouse"` olarak, operatör ise
> `script_id@version` kaydından `ScriptRef` olarak bildirilir. Graph bir Lakehouse v1 tablosundan
> `change_point` ile v2 üretir (`tests/test_tool_table_continuation.py`). Rapor:
> `Reports/2026-09-17_tool-table-continuation.md`. Oran adımı (birinci boşluk) hâlâ açıktır.

## 3. Çalışan kısım — `change_detection` handler'ı Lakehouse tablosu üzerinde

Oran sütunu olmadığından kanıt amaçlı NPL seviye sütununda çalıştırıldı. Bu Q09'un cevabı değildir;
zincirin geri kalanının (katalog bağlama, `period` anahtarı, handler, doğrulayıcılar, yayım) çalıştığını gösterir.

```text
run_id          : run_q09_change_point
tool_name       : change_detection      script change_point@1.0.0
arguments       : {"column": "bddk_nonperforming_loans_month_end"}
transform       : pct_change  (kayıttan: stock)      unit TRY_million
status          : inconclusive  (kararlı kırılma yok; aday 2023-12 hassasiyet kontrolünde düştü)
artifact        : artifact_98cb276fa027493b8fc83d0d73f9c788 v2  (parent v1)
table.csv       : 19b6fa908acc22232fecc138bdeba39194290dbd6c6d8efb8b46ee09ff26ebd2
evidence.json   : 5481fc0d13da14b5f77a7f7fcab23923f12ebf9cbf6cd0fa46255ccb26c34c11
input_table_sha256 (kanıt) : ec8683f76d436733aae306b22683ff2bc76fdbf9e1f9d4dd40128399f3c9e694
                             = Lakehouse v1 table.csv sha256 (bayt bayt aynı)
```

Doğrulayıcılar:

| Verifier | Sonuç |
|---|---|
| change_point.recompute | passed |
| change_point.parent_columns_unchanged | passed |
| change_point.regime_column_wellformed | passed |
| common.evidence_binding | passed |
| common.series_binding | passed |

Üretilen cümle (yalnız doğrulanmış değerlerden):

> bddk_nonperforming_loans_month_end serisinde 65 gözlem incelendi; hassasiyet kontrolünü geçen kararlı
> bir kırılma bulunamadı. Ceza değiştirildiğinde kaybolan kırılma adayları: 2023-12. Dönem ortalamaları:
> 2023-12 öncesi 160506.6765; 2023-12 sonrası 404316.7419. Kırılma tarihi tek başına neden göstermez.

## 4. Q04 denemesi (kredi/mevduat oranı)

Lakehouse `bddk.total_credit.month_end` + `bddk.total_deposits.month_end` tablosunu üretti
(66 satır, TRY_million, aynı snapshot). Oran adımı Q09 ile aynı eksik yüzünden çalışmadı: **BLOKE**, aynı sahip.

## Bu denemenin açtığı yol

Eksik tek parça oran adımıdır. Pipeline recipe geldiğinde Q09 ve Q04 için sıra şudur: recipe tabloyu yayımlar,
`change_detection` handler'ı oran sütununda çalışır, `CAPABILITY_MATRIX.json` ve `TICKET-D2-013` o zaman güncellenir.
Handler tarafında bunun için değişiklik gerekmez; bu kayıttaki 3. adım aynı yolun NPL seviyesinde çalışan halidir.
