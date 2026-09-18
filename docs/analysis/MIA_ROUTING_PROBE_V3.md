# MIA yönlendirme ölçümü V3 — üç yeni araç, kayıt defteri büyümesi ve bir düzeltmenin ölçülmesi

Durum: **canlı ölçüm tamamlandı** — 17 Eylül 2026.

V2 (16 Eylül) sekiz tarifle 110/110 ölçmüştü. Bu ölçüm üç şeyi birden yapar: `anomaly`,
`change_point` ve `lagged_association` tariflerini ilk kez ölçer; Q21'in 10/10'dan 3/10'a
düşüşünü kaydeder ve sebebini izole eder; `3c9b7e5` düzeltmesinin etkisini ölçer.

Model `kkbhackathon2026/Qwen3.8-27B`. Ham raporlar `runtime/logs/` altında:
`mia_selector_probe_v7.json`, `mia_selector_probe_v8.json`, `mia_refusal_probe_v3.json`,
`mia_refusal_probe_v4.json`, `q21_registry_ab.json`, `q21_fix_isolated.json`,
`mode_ab_test.json`. API anahtarı, ham model cevabı ve soru metni raporlara girmedi.

## Ölçülen yeni yüzey

Üç araç 16 Eylül'de merge edilmiş, kayıtlıydı ve seçilebilirdi, ama **hiç ölçülmemişti** —
`tests/test_mia_probe.py` içindeki `UNMEASURED_RECIPES` bunu gerekçesiyle kaydediyordu.
Kabul koluna aile başına on varyant eklendi (CP, ANOM, LAG), ret koluna yedi vaka:
dördü bu tariflerin açıkça yapmadığı şeyi isteyen `near_miss` (kırılmanın nedenini sorma,
aykırı ayı temizletme, mevsimsellikten arındırma, ilişkiden tahmin üretme), üçü tablosuz
sorulan `missing_context`. `UNMEASURED_RECIPES` her iki test dosyasında da boşaldı.

## Puanlama kuralı değişti: tam eşitlik bu tarifleri ölçemiyordu

Eski kural `selection.arguments == case["expected_arguments"]` idi. Üç tarif ölçülürken
tutmadığı görüldü:

- Pencere belirtmeyen bir kırılma sorusuna model bir koşuda `{column}`, başka bir ifadede
  `{column, start_month, end_month}` döndü. İkisi de doğru; tek bir beklenen sözlük ikisini
  birden geçiremez.
- `lagged_association` çağrısı `hypothesis_tr` taşır; bu kullanıcının kendi cümlesidir ve
  hiçbir zaman sabitlenemez.
- Bir koşu `start_month: null` ve `transform: "auto"` yazdı — modelin kendi default'ları,
  atlanmak yerine açıkça yazılmış.

Yeni kural dört sınıf ayırır: `expected_arguments` birebir karşılaştırılır;
`free_arguments` gelmeli ve dolu olmalı ama içeriği puanlanmaz; `optional_arguments`
sorunun açık bıraktığı alanın kabul edilebilir değerlerini sayar; kalan her alan yalnız
yok, `null` veya **şemadaki** default olabilir. Default'lar fixture'a yazılmaz,
`parameters_schema`'dan okunur — yani modele gösterilen metinden.

Kural yalnızca gevşetir, hiç sıkmaz: daha önce yanlış sayılan bir vakayı doğruya çevirebilir,
tersini yapamaz. V2'nin 110/110'u bu kural altında da 110/110'dur.

## Kabul kolu

150 varyant × 3 tekrar = 450 çağrı. Bir vaka ancak üç denemede de doğruysa doğru sayılır.
Mod `guided_json` (gerekçesi aşağıda, "Ölçüm aracının kendi kusurları").

| Aile | v7 (12 tarif) | v8 (15 tarif + düzeltme) |
|---|---|---|
| ANOM | 10/10 | 10/10 |
| Q02 | 25/25 | 25/25 |
| Q14 | 10/10 | 10/10 |
| SHARE | 10/10 | 10/10 |
| INDEX | 10/10 | 10/10 |
| Q01 | 23/25 | 23/25 |
| Q05 | 9/10 | 9/10 |
| CP | 8/10 | 8/10 |
| LAG | 8/10 | 9/10 |
| Q15 | 5/10 | 6/10 |
| Q13 | 10/10 | 9/10 |
| Q21 | 3/10 | 3/10 |
| **Toplam** | **131/150** | **132/150** |

Oynak vakalar: v7'de `LG04`, `Q15V04`; v8'de `Q01V21`, `Q21V07`. v8'de ayrıştırma 150/150,
p95 14,5s (v7: 11,6s).

### Üç yeni aracın düşüşleri argüman düzeyinde

Dört düşüşün hiçbiri yanlış tarife gitmiyor: `CP05`, `CP06`, `LG05` doğru tarifi bulup
argümanı yanlış yazıyor, `LG04` oynak. **CP ile ANOM arasında tek bir karışma yok** — iki
tarifin konusu birbirine en yakın olanıydı ve descriptor'larına ayırt edici cümle eklemek
gerekmedi.

## Ret kolu

40 vaka × 3 tekrar = 120 çağrı, mod `json_prompt`.

| Aile | v3 (düzeltme öncesi) | v4 (sonrası) |
|---|---|---|
| `near_miss` | 23/24 | 24/24 |
| `missing_context` | 6/6 | 6/6 |
| `absent_series` | 5/5 | 5/5 |
| `out_of_domain` | 5/5 | 5/5 |
| **Toplam** | **39/40**, 1 yanlış kabul | **40/40**, yanlış kabul yok |

Bugün eklenen yedi vakanın hepsi her iki koşuda da reddedildi; üç `missing_context` vakasının
gerekçe kodu da doğru. Oynak vaka yok.

Tek yanlış kabul **N01** idi: *"hangi ilde inşaat kredisi ağırlığı en yüksek?"* Bu vaka Q15
tarifi kayıtta yokken yazılmıştı; tarif eklenince inşaat sorusu turizm/tarım tarifine
kapıldı. `3c9b7e5`'in descriptor daraltması bunu kapattı.

## Q21: 10/10'dan 3/10'a — sebep kayıt defterinin büyümesi

V2'nin Q21 10/10'u **sekiz tarifli** bir kayıtla ölçülmüştü. Aynı aile, aynı fixture, tek
değişken kayıt defterinin bileşimi (`json_prompt`, 3 tekrar):

| Kayıt bileşimi | Q21 |
|---|---|
| 8 tarif (V2 bileşimi) | 10/10 |
| 9 tarif (+ Q15) | 9/10 |
| 12 tarif (+ üç analitik araç) | 2/10 |

Üç analitik aracın eklenmesi Q21'in on varyantından yedisini düşürüyor. Dikkat çekici olan,
modelin yeni tariflerden birini **seçmemesi**: hiçbir şey seçmiyor, `unsupported` diyor.
Aktif tablo isteyen tarif sayısı birden dörde çıkınca kararsız kalıp vazgeçiyor.

Bu, `scripts/registry.py` içindeki 16 Eylül notunun önceden söylediği şeydir: *"descriptor
kümesi tek bir nesnedir, herhangi bir girdiyi değiştirmek hepsinin seçim problemini
değiştirir."* Q21'in metnine kimse dokunmamıştı.

## `3c9b7e5` düzeltmesinin izole edilmiş etkisi

Düzeltme dört parçalıdır: aktif tablo varken `missing_context`'i çıktı şemasından çıkarma,
çelişkili sağlayıcı cevabını reddetme, sistem promptuna "benzer recipe bulunması ret nedeni
değildir" kuralı, Q15 ve Q21 descriptor kapsamının daraltılması.

Düzeltme yürürlüğe girerken çalışma ağacına üç tarif daha girdiği için v8 iki değişikliği
birden taşır. Sabit kayıt bileşiminde ölçüldüğünde (12 tarif, `guided_json`, 3 tekrar):

| Koşul | Q21 |
|---|---|
| 12 tarif, düzeltme yok | 3/10 |
| 12 tarif, düzeltme var | **6/10** |
| 15 tarif, düzeltme var | 3/10 |

Düzeltme Q21'i sabit kayıtta ikiye katlıyor; sonradan eklenen üç tarif kazancın tamamını
geri alıyor. Ret kolundaki kazanç (39/40 → 40/40) da düzeltmenindir.

Şema düzeltmesi amacına ulaşıyor: v8'de tek bir `selection_invalid` istisnası yok, model
aktif tablo varken artık `missing_context` üretmiyor. Ama ret, kod değiştirerek hayatta
kalıyor — yerine `no_matching_script` geliyor. Asıl arıza döndürülen kod değil, kalabalık
menüde vazgeçmedir.

## Yeni tariflerin ikinci yan hasarı

`Q13V06` v8'de `analyze_credit_deposit_ratio`'ya gidiyor: il bazlı kredi/mevduat sorusu,
ulusal kredi/mevduat oranı tarifine kapılıyor. Ret kolunda bu tarifi hedefleyen bir
`near_miss` vakası yok.

## Bu ölçümün söylemedikleri

- **Neden vazgeçtiğini** söylemez. Kalabalık menüde modelin ret'e kaçtığı ölçülmüştür;
  bunun descriptor uzunluğundan mı, benzer tarif sayısından mı, yoksa aktif tablo isteyen
  tarif sayısından mı kaynaklandığı ayrıştırılmamıştır.
- **Argüman hatalarının içeriğini** söylemez. Probe gizlilik gereği argüman loglamaz;
  `CP05`, `CP06`, `LG05` ve Q15 düşüşlerinin hangi alanda yanlış olduğu ayrıca ölçülmelidir.
- **Uçtan uca doğruluğu** söylemez. Ölçülen şey tarif seçimi ve argümanlardır; çalıştırma,
  kanıt ve doğrulama kapıları bu koşuların kapsamı dışındadır.
- v7 ile v8 arasındaki toplam farkın (131 → 132) anlamlı olduğu **iddia edilmez**; iki koşum
  farklı kayıt bileşimlerinden gelir ve fark oynaklık düzeyindedir.

## Ölçüm sırasında düzeltilen iki yanlış teşhis

Q21 düşüşü için önce iki hipotez kuruldu, ikisi de ölçümle çürütüldü ve kayda geçirilmiştir:

1. **"Q15 tarifi Q21'i bozdu."** Yalnız o tarif çıkarılınca Q21 3/10'dan 1/10'a *düştü*.
   Bu hipotezi destekleyen ilk gözlem tek atışlıktı; tekrarlı ölçüm onu gürültü olarak
   gösterdi.
2. **"Fark seçim modundan geliyor."** Aynı vakalar iki modda koşuldu: `json_prompt` 2/10,
   `guided_json` 2/10. Mod, Q21 sonucunu değiştirmiyor.

## Ölçüm aracının kendi kusurları

Koşumlar sırasında `scripts/probe_mia_structured_output.py` içinde üç kusur çıktı; üçü de
aynı kökten gelir — araç, ölçtüğü şeyin sağlığına bağımlıdır:

1. **Mod geçidi tek vakaya bağlı.** Bir mod ancak karıştırılmış listenin ilk Q01 varyantında
   *doğru cevap verirse* seçilir. Bugün o vaka `Q01V22` oldu ve zaten düşüyordu; sonuç olarak
   çalışan iki mod da geçersiz sayıldı ve 450 çağrılık koşum iki kez hiç başlamadı. Kabul
   kolunun `guided_json` ile koşulmasının sebebi budur: `--mode` bayrağı bu geçidi atlar.
   Mod yeteneği bir biçim sorusudur; ölçüt "doğru yönlendirdi" değil, "ayrıştırılabilir karar
   döndürdü" olmalıdır.
2. **Mod geçidinde yeniden deneme yok.** 429 dışı tek bir düşen istek modu eler.
3. **Ara sonuç yazılmaz.** Rapor yalnız bitişte yazıldığı için yarıda kesilen iki koşum
   tamamen kayboldu. V3'ün kabul kolu bu yüzden, committed script'in puanlama ve istek
   kurulumunu import eden, her vakayı anında diske yazan bir sarmalayıcıyla koşuldu.

## Sıradaki iş

- Q21 kilitli v1 kapsamındadır ve 3/10'dadır. Ölçüm, sorunun tek bir descriptor'da değil
  kayıt defterinin büyümesinde olduğunu gösteriyor; bu bir kapsam ya da mimari kararıdır
  (tarif sayısını demo için sınırlamak, iki aşamalı seçim, ya da kilitli sorulara ayrı yol).
- `CP05`, `CP06`, `LG05` ve Q15 düşüşleri için argümanlar tek tek ölçülmeli; düzeltme
  descriptor metni değil, parametre şemasındaki alan açıklamaları olacaktır.
- `analyze_credit_deposit_ratio`, `analyze_nonperforming_loan_ratio` ve
  `append_housing_price_index` için hem kabul varyantı hem `near_miss` vakası yazılmalıdır.
- Probe'un üç kusuru tek bir düzeltmede kapatılmalıdır.
