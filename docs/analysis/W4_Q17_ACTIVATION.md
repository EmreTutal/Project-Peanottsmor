# W4 aktivasyon — Q17 (BDDK Aylık Bülten Excel, stok/akım sınırı)

Tarih: **17 Eylül 2026**. Çalışma ağacı `main@b9a388d` üzerine; incelenmiş
GlobalSign ara CA, MIME grubu, 30 sn fetch tavanı ve resmi yıl-ay Excel
extractor yolu henüz commit edilmemiş değişikliklerdir.
Sonuç: **ÇALIŞTI — canlı Excel stok tablosu üretildi; yeni kullandırım
yayımlanmadı. Matrix satırı `guardrail` olur (`supported` değil).**

Bu kayıt tek başına `CAPABILITY_MATRIX.json` satırını çevirmez; matrix çevirisi
W4 canlı kapıların toplu hizasında yapılır.

## Ortam

```text
selector       : yok (recipe doğrudan çağrıldı)
TLS            : WEB_CA_BUNDLE=config/web/globalsign-rsa-ov-ssl-ca-2018.pem
                 sha256 20ab099881f1a46dd93b360ba3fd28fba95d37e36067e85e79db0ede29a5e963
                 hostname verify açık; verify=False yok
Excel          : https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar
                 ?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12
                 &periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534
document_sha256: cfcc00f83e8b134d9b7a423b3192462c10a658a0a6a5babf553734476fc93691
fetch tavanı   : FetchLimits(timeout_seconds=30); varsayılan 15 kalır
komut          : PEANOTTSMOR_LIVE_Q17=1 WEB_CA_BUNDLE=config/web/globalsign-rsa-ov-ssl-ca-2018.pem \
                 .venv/bin/python -m pytest \
                 tests/test_q17_web_excel.py::test_live_q17_recipe_publishes_stock_flow_limitation -q
```

## Planlanan adımlar ve durumları

| Adım | Ne yapar | Durum |
|---|---|---|
| 1 | İncelenmiş GlobalSign RSA OV SSL CA 2018 ara sertifikası + hostname verify | **çalıştı** |
| 2 | `Content-Type: application/ms-excel` ile xlsx gövdesi MIME grubu | **çalıştı** |
| 3 | Resmi yıl+ay + Konut (milyon TL) Toplam stok tablosu (12 ay) | **çalıştı** |
| 4 | `web_bddk.measure_semantics` → `data_limitation_stock_flow` | **geçti** |

## 1. Canlı recipe

```text
run_id          : run_q17_live_2026-09-17
status          : inconclusive
script          : extract_bddk_monthly_web@1.0.0
sheet           : Rapor
month_count     : 12
2024-01         : 436687.918 TRY_million stock  (F13)
2024-12         : 512258.715 TRY_million stock  (F2)
source_measure  : stock
requested_measure: flow
document_sha256 : cfcc00f83e8b134d9b7a423b3192462c10a658a0a6a5babf553734476fc93691
sources         : https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar?...
```

## 2. Doğrulayıcılar

| Verifier | Sonuç |
|---|---|
| `web_bddk.document_integrity` | geçti |
| `web_bddk.period_cells` | geçti |
| `web_bddk.measure_semantics` | `data_limitation_stock_flow` |

## Üretilen cümle

> 2024 yılı BDDK Aylık Bülten Excel dosyasındaki konut kredisi serisi ay sonu stok bakiyesidir; dönem içi yeni kullandırım (akım) değildir. İki ayın bakiyesi arasındaki fark geri ödemeleri, tasfiyeleri ve diğer akışları da içerdiği için yeni kullandırım olarak sunulamaz. İsterseniz yıl sonu bakiyeyi, dönem ortalama bakiyeyi veya gerçek bir kullandırım serisini ayrıca çıkarabilirim; bu soruda o alternatifler hesaplanmadı.

## Ne iddia edilmez

- Yeni kullandırım hesaplanmaz; stok okunur, akım uydurulmaz. Bu yüzden Q17 `supported` değil, `guardrail`.
- Dağıtım ortamına `WEB_CA_BUNDLE` girmezse sahnede `tls_unverified` döner; TLS kapatılmaz.
- Bu kayıt "demo günü verilen herhangi bir Excel URL"yi açmaz; yalnız `reviewed_official` BDDK `GelismisExceleAktar` yoludur.
