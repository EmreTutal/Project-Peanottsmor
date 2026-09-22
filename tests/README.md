# Testler

Test süiti üretim modülleriyle aynı sorumluluk sınırlarına göre gruplanır:

- `agent/`: planlama, yeniden planlama, bütçe, dedup, timeout,
  tamamlama kapısı ve uçtan uca kabul senaryoları.
- `analytics/`: compute operatörleri, anomaly, change detection, causality ve
  bunların bağımsız verifier testleri. Tool ve verifier dosyaları güven sınırını
  görünür tutmak için ayrıdır.
- `lakehouse/`: katalog, SQL, veri bağlama, frekans politikası ve artifact
  yaşam döngüsü.
- `ingestion/`: kaynak adaptörleri, Bronze/Silver/curation ve backfill akışları.
- `web/`: güvenli retrieval, kaynak politikası, parser, OCR ve belge araçları.
- `core/` ve `ui/`: ortak tool sınırları, çalışma zamanı korumaları ve Streamlit
  davranışı.
- `support/`: alanlara özgü paylaşılan builder'lar; ortak pytest kaynak yaşam
  döngüsü `conftest.py` içindedir.

Özellikle `agent/` altında:

- `test_agent_*`, `test_plan_validation.py`, `test_completion_gate.py`:
  planlama, yeniden planlama, bütçe, dedup, timeout ve tamamlama kapısı.
- `test_goal_scenarios.py`, `test_evaluate_agent.py`: çekirdek uçtan uca akışlar ve offline değerlendirme kaydı.

Kanonik soru listesi, recipe selector, eski CLI/LangGraph yolu ve Day 2 batch
analizi ürün hedefinin parçası olmadığı için bunlara ait kabul testleri tutulmaz.

```bash
python -m pip install -e ".[dev,web,ui]"
python -m pytest -q -p no:cacheprovider
```

Canlı ağ testleri yalnız ilgili `PEANOTTSMOR_LIVE_*` değişkeni açıkken çalışır.
