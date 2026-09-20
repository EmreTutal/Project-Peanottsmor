# Open work

Yalnızca henüz kapanmamış hedefler burada tutulur. Tamamlanan işler için yeni rapor, ticket,
status veya acceptance Markdown dosyası açılmaz; gerçek durum kod, test ve `config/` kaydıdır.

## Release

- Temiz kurulumda `python -m pip install -e ".[dev,web,orchestration,ui]"` ve tam `pytest`
  koşusunu son commit üzerinde kaydet.
- Demo script'ine medallion kartını ve dört adımlı workflow'u ekleyip yerel UI provası yap.
- `config/capabilities.v1.json` içindeki eski Phase 0 baseline'ını mevcut destek durumuyla
  uzlaştır.

## External

- MIA kota, concurrency ve context limitlerini organizatörden al; load test yapma.
- "EVDS all series" kabulünün metadata envanteri mi, indirilen gözlemler mi olduğunu netleştir.

## Code

- `analyze_credit_deposit_ratio` ve `analyze_nonperforming_loan_ratio` için claim renderer ekle.
- `change_point` için "seviyesi ne zaman değişti" descriptor çakışmasını `CP11` ile ölç.
- CP05, CP06, CP10, AN06, LG04 ve LG05 argument-level routing hatalarını düzelt.
- `lagged_association` ratio transform açıklamasını gerçek yürütmeyle eşleştir.

## Next design work

- Phase 5 iki aşamalı selector deneyi ve benchmark ölçümleri tamamlandı (tam menü korundu, Faz 5 kapandı).
- Lakehouse Closure tamamlandı: İkinci `SourceAdapter` (BDDK), `discover_series` & `resolve_catalog_series`, fail-closed kalite kapıları, `DatasetSchemaSnapshotRef` & `SchemaCapabilityRef`, composite-key & 1:1 cardinality `validate_join` & `execute_validated_join`, `StepLifecycleState` trace ve gerçek orchestrator E2E testi bağlandı.
