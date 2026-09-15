# D04 — kapsam ve pencere mutabakatı

Durum: **dış yanıt bekliyor**
Güncelleme: 15 Eylül 2026

## Karara bağlanan veri penceresi

Projenin sürümlenen ana veri penceresi **2021-01–2026-06** ve **66 takvim ayıdır**.
Bu karar `config/metrics/housing_first_slice.json`, ingestion CLI varsayılanları ve
ilk çekim dokümanında tekilleştirilmiştir. Eski `2021-08–2026-07` varsayılanı artık
ürün kapsamını tanımlamaz.

Bu veri penceresi, tek tek soruların daha dar dönem istemesine engel değildir. Q01
sunum metnindeki **2021-01–2025-12 / 60 ay** aralığını kullanır; kaynak veri paketi
bu aralığı ve Haziran 2026'ya kadar sonraki soruları kapsar.

## Mentora gönderilecek tek kabul sorusu

> “EVDS tüm seriler” teslim ölçütü, tüm seri metadata envanterinin ve temin
> durumunun raporlanması mı, yoksa 2021-01–2026-06 dönemindeki bütün EVDS
> gözlemlerinin indirilmesi mi?

Yanıt geldiğinde aşağıdaki alanlar doldurulmadan D04 `pass` sayılmaz:

| Alan | Değer |
|---|---|
| Yanıt tarihi | Bekleniyor |
| Yanıtlayan / kaynak | Bekleniyor |
| Kabul edilen tanım | Bekleniyor |
| Etkilenen görevler | V02, T03 |

Yanıt alınana kadar V02 ve T03, “EVDS tüm seriler tamamlandı” iddiası üretemez.
Bu dış bağımlılık, karara bağlanan 66 aylık veri penceresini veya D01/D02 erişim
kanıtlarını geçersiz kılmaz.
