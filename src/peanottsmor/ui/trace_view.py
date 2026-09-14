"""Turn a run's record into the lines the page shows.

Kept apart from `app` on purpose: this is the half that decides *what* is shown,
and it must be testable without a browser or a Streamlit runtime. `app` only
decides where the lines go.

Every line quotes a recorded value. Nothing is computed, rounded, summarised or
rephrased, because the claim this screen makes is that it shows what happened —
so a value that is not in the record does not belong on the page either.
"""

from __future__ import annotations

from ..orchestration.trace import RunTrace


ABSENT_TR = "kayıt yok"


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

    table = f"Tablo: {trace.artifact_id} v{trace.artifact_version}"
    if trace.parent_version is not None:
        # The lineage is the point of versioning, so it is stated rather than
        # left for the reader to infer from the version number.
        table += f" (v{trace.parent_version} sürümünden türetildi)"
    lines.append(table)

    lines.append(f"Veri seti sha256: {trace.dataset_sha256 or ABSENT_TR}")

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
