# Testler

Test süiti ürünün tek agentic akışını ve bu akışın çağırdığı sınırları kapsar:

- `test_agent_*`, `test_plan_validation.py`, `test_completion_gate.py`:
  planlama, yeniden planlama, bütçe, dedup, timeout ve tamamlama kapısı.
- `test_lakehouse_*`, `test_series_resolution.py`: katalog ve veri materializasyonu.
- `test_analytics_tools.py`, analitik yöntem ve verifier testleri: compute,
  anomaly, change detection ve causality.
- `test_web_*`, `test_safe_fetch.py`, `test_security_*`: güvenli web ve parser sınırları.
- `test_goal_scenarios.py`, `test_evaluate_agent.py`: çekirdek uçtan uca akışlar ve offline değerlendirme kaydı.
- veri/handoff testleri: sürümlü tabloların şema, kapsama ve checksum kontrolleri.

Kanonik soru listesi, recipe selector, eski CLI/LangGraph yolu ve Day 2 batch
analizi ürün hedefinin parçası olmadığı için bunlara ait kabul testleri tutulmaz.

```bash
python -m pip install -e ".[dev,web,ui]"
python -m pytest -q -p no:cacheprovider
```

Canlı ağ testleri yalnız ilgili `PEANOTTSMOR_LIVE_*` değişkeni açıkken çalışır.
