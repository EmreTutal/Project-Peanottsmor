# D kapıları — güncel kapanış durumu

Durum tarihi: **16 Eylül 2026**

Makinece okunabilir tek durum kaydı
[`analysis/D_GATE_STATUS.json`](analysis/D_GATE_STATUS.json) dosyasıdır. Aşağıdaki tablo
onun insan-okur özetidir. `PASS` yalnız repoda tekrar incelenebilir kanıt
bulunduğunu, `WAITING_EXTERNAL` ise ekip içinde yapılabilecek işin tamamlanıp
yazılı dış bilgi beklendiğini ifade eder.

| Kapı | Durum | Kanıt | Kalan iş |
|---|---|---|---|
| D01 BDDK gerçek çekim | **PASS** | Aylık [`D01_BDDK_ACCEPTANCE.json`](analysis/D01_BDDK_ACCEPTANCE.json), Q01 haftalık [`D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json`](analysis/D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json) ve doğrulayıcıları | Yok; `month_end` ve Q01'in `total` serileri ayrı kimliklerle doğrulandı. |
| D02 EVDS erişimi | **PASS** | [`D02_EVDS_ACCEPTANCE.json`](analysis/D02_EVDS_ACCEPTANCE.json), `scripts/validate_d02_evds_gate.py` | Yok |
| D03 MIA yetenekleri | **WAITING_EXTERNAL** | [`MIA_YETENEK.md`](MIA_YETENEK.md), [`D03_MIA_CAPABILITIES.json`](analysis/D03_MIA_CAPABILITIES.json), [`MIA_SELECTOR_PROBE.md`](analysis/MIA_SELECTOR_PROBE.md) | Organizatör/Kloudeks'ten kesin kota, concurrency ve context sınırları |
| D04 kapsam/pencere | **WAITING_EXTERNAL** | [`D04_SCOPE_ACCEPTANCE.md`](analysis/D04_SCOPE_ACCEPTANCE.md); config/CLI `2021-01–2026-06`, 66 ay | Mentordan “EVDS tüm seriler” kabul tanımı |
| D05 sözleşme/çalışma | **PASS** | [`SOZLESMELER.md`](SOZLESMELER.md), [`CONTRIBUTING.md`](../CONTRIBUTING.md) | Kurallar sonraki PR'larda uygulanır |

## Dış yanıtların işlenmesi

D03 veya D04 için yanıt geldiğinde tarih, yanıtlayan/kaynak ve aynen uygulanacak
kabul kuralı ilgili kanıt dosyasına yazılır. Ardından JSON durum kaydı `PASS`
yapılır ve etkilediği downstream görevler açılır. Sözlü varsayım veya yük testiyle
tahmin dış yanıtın yerine geçmez.

## Tekrar üretilebilir kontroller

Canlı raw yanıtlar `.gitignore` kapsamında yerel kalır. D01/D02 validator'ları
yerel manifest ve raw hash'ini tekrar kontrol ederek redakte acceptance JSON'u
üretir. Repo içindeki statik tutarlılık kontrolleri:

```powershell
python -m pytest tests/test_d_gate_acceptance.py -q -p no:cacheprovider
```
