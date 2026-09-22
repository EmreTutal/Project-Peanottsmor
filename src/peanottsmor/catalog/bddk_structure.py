"""The item structure of BDDK monthly series (Goal_Uygulama_Plani.md T04.2).

Every BDDK monthly series is one variant of one reported item: a bank group
and a column of the same table row. The id says which, so the name is never
parsed (item names contain " - " themselves):

    bddk.monthly.<item_hash>.<party>.<column>

`item_hash` joins the reviewed source inventory, which gives the table and the
item name. `config/catalog/bddk_columns.v1.json` says what each column of a
table means on the currency and maturity axes, which bank group stands for a
phrase that names none, and which tables have a verified default column --
one whose value was checked to be the sum of its parts on a bundle.

With that, a tie between variants of the same item can be settled the way a
reader would settle it (the sector, the total), and says so in the reason. A
tie between different items is never settled here.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import SeriesMeta

BDDK_COLUMNS_RELATIVE = Path("config") / "catalog" / "bddk_columns.v1.json"
BDDK_INVENTORY_RELATIVE = Path("data") / "catalog" / "bddk_source_inventory.csv"
SERIES_PREFIX = "bddk.monthly."
_REPO_ROOT = Path(__file__).resolve().parents[3]


class Verification(BaseModel):
    """Where and how closely a table's total was checked against its parts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle: str = Field(min_length=1)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    max_rel_diff: float = Field(ge=0)
    points: int = Field(ge=1)


class Axis(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    default: str = Field(min_length=1)
    #: T04.1 dimension id -> the values of this axis that satisfy it.
    dimensions: dict[str, tuple[str, ...]] = Field(default_factory=dict)


class TableColumns(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #: column slug -> axis -> value.
    columns: dict[str, dict[str, str]]
    verified: Verification | None = None
    #: The last check that exceeded the tolerance; the table stays without a default.
    verification_failed: Verification | None = None


class BddkColumnsDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    schema_version: str
    default_party: str = Field(min_length=1)
    relative_tolerance: float = Field(gt=0)
    #: BDDK publishes rounded values; a sum of n rounded parts may differ from
    #: its rounded total by up to half a unit per term, which is not an error.
    rounding_unit: float = Field(ge=0)
    axes: dict[str, Axis]
    tables: dict[str, TableColumns] = Field(default_factory=dict)
    no_default_tables: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _tables_use_known_axes(self) -> "BddkColumnsDocument":
        for table, spec in self.tables.items():
            if table in self.no_default_tables:
                raise ValueError(f"{table}: hem tables hem no_default_tables icinde")
            defaults = []
            for slug, values in spec.columns.items():
                unknown = set(values) - set(self.axes)
                if unknown:
                    raise ValueError(f"{table}.{slug}: bilinmeyen eksen {sorted(unknown)}")
                if all(values[axis] == self.axes[axis].default for axis in values):
                    defaults.append(slug)
            if len(defaults) != 1:
                raise ValueError(f"{table}: tam bir varsayilan kolon olmali, bulunan {defaults}")
        return self


@dataclass(frozen=True)
class BddkItem:
    table_name: str
    item_name: str


@dataclass(frozen=True)
class Variant:
    """One series seen as a variant of its item."""

    series_id: str
    item_key: str
    party: str
    column: str
    table_name: str
    item_name: str
    #: (axis, value) pairs; empty for a column the dictionary does not know.
    axes: tuple[tuple[str, str], ...]

    @property
    def leaf_name(self) -> str:
        """The item's own last segment; the rest names its parents."""

        return self.item_name.split(" - ")[-1]


class BddkStructure:
    """Variants of BDDK items, and the defaults that may settle a tie between them."""

    def __init__(self, document: BddkColumnsDocument, items: Mapping[str, BddkItem]) -> None:
        self.document = document
        self._items = dict(items)
        self._variant = lru_cache(maxsize=131072)(self._variant_uncached)

    @property
    def default_party(self) -> str:
        return self.document.default_party

    def _variant_uncached(self, series_id: str) -> Variant | None:
        if not series_id.startswith(SERIES_PREFIX):
            return None
        parts = series_id.split(".")
        if len(parts) != 5:
            return None
        _, _, item_key, party, column = parts
        item = self._items.get(item_key)
        if item is None:
            return None
        table = self.document.tables.get(item.table_name)
        axes = tuple(sorted(table.columns[column].items())) if table and column in table.columns else ()
        return Variant(series_id, item_key, party, column, item.table_name, item.item_name, axes)

    def variant(self, series_id: str) -> Variant | None:
        """The series as a variant of a known item, or `None` for anything else."""

        return self._variant(series_id)

    def item_key(self, series_id: str) -> str:
        """What groups variants: the item hash, or the series itself when unstructured."""

        variant = self.variant(series_id)
        return variant.item_key if variant is not None else series_id

    def defaults_verified(self, table_name: str) -> bool:
        table = self.document.tables.get(table_name)
        return bool(
            table is not None
            and table.verified is not None
            and table.verified.max_rel_diff <= self.document.relative_tolerance
        )

    def is_default_column(self, variant: Variant) -> bool:
        return bool(variant.axes) and self.defaults_verified(variant.table_name) and all(
            value == self.document.axes[axis].default for axis, value in variant.axes
        )

    def satisfies(self, series_id: str, dimension_id: str) -> bool:
        """Whether the series' column carries a T04.1 dimension ("Kısa Toplam" is short)."""

        variant = self.variant(series_id)
        if variant is None:
            return False
        for axis, value in variant.axes:
            if value in self.document.axes[axis].dimensions.get(dimension_id, ()):
                return True
        return False

    def choose_default(
        self,
        variants: Sequence[Variant],
        *,
        named_dimensions: frozenset[str],
        party_named: bool,
    ) -> tuple[Variant, str] | None:
        """The one variant the defaults leave, and the reason text; `None` if not one.

        Only variants of a single item are ever settled. The bank group falls
        to `default_party` unless the phrase named one. The column falls to the
        table's verified default on each axis the phrase did not name; on a
        named axis only the values that satisfy the named dimension stay.
        """

        if not variants or len({variant.item_key for variant in variants}) != 1:
            return None
        # Only a reviewed table is settled at all, the bank group included: a
        # tie across the groups of an unreviewed item ("Döviz Varlıkları
        # Toplamı" for "toplam varlıklar") is often a weak name match, and the
        # group tie is what kept it from binding.
        if variants[0].table_name not in self.document.tables:
            return None
        pool = list(variants)
        applied: list[str] = []
        if not party_named:
            pool = [variant for variant in pool if variant.party == self.default_party]
            if len({variant.party for variant in variants}) > 1:
                applied.append(f"banka grubu={self.default_party}")
        elif len({variant.party for variant in pool}) > 1:
            return None
        if len({variant.column for variant in pool}) > 1:
            table_name = pool[0].table_name
            if not self.defaults_verified(table_name):
                return None
            allowed: dict[str, set[str]] = {}
            for axis_name, axis in self.document.axes.items():
                named = {
                    value
                    for dimension in named_dimensions
                    for value in axis.dimensions.get(dimension, ())
                }
                allowed[axis_name] = named or {axis.default}
            pool = [
                variant
                for variant in pool
                if variant.axes and all(value in allowed[axis] for axis, value in variant.axes)
            ]
            if len(pool) == 1:
                applied.append(f"kolon={pool[0].column}")
        if len(pool) != 1:
            return None
        return pool[0], "varsayilan boyut: " + ", ".join(applied)

    def unjoined(self, catalog: Sequence[SeriesMeta]) -> tuple[str, ...]:
        """BDDK monthly ids the inventory does not know; they resolve unstructured."""

        return tuple(
            series.series_id
            for series in catalog
            if series.series_id.startswith(SERIES_PREFIX) and self.variant(series.series_id) is None
        )


def _read_inventory(path: Path) -> dict[str, BddkItem]:
    items: dict[str, BddkItem] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            inventory_id = row.get("inventory_id", "")
            if not inventory_id.startswith(SERIES_PREFIX):
                continue
            items[inventory_id[len(SERIES_PREFIX):]] = BddkItem(
                table_name=row.get("table_name", ""), item_name=row.get("item_name", "")
            )
    return items


def load_bddk_columns(repo_root: Path | None = None) -> BddkColumnsDocument:
    """The reviewed column dictionary. A missing file is an error."""

    path = (repo_root or _REPO_ROOT) / BDDK_COLUMNS_RELATIVE
    if not path.is_file():
        raise FileNotFoundError(f"BDDK kolon sozlugu bulunamadi: {path}")
    return _load_columns(str(path.resolve()), path.stat().st_mtime_ns)


@lru_cache(maxsize=4)
def _load_columns(path: str, mtime_ns: int) -> BddkColumnsDocument:
    del mtime_ns  # cache key only
    return BddkColumnsDocument.model_validate_json(Path(path).read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _load_structure(columns_key: tuple[str, int], inventory_key: tuple[str, int] | None) -> BddkStructure:
    document = _load_columns(*columns_key)
    items = _read_inventory(Path(inventory_key[0])) if inventory_key is not None else {}
    return BddkStructure(document, items)


def load_bddk_structure(repo_root: Path | None = None) -> BddkStructure:
    """The structure for the catalog under `repo_root`.

    The column dictionary is reviewed configuration and is read from this
    package's repository, as `series_matching.v1.json` is. The inventory is
    generated data kept next to the bundle under `repo_root`; without it every
    BDDK series is unstructured and resolves as before T04.2.
    """

    root = repo_root or _REPO_ROOT
    columns = _REPO_ROOT / BDDK_COLUMNS_RELATIVE
    if not columns.is_file():
        raise FileNotFoundError(f"BDDK kolon sozlugu bulunamadi: {columns}")
    inventory = root / BDDK_INVENTORY_RELATIVE
    inventory_key = (
        (str(inventory.resolve()), inventory.stat().st_mtime_ns) if inventory.is_file() else None
    )
    return _load_structure((str(columns.resolve()), columns.stat().st_mtime_ns), inventory_key)


def structure_from_items(
    items: Mapping[str, BddkItem], document: BddkColumnsDocument | None = None
) -> BddkStructure:
    """A structure over given items -- for a pinned slice or a test catalog."""

    return BddkStructure(document or load_bddk_columns(), items)


@dataclass(frozen=True)
class SumCheck:
    """How far a table's default columns are from the sum of their parts."""

    table_name: str
    max_rel_diff: float
    points: int
    #: (series_id of the total, period) where the largest difference was seen.
    worst: tuple[str, str] | None


def check_column_sums(
    structure: BddkStructure,
    table_name: str,
    values: Mapping[str, Mapping[str, float]],
) -> SumCheck:
    """Compare every default column of `table_name` with the sum of its parts.

    For each axis, with the other axes held fixed, the column at the axis
    default must equal the sum of the columns at every other value of that
    axis, in each bank group and period all of them report. `values` maps
    series id to period to value. Rounding is allowed for first: half a
    `rounding_unit` per term (the total and each part). What is left is
    divided by the larger of the two magnitudes; two zeros agree.
    """

    table = structure.document.tables[table_name]
    by_variant: dict[tuple[str, str], dict[str, str]] = {}
    for series_id in values:
        variant = structure.variant(series_id)
        if variant is None or variant.table_name != table_name or not variant.axes:
            continue
        by_variant.setdefault((variant.item_key, variant.party), {})[variant.column] = series_id

    worst: tuple[str, str] | None = None
    max_diff = 0.0
    points = 0
    for columns in by_variant.values():
        for axis_name, axis in structure.document.axes.items():
            groups: dict[tuple[tuple[str, str], ...], tuple[str | None, list[str]]] = {}
            for slug, series_id in columns.items():
                axes = table.columns[slug]
                if axis_name not in axes:
                    continue
                others = tuple(sorted((k, v) for k, v in axes.items() if k != axis_name))
                total, parts = groups.get(others, (None, []))
                if axes[axis_name] == axis.default:
                    total = series_id
                else:
                    parts = [*parts, series_id]
                groups[others] = (total, parts)
            for total, parts in groups.values():
                if total is None or not parts:
                    continue
                periods = set(values[total]).intersection(*(values[part] for part in parts))
                for period in sorted(periods):
                    whole = values[total][period]
                    summed = sum(values[part][period] for part in parts)
                    scale = max(abs(whole), abs(summed))
                    rounding = structure.document.rounding_unit / 2 * (len(parts) + 1)
                    excess = max(0.0, abs(whole - summed) - rounding)
                    diff = excess / scale if scale else 0.0
                    points += 1
                    if worst is None or diff > max_diff:
                        max_diff, worst = diff, (total, period)
    return SumCheck(table_name, max_diff, points, worst)
