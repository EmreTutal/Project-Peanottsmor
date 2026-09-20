"""Turn a run's record into the lines the page shows.

Kept apart from `app` on purpose: this is the half that decides *what* is shown,
and it must be testable without a browser or a Streamlit runtime. `app` only
decides where the lines go.

Every line quotes a recorded value. Nothing is computed, rounded, summarised or
rephrased, because the claim this screen makes is that it shows what happened —
so a value that is not in the record does not belong on the page either.
"""

from __future__ import annotations

from ..lakehouse.medallion import MedallionLineage
from ..orchestration.trace import RunTrace


ABSENT_TR = "kayıt yok"


def _short(sha: str | None) -> str:
    """A hash as the eye compares it; the full value stays in the manifests."""

    return sha[:12] if sha else ABSENT_TR


def workflow_status(trace: RunTrace) -> tuple[str, str] | None:
    """Two separate statements for a bounded workflow: did it run, what did it find.

    A workflow whose every step verified and published has completed, whatever
    its last step found. Its finding keeps its own grade -- an `inconclusive`
    "no unusual month" is a result, not a failure -- so the two are never merged
    into one badge. Returns None for anything that is not a workflow step.
    """

    if not trace.workflow_id or not trace.workflow_step:
        return None
    index, _, total = trace.workflow_step.partition("/")
    clean = not any(check.status in {"failed", "not_testable"} for check in trace.checks)
    if index != total or not clean:
        completion = f"İş akışı adım {trace.workflow_step}"
    else:
        completion = f"İş akışı tamamlandı · {total}/{total} adım doğrulandı"
    return completion, f"Bulgu: {trace.grade or ABSENT_TR}"


def workflow_lines(trace: RunTrace) -> tuple[str, ...]:
    """The bounded-workflow chain this version belongs to, as recorded."""

    if not trace.workflow_id:
        return ()
    lines = [f"İş akışı: {trace.workflow_id} · adım {trace.workflow_step or ABSENT_TR}"]
    lines.extend(
        f"  {number}. {step}" for number, step in enumerate(trace.workflow_steps, start=1)
    )
    return tuple(lines)


def medallion_lines(lineage: MedallionLineage) -> tuple[str, ...]:
    """Bronze → Silver → Gold for one cited snapshot, each value quoted."""

    silver_bits = [f"sha256 {_short(lineage.silver_observations_sha256)}"]
    if lineage.silver_row_count is not None:
        frequency = f" {lineage.silver_frequency}" if lineage.silver_frequency else ""
        silver_bits.append(f"{lineage.silver_row_count}{frequency} gözlem")
    silver_bits.append(f"kalite {lineage.silver_quality or ABSENT_TR}")
    gold_bits = [f"sha256 {_short(lineage.gold_observations_sha256)}"]
    if lineage.gold_row_count is not None:
        gold_bits.append(f"{lineage.gold_row_count} ay")
    if lineage.window:
        gold_bits.append(lineage.window)
    gold_bits.append(f"kalite {lineage.gold_quality or ABSENT_TR}")
    transform = lineage.transform or ABSENT_TR
    if lineage.rounding:
        transform += f" ({lineage.rounding})"
    lines = [
        f"Veri katmanları: {lineage.series_id or lineage.dataset_id}",
        f"Bronze: {lineage.bronze_ingest_id or ABSENT_TR} · ham yanıt sha256 "
        f"{_short(lineage.bronze_raw_sha256)}",
        f"  ↓ {lineage.parser or ABSENT_TR}",
        "Silver: " + " · ".join(silver_bits),
        f"  ↓ {transform}",
        "Gold: " + " · ".join(gold_bits),
        f"  ↓ katalog binding: {lineage.snapshot_id}",
    ]
    if lineage.excluded_periods:
        lines.append(
            "Pencere dışı (Silver'da var, Gold'da yok): " + ", ".join(lineage.excluded_periods)
        )
    return tuple(lines)


def trace_lines(trace: RunTrace) -> tuple[str, ...]:
    """Render the run record as display lines, in a fixed order."""

    lines: list[str] = [f"Koşu: {trace.run_id}"]

    if trace.script_id and trace.script_version:
        lines.append(f"Script: {trace.script_id}@{trace.script_version}")
    if trace.step_id:
        lines.append(f"Adım: {trace.step_id}")
    if trace.phases:
        lines.append("Faz izi: " + " → ".join(trace.phases))
    if trace.context_package_id:
        lines.append(f"Context paketi: {trace.context_package_id}")
    if trace.last_tool_name:
        lines.append(f"Araç: {trace.last_tool_name}")
    if trace.search_backend_id:
        lines.append(f"Arama backend: {trace.search_backend_id}")
    if trace.document_sha256:
        lines.append(f"Belge sha256: {trace.document_sha256}")
    if trace.parser_version:
        lines.append(f"Parser: {trace.parser_version}")
    if trace.extractor_version:
        lines.append(f"Extractor: {trace.extractor_version}")
    if trace.extraction_method:
        lines.append(f"Yöntem: {trace.extraction_method}")
    if trace.ocr_model:
        lines.append(f"OCR modeli: {trace.ocr_model}")
    if trace.fetched_at:
        lines.append(f"Fetch zamanı: {trace.fetched_at}")
    if trace.elapsed_ms is not None:
        lines.append(f"Süre: {trace.elapsed_ms} ms")

    table = f"Tablo: {trace.artifact_id} v{trace.artifact_version}"
    if trace.parent_version is not None:
        # The lineage is the point of versioning, so it is stated rather than
        # left for the reader to infer from the version number.
        table += f" (v{trace.parent_version} sürümünden türetildi)"
    lines.append(table)

    lines.append(f"Veri seti sha256: {trace.dataset_sha256 or ABSENT_TR}")
    if trace.step_lifecycle:
        lines.append(f"Yaşam döngüsü: {trace.step_lifecycle}")
    if trace.step_lifecycle_events:
        lines.append("Adım olayları: " + " → ".join(trace.step_lifecycle_events))
    if trace.catalog_resolutions:
        lines.append("Katalog Keşfi:")
        for res in trace.catalog_resolutions:
            q = res.get("query", "")
            sid = res.get("matched_series_id", "")
            origin = res.get("origin", "catalog")
            lines.append(f"  - {q} → {sid} ({origin})")
    if trace.schema_capabilities:
        lines.append("Şema Yetkisi:")
        for scap in trace.schema_capabilities:
            ds = scap.get("dataset_id", "")
            lines.append(f"  - {ds} (onaylı)")
    if trace.join_capabilities:
        lines.append("Join Yetkisi:")
        for jcap in trace.join_capabilities:
            left_ds = jcap.get("left_dataset_id", "")
            right_ds = jcap.get("right_dataset_id", "")
            lines.append(f"  - {left_ds} ⋈ {right_ds} (doğrulandı)")
    for lineage in trace.medallion:
        lines.extend(medallion_lines(lineage))
    lines.extend(workflow_lines(trace))
    status = workflow_status(trace)
    if status is not None:
        lines.extend(status)

    if trace.checks:
        lines.append(
            f"Doğrulama: {trace.passed_check_count}/{len(trace.checks)} kontrol geçti"
        )
        lines.extend(
            f"  · {check.verifier_id}: {check.status}" for check in trace.checks
        )
    else:
        # A published answer with no recorded checks is worth seeing as such.
        lines.append(f"Doğrulama: {ABSENT_TR}")

    if trace.grade:
        lines.append(f"Kanıt derecesi: {trace.grade}")
    if trace.renderer_version:
        lines.append(f"Renderer: {trace.renderer_version}")
    lines.extend(f"Kaynak: {source}" for source in trace.sources)

    return tuple(lines)
