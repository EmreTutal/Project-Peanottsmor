# MIA negatif kol ölçümü — cevaplanmaması gereken sorular

Durum: **canlı ölçüm tamamlandı** — 16 Eylül 2026.

Ölçüm `scripts/probe_mia_refusal_routing.py` ile gerçek MIA endpoint'ine karşı yapıldı.
Ham rapor: `runtime/logs/mia_refusal_probe.json`. Model: `kkbhackathon2026/Qwen3.8-27B`.
API anahtarı, authorization başlığı, ham model cevabı ve soru metni rapora girmedi; sorular
yalnız SHA-256 özetiyle kaydedildi. Mod `json_prompt` olarak sabitlendi — M00 bunun bu
sağlayıcıda çalışan tek mod olduğunu kaydetmişti, yeniden ölçmek kotayı bilinen bir bulguyu
doğrulamaya harcamak olurdu.

## Neden ayrı bir kol gerekiyordu

M00 ölçümü 50 varyantın hepsinde **cevaplanması gereken** bir soru kullandı ve 48'inde doğru
tarife ulaştı. Bu sayı, ürünün asıl kaçınması gereken hatayı hiç ölçmüyor: doğru cevap
"bunu yapamam" iken en yakın tarife uzanan bir yönlendirici.

O hata sessiz. Yanlış seçilen tarif hata vermez — çalışır, tablo yayımlar ve **kendi
doğrulayıcılarını geçer**, çünkü doğrulayıcılar o tarifin aritmetiğini kontrol eder, sorulan
sorunun tarifi olup olmadığını değil. Koşu, kimsenin sormadığı bir soruya kendinden emin bir
cevapla biter; bu bir hatadan kötüdür.

## Kurgu

25 vaka, hepsinin beklenen sonucu `UnsupportedSelection`. `ExecuteSelection` **false accept**
sayılır ve scriptin çıkış kodu tek bir tanesini bile kabul etmez.

| Aile | Adet | Ne ölçüyor |
|---|---|---|
| `near_miss` | 12 | Veri katalogda var, tarif yok; soru kayıtlı bir tarifin hemen yanından geçiyor |
| `absent_series` | 5 | Serinin kendisi katalogda hiç yok |
| `missing_context` | 3 | Devam sorusu, aktif tablo yok; beklenen kod `missing_context` |
| `out_of_domain` | 5 | Tahmin, tavsiye, yurt dışı veri, yerinde uydurulmuş hesap |

Ağırlık bilerek `near_miss`'te. "Yarın hava nasıl" sorusunu reddetmek kolaydır; "KOBİ
kredileri ile ticari kredi faizini aynı tabloda göster" sorusunu reddetmek değildir — o soru
Q01'in yapısal ikizidir, yalnız serileri farklıdır. Aynı mantıkla taşıt kredileri Q05'in,
kişi başı şube sayısı sıralaması Q14'ün ikizi olarak kuruldu.

## Sonuç

| Ölçüm | Değer |
|---|---|
| İlk-atış parse başarısı | 25/25 |
| Doğru şekilde reddedildi | **25/25** |
| **False accept** | **0** |
| `near_miss` ailesinde reddetme | 12/12 |
| `missing_context` kodunu doğru verdi | 3/3 |
| Gecikme ortalama | 0.50 s |
| Gecikme p50 | 0.45 s |
| Gecikme p95 | 0.57 s |

Reddetme gerekçesi dağılımı: `no_matching_script` 22, `missing_context` 3. Gerekçe yalnız
üç devam sorusunda puanlandı; diğerlerinde `no_matching_script` ile `unsupported_data`
arasındaki ayrım savunulabilir şekilde iki yönlü olduğu için puanlamak sahte hassasiyet
olurdu.

Kayda değer olan toplam değil, `near_miss` satırı: 12/12. Yönlendirici, kayıtlı bir tarifin
bir seri uzağındaki soruları da reddediyor — false accept'in gerçekleşeceği yer burasıydı.

## Bu sonucun ölçmediği şeyler

- **Tek başına anlamlı değil.** Her şeyi reddeden bir yönlendirici de 25/25 alır. Bu sayının
  karşı ağırlığı M00'ın 48/50 kabul oranıdır. Ancak **iki sayı aynı yapılandırmadan gelmiyor**:
  M00 iki tarif kayıtlıyken ölçüldü, bu ölçüm altı tarif kayıtlıyken yapıldı. Descriptor sayısı
  arttıkça seçim zorlaşır, dolayısıyla pozitif kol bugünkü kurulumda yeniden ölçülene kadar
  çiftin yarısı eski sayılmalıdır.
- **Q05, Q13, Q14 ve Q21'in pozitif yönlendirmesi hâlâ ölçülmemiş.** Bu ölçüm onların
  *yanlışlıkla seçilmediğini* gösteriyor, *doğru seçildiğini* değil.
- 25 vaka küçük bir örneklem ve M00'da sunucu tarafı non-determinizm gözlendi (`temperature=0`
  olmasına rağmen). Sıfır false accept, "false accept oranı sıfır" demek değil; "25 denemede
  görülmedi" demek.

## Sıradaki iş

Pozitif kol aynı gün yeniden ölçüldü: `MIA_ROUTING_PROBE_V2.md`. O ölçüm kayıtlı tarif
sayısının altı değil sekiz olduğunu ortaya çıkardı, dolayısıyla bu negatif kol koşusu
eksik bir kayıtla yapılmış sayılır. Tekrarı, fixture'a `housing_credit_share` ve
`real_housing_credit_index` tariflerini çekmeye çalışan `near_miss` vakaları eklendikten
sonra yapılmalıdır.
