# Analitik araçlar canlı uçtan uca smoke — change_point, anomaly, lagged_association

Tarih: **18 Eylül 2026**. Commit: `9625c6f` (`main`) üzerinde Emir'in commit edilmemiş P2 çalışma
ağacı (tool tablosu yükleyici, Q19 fixture, Granger stdout düzeltmesi). Sonuç:
**PASS — üç araç da gerçek MIA seçimiyle koştu, doğrulayıcılar geçti, artifact'ler hash'iyle
okundu. Bir yönlendirme bulgusu ve bir CLI çıktı hatası kayıt altında.**

Bu kayıt `MIA_ROUTING_LOG.md` içindeki 18 Eylül analitik probe'unun yerine geçmez; probe seçimi
ölçer, buradaki koşular artifact yazımını, lineage'ı ve doğrulamayı gerçek MIA çağrısıyla kanıtlar.
`W0_W3_ACCEPTANCE.md` (14 Eylül Q01/Q02) ile aynı biçimdedir.

## Ortam

```text
model          : kkbhackathon2026/Qwen3.8-27B
endpoint       : https://mia.csp.kloudeks.com/v1
mod            : json_prompt
format onarımı : kapalı (MIA_ENABLE_FORMAT_REPAIR=0)
giriş          : python -m peanottsmor.cli ask --json --artifact-id ... --artifact-version ...
artifact kökü  : data/artifacts (gerçek depo)
veri           : data/handoff/day1/p0_monthly_dataset.csv
                 sha256 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

API anahtarı, authorization başlığı, tam prompt ve ham model cevabı bu kayda girmedi.
Canlı çağrı bütçesi: 3 planlı tur + 2 yeniden deneme = 5 seçici çağrısı; 429 görülmedi.

## 0. Ön koşul tablolar — model çağrısı yok

İki giriş tablosu **fixture seçiciyle** (model yok) gerçek depoya yayımlandı, böylece canlı
çağrılar yalnız üç analitik tura harcandı.

```text
Q01  run_id   : run_smoke_q01_fixture
     artifact : artifact_e4a272b285574b5d89cd1d639e997b47 v1
     table.csv: 8b855621f3ebb3a793ee550527c8a9f932e2b23a1479ede53787595f69514a51
               = 14 Eylül W0_W3_ACCEPTANCE kaydındaki Q01 table.csv ile bayt bayt aynı
Sales run_id   : run_smoke_lakehouse_sales   (Lakehouse tool, evds.housing_sales.total, 2021-01..2025-12)
     artifact : artifact_a061f0ff16a84944b6c6b2bef2cede50 v1   producer tool/lakehouse
     table.csv: 9fc9536dcbd3997fbcf2d4c0c2feefde6915881c026ab06236ee93d5fe0c3e74
     sütunlar : period, evds_housing_sales_total   (60 satır)
```

Q21 tablosu konut satış **sayısını** yayımlamaz (yalnız ipotekli payı), bu yüzden "konut satışlarında
aykırı ay" sorusu için satış serisi Lakehouse aracıyla yayımlandı. Bu tablonun aktif tablo olarak
yüklenebilmesi 17 Eylül'deki T03 değişikliğine dayanır (`Reports/2026-09-17_tool-table-continuation.md`).

## 1. change_point — faiz kolonu

### 1a. İlk ifade: yanlış yönlendirme, iki denemede de kararlı

Soru: `Bu tabloda konut kredisi faizinin seviyesi ne zaman değişti?` — aktif tablo Q01 v1.

```text
deneme 1  run_eb2f01146034410e8acb7e75767a4fe5  selected analyze_housing_credit_rate@1.0.0
          → yeni artifact artifact_25c251ff87aa405198c333486f77835e v1 (Q01 sıfırdan yeniden üretildi)
deneme 2  run_b3eafd2429c944318943ba56ad4b0734  aynı soru, aynı seçim
          → yeni artifact artifact_1c3c3bb477a74afea54e25658e34c983 v1
```

Model aktif tablo dururken Q01'i seçti; devam etmedi, tabloyu yeniden üretti (her ikisi de
`8b855621…` ile aynı içerik). Bu ifade probe fixture'ında yok; "faizinin seviyesi değişti" Q01
descriptor'ındaki "faiz düşüşlerini işaretler"e çekiliyor. Descriptor önerisi
`MIA_ROUTING_LOG.md` "Unapplied descriptor proposals" 1'de; 18 Eylül'de uygulanmadı
(CP11 dışlama cümlesi T02 sonrası pinlendi; canlı yeniden ölçüm OPEN_WORK'te).

### 1b. Fixture tarzı ifade: doğru yönlendirme

Soru: `Faiz kolonunda kırılma noktalarını bul.` — aktif tablo Q01 v1.

```text
run_id          : run_7ef7b867a8394315a33593424b642adc
status          : ok
selected_script : change_point@1.0.0
arguments       : {"column":"housing_loan_rate_percent"}
artifact        : artifact_e4a272b285574b5d89cd1d639e997b47 v3   (parent v1)
table.csv       : b10ccdb8f5b9a031d3c3276bc61936c4d2175399ada06cf17a8366c46f0a0f00
evidence.json   : 9a86dd0a52ab010343d260426e57cb5f8c3c88a14cffa12f75dbfa2d2004e874
input_table_sha256 (kanıt) : 8b855621… = Q01 v1 table.csv
transform       : none (kayıttan: faiz oranı)
```

Doğrulayıcılar: `change_point.recompute`, `change_point.parent_columns_unchanged`,
`change_point.regime_column_wellformed`, `common.evidence_binding`, `common.series_binding` — **5/5 passed**.

Cevap: *"housing_loan_rate_percent serisinde 60 gözlem üzerinde 1 kararlı kırılma bulundu:
2023-07. Dönem ortalamaları: 2023-07 öncesi 18.7257; 2023-07 sonrası 40.92. Kırılma tarihi tek
başına neden göstermez."* Kırılma cezaların üçünde de (2.5, 5.0, 7.5) mevcut. Yeni sütun
`regime_housing_loan_rate_percent`, ilk satır 1, son satır 2; Q01'in sütun ve hücreleri korundu.

Sürüm numarası v3, v2 değil: aynı v1'den önce lagged_association (aşağıda, v2) dallanmıştı;
Kadir'in 17 Eylül dallanma değişikliği (`21e1183`) bir sonraki boş numarayı verir, `parent` v1'i gösterir.

## 2. lagged_association — faiz → kredi, nedensellik düzeyi

Soru: `Faiz düşüşü konut kredisi bakiyesini artırıyor mu? Neden-sonuç düzeyinde cevap ver.` — aktif tablo Q01 v1.

```text
run_id          : run_a7e20bdd7c1b42bf8a32f0667a2dada3
status          : ok
selected_script : lagged_association@1.0.0
arguments       : {"cause_column":"housing_loan_rate_percent","effect_column":"housing_loans_total_try_million",
                   "claim_level":"causal","hypothesis_tr":"Faiz düşüşü konut kredisi bakiyesini artırıyor mu?",
                   "max_lag":6,"transform":"auto","start_month":null,"end_month":null}
artifact        : artifact_e4a272b285574b5d89cd1d639e997b47 v2   (parent v1; tablo değişmedi)
table.csv       : 8b855621f3ebb3a793ee550527c8a9f932e2b23a1479ede53787595f69514a51  (= v1, bayt bayt)
evidence.json   : ca2a9bb49f119cc7…  (tam değer runtime/logs değil, artifact dizininde)
grade           : weak_association      claim_level: causal
```

Doğrulayıcılar: `causality.recompute`, `causality.table_unchanged`, `causality.vocabulary`,
`common.evidence_binding`, `common.series_binding` — **5/5 passed**.

Cevap: *"… 59 ortak ay üzerinde (aylık fark, aylık yüzde değişim) tarandı. En güçlü ilişki 2 ay
gecikmede (çapraz korelasyon -0.405, Granger p 0.1037); sağlamlık yeniden çalıştırmalarında
korundu. Zayıf bir birliktelik var; anlamlılık veya sağlamlık koşulları tam sağlanmadı. Daha
güçlü bir hüküm için kontrol değişkenleri (politika faizi, gelir, konut arzı) ve daha uzun bir
ortak dönem gerekir. Bu sonuç gözlemsel bir ilişki taramasıdır; nedensellik kanıtı değildir."*
Model yönü doğru yazdı, `claim_level=causal` çıkardı, hipotezi olduğu gibi taşıdı; sorulmayan
`max_lag`, `transform`, `start/end_month` alanlarını default değerleriyle açıkça yazdı (probe'un
LG04/LG05 bulgusuyla tutarlı, sonuç değişmedi).

**CLI hatası bulundu ve düzeltildi.** `--json` çıktısı 10.8 KB statsmodels Granger tablosuyla
başlıyordu (36 blok), JSON ondan sonra geliyordu; `json.load` doğrudan başarısız. Sebep:
statsmodels 0.15 `verbose` argümanını kaldırdı ve tabloları koşulsuz basıyor. Düzeltme:
`analytics/recipes/lagged_association.py` ve `verification/lagged_association.py` Granger
çağrısını `redirect_stdout` içine aldı; regresyon testi
`tests/test_lagged_association.py::test_the_recipe_and_its_verifier_write_nothing_to_stdout`.
Bu kayıttaki çıktı düzeltmeden **önce** alındı; hesap ve artifact etkilenmedi.

## 3. anomaly — konut satışları (Lakehouse tablosu)

Soru: `Bu tablodaki konut satışlarında olağandışı aylar hangileri?` — aktif tablo Lakehouse satış v1.

```text
run_id          : run_1cb3d278ef6a4aaa853141ce53d96ee1
status          : ok
selected_script : anomaly@1.0.0
arguments       : {"column":"evds_housing_sales_total"}
artifact        : artifact_a061f0ff16a84944b6c6b2bef2cede50 v2   (parent v1, tool/lakehouse)
table.csv       : f0c4109b1e919d3c…
evidence.json   : cc22212d89eeb69d…
input_table_sha256 (kanıt) : 9fc9536d… = Lakehouse v1 table.csv
transform       : pct_change (kayıttan: akım)   deseasonalized: true (STL)   threshold: 3.5
```

Doğrulayıcılar: `anomaly.recompute`, `anomaly.parent_columns_unchanged`,
`anomaly.flag_column_wellformed`, `common.evidence_binding`, `common.series_binding` — **5/5 passed**.

Cevap: *"evds_housing_sales_total serisinde 59 gözlem üzerinde 12 aykırı ay bulundu; aykırı aylar:
2021-06 (yukarı, 15.792), 2025-05 (aşağı, -11.967), 2024-07 (yukarı, 6.992), 2022-12 (yukarı,
6.567), 2023-06 (aşağı, -6.484), 2022-07 (aşağı, -5.699), 2023-05 (yukarı, 5.369), 2023-07
(yukarı, 4.991), 2024-04 …"* Uyarılar: aykırılığın neden olmadığı, yüzde değişim ölçeği,
ilk ayın düştüğü, STL ayrıştırması ve "önce change_point çalıştırılması önerilir".

Bu tur, bir tool tablosundan (`metadata.json`, `period` anahtarı, `producer_kind=tool`) gerçek
modelle devam eden ilk kayıtlı koşudur.

## 4. Okuma-geri kontrolleri

| Kontrol | Sonuç |
|---|---|
| Üç yayının `table.csv` ve `evidence.json` sha256'sı `AnswerResponse` ile | eşleşiyor (6/6) |
| Her `evidence.json` içindeki `input_table_sha256` üst sürümün `table.csv`'si ile | eşleşiyor (3/3) |
| `verification.safe_to_synthesize` | üçünde `true`, 15/15 kontrol `passed` |
| `selection.json` argümanları ↔ cevaptaki seçim | aynı |
| Q01 v1 hücreleri v2 (lagged, tablo değişmez) ve v3 (change_point, sütun eklenir) sonrası | korundu (verifier `table_unchanged` / `parent_columns_unchanged`) |
| Q01 v1 hash'i 14 Eylül kaydıyla | aynı (`8b855621…`) |

## Sonuç

Üç analitik araç gerçek modelle, gerçek veriyle ve gerçek artifact yazımıyla uçtan uca çalışıyor;
LLM yalnız tarif ve argüman seçti. İki bulgu: (1) "seviyesi ne zaman değişti" ifadesi aktif tablo
varken Q01'e gidiyor ve tabloyu yeniden üretiyor — descriptor önerisi kayıtlı, uygulanmadı;
(2) lagged_association CLI JSON çıktısını bozuyordu — düzeltildi ve test altına alındı.
