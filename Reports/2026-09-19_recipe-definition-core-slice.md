# Generic RecipeDefinition çekirdek dilimi

**Date:** 2026-09-19   **Owner:** Kadir   **Status:** done with limits

## What it does now

Beş genel recipe artık script kaydını ve plan doğrulama sözleşmesini iki ayrı merkezi
tabloda tekrar etmiyor. Her recipe kendi modülünde spec, parametre modeli, handler,
requirement ve verifier listesini tek `RecipeDefinition` kaydı olarak beyan ediyor;
script registry ile plan compiler aynı kaydı kullanıyor.

## How it works

1. `RecipeDefinition`, mevcut `RegisteredScript` sözleşmesini requirement ve verifier listeleriyle genişletir.
2. Definition oluşturulurken parametre şeması doğrudan Pydantic modelinden üretilir.
3. Startup doğrulaması boş veya yinelenen requirement/verifier listesini reddeder.
4. Startup doğrulaması kayıtlı JSON şeması ile parametre modelinin şeması farklıysa kapanır.
5. Genel tablo, dış seri onboarding, genel operatör devamı, katalog append ve dış-seri append modülleri kendi definition'larını beyan eder.
6. `build_registry()` bu beş modülün definition nesnesini doğrudan kaydeder.
7. `PLAN_TEMPLATES` aynı definition'lardan kapalı plan görünümünü üretir.

## How we know it works

- Definition testleri registry nesnesi ile plan template'inin aynı script ref, active-artifact kuralı, requirement ve verifier listesini kullandığını kontrol eder.
- Negatif testler boş/yinelenen id'leri, parametre şeması drift'ini ve duplicate registration'ı reddeder.
- Generic recipe ve orchestrator paketi: `119 passed, 98 subtests passed`.
- Registry, contract ve finans-dışı canary paketi: `54 passed`.
- Tekrar komutları:
  - `.venv/Scripts/python.exe -m pytest tests/test_recipe_definitions.py tests/test_series_resolution.py tests/test_operator_continuation.py tests/test_append_catalog_series.py tests/test_append_external_series.py tests/test_external_series_confirmation.py tests/test_orchestration_engine.py -q -p no:cacheprovider --basetemp .pytest-tmp-faz42-20260919`
  - `.venv/Scripts/python.exe -m pytest tests/test_recipe_definitions.py tests/test_domain_canary.py tests/test_contracts.py tests/test_mia_probe.py -q -p no:cacheprovider --basetemp .pytest-tmp-faz42-registry-20260919`

## What it does not do

- Claim renderer ve verified-value extractor henüz definition kaydına taşınmadı; mevcut güvenilir merkezi dallar çalışmaya devam ediyor.
- Finans recipe'leri henüz definition sahibi değil ve `domains/finance/` altına taşınmadı.
- Bu dar paket tam test suite, clean clone veya canlı MIA probe yerine geçmez.
- Definition discovery açık import listesi üzerinden ilerliyor; gizli import side-effect taraması eklenmedi.

## How to show it

`tests/test_recipe_definitions.py` çalıştırılır. Bir generic recipe'nin modülündeki
`DEFINITION` kaydı ile registry lookup ve `PLAN_TEMPLATES` sonucunun aynı requirement ve
verifier closure'ını taşıdığı gösterilir; ardından eksik verifier negatif testi açılır.

## Decisions worth knowing

- Migration generic recipe'lerle başladı; finans davranışını aynı turda taşımak gereksiz regresyon yüzeyi açardı.
- Claim/verifier için sahte placeholder callable eklenmedi; taşınmayan sözleşme definition içinde varmış gibi gösterilmedi.
- Plan compiler definition'ı kendi kapalı `PlanTemplate` tipine projekte ediyor; model hâlâ plan yazamıyor.

## Files

- Contract ve factory: `src/peanottsmor/scripts/spec.py`
- Registry: `src/peanottsmor/scripts/registry.py`
- Plan projection: `src/peanottsmor/orchestration/engine.py`
- Generic definitions: `src/peanottsmor/analytics/recipes/{registered_series_table,external_monthly_series,operator_continuation,append_catalog_series,append_external_series}.py`
- Tests: `tests/test_recipe_definitions.py`, `tests/test_domain_canary.py`
