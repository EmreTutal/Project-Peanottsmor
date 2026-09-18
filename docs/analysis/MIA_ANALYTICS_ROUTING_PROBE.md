# MIA yönlendirme ölçümü — üç analitik araç, tek geçiş

Durum: **canlı ölçüm tamamlandı** — 18 Eylül 2026, 19:21 UTC. Commit `9625c6f` üzerinde çalışma
ağacı (Emir'in commit edilmemiş P2 işi; kayıt defteri ve descriptor metinleri `main` ile aynı).
Ham rapor: `runtime/logs/mia_analytics_routing_probe.json`. Komut: `python scripts/probe_mia_analytics_routing.py`.

Sonuç: **kabul kolu 30/30 doğru tarif, 26/30 doğru tarif + argüman; ret kolu 7/7, yanlış kabul
yok; 429 görülmedi.** Eşik (~%85, 26/30) tam sınırda karşılandı; descriptor değişikliği zorunlu
değil, ancak aynı gün yapılan canlı smoke (`ANALYTICS_LIVE_SMOKE.md`) fixture dışı bir ifadede
kararlı bir yanlış yönlendirme buldu; öneri aşağıda, uygulanmadı.

## Neden ayrı bir koşu

`MIA_ROUTING_PROBE_V3.md` (17 Eylül, Kadir) üç aracı 3 tekrarla ölçtü: ANOM 10/10, CP 8/10,
LAG 9/10, ret kolu 40/40. O ölçümden sonra `0390859` ile `orchestration/execution.py` seçim
sonrası bir doldurma adımı aldı (descriptor'lar değişmedi) ve amaç **kota harcamadan** aynı yüzeyi
tek geçişle yeniden görmekti. Tam probe'lar 450 + 120 çağrıdır; bu koşu 37 çağrıdır.

## Yöntem

`docs/analysis/MIA_SELECTOR_PROBE.md` (M00) ve `scripts/probe_mia_structured_output.py` ile aynı:

- Model `kkbhackathon2026/Qwen3.8-27B`, mod `json_prompt`, sıcaklık 0, `enable_thinking=False`
  (`MiaSelector` bunu her çağrıda kendisi ekler). Kayıt defteri: 18 seçilebilir descriptor.
- Vaka başına **bir** çağrı; çağrılar arası 750 ms; yalnız HTTP 429'da üstel geri çekilme.
- Kabul kolu: `tests/fixtures/mia_selector_variants.json` içindeki `CP01–10`, `AN01–10`, `LG01–10`
  (30 vaka; hepsi aktif Q01 tablosu üzerinde). Puanlama `probe_mia_structured_output._arguments_match`:
  `expected_arguments` birebir (**sütun adları dahil**), `free_arguments` dolu olmalı,
  `optional_arguments` izinli değerler, geri kalan alanlar yalnız yok/`null`/şema default'u.
- Ret kolu: `tests/fixtures/mia_selector_negative_variants.json` içindeki `N34–N37` (üç tarifin
  yapmadığı şeyi isteyen near-miss) ve `N38–N40` (tablosuz devam sorusu, beklenen kod
  `missing_context`). Puanlama `probe_mia_refusal_routing._classify`.
- Rapora giren: soru SHA-256'sı, ulaşılan tarif, parse/doğru tarif/doğru argüman bayrakları,
  yanlış argüman **adları** (değerleri değil), ret gerekçe kodu, gecikme. API anahtarı, ham
  model metni ve soru metni girmez.

## Sonuçlar

| Ölçü | Değer |
|---|---|
| İlk denemede parse | 30/30 |
| Doğru tarif | 30/30 |
| Doğru tarif + argümanlar | 26/30 |
| CP | tarif 10/10, argüman 8/10 |
| ANOM | tarif 10/10, argüman 10/10 |
| LAG | tarif 10/10, argüman 8/10 |
| Ret: reddedilen / yanlış kabul | 7/7 / 0 |
| `missing_context` gerekçe kodu doğru | 3/3 (N38–N40); near-miss'ler `no_matching_script` ile reddedildi |
| Gecikme ortalama / p50 / p95 | 4.70 s / 4.36 s / 7.87 s (kabul 1.86–9.89 s, ret 2.23–5.48 s) |

V3 ile karşılaştırma: tarif düzeyinde üç aile de 10/10 (V3'te CP 8/10 ve LAG 9/10 argüman
düzeyinde düşüyordu; burada da öyle). CP ile ANOM arasında yine tek bir karışma yok. Gecikme
V2'nin 0.89 s ortalamasının beş katı; iki gün önce ölçülen 11–14 s p95'ten iyi ama sunucu
tarafı yükü belli ki değişken.

### Her kaçırma tek tek

Dördü de doğru tarife gitti; hiçbiri yanlış tarif değil. Kaçırma argüman düzeyinde.

| Vaka | Soru (özet) | Yanlış alanlar | Analiz |
|---|---|---|---|
| CP05 | "konut kredisi serisinin rejim değiştirdiği noktaları" | `column` | "Konut kredisi serisi" iki sütuna da uyuyor (bakiye ve faiz); model faiz sütununu seçti, fixture bakiyeyi bekliyor. Sorunun kendisi belirsiz; V3'te de aynı vaka düştü. Fixture'ın hatası kadar modelin hatası. |
| CP06 | "büyüme hızının değiştiği kırılma noktaları" | `transform` | Model "büyüme hızı" ifadesinden `transform: pct_change` yazdı; şema default'u `auto` olduğu için kural bunu yanlış sayıyor. Tarif için sonuç **aynı** (bakiye stok → auto zaten pct_change seçer). Puanlama kuralının katılığı; gerçek bir hata değil. V3'te de düştü. |
| LG04 | "en fazla 3 ay gecikme" değil, pencere/lag belirtmeyen soru | `max_lag`, `transform` | Model sorulmayan `max_lag` için default dışı bir değer ve `transform` için açık bir değer yazdı. Sorulmamış bir sınırı uydurmak gerçek bir hata; V3'te de oynaktı. |
| LG05 | "Kredi bakiyesindeki değişimin faize gecikmeli ilişkisi" | `cause_column`, `effect_column`, `max_lag`, `transform` | Yön ters çevrildi: soru krediyi neden, faizi sonuç olarak koyuyor; model faiz→kredi yazdı. Ek olarak `max_lag` ve `transform` uydurma. Yön tersliği bu ailenin tek anlamlı riski; V3'te de düştü. |

## Eşik ve descriptor önerisi

26/30 eşiği karşılıyor; probe tek başına descriptor değişikliği gerektirmiyor. Aşağıdaki öneriler
**uygulanmadı**; `config/scripts/registry.v1.json` değişmedi.

1. **`change_point` descriptor'ına "seviyesi ne zaman değişti" kalıbı.** Aynı gün canlı smoke'ta
   *"Bu tabloda konut kredisi faizinin seviyesi ne zaman değişti?"* sorusu aktif tablo varken iki
   denemede de `analyze_housing_credit_rate`'e (Q01) gitti ve tabloyu sıfırdan yeniden üretti.
   Q01'in descriptor'ı "faiz düşüşlerini ... işaretler" dediği için "faizin seviyesi değişti"
   Q01'e çekiliyor. Öneri, `change_point` `description_tr` sonuna: *"Aktif tablodaki bir sütunun
   'seviyesi ne zaman değişti', 'ne zaman kırıldı', 'rejim değiştirdi' soruları bu tarife gider;
   tabloyu yeniden üretmez."* Bu ifade fixture'a `CP11` olarak da eklenmeli ki ölçülsün.
2. **`lagged_association` parametre açıklamalarına yön kuralı.** `cause_column` açıklamasına:
   *"Soruda 'X'in Y'ye etkisi' veya 'X, Y'yi artırır mı' biçiminde önce anılan seri; 'Y'nin X'e
   ilişkisi' biçiminde ise Y."* `max_lag` açıklaması bugün boş; *"Yalnız soru açık bir gecikme
   sınırı veriyorsa doldur; aksi halde atla."* diye doldurulmalı (LG04/LG05).
3. Puanlama tarafı, descriptor değil: CP06'nın `transform: pct_change` cevabı tarifin `auto`
   ile vereceği sonuçla aynı. `_arguments_match` kuralına "auto'nun çözeceği değerle eşit açık
   transform doğru sayılır" istisnası eklenirse bu vaka ölçüm gürültüsü olmaktan çıkar. Karar
   Kadir'in (kural onun).
