# Gün 1 temiz veri handoff paketi

Kadir için başlangıç dosyası: **`p0_monthly_dataset.csv`**.

Bu dosya 2021-01 ile 2026-06 arasında 66 benzersiz aylık gözlem ve dokuz sütun içerir. Eksik değer, tekrar eden ay veya sayısal ayrıştırma hatası yoktur; tüm kayıtlı kalite kapıları `pass` durumundadır.

## Dosyalar

| Dosya | Rol |
|---|---|
| `p0_monthly_dataset.csv` | Analiz ve entegrasyon için kanonik birleşik tablo |
| `evds_p0_monthly.csv` | Aylık EVDS faiz, TÜFE, KFE ve konut satış serileri |
| `bddk_credit_stocks_weekly.csv` | Temizlenmiş haftalık BDDK kredi stokları |
| `bddk_credit_stocks_monthly.csv` | Her ayın son gözleminden üretilmiş aylık BDDK stokları |
| `series_registry.csv` | Seri kodu, kaynak, birim, frekans ve dönüşüm sözlüğü |
| `quality/*.json` | Kaynak ve birleşim kalite kontrolleri |
| `input_manifest.json` | Orijinal çalışmanın kaydı: `data/mart/` artifact hash'i, kapsam ve çalışma ortamı |
| `CHECKSUMS.sha256` | Paket bütünlük değerleri |

## Kanonik tablo sütunları

- `month_start`: aylık anahtar.
- `bddk_observation_date`: aylık stok için kullanılan son haftalık gözlem tarihi.
- `consumer_loans_total_try_million`: kredi kartları hariç tüketici kredileri, milyon TL.
- `housing_loans_total_try_million`: konut kredileri, milyon TL.
- `housing_loan_rate_percent`: konut kredisi faizi, yüzde.
- `cpi_2025_100`: TÜFE, 2025=100.
- `housing_price_index`: Türkiye Konut Fiyat Endeksi.
- `housing_sales_total_count`: aylık toplam konut satışı.
- `housing_sales_mortgaged_count`: aylık ipotekli konut satışı.

## Kaynak ve dönüşüm

- EVDS serileri: `TP.KTF12`, `TP.TUKFIY2025.GENEL`, `TP.KFE.TR`, `TP.AKONUTSAT1.KTRTOPLAM`, `TP.AKONUTSAT2.KTRTOPLAM`.
- BDDK tanımları: `Tüketici Kredileri (4+5+6)` ve `a) Konut`, Sektör / Toplam (TL) / Milyon TL.
- BDDK aylıklaştırma: her takvim ayındaki son mevcut haftalık gözlem.
- Birleşim: `month_start` üzerinde bire bir outer kontrol, ardından yalnız tam eşleşen 66 ay.

Tüketici kredisi serisi kredi kartlarını içermez. Benzer adlı EVDS tüketici-kredisi-ve-kart serisi tanım uyuşmazlığı nedeniyle bunun yerine kullanılmamalıdır.

## Hızlı doğrulama

Repo kökünden:

```powershell
python scripts/validate_day1_handoff.py
```

Beklenen sonuç `PASS`, 66 satır ve `2021-01`–`2026-06` kapsamıdır.

Bütünlük kontrolü `CHECKSUMS.sha256` üzerinden yapılır; bu değerler repoda duran paket dosyalarını kapsar. `input_manifest.json` içindeki hash ise paketin kopyalandığı `data/mart/p0_monthly_dataset.csv` artifact'ını belgeler ve orijinal çalışma kaydı olarak değiştirilmeden bırakılmıştır.

Ham kaynak dosyaları bu küçük Git handoff paketine eklenmedi. EVDS anahtarı hiçbir dosyada tutulmaz; yeniden çekim için yerel `EVDS_API_KEY` kullanılır.
