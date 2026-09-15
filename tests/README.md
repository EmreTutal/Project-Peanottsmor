# Doğrulama

Test süiti veri şeması ve handoff checksum'larından registry/selector'a,
lakehouse ve operator'lardan artifact/kanıt/verifier zincirine, LangGraph
checkpoint/resume ve UI presenter katmanına kadar çalışan yolları kapsar.

`fixtures/` yalnız küçük, paylaşılabilir ve açıkça etiketlenmiş sentetik/test
örnekleri içindir. Büyük veri, anahtar veya gerçek indirme arşivi eklenmez.
Canlı kaynak testleri varsayılan `pytest` koşusuna girmez; redakte sonuçları
`docs/analysis/` altında tutulur.

`fixtures/agent_questions_v1.json`, veri temini, seri çözümleme, planlama, araç seçimi, hesap, kaynak gösterimi ve güvenlik sınırlarında ortak kullanılacak 21 soruluk kanonik kabul setidir. V1 teslim kapsamı fixture içindeki `scope_lock` alanında ayrıca kilitlidir. Soruların okunabilir açıklaması `docs/ORNEK_AGENT_SORULARI.md` dosyasındadır.

```powershell
python scripts/validate_day1_handoff.py
python -m pytest tests -q -p no:cacheprovider
```
