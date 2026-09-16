# MIA yönlendirme ölçümü V2 — iki kol, sekiz tarif, tek yapılandırma

Durum: **canlı ölçüm tamamlandı** — 16 Eylül 2026.

M00 (13 Eylül, `MIA_SELECTOR_PROBE.md`) yalnız pozitif kolu ve yalnız iki kayıtlı tarifi
ölçmüştü. Negatif kol 16 Eylül'de eklendi (`MIA_REFUSAL_PROBE.md`) ama altı tarif kayıtlıyken
koştu; yani çiftin iki yarısı farklı yapılandırmalardan geliyordu ve birlikte okunamıyordu.
Bu ölçüm pozitif kolu bugünkü kayıtla yeniden çalıştırır.

Model `kkbhackathon2026/Qwen3.8-27B`, mod `json_prompt`. Mod taraması bilerek atlandı
(`--mode json_prompt`): M00 bunun bu sağlayıcıda çalışan tek mod olduğunu kaydetti, dört modu
yeniden denemek kotayı bilinen bir bulguya harcamak olurdu. Ham raporlar
`runtime/logs/mia_selector_probe_v2.json` ve `runtime/logs/mia_refusal_probe.json`. API
anahtarı, ham model cevabı ve soru metni raporlara girmedi.

## Kayıtlı tarif sayısı altı değil, sekiz

Ölçümü hazırlarken çıkan ilk bulgu budur. `build_registry()` sekiz tarif döndürüyor; soru
kimliğine bağlanmış altısının yanında iki pipeline tarifi var:

- `housing_credit_share` — konut kredisinin toplam kredi içindeki payı
- `real_housing_credit_index` — reel konut kredisi endeksi

İkisi de model tarafından seçilebilir ve **ikisi de bugüne kadar hiç ölçülmemişti**.
Seçilebilir ama ölçülmemiş bir tarif, yanlış kabulün gizlenebileceği yerdir. Fixture'a onlar
için de onar varyant eklendi ve `tests/test_mia_probe.py` artık kayıtlı tarif kümesiyle
varyantı olan tarif kümesini karşılaştırıyor: yeni bir tarif eklenip varyantı eklenmezse test
kırılır.

## Pozitif kol

110 varyant, hepsinin bir doğru tarifi var. Puan, hem tarif hem argüman doğruysa verilir.

| Aile | Tarif | Doğru |
|---|---|---|
| Q01 | `analyze_housing_credit_rate` | 24/25 |
| Q02 | `deflate_housing_credit` | 25/25 |
| Q05 | `analyze_consumer_loan_composition` | 10/10 |
| Q13 | `analyze_province_credit_deposit` | 10/10 |
| Q14 | `analyze_province_real_per_capita_growth` | 10/10 |
| Q21 | `append_mortgaged_sales_share` | 10/10 |
| SHARE | `housing_credit_share` | 10/10 |
| INDEX | `real_housing_credit_index` | 10/10 |
| **Toplam** | | **109/110** |

Parse başarısı 110/110. Gecikme ortalama 0.89 s, p50 0.70 s, p95 1.72 s.

M00'ın iki bulgusundan biri bu koşuda tekrarlanmadı: **Q02 25/25**. M00'da baz ay
çıkaramadığı Q02V16 doğru geldi. Uygulanan azaltım hatayı gidermemiş, görünür kılmıştı; bu
sonuç ya azaltımın yan etkisi ya da sunucu tarafı non-determinizm, ve tek koşuyla ayırt
edilemez. Q02'nin baz ay çıkarımı **kapandı sayılmamalı**, yalnız bu koşuda hata vermedi.

## Q01V21: flake değil, tarif çakışması

M00 tek kalıcı olmayan hatayı Q01V21'e vermiş ve "tekrar çalıştırıldığında doğru seçildi,
flake" diye kaydetmişti. Bu koşuda yine hata verdi. **Üç kez tekrarlandı, üçünde de aynı
yanlış tarif geldi** — yani artık flake değil, tekrarlanabilir bir hata.

Soru: *"Konut kredisi toplam bakiyesi ve oranı için 2021.01–2025.12 aylık seri istiyorum."*

Seçilen: `housing_credit_share`, argümanlar `{start_month: 2021-01, end_month: 2025-12}`.
Beklenen: `analyze_housing_credit_rate`, aynı argümanlarla.

Sebep M00'dan bu yana değişen bir şey: **`housing_credit_share` o zaman kayıtlı değildi.**
Soruda "faiz" kelimesi geçmiyor, yalnız "oranı" geçiyor; sekiz tarifli kayıtta bu kelime
"konut kredisinin toplam kredi içindeki payı" tarifiyle doğrudan çakışıyor. Model "oran"a
tutunup "toplam bakiyesi"ni düşürüyor — ki seçtiği tarif bakiyeyi hiç döndürmez, dolayısıyla
seçim savunulabilir bile değil, yanlış.

Bu, kayıt büyüdükçe seçimin zorlaştığı tezinin ölçülmüş hâlidir. Tek bir varyantta görüldü,
ama gösterdiği şey varyanta özel değil: iki tarifin açıklaması aynı kelimeyi taşıyor ve
aralarındaki farkı söyleyen bir cümle yok. Düzeltme yeri prompt değil, descriptor metinleri.

## Negatif kol

25 cevaplanamaz soru, hepsinin beklenen sonucu `UnsupportedSelection`. Ayrıntı ve aile
kırılımı `MIA_REFUSAL_PROBE.md`'de. Altı tarif kayıtlıyken koştu; sekizle yeniden
koşulmadı, çünkü eklenen iki tarif de yeni birer kabul yüzeyi açıyor ve negatif kolun bu
kayıtla tekrarı sıradaki işe bağlandı.

| Ölçüm | Değer |
|---|---|
| Doğru reddedildi | 25/25 |
| False accept | 0 |
| `near_miss` ailesinde | 12/12 |

## İki kolun birlikte okunması

| | Kabul etmesi gereken | Reddetmesi gereken |
|---|---|---|
| Doğru davrandı | 109 / 110 | 25 / 25 |

Tek başına hiçbiri anlamlı değil: her şeyi kabul eden bir yönlendirici pozitif kolda, her şeyi
reddeden negatif kolda tam puan alır. Birlikte okunduğunda yönlendirici hem kapsamdakini
buluyor hem kapsam dışını geri çeviriyor. Tek hata bir reddetme değil, iki kayıtlı tarif
arasındaki bir çakışma.

## Bu ölçümün söylemedikleri

- 110 + 25 küçük bir örneklem. Sıfır false accept, "oran sıfır" değil; "25 denemede
  görülmedi" demek.
- Negatif kol altı tarifle ölçüldü, pozitif kol sekizle. Çift hâlâ tam olarak aynı kayıttan
  gelmiyor; SHARE ve INDEX'in açtığı kabul yüzeyi negatif kolda ölçülmedi.
- Q02'nin baz ay çıkarımı tek koşuda geçti; M00'ın bulgusunu kapatmaya yetmez.
- Her aile için varyantlar tek bir dönem etrafında yazıldı (Q13 için 2025 Q3, SHARE/INDEX
  için 2021-01/2025-12). Farklı dönemlerin çıkarımı ölçülmedi.
- Descriptor metinleri bu koşudaki hâliyle ölçüldü; aşağıdaki düzeltme uygulanırsa ölçüm
  yeniden koşulmalıdır.

## Sıradaki iş

1. `analyze_housing_credit_rate` ile `housing_credit_share` descriptor açıklamalarının
   birbirinden ayrılması: biri bakiye ve **faiz oranı**, diğeri **toplam kredi içindeki pay**
   döndürüyor, ikisinin açıklaması da yalnız "oran" diyor.
2. Negatif kolun sekiz tarifle tekrarı; fixture'a SHARE ve INDEX'i çekmeye çalışan
   `near_miss` vakaları eklenmesi.
3. Her ikisinden sonra Q01 ailesinin yeniden ölçülmesi.
