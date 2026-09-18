# Veri hattı belgelerinin gerçekle uzlaştırılması — 2026-09-18

## Neden

Ekip toplantısı sonrası (Can), veriyi anlatan .md dosyalarının gerçek koddan ne kadar saptığını
kontrol etmemiz istendi. `docs/ILK_VERI_CEKIMI.md` (11 Eylül) ve `docs/VERI_DOSYA_YAPISI.md`
(11-13 Eylül) o tarihte planlanan bir mimariyi anlatıyordu; bu not neyin planlandığını, neyin
gerçekleştiğini ve aradaki farkın nereden geldiğini kaydeder. Tam ticket:
`analysis/tickets/TICKET-T24-data-docs-reconciliation.md`.

## 11 Eylül'de planlanan

Üç katmanlı ("medallion") bir mimari: `raw` (ham çekim, Git dışı) → `normalized` (kaynak bazlı
ayrıştırılmış, temizlenmiş Parquet gözlemleri) → `curated` (onaylı birleştirme/dönüşüm sonucu
Parquet tablolar). Bunun üzerine bir `catalog/` (seri metadata'sı, planda Parquet) ve sorgu
katmanı olarak DuckDB (`runtime/db/`) planlanıyordu. Kalite ve karantina için ayrı `quality/` ve
`quarantine/` klasörleri de bu planın parçasıydı.

## Gerçekleşen

- **Ham çekim (`raw/`, `manifests/ingestion/`):** planlandığı gibi çalışıyor — `peanottsmor-ingest`
  CLI (`bddk-monthly`, `evds`, `first-slice`) bugün de aynı şekilde çalışır.
- **Normalize/curated katmanları:** **hiç kurulmadı.** `src/peanottsmor/normalization/` ve
  `src/peanottsmor/validation/` modülleri var ama hiçbir script veya production kod yolu onları
  çağırmıyor — yalnızca testler kullanıyor. `data/normalized/`, `data/curated/` klasörleri boş
  iskelet olarak duruyor.
- **Katalog:** Parquet değil, **CSV**. `data/handoff/day1/series_registry.csv`,
  `data/catalog/series_registry_full_v1.csv`, `series_bindings.csv`, `series_aliases.csv` —
  `src/peanottsmor/catalog/loader.py` ve `src/peanottsmor/analytics/column_semantics.py` bunları
  doğrudan okur.
- **DuckDB:** hiç kullanılmadı. Görev T18
  (`Temporary Work Split Folder/STATUS_AND_WORK_SPLIT.md`) bunu bilinçli olarak atladı;
  `runtime/db/` boş, kodda hiçbir `import duckdb` yok.
- **Kalite/karantina (`quality/`, `quarantine/`):** hiç kurulmadı, boş iskelet.
- **Analiz çıktıları (`artifacts/`):** planlandığı gibi var ama format farklı — `table.parquet`
  değil `table.csv`; `plan.json`/`chart.json`/`report.md` yok, bunun yerine `result.json` var
  (hangi script'in hangi parametrelerle bu sürümü ürettiğini tutar).

## Neden bu şekilde gerçekleşti

Kısa özet: kapsam, hackathon'un zaman baskısı altında daraltıldı. Reel kredi gibi dönüşümler ayrı
bir "curated" katmanı yerine doğrudan recipe kodunda (`analytics/recipes/`) hesaplanacak şekilde
tasarlandı — bu, ayrı bir Parquet/DuckDB katmanı inşa etmeden, her sorunun kendi doğrulanmış
tablosunu üretmesini sağladı. Orijinal medallion planı makul bir başlangıç tasarımıydı; T18'in
kaydettiği gibi bilinçli olarak basitleştirildi, unutulmadı veya başarısız olmadı.

## Ne değişti (bu reconciliation'da)

- `docs/ILK_VERI_CEKIMI.md` — "Sonraki mimari adım" bölümü gerçeğe göre yeniden yazıldı.
- `docs/VERI_DOSYA_YAPISI.md` — repo ağacı, dosya tablosu ve artifact iç yapısı
  [KULLANILIYOR]/[KULLANILMIYOR] etiketleriyle düzeltildi.
- `data/README.md` — DuckDB satırı düzeltildi.
- `data/handoff/day1/README.md`, `data/handoff/agent_questions_v1/README.md`,
  `data/handoff/agent_questions_full_v1/README.md`, `scripts/day1_handoff/README.md` —
  kontrol edildi, zaten doğru, **değiştirilmedi**.

## Kapsam dışı bırakılan

Gelecekte yeni bir veri kaynağının nasıl ekleneceğine dair bir "düzenleme algoritması" bilinçli
olarak bu notun/ticket'ın dışında tutuldu — bu, T23'ün (Kadir/Emir'in kararını bekleyen) konusu.
Bu reconciliation onun için gereken temiz, doğru bir zemin hazırlıyor, kararın yerine geçmiyor.
