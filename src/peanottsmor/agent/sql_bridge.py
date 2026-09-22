"""Glue between the agent's `LoadedArtifact` tables and the `sql` tool's
Arrow-only world, plus the short table refs a plan's `sql`/`lakehouse` steps
hand each other across turns.

Kept out of `executor.py` on purpose: converting a CSV-backed
`LoadedArtifact` into a typed `pyarrow.Table`, and checking that a
`preserve_current_table=True` SQL result kept a parent's own rows/columns
intact, are both SQL-tool-specific concerns that do not belong in the
general dispatch switch.
"""

from __future__ import annotations

import pyarrow as pa

from ..evidence.artifacts import LoadedArtifact

#: Preference order for the column a preservation check keys rows by. Every
#: table this runtime produces carries one of these (`agent/context.py`'s
#: `MONTH_COLUMNS`), so this is not a guess at an arbitrary table's shape.
_KEY_COLUMN_CANDIDATES: tuple[str, ...] = ("period", "month_start")


class TablePreservationError(RuntimeError):
    def __init__(self, error_code: str, message_tr: str) -> None:
        super().__init__(message_tr)
        self.error_code = error_code


def loaded_artifact_to_arrow(loaded: LoadedArtifact) -> pa.Table:
    """Type-coerce a CSV-backed table into Arrow, the same way
    `evidence/artifacts.py:_read_cell` reads one cell: empty means absent,
    a value that parses as a number becomes one, anything else stays text.

    Per-column rather than per-cell: a column is numeric only when every one
    of its non-empty values parses, so a period column ("2021-01") never
    silently becomes numbers-with-some-nulls just because one row is blank.
    """

    columns: dict[str, pa.Array] = {}
    for name in loaded.columns:
        raw = [row.get(name, "") for row in loaded.rows]
        numeric: list[float | None] = []
        all_numeric = True
        for value in raw:
            if value == "":
                numeric.append(None)
                continue
            try:
                numeric.append(float(value))
            except ValueError:
                all_numeric = False
                break
        if all_numeric:
            columns[name] = pa.array(numeric, type=pa.float64())
        else:
            columns[name] = pa.array(
                [value if value != "" else None for value in raw], type=pa.string()
            )
    return pa.table(columns)


def _key_column(columns: tuple[str, ...]) -> str | None:
    return next((name for name in _KEY_COLUMN_CANDIDATES if name in columns), None)


def check_table_preserved(
    *, parent: pa.Table, result: pa.Table
) -> None:
    """Refuse a `preserve_current_table=True` SQL result that dropped a
    column the parent had, or changed a value the parent already published
    for a key the result still carries (Goal_Uygulama_Plani.md P02 item 9,
    the same guarantee `lakehouse.append` gives a controlled join).

    A result that adds new columns or new keys (a wider window, say) is
    fine; one that silently overwrites or loses what was already there is
    exactly the failure this check exists to catch.
    """

    missing_columns = set(parent.column_names) - set(result.column_names)
    if missing_columns:
        raise TablePreservationError(
            "table_preservation_violated",
            f"Sonuç, önceki tablonun sütunlarını kaybetti: {sorted(missing_columns)}.",
        )

    key = _key_column(parent.column_names)
    if key is None or key not in result.column_names:
        # No recognisable key to compare rows by; the column-loss check above
        # is still real protection, so this is not itself a refusal.
        return

    parent_by_key = {
        row[key]: row for row in parent.to_pylist()
    }
    result_by_key = {row[key]: row for row in result.to_pylist()}
    for key_value, parent_row in parent_by_key.items():
        result_row = result_by_key.get(key_value)
        if result_row is None:
            raise TablePreservationError(
                "table_preservation_violated",
                f"Sonuç, önceki tabloda var olan {key}={key_value!r} satırını kaybetti.",
            )
        for column, parent_value in parent_row.items():
            if column not in result_row:
                continue
            if result_row[column] != parent_value:
                raise TablePreservationError(
                    "table_preservation_violated",
                    f"Sonuç, {key}={key_value!r} satırında önceden yayımlanmış "
                    f"{column!r} değerini değiştirdi.",
                )


#: Evidence key a published SQL table carries when one of its inputs had
#: uncertain source cells, so the uncertainty survives further derivation.
UNCERTAIN_INPUTS_KEY = "uncertain_source_inputs"


def uncertain_source_columns(loaded: LoadedArtifact) -> tuple[frozenset[str], frozenset[str]]:
    """`(ambiguous, missing)` column names of a document-derived table.

    Read from the per-cell provenance `tools/document.py` publishes. A table
    derived from an uncertain input (see `UNCERTAIN_INPUTS_KEY`) is treated as
    ambiguous in every column: which of its values came from which source
    cell is no longer known.
    """

    evidence = loaded.evidence or {}
    if evidence.get(UNCERTAIN_INPUTS_KEY):
        return frozenset(loaded.columns), frozenset()
    extraction = evidence.get("document_extraction")
    cells = extraction.get("cells") if isinstance(extraction, dict) else None
    ambiguous: set[str] = set()
    missing: set[str] = set()
    for row in cells if isinstance(cells, list) else ():
        if not isinstance(row, dict):
            continue
        for column, source in row.items():
            status = source.get("status") if isinstance(source, dict) else None
            if status == "ambiguous":
                ambiguous.add(column)
            elif status == "missing":
                missing.add(column)
    return frozenset(ambiguous), frozenset(missing)
