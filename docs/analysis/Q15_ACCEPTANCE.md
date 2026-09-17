# Q15 kabul kaydı — il bazında sektörel kredi yoğunlaşması

> **2026-09-17 güncellemesi:** Bu kayıt, D2-D050–D2-D058 kararlarına dayanan ve
> çeyrek-çeyrek HHI katkısı/en-çok-artan-çeyrek metriklerini hesaplayan önceki
> `analyze_province_sector_concentration` implementasyonunu belgeler. O
> implementasyon, veri-analiz sahibinin D2-D050–D2-D063 kararlarına (uç-dönem
> birleşimi izleme, yüzde-puan birincil metrik) dayanan implementasyonuyla
> `main`e alınırken **supersede edilmiştir** — kararlar tek tek kullanıcı
> onayıyla değil "açılış konuşmasına göre karar ver" yetkisiyle alındığı için
> güncel implementasyon temel alınmadı. Aşağıdaki yerel kapı sonuçları ve
> doğrulayıcı kimlikleri artık koddaki gerçek recipe ile eşleşmiyor; yalnız
> canlı MIA yönlendirme kaydı (Q15 sorusunun doğru recipe'yi seçtiği) tarihsel
> olarak geçerliliğini korur. Güncel kabul durumu için
> `docs/analysis/DAY2_CURRENT_STATUS.md` ve `analysis/tickets/TICKET-D2-012-deterministic-question-wave.md`
> dosyalarına bakın.

```text
recorded_at: 2026-09-16T16:49:54+03:00
updated_at: 2026-09-16T20:43:36+03:00
design_version: 1.7 (locked)
decision_basis: D2-D050 through D2-D058
local_gate_status: pass
live_mia_routing_status: pass
capability_status: supported
w2_status: pass
```

## Kilitli kapsam ve sonuç

Q15, kaynakta bulunan `turizm` ile `ziraat_ve_balikcilik` ana nakdi kredi
stoklarını kullanır. Birincil evren 81 yurt içi ildir; `YURT DIŞI` her sektör ve
çeyrek için ayrı kanıtta korunur ve yurt içi HHI hesabına katılmaz. HHI
`10000 * sum(pay^2)` formülüyle, il katkısı da
`10000 * (pay_t^2 - pay_t-1^2)` formülüyle tam hassasiyette hesaplanır. Sonuç
yalnız betimseldir; kredi stoku yeni kullandırım veya ekonomik neden olarak
yorumlanmaz.

Tam 2021-Q1–2026-Q2 ızgarası 22 çeyrek, 81 il ve iki sektör için 3.564 sonuç
satırı üretir. En yüksek çeyreklik HHI artışları şunlardır:

- Turizm: 2021-Q3 → 2021-Q4, `207.282746357957628701676885` puan.
- Ziraat ve Balıkçılık: 2023-Q3 → 2023-Q4,
  `34.2422277091027209533192796` puan.

Bu sayılar recipe'nin kendi kabulü olarak kullanılmadı; aşağıdaki bağımsız yol
ham CSV'yi doğrudan okuyup yeniden hesapladı.

## Yerel kapı sonuçları

| Kapı | Sonuç | Kanıt |
|---|---|---|
| Kullanıcı kararı | PASS | D2-D050–D2-D058, sürüm 1.7; kullanıcı kilit yanıtı `tamam` |
| Sürümlü yürütme | PASS | `panel_hhi@1.0.0` ve `analyze_province_sector_concentration@1.0.0` |
| Evidence ve kapalı renderer | PASS | Yalnız doğrulanmış özet değerlerinden Türkçe yanıt; kaynak seri, birim, evren, formül ve `YURT DIŞI` lineage'ı korunuyor |
| Bağımsız doğrulama | PASS | Beş ayrı verifier ham `finturk_sectoral_credits.csv` satırlarından yeniden hesaplıyor |
| Fault injection | PASS | Yanlış pay/payda/HHI/birim; yanlış dönem, delta ve katkı; eksik/yinelenen satır; yanlış sıra/top grup; `YURT DIŞI`; yanlış sektör; harita fallback'i ve nedensel dil engellendi |
| Aday fixture değerlendirmesi | PASS | `python scripts/run_narrow_eval.py --selector fixture --case Q15`: beklenen `answer`, gözlenen `answer`, semantik `1/1`; routing bilinçli olarak `not_measured` |
| Day 1 bütünlüğü | PASS | 66 satır, 2021-01–2026-06, SHA-256 `27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5` |
| Tam regresyon ve parity | PASS | Güncel `main@af5aa5a` tabanında sandbox'ta 1.025 test + 360 alt test geçti; yalnız yerel soket yasağına takılan test izinli yalıtılmış koşuda geçti. Birleşik kod sonucu 1.026/1.026; Q01/Q02 parity değişmedi |
| Selector/refusal fixture kapsamı | PASS | Q15 için 10 olumlu ifade aynı kilitli argümanlara bağlandı; inşaat-sektörü near-miss vakası Q15 çekicisine taşındı ve desteklenmeyen sektörün sessizce kabul edilmemesi sözleşmeye bağlandı |
| Canlı MIA Q15 yönlendirmesi | PASS | Kullanıcı dış aktarımı açıkça onayladı; tek Q15 koşusu beklenen `answer` sonucuna ulaştı, `routing=ok`, semantik `1/1`, süre 5.042 ms |

Bağımsız verifier kimlikleri:

- `province_sector_concentration.panel_shape`
- `province_sector_concentration.shares_hhi`
- `province_sector_concentration.change_contributions`
- `province_sector_concentration.ranking_ties`
- `province_sector_concentration.units_population_claims`

## Aktivasyon sonucu

Q15 canlı kapı geçmeden önce yalnız açık aday koşusunda erişilebiliyor ve varsayılan
ürün registry'sinin dışında tutuluyordu. Canlı smoke geçtikten sonra aday kapısı
kaldırıldı; Q15 varsayılan registry'ye alındı ve capability matrix'te `supported`
olarak etkinleştirildi.

## Canlı smoke kaydı ve W2 kapanışı

Kullanıcı, Q15 sorusunun, kayıtlı recipe açıklamalarının ve yapılandırılmış çıktı
şemasının `https://mia.csp.kloudeks.com/v1` adresindeki harici servise ortamda
tutulan kimlik bilgisiyle gönderilmesini açıkça onayladı. Tek canlı vaka:

- soru karması: `c4744a578408de3be49fcc16d6f6d11ddb5da44b3fb4918f746f03d8f7091571`;
- beklenen/gözlenen disposition: `answer` / `answer`;
- semantik sonuç: `1/1`;
- yönlendirme: `ok`;
- hata kodu: yok;
- süre: 5.042 ms.

Fixture sonucu canlı routing başarısı sayılmadı; iki ölçüm ayrı tutuldu. Canlı
kapı da geçtiği için Q15'in bütün kabul koşulları sağlandı ve W2 `pass` olarak
kapatıldı.
