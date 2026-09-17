# Çalıştırma girişleri

Bu dizin tekrar edilebilir veri paketi üretimi, canlı sağlayıcı probe'ları, kabul
kapısı doğrulaması ve dar eval komutlarını içerir. Ürün iş mantığı
`src/peanottsmor/` altında kalır; scriptler adapter ve rapor üretim girişidir.

- `validate_day1_handoff.py`: sürümlü day1 paketi ve 66 aylık ana tablo kapısı.
- `validate_d01_bddk_gate.py`, `validate_q01_bddk_weekly_gate.py`,
  `validate_d02_evds_gate.py`: yerel ignored raw yanıtları doğrulayıp redakte
  acceptance JSON'u üretir. Q01 doğrulayıcısı haftalık `a) Konut` serisini ayrıca
  ayın son gözlemine indirger ve iki handoff tablosuyla uzlaştırır.
- `probe_mia_structured_output.py`, `probe_mia_capabilities.py`: anahtarı yalnız
  ortamdan alan canlı MIA ölçümleri; normal test süitinin parçası değildir.
- `build_agent_question_handoff.py`, `build_agent_question_full_data.py`:
  sürümlü test/handoff paketlerini deterministik üretir.
- `build_catalog_bindings.py`: gözden geçirilmiş veri dosyaları ile seri
  kimlikleri arasındaki katalog bağlarını üretir.
- `run_narrow_eval.py`: Q01/Q02 ve netleştirme/resume davranışı için dar eval.
- `build_day2_feature_mart.py`: kilitli D2-002 planından sızıntısız feature martı,
  kalite kaydını, girdi manifestini ve dönüşüm defterini üretir.
- `validate_day2_feature_mart.py`: üretici kodunu kullanmadan beş sabit örnek ayı,
  tüm sınır aylarını, hashleri ve dönüşüm defteri kapsamını doğrular.
- `build_day2_descriptives.py`: D2-003 betimleyici tablolarını, ortak-örnek
  korelasyonlarını, ADF/KPSS tanılarını, SVG grafikleri ve kısa raporu üretir.
- `validate_day2_descriptives.py`: D2-003 hesaplarını, 61 satırlık örnek bağını,
  figür etiketlerini ve manifest hashlerini üreticiden bağımsız denetler.

Komutların kabul anlamı ilgili `docs/analysis/` kaydında ve kök README'de
açıklanır. Script çıktısı başarılı görünse bile bu kayıt olmadan kapı `PASS`
sayılmaz.
