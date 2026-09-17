# W4 aktivasyon — Q19 (OCR toplam kredi ve lakehouse uzlaştırması)

Tarih: **17 Eylül 2026**. Çalışma ağacı `origin/main@fbab0d2` üzerine; Unlimited-OCR
layout token temizliği ve sıkılaştırılmış canlı smoke henüz commit edilmemiş
değişikliklerdir.
Sonuç: **ÇALIŞTI — canlı MIA OCR eşleşmesi ve 17 Eylül akşamı tarihli public
HTTPS PNG fetch'i (sha pin) geçti. Matrix satırı `supported`.**

Bu kayıt `CAPABILITY_MATRIX.json` Q19 satırının kanıtıdır. OCR kapısı 17 Eylül
öğleden sonra, public HTTPS kapısı aynı gün akşamı geçti.

## Ortam

```text
selector       : yok (recipe doğrudan çağrıldı)
OCR            : kkbhackathon2026/Unlimited-OCR
transport      : test ImageTransport (aynı PNG baytı; golden URL artık public HTTPS)
PNG            : tests/fixtures/web/q19_total_credit.png
image_sha256   : 94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6
golden URL     : https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png
public URL     : aynı; Content-Type image/png; sha pin 17 Eylül 2026 akşamı
                 PEANOTTSMOR_LIVE_Q19_PUBLIC=1 ile geçti
                 üçüncü taraf nesne deposuna yükleme yapılmadı
yerel fixture  : scripts/serve_agent_question_fixtures.py (SafeFetcher kabul etmez)
komut          : PEANOTTSMOR_LIVE_OCR=1 .venv/bin/python -m pytest \
                 tests/test_q19_web_ocr.py::test_live_mia_ocr_smoke_does_not_log_secrets -q
```

## Planlanan adımlar ve durumları

| Adım | Ne yapar | Durum |
|---|---|---|
| 1 | Canlı Unlimited-OCR, eşleşme veya uyuşmazlık (schema_mismatch geçmez) | **çalıştı — eşleşme** |
| 2 | Lakehouse 2025-12 / 2026-06 uzlaştırma ve bağımsız yüzde | **çalıştı** |
| 3 | Aynı PNG'yi public HTTPS hosttan çek (sha pin) | **çalıştı — 17 Eylül akşamı** |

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

Tarihli host, özel proje reposundan ayrı public GitHub kopyasıdır (üçüncü taraf
nesne deposu değil). T13 Streamlit `app/static/` yolu ayrıca kullanılabilir; golden
soru bu URL'ye sabitlendi.

```text
url            : https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png
content-type   : image/png
image_sha256   : 94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6
komut          : PEANOTTSMOR_LIVE_Q19_PUBLIC=1 .venv/bin/python -m pytest \
                 tests/test_q19_web_ocr.py::test_live_q19_public_https_image_matches_fixture_hash -q
tarih          : 2026-09-17 (akşam)
sonuç          : geçti; SafeFetcher TLS açık, bayt fixture ile birebir
```

Golden soru metni `tests/fixtures/agent_questions_v1.json` içinde bu HTTPS adresini taşır.

## Ne iddia edilmez

- Bu kayıt "demo günü verilen herhangi bir görsel URL"yi açmaz; sabit 2025-12 /
  2026-06 toplam kredi çiftidir.
- Enjekte transport OCR kapısını ölçer; public fetch kapısı ayrı tarihli smoke'tur.
- Venue internet yoksa bu tarihli koşu gösterilir; sahte canlı iddia edilmez.
- GitHub raw kesilirse ürün `resource_unavailable` veya fetch hatası döner; localhost'a düşmez.
