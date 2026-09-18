# W4 aktivasyon — Q18 (Borsa İstanbul Altın İşlemleri PDF)

Tarih: **17 Eylül 2026**. Çalışma ağacı `main@b9a388d` üzerine; resmi `kmp_au.pdf`
fixture'ı, resmi tablo extractor yolu ve sıkılaştırılmış canlı smoke henüz
commit edilmemiş değişikliklerdir.
Sonuç: **ÇALIŞTI — canlı landing + resmi PDF + EVDS örtüşmesi doğrulanmış tablo üretti.**
17 Eylül akşamı: resmi sütunlar başlık x-konumuna bağlanır; verifier saklanan PDF baytını yeniden okur.

Bu kayıt tek başına `CAPABILITY_MATRIX.json` satırını çevirmez; matrix çevirisi
W4 canlı kapıların toplu hizasında yapılır.

## Ortam

```text
selector       : yok (recipe doğrudan çağrıldı)
katalog        : data/catalog/series_registry_full_v1.csv
pinli EVDS     : data/handoff/agent_questions_full_v1/evds_bist_gold_monthly_latest.csv
                 sha256 616465ab49a288d0309d8331c9e2de0990a7cbcd35e8b94cfbf1ca7d2dc03d41
PDF            : https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf
document_sha256: b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831
                 (16 Eylül smoke ve handoff manifesti ile aynı)
komut          : PEANOTTSMOR_LIVE_Q18=1 .venv/bin/python -m pytest \
                 tests/test_q18_web_pdf.py::test_live_bist_smoke -q
```

## Planlanan adımlar ve durumları

| Adım | Ne yapar | Durum |
|---|---|---|
| 1 | Landing sayfası public HTTPS + TLS | **çalıştı** |
| 2 | Resmi `kmp_au.pdf` indirme ve etiketli tablo çıkarımı | **çalıştı** |
| 3 | Örtüşen ayları pinli EVDS BIST altın kapanışı ile hizala | **çalıştı** (2026-07, 2026-08) |
| 4 | `web_bist.*` doğrulayıcıları | **geçti** (17 Eylül akşamı `extraction_recomputed` eklendi) |

## 1. Canlı recipe

```text
run_id          : run_q18_live_2026-09-17
status          : ok
script          : analyze_bist_gold_web@1.0.0
report_period   : 2026-01/2026-08
overlap         : 2026-07 .. 2026-08   (2 ay)
quantity        : 26166 kg → 18696 kg  (down)
evds_price      : 6160 TL/gr → 7150 TL/gr  (up)
volume_tl       : Ağustos 42.923.527.122 TL
document_sha256 : b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831
sources         : https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri
                  https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf
```

## 2. Doğrulayıcılar

| Verifier | Sonuç |
|---|---|
| `web_bist.document_period` | geçti |
| `web_bist.fields_and_units` | geçti |
| `web_bist.evds_alignment` | geçti |
| `web_bist.direction_recomputed` | geçti |
| `web_bist.extraction_recomputed` | geçti (saklanan PDF baytı + etiket konumuna bağlı sütunlar) |

## Üretilen cümle

> Borsa İstanbul Altın İşlemleri belgesinin rapor dönemi 2026-01/2026-08. İşlem miktarı 26166 kg düzeyinden 18696 kg düzeyine geriledi. EVDS BIST altın kapanışı (TL/gr) 6160 düzeyinden 7150 düzeyine yükseldi. Fiyat yönü ile işlem miktarı yönü aynı değildir. Nedensellik iddiası yoktur.

## Ne iddia edilmez

- `web_bist.extraction_recomputed` saklanan PDF baytını extractor ile yeniden okur; recipe'yi import etmez. Sütunlar başlık etiketlerinin x konumuna bağlanır; 0/3/6/9 indeks fallback yoktur.
- Bu kayıt "demo günü verilen herhangi bir URL"yi açmaz; varsayılan Borsa İstanbul landing ve `kmp_au.pdf` içindir.
- Layout değişirse extractor `extraction_schema_mismatch` üretir.
