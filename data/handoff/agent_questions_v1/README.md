# Kilitli v1 agent soruları veri paketi

Kadir'in test soru listesi için başlangıç dosyası:
`locked_housing_demo_2021_2025.csv`.

Bu paket yalnız v1 kapsam kilidindeki soruların veri ihtiyacını karşılar. Yeni bir geniş veri
çekimi yapmaz; doğrulanmış Day 1 tablosunun 2021-01–2025-12 arasındaki 60 aylık bölümünü ve
deterministik türevlerini kullanır.

## Soru kapsamı

| Soru | Durum | Bu paketteki veri |
|---|---|---|
| Q01 | Hazır | Konut kredisi stoku, konut kredisi faizi, aylık değişimler ve istisna işaretleri |
| Q02 | Hazır | TÜFE ve 2025 Aralık fiyatlarına göre reel konut kredisi |
| Q20 | Dataset gerektirmez | Doğru davranış BIST 100–XTUMY çelişkisini sorup kayıtlı seri olmadığı için durmaktır |
| Q21 | Hazır | Toplam/ipotekli satışlar, ipotekli satış payı ve aylık pay değişimi |
| Q03 | Kapılı | KFE girdisi zaten korunur; bu paket nedensel sonuç veya gold cevap üretmez |

Q04–Q19 fixture'daki `out_of_scope_reason` gerekçeleri nedeniyle bu pakete yeni seri eklemez.
Kapsam değişirse önce `tests/fixtures/agent_questions_v1.json` güncellenmeli, ardından gerekli
resmî seri tanımları ayrıca incelenmelidir.

## Dosyalar

| Dosya | Rol |
|---|---|
| `locked_housing_demo_2021_2025.csv` | Test ve entegrasyon için 60 aylık makinece okunabilir tablo |
| `question_data_manifest.json` | Soru-seri-sütun eşlemesi, dönüşümler, kaynak ve çıktı hash'leri |
| `CHECKSUMS.sha256` | Paket dosyalarının byte düzeyinde bütünlük değerleri |

## Önemli tanımlar

- Kredi bakiyesi aylık stoktur; yeni kredi kullandırımını göstermez.
- Konut kredisi faizi haftalık akım oranlarının aylık ortalamasıdır.
- Reel kredi = `nominal_t × TÜFE_2025-12 / TÜFE_t`.
- İpotekli satış payı = `100 × ipotekli satış / toplam satış`.
- İlk ayın değişim sütunları önceki ay paket dışında olduğu için bilinçli olarak boştur.
- `housing_price_index` yalnız zaten mevcut Q03 girdisini korur; Q03 kapısı açılmadan yorumlanmaz.

## Yeniden üretme ve doğrulama

Repo kökünden:

```powershell
python scripts/build_agent_question_handoff.py
python -m pytest tests/test_agent_question_data_handoff.py
```

Beklenen üretim sonucu `PASS: 60 rows, 2021-01 through 2025-12, Q01/Q02/Q21 data ready`.
