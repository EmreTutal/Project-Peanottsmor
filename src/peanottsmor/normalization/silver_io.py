"""Silver's on-disk format: one typed Parquet file per snapshot, and one reader
for every table the lakehouse registers.

Parquet keeps what CSV could only spell: a missing value is a null, not an
empty string; a float is a float64; a period is a date. The bytes are
deterministic for a given pyarrow version -- no wall clock, no writer
timestamp -- so re-materialising the same Bronze gives the same file and the
immutability check in `materialize.write_immutable` keeps working.

`read_table_rows` is the one read path. It returns every cell as the string the
old CSV Silver held (floats via `repr`, booleans as `true`/`false`, dates in ISO
form, null as ``""``), so code that consumed CSV rows -- the lakehouse table
builder, Gold curation -- reads Parquet unchanged. Reviewed handoff packages
stay CSV and go through the same function.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

import pyarrow as pa
import pyarrow.parquet as pq

from ..contracts import Observation

#: The file name every Silver snapshot publishes its observations under.
SILVER_OBSERVATIONS = "observations.parquet"
#: What a Silver snapshot published before the Parquet switch; still readable.
LEGACY_SILVER_OBSERVATIONS = "observations.csv"

SILVER_SCHEMA = pa.schema(
    [
        pa.field("series_id", pa.string(), nullable=False),
        pa.field("source", pa.string(), nullable=False),
        pa.field("period_start", pa.date32(), nullable=False),
        pa.field("period_end", pa.date32(), nullable=False),
        pa.field("frequency", pa.string(), nullable=False),
        pa.field("reported_value", pa.float64()),
        pa.field("value", pa.float64()),
        pa.field("unit", pa.string(), nullable=False),
        pa.field("transformation_rule", pa.string(), nullable=False),
        pa.field("is_reset", pa.bool_(), nullable=False),
        pa.field("quality_flags", pa.string(), nullable=False),
        pa.field("quality_status", pa.string(), nullable=False),
        pa.field("source_ref", pa.string(), nullable=False),
    ]
)
SILVER_COLUMNS = tuple(SILVER_SCHEMA.names)


class TableReadError(RuntimeError):
    """A registered table could not be read in a supported format."""


def _parquet_bytes(table: pa.Table) -> bytes:
    sink = io.BytesIO()
    pq.write_table(
        table,
        sink,
        compression="zstd",
        version="2.6",
        use_dictionary=True,
        write_statistics=True,
        store_schema=False,
    )
    return sink.getvalue()


def _float_or_none(value: float | None) -> float | None:
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def dimension_column(name: str) -> str:
    """The Silver column a declared observation dimension is written to."""

    return f"dim_{name}"


def silver_parquet_bytes(
    observations: Sequence[Observation], dimension_columns: Sequence[str] = ()
) -> bytes:
    """The Silver observations file, in the order the parser produced them.

    A panel source (FinTürk: one row per province) names the dimensions that
    distinguish its rows; each becomes a typed ``dim_<name>`` string column after
    the standard ones. Without any, the file is byte-identical to before.
    """

    columns: dict[str, list[object]] = {name: [] for name in SILVER_COLUMNS}
    for item in observations:
        columns["series_id"].append(item.series_id)
        columns["source"].append(str(item.source))
        columns["period_start"].append(date.fromisoformat(item.period_start))
        columns["period_end"].append(date.fromisoformat(item.period_end))
        columns["frequency"].append(item.frequency.value)
        columns["reported_value"].append(_float_or_none(item.reported_value))
        columns["value"].append(_float_or_none(item.value))
        columns["unit"].append(item.unit)
        columns["transformation_rule"].append(item.transformation_rule)
        columns["is_reset"].append(bool(item.is_reset))
        columns["quality_flags"].append("|".join(item.quality_flags))
        columns["quality_status"].append(item.quality_status.value)
        columns["source_ref"].append(item.source_ref)
    schema = SILVER_SCHEMA
    for name in dimension_columns:
        missing = [item.series_id for item in observations if name not in item.dimensions]
        if missing:
            raise TableReadError(f"{missing[0]}: {name!r} boyutu eksik")
        columns[dimension_column(name)] = [item.dimensions[name] for item in observations]
        schema = schema.append(pa.field(dimension_column(name), pa.string(), nullable=False))
    return _parquet_bytes(pa.table(columns, schema=schema))


def silver_parquet_bytes_from_rows(rows: Iterable[dict[str, str]]) -> bytes:
    """Rebuild the Parquet file from CSV-era Silver rows (used by the migration).

    The parse is the exact inverse of the old CSV writer, so the result equals
    what `silver_parquet_bytes` writes for the same observations.
    """

    columns: dict[str, list[object]] = {name: [] for name in SILVER_COLUMNS}
    for row in rows:
        missing = [name for name in SILVER_COLUMNS if name not in row]
        if missing:
            raise TableReadError(f"CSV Silver satırında sütun eksik: {missing}")
        for name in SILVER_COLUMNS:
            raw = row[name]
            if name in {"period_start", "period_end"}:
                columns[name].append(date.fromisoformat(raw))
            elif name in {"reported_value", "value"}:
                columns[name].append(None if raw == "" else float(raw))
            elif name == "is_reset":
                if raw not in {"true", "false"}:
                    raise TableReadError(f"is_reset beklenmeyen değer: {raw!r}")
                columns[name].append(raw == "true")
            else:
                columns[name].append(raw)
    return _parquet_bytes(pa.table(columns, schema=SILVER_SCHEMA))


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return "" if math.isnan(value) else repr(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _parquet_table(source: Path | bytes) -> pa.Table:
    try:
        return pq.read_table(pa.BufferReader(source) if isinstance(source, bytes) else source)
    except (OSError, pa.ArrowException) as exc:
        raise TableReadError(f"Parquet okunamadı: {exc}") from exc


def parquet_rows(source: Path | bytes) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """Columns and rows of a Parquet file, every cell as CSV-era text."""

    table = _parquet_table(source)
    columns = tuple(table.column_names)
    data = {name: table.column(name).to_pylist() for name in columns}
    rows = [
        {name: _cell_text(data[name][index]) for name in columns}
        for index in range(table.num_rows)
    ]
    return columns, rows


def silver_observation_file(silver_dir: Path) -> str | None:
    """The observations file a Silver snapshot holds: Parquet, else legacy CSV."""

    for name in (SILVER_OBSERVATIONS, LEGACY_SILVER_OBSERVATIONS):
        if (silver_dir / name).is_file():
            return name
    return None


def silver_observation_rows(name: str, content: bytes) -> list[dict[str, str]]:
    """Text rows of a Silver observations file named by `silver_observation_file`."""

    if name == SILVER_OBSERVATIONS:
        return parquet_rows(content)[1]
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"))))


def _csv_lines(path: Path) -> list[str]:
    """CSV lines without the `#` header block our generated files carry."""

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [line for line in handle if not line.lstrip().startswith("#")]


def read_table_rows(path: Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """Columns and text rows of a registered table, chosen by file suffix."""

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        return parquet_rows(path)
    if suffix == ".csv":
        reader = csv.DictReader(_csv_lines(path))
        rows = list(reader)
        return tuple(reader.fieldnames or ()), rows
    raise TableReadError(f"Desteklenmeyen tablo biçimi: {path.name}")


def read_table_columns(path: Path) -> tuple[str, ...]:
    """Column names only; Parquet answers from its footer without reading rows."""

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        try:
            return tuple(pq.read_schema(path).names)
        except (OSError, pa.ArrowException) as exc:
            raise TableReadError(f"Parquet şeması okunamadı: {exc}") from exc
    if suffix == ".csv":
        lines = _csv_lines(path)
        return tuple(next(csv.reader(lines), ()))
    raise TableReadError(f"Desteklenmeyen tablo biçimi: {path.name}")


def read_table_distinct_values(path: Path, column: str) -> set[str]:
    """Read one column only and return its non-null values as text."""

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        try:
            table = pq.read_table(path, columns=[column])
        except (OSError, pa.ArrowException) as exc:
            raise TableReadError(f"Parquet filtre sütunu okunamadı: {exc}") from exc
        return {
            _cell_text(value)
            for value in table.column(column).to_pylist()
            if value is not None
        }
    if suffix == ".csv":
        reader = csv.DictReader(_csv_lines(path))
        if column not in (reader.fieldnames or ()):
            raise TableReadError(f"CSV filtre sütunu yok: {column}")
        return {(row.get(column) or "").strip() for row in reader if row.get(column)}
    raise TableReadError(f"Desteklenmeyen tablo biçimi: {path.name}")


def table_holds_multiple_series(path: Path, *, series_column: str = "series_id") -> bool:
    """Whether `path` names more than one distinct value in `series_column`.

    A Silver/Gold observation file conventionally carries a `series_id`
    column even when it holds exactly one series -- so the column's mere
    presence is not a multi-series signal, more than one distinct value in
    it is. Reads only that column, not the whole file: a Parquet read is
    columnar and a CSV scan stops as soon as a second value is seen. A file
    with no such column returns `False` -- it cannot be ambiguous on an axis
    it does not have.
    """

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        try:
            schema = pq.read_schema(path)
            if series_column not in schema.names:
                return False
            column = pq.read_table(path, columns=[series_column]).column(series_column)
        except (OSError, pa.ArrowException) as exc:
            raise TableReadError(f"Parquet şeması okunamadı: {exc}") from exc
        import pyarrow.compute as pc

        return bool(pc.count_distinct(column, mode="only_valid").as_py() > 1)
    if suffix == ".csv":
        lines = _csv_lines(path)
        reader = csv.reader(lines)
        try:
            header = next(reader)
        except StopIteration:
            return False
        if series_column not in header:
            return False
        index = header.index(series_column)
        seen: set[str] = set()
        for row in reader:
            if index < len(row):
                seen.add(row[index])
            if len(seen) > 1:
                return True
        return False
    raise TableReadError(f"Desteklenmeyen tablo biçimi: {path.name}")
