# W4 aktivasyon — Q19 (OCR toplam kredi ve lakehouse uzlaştırması)

Tarih: **17 Eylül 2026**. Çalışma ağacı `origin/main@fbab0d2` üzerine; Unlimited-OCR
layout token temizliği ve sıkılaştırılmış canlı smoke henüz commit edilmemiş
değişikliklerdir.
Sonuç: **KISMI — canlı MIA OCR eşleşmesi çalıştı; public HTTPS görsel hostu
tarihli değil. Matrix satırı `blocked` kalır.**

Bu kayıt tek başına `CAPABILITY_MATRIX.json` satırını çevirmez. Planın iki kapısı
(OCR + public HTTPS) birlikte geçmeden Q19 `supported` yazılmaz.

## Ortam

```text
selector       : yok (recipe doğrudan çağrıldı)
OCR            : kkbhackathon2026/Unlimited-OCR
transport      : test ImageTransport (aynı PNG baytı, golden localhost URL)
PNG            : tests/fixtures/web/q19_total_credit.png
image_sha256   : 94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6
golden URL     : http://127.0.0.1:8765/q19_total_credit.png  (değiştirilmedi)
public URL     : yok — T13 Streamlit URL'si henüz takıma gelmedi;
                 üçüncü taraf nesne deposuna yükleme yapılmadı
komut          : PEANOTTSMOR_LIVE_OCR=1 .venv/bin/python -m pytest \
                 tests/test_q19_web_ocr.py::test_live_mia_ocr_smoke_does_not_log_secrets -q
```

## Planlanan adımlar ve durumları

| Adım | Ne yapar | Durum |
|---|---|---|
| 1 | Canlı Unlimited-OCR, eşleşme veya uyuşmazlık (schema_mismatch geçmez) | **çalıştı — eşleşme** |
| 2 | Lakehouse 2025-12 / 2026-06 uzlaştırma ve bağımsız yüzde | **çalıştı** |
| 3 | Aynı PNG'yi public HTTPS hosttan çek (sha pin) | **bloke — host yok** |

## 1. Canlı OCR (enjekte transport)

```text
run_id          : run_q19_live_ocr_2026-09-17
status          : ok
script          : reconcile_ocr_credit_web@1.0.0
matched         : true
2025-12         : 23.122.195 milyon TL  (web = lakehouse)
2026-06         : 26.783.572 milyon TL  (web = lakehouse)
percent_change  : 15.8349…  (lakehouse çiftinden; OCR yüzdesi okunmaz)
ocr_raw_len     : 458 karakter; <|ref|>/<|det|> layout tokenı var
image_sha256    : 94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6
```

D03 hash probe bu kapı sayılmaz; bu koşu recipe + verifier üzerinden geçti.

## 2. Doğrulayıcılar

| Verifier | Sonuç |
|---|---|
| `web_ocr.document_integrity` | geçti |
| `web_ocr.labels_periods_units` | geçti |
| `web_ocr.lakehouse_reconciliation` | geçti |
| `web_ocr.percent_change_recomputed` | geçti |

## Üretilen cümle

> Görseldeki toplam kredi stoku 2025-12 döneminde 23.122.195 milyon TL, 2026-06 döneminde 26.783.572 milyon TL olarak okundu ve BDDK aylık serisiyle uzlaştı. Dönemler arası yüzde değişim %15,83.

## Public HTTPS

CAN'ın T13 dağıtımında `tests/fixtures/web/q19_total_credit.png` için public
HTTPS yol bekleniyor. Yol gelince:

```text
PEANOTTSMOR_LIVE_Q19_PUBLIC_URL=https://…/q19_total_credit.png \
  .venv/bin/python -m pytest \
  tests/test_q19_web_ocr.py::test_live_q19_public_https_image_matches_fixture_hash -q
```

Aynı sha pinlenmeden Q19 `supported` yazılmaz. Golden localhost soru metni
`tests/fixtures/agent_questions_v1.json` içinde kalır.

## Ne iddia edilmez

- Bu kayıt "demo günü verilen herhangi bir görsel URL"yi açmaz; sabit 2025-12 /
  2026-06 toplam kredi çiftidir.
- Fixture canlı diye sunulmaz. Enjekte transport OCR kapısını ölçer, public
  fetch kapısını ölçmez.
- Venue internet yoksa bu tarihli koşu gösterilir; sahte canlı iddia edilmez.
