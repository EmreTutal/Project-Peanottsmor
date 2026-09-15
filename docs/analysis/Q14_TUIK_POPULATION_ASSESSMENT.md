# Q14 TÜİK Province-Population Compatibility Assessment

```text
assessed_at: 2026-09-16T01:13:32.5375500+03:00
decision_version: 1.6
status: not_testable
reason_code: exact_2026q2_tuik_population_unavailable
```

## Decision

Q14's primary result uses the per-capita credit and total-deposit fields published by FinTürk.
The approved hybrid design permits an independent recomputation with official TÜİK province
population only when the population observation is definitionally and temporally compatible with
both requested quarter endpoints.

TÜİK's reviewed ADNKS source is annual and states that current population information is
published once a year. The latest reviewed release is **Adrese Dayalı Nüfus Kayıt Sistemi
Sonuçları, 2025**, with a 31 December 2025 reference date and a 9 February 2026 publication date:

- https://data.tuik.gov.tr/Bulten/Index?p=Adrese-Dayali-Nufus-Kayit-Sistemi-Sonuclari-2025-53899

That observation is not an exact 2026-Q2 population denominator. The robustness branch therefore
returns `not_testable`. It does not interpolate, project, carry the 2025 value forward, or replace
the FinTürk primary denominator. This limitation does not change primary ranking membership or
support status under D2-D041 and D2-D048.

## Reopening condition

The robustness branch may be re-evaluated only after a reviewed official source supplies a
province population observation that is explicitly compatible with the requested 2026-Q2
endpoint and an audited province crosswalk covers the complete primary entity universe.
