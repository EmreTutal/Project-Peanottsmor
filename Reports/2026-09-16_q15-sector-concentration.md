# Q15: il bazında sektörel kredi yoğunlaşması

**Date:** 2026-09-16   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

Kullanıcı 2021-Q1–2026-Q2 arasında turizm ile ziraat ve balıkçılık kredilerinin
illerdeki dağılımını ve yoğunlaşmasını sorabilir. Sistem 22 çeyrek için 81 ilin
bakiyesini, payını, sırasını, HHI yoğunlaşmasını, çeyreklik HHI değişimini ve her
ilin bu değişime katkısını verir. Sonuç yalnız betimseldir ve yalnız bağımsız
doğrulama geçtikten sonra yayımlanır.

## How it works

1. Kayıtlı Q15 tarifi kilitli 2021-Q1–2026-Q2 dönemini ve iki FinTürk serisini seçer.
2. Lakehouse okuyucusu 22 çeyrek, 81 il ve ayrı `YURT DIŞI` satırından oluşan paneli kurar.
3. Panel-HHI bileşeni eksik veya yinelenen anahtar, yanlış birim, eksik dönem ve sıfır toplamda işlemi durdurur.
4. Her sektör ve çeyrek için il payları yurt içindeki 81 ilin toplamından hesaplanır.
5. HHI `10000 * sum(pay^2)`, il katkısı `10000 * (pay_t^2 - pay_t-1^2)` olarak tam hassasiyetle hesaplanır.
6. Tablo bakiyeyi milyon TL gösterirken ham bin TL değeri ve dönüşüm kuralı kanıtta korunur.
7. Beş bağımsız doğrulayıcı ham CSV'yi recipe hesabını import etmeden yeniden okuyup sonucu karşılaştırır.
8. Kapalı renderer yalnız doğrulanmış dönem, il, sektör ve HHI özetlerinden Türkçe cevap üretir.

## How we know it works

- Kontroller panel şekli, pay ve HHI aritmetiği, HHI değişimi ile il katkılarının uzlaşması, sıralama/eşitlik ve birim-evren-iddia sözleşmesini ayrı ayrı yeniden hesaplar.
- Hata enjeksiyonları yanlış pay, HHI, ölçek, dönem, katkı, sıra, sektör, `YURT DIŞI` üyeliği, harita fallback'i ve nedensel dili engeller.
- Güncel tam koşu 1.025 sandbox testi ve 360 alt testi geçti; sandbox'ın engellediği tek yerel-soket testi izinli yalıtılmış koşuda geçti. Birleşik sonuç 1.026/1.026'dır. Yeniden çalıştırma: `.venv/bin/python -m pytest -q`.
- Gerçek veride turizm HHI'sinin en büyük çeyreklik artışı 2021-Q3→2021-Q4'te `207.282746` puan, ziraat ve balıkçılık artışı 2023-Q3→2023-Q4'te `34.242228` puandır.
- Selector fixture'ı Q15 için 10 olumlu ifade ve desteklenmeyen inşaat sektörü için bir near-miss içerir; canlı Q15 smoke kaydı bundan ayrı olarak 1/1 geçmiştir.

## What it does not do

- Kredi stokundan yeni kredi kullandırımını veya ekonomik nedeni çıkarmaz.
- `YURT DIŞI` bakiyesini yurt içi il HHI hesabına katmaz; yalnız bağlam kanıtında tutar.
- Doğrulanmış il-geometri eşlemesi olmadığı için harita yayımlamaz.
- Turizm ile ziraat ve balıkçılık dışındaki sektörleri bu kilitli tarifle hesaplamaz.
- Eksik ili doldurmaz ve daha kısa bir dönem ızgarasına sessizce düşmez.

## How to show it

Arayüzde `2021 ilk çeyrek-2026 ikinci çeyrek arasında turizm ve tarım kredilerinin il bazındaki dağılımını ve yoğunlaşmasını göster.` sorusunu sorun. Cevaptaki iki maksimum HHI-artış dönemini, tablodaki `province_share_percent`, `hhi_0_10000` ve `hhi_contribution_qoq` kolonlarını, ardından evidence dosyasındaki beş başarılı doğrulama kaydını gösterin.

## Decisions worth knowing

- Kullanıcının “tarım” ifadesi kaynakta bulunan birleşik `ziraat_ve_balikcilik` serisine bağlandı ve tam adı çıktıda korundu.
- Payda yalnız 81 yurt içi ildir; `YURT DIŞI` ayrı kanıttır.
- İlk grup yuvarlanmamış payla belirlenir ve onuncu sıradaki tam eşitliklerin tamamı korunur.
- Kanıt tavanı betimseldir; yoğunlaşma artışına neden atanmaz.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/province_sector_concentration.py`
- Panel calculation: `src/peanottsmor/analytics/operators/panel_hhi.py`
- Independent checks: `src/peanottsmor/verification/province_sector_concentration.py`
- Registration and answer: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q15_province_sector_concentration.py`, `tests/fixtures/mia_selector_variants.json`, `tests/fixtures/mia_selector_negative_variants.json`
- Acceptance record: `docs/analysis/Q15_ACCEPTANCE.md`
