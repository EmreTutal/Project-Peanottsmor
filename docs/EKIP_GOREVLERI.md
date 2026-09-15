# Önerilen ekip görevleri

Durum tarihi: 13 Eylül 2026; Can bölümü 15 Eylül 2026'da eklendi. Aşağıdaki sahiplikler öneridir; ekip kısa bir mesajla onaylamalı veya yeniden atamalıdır. Her görev ölçülebilir bir teslim ve ikinci göz gerektirir.

## Can — D kapılarının kanıt kaydında kapanmayan beş nokta

Öncelik: D01 ilk, gerisi sırayla. Kapıların kendisi (`e48be56`) sağlam; aşağıdakiler kaydın
neyi kanıtladığını daraltan boşluklar.

**15 Eylül entegrasyon durumu:** 2–5 numaralı kanıt boşlukları kapatıldı. D01 kaydı artık
kanıtladığı `bddk.housing_loans.month_end` serisini ve Q01'in kullandığı
`bddk.housing_loans.total` serisini kapsamadığını makinece bildiriyor; işaretli yuvarlama
dağılımı `-1: 4, 0: 52, +1: 10` olarak kaydedildi. Pencere sayısı merkezi config'den
okunuyor, D02 sınır taşması ve düşürme kuralı kayıtlı, kapı durumlarının tek kaynağı
`docs/analysis/D_GATE_STATUS.json`, testler belge düzyazısına bağlı değil. Açık kalan tek
tasarım kararı Q01 için ayrı `total` kabul kaydı üretmek ile Q01'i kullanıcı onayıyla
`month_end` serisine taşımak arasındadır; mevcut sayılar onaysız değiştirilmemiştir.

### 1. D01 hangi seriyi kanıtladığını söylemiyor — ve Q01'in kullandığı seri o değil

`D01_BDDK_ACCEPTANCE.json` 2021-01 için `276785` diyor ve bunu `bddk_monthly.csv` ile
eşleştiriyor. Ölçüldü:

```
bddk.housing_loans.month_end   2021-01 = 276785.0     <- D01'in kanıtladığı
bddk.housing_loans.total       2021-01 = 276870.67    <- Q01'in yayımladığı
```

`series_bindings.csv`'ye göre `month_end` → `full_v1.bddk_monthly` (Aylık Bülten),
`total` → `day1.p0_monthly` (Haftalık Bülten, last-observation). 13 Eylül notu ikisinin
66 ayın hepsinde ayrıştığını, ortalama farkın 315 milyon TL olduğunu zaten kaydetmişti.
Yani kapı gerçek ama **başlık recipe'inin sayılarını kapsamıyor**, ve `D_GATE_STATUS.md`
**PASS** derken bu ayrım görünmüyor.

- Kayda `series_id` alanı ekle: bu kanıt hangi kayıtlı seriyi kapsıyor.
- `D_GATE_STATUS.md`'de D01'in kapsamını tek cümleyle daralt.
- Karar: `bddk.housing_loans.total` için ayrı bir kabul kaydı mı üretilecek, yoksa
  Q01'in `month_end`'e taşınması mı tercih edilecek? İkincisi veri kararı, tek başına
  alınmamalı.

Bitti koşulu: kaydı okuyan biri hangi serinin doğrulandığını ve hangisinin doğrulanmadığını
kayıttan görebiliyor.

### 2. Testler Türkçe düzyazıya assert ediyor

`tests/test_d_gate_acceptance.py` şu dizgeleri arıyor: `"dış yanıt bekliyor"`,
`"Bekleniyor"`, `"en az bir ekip arkadaşı"`, `"| D01 BDDK gerçek çekim | **PASS** |"`.
Bir yazım düzeltmesi veya tablo biçimi değişikliği suite'i kırar ve kırılma neyin geriye
gittiğini söylemez. Daha kötüsü, düzeltmenin kolay yolu belgeyi teste uydurmak olur —
yetki yönü tersine döner.

- `D_GATE_STATUS`'ü D01–D03 gibi makine okunabilir hale getir (`docs/analysis/D_GATE_STATUS.json`).
- Markdown tablo o kayıttan üretilsin ya da ona atıf yapsın.
- Test JSON'daki `status` alanlarını okusun, Markdown'ı değil.

Bitti koşulu: bir belgeyi yeniden yazmak testi kırmıyor; bir kapının durumunu değiştirmek kırıyor.

### 3. D01'de tolerans ölçümün kendisine eşit

`maximum_absolute_delta_try_million: "1"` ve `rounding_tolerance_try_million: "1"`; test
`<=` kontrol ediyor, yani sınırda geçiyor. Kaynak tam milyona yuvarlıyorsa ±1 beklenir, ama
bu haliyle **sistematik +1 sapması ile rastgele yuvarlama ayırt edilemiyor**.

- Kayda dağılımı yaz: `TP+YP−Toplam` farkının kaç ayda `-1`, `0`, `+1` olduğu.
- İşaret dengesizse (örneğin 66 ayın 60'ı `+1`) bu yuvarlama değil, sistematik bir fark;
  o durumda kapı PASS kalmamalı.

Bitti koşulu: kayıt farkın yuvarlama olduğunu gösteriyor, yalnızca toleransın içinde olduğunu değil.

### 4. Pencere `66` testte sabit yazılmış

`test_d04` pencereyi `config/metrics/housing_first_slice.json`'dan okuyor ama `test_d01`
`66`'yı gömüyor. Pencere bir daha değişirse dört yerde düzeltme gerekiyor.

- `test_d01` beklenen ay sayısını `expected_months`'tan alsın.

Bitti koşulu: pencere tek dosyada değişiyor, test kendiliğinden takip ediyor.

### 5. D02 istenen pencerenin dışına taşıyor, kayıt bunu açıklamıyor

`observed_period.end = 2026-07-03` > istenen `2026-06-30`. Haftalık seride ay sonunu aşan
hafta için beklenen bir durum, ama kayıt bunu söylemiyor; test yalnızca `>=` ile geçiriyor.
Aylığa indirgeyen bir adım bu taşmayı tek gözlemlik bir 2026-07 ayına çevirebilir.

- Kayda taşmanın neden beklendiğini ve aylıklaştırmada hangi kuralın onu düşürdüğünü yaz.

Bitti koşulu: taşma açıklanmış bir özellik, testin sessizce kabul ettiği bir artık değil.

### Bağlam

Operatör kütüphanesi bu sırada indi (`fee047e`..`38a0dc3`): `delta`, `pct_change`,
`rebase_index`, `ratio`, `deflate`, `filter_months`. Q02 artık `deflate@1.0.0` çağırıyor ve
TÜFE lakehouse'tan geliyor, yani `evds.cpi`'nin snapshot'ı kanıta giriyor. `docs/SOZLESMELER.md`
içindeki `DerivedColumn` özeti güncel.

## Veri entegrasyon ve kalite sorumlusu — veri paketi tüketimi ve bağımsız kontrol

Öncelik: bugün.

- `data/handoff/day1/p0_monthly_dataset.csv` dosyasını kullanacağı dal/modüle bağla.
- `python scripts/validate_day1_handoff.py` kontrolünü çalıştır ve 66 ay, tarih aralığı, eksiksizlik ve hash sonucunu doğrula.
- Sütun adları, birimler ve BDDK aylıklaştırma kuralını `data/handoff/day1/README.md` ile karşılaştır.
- En az ilk, orta ve son ayı kaynak/kalite kayıtlarıyla bağımsız gözden geçir; bulguyu PR notuna yaz.

Bitti koşulu: doğrulama geçer, kullanılan dataset yolu tekilleşir ve veri tüketici modülü aynı dosya/hash'i referans eder.

## Repo ve entegrasyon sorumlusu — entegrasyon gözden geçirmesi

Öncelik: handoff PR'ı açıldıktan sonra.

- Veri handoff istisnasının repo politikasına uygunluğunu gözden geçir.
- Handoff dalını ana dal ile çakışma, isimlendirme ve CI açısından kontrol et.
- Merge ve sonraki branch/PR kuralını ekip adına netleştir.

Bitti koşulu: PR üzerinde merge/istek-değişiklik kararı ve entegrasyon sorumlusu görünürdür.

## Benchmark steward — bağımsız mühürleme

Sahip: kullanıcı ve agent geliştirmesini yapmayan bir ekip üyesi seçilmeli.

- Altı aday veri setinin lisans, erişim, bağımsız kaynak ve hash kayıtlarını tut.
- Track A'nın sekiz başarılı ve üç kontrollü-failure vakasının altın cevaplarını geliştirme sahibinden ayrı sakla.
- 18 Eylül 18.00 TSİ dondurmasında manifest, prompt, tool registry ve model konfigürasyon hash'lerini yayımla.

Bitti koşulu: mühürlü manifest geliştirme sahibinin final cevapları önceden görmediğini gösterecek şekilde kayıtlıdır.

## Kloudeks/model erişimi ve organizatör iletişimi

Sahip: ekipçe atanmalı.

- Kullanılabilir tam model kimlikleri, tool/JSON desteği, context sınırı, kota, eşzamanlılık ve gecikme bilgisini öğren.
- Resmî teslim saatini ve zorunlu yükleme materyallerini organizatörden yazılı doğrula.
- Sonuçları `docs/` altında kısa bir erişim/teslim notuna işle.

Bitti koşulu: model bake-off gerçek seçeneklerle koşabilir ve 20 Eylül'de varsayılan saat riski kalmaz.

## Can — veri ve bilimsel tasarım sahibi

- Gün 2 açık kararlarını `grill-me` ile tamamla ve tasarım sürümünü açıkça kilitle.
- Gate 0–7 çıktılarının aynı input hash'i ve karar kimliklerini taşımasını sağla.
- Kausal dil sınırını koru; eksik confounder'ları ve ek veri ihtiyacını görünür bırak.

Bitti koşulu: kilitli plan, feature mart, model/diagnostic/robustness tabloları ve claim audit birbirine referans verir.

## Takımın bugün birbirine bildirmesi gerekenler

- Veri entegrasyon ve kalite sorumlusuna ana dataset yolunu iletin.
- Benchmark bağımsız doğrulama sorumluluğunu atayın.
- Kloudeks/model erişimi ve organizatör sorusu için bir sahip seçin.
- Bu handoff PR'ını en az iki kişi gözden geçirsin.
