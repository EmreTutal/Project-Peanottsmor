# Doğrulama

Test süiti veri şeması ve handoff checksum'larından registry/selector'a,
lakehouse ve operator'lardan artifact/kanıt/verifier zincirine, LangGraph
checkpoint/resume ve UI presenter katmanına kadar çalışan yolları kapsar.

`fixtures/` yalnız küçük, paylaşılabilir ve açıkça etiketlenmiş sentetik/test
örnekleri içindir. Büyük veri, anahtar veya gerçek indirme arşivi eklenmez.
Canlı kaynak testleri varsayılan `pytest` koşusuna girmez; redakte sonuçları
`docs/analysis/` altında tutulur.

`fixtures/agent_questions_v1.json`, veri temini, seri çözümleme, planlama, araç seçimi, hesap, kaynak gösterimi ve güvenlik sınırlarında ortak kullanılacak 21 soruluk kanonik kabul setidir. V1 teslim kapsamı fixture içindeki `scope_lock` alanında ayrıca kilitlidir. Soru metinleri fixture'ın `question_tr` alanındadır; `scope_lock` 14 Eylül kilididir, güncel destek durumu değildir (tek kaynak: `docs/analysis/CAPABILITY_MATRIX.json`).

`support/` test yardımcılarını içerir (analitik veri üreticileri, süreç yeniden başlatma
sürücüsü, W4 soru varyantları). `live_search` işaretli testler yalnız
`PEANOTTSMOR_LIVE_SEARCH=1` ile çalışır; diğer `PEANOTTSMOR_LIVE_*` değişkenleri de yalnız
canlı smoke testlerini açar.

Bazı testler belge metnine bağlıdır; bu dosyaları düzenlerken dikkat edin:

- `test_capability_matrix.py`: `README.md`, `docs/analysis/DAY2_CURRENT_STATUS.md`,
  `docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md` ve `analysis/tickets/README.md` içinde
  sabit dizgiler arar; matristeki her `evidence_refs` yolunun var olmasını ister.
- `test_day2_feature_mart.py`, `test_day2_descriptives.py`:
  `analysis/plans/day2_analysis_plan.md` dosyasını okur ve hash'ler.
- `test_mvp_recipes.py`: `config/scripts/registry.v1.json` dosyasını bayt bayt karşılaştırır.

```powershell
python -m pip install -e ".[dev,web,orchestration,ui]"
python scripts/validate_day1_handoff.py
python -m pytest -q -p no:cacheprovider
```

`ui` extra'sı kurulu değilse `altair` isteyen bir UI testi `ModuleNotFoundError` ile düşer.
`test_orchestration_graph.py::test_a_resubmitted_command_does_no_work_in_a_new_process`
tam süit yükü altında zamanlama nedeniyle nadiren düşebilir; tek başına geçer.
