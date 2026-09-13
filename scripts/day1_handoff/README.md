# Gün 1 kaynak çalışma betikleri

Bu klasör, temiz veri handoff paketini hazırlarken kullanılan kaynak çalışma betiklerini tarihsel ve denetlenebilir biçimde korur. Bunlar repo içindeki güncel `peanottsmor.ingestion` modüllerinin yerine geçmez; entegrasyon sırasında tek kanonik pipeline seçilmelidir.

- `fetch_evds_p0.py`: anahtarı ortamdan veya gizli istemden alarak P0 EVDS serilerini çeker; anahtarı diske yazmaz.
- `clean_evds_p0_web.py`: EVDS web CSV'sini aylık tabloya ve kalite kaydına dönüştürür.
- `clean_bddk_credit_history.py`: BDDK haftalık gelişmiş gösterim raporunu temizler ve ayın son gözlemiyle aylıklaştırır.
- `build_p0_monthly_dataset.py`: aylık EVDS ve BDDK tablolarını bire bir ay anahtarıyla birleştirir.

Betikler orijinal çalışma alanındaki `data/raw`, `data/clean`, `data/mart` yollarını bekler. Ham dosyalar ve EVDS anahtarı Git'e eklenmediğinden bu klasör tek başına tam yeniden çekim paketi değildir. Takım repo mimarisine kalıcı entegrasyon için mevcut `src/peanottsmor/ingestion` ve `normalization` sözleşmeleri kullanılmalıdır.
