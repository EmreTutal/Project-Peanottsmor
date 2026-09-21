"""What a published table says about itself.

Section 5b of the tool contract records that `metadata.json` was specified and
`result.json` was built: the store writes the MVP's `AnswerResponse`, which
names a `ScriptRef` producer and an `answer_tr`. A tool has neither. Bending a
tool call into that record to get an artifact id back would write a recipe
identity that never ran, and every reader downstream would believe it.

So a published table carries this record instead, and `producer_kind` is the
field that keeps the two kinds of producer apart rather than blurring them.

`preview` lives here and not on `ArtifactRef`. Section 3 puts it on the ref, but
the built `ArtifactRef` is also used for evidence files, where a preview means
nothing, and it is serialised into `result.json`, where an added field would
change bytes that other artifacts already pin by hash. Five rows is a shape
check -- "is this column empty or absurd" -- and it belongs with the table's own
description.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .lakehouse import TableColumn
from .mvp import ActiveArtifactRef, ArtifactRef
from .operators import DerivedColumn, OperatorStep

#: Section 3: "first N rows (default N=5, max 10)".
PREVIEW_ROWS = 5


class TableArtifactMetadata(BaseModel):
    """The sidecar for one published table version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str
    version: int = Field(ge=1)
    created_at_utc: str

    #: A public tool name, or an internal `script_id@version`. Kept apart so
    #: nobody has to guess which namespace the string came from.
    producer_kind: Literal["tool", "script"]
    producer: str = Field(min_length=1)

    run_id: str = Field(min_length=1)

    table: ArtifactRef
    evidence: ArtifactRef | None = None
    parent: ActiveArtifactRef | None = None

    row_count: int = Field(ge=0)
    period_column: str
    start_period: str | None = None
    end_period: str | None = None
    columns: tuple[TableColumn, ...] = ()
    series_ids: tuple[str, ...] = ()
    snapshot_ids: tuple[str, ...] = ()

    #: Columns nobody stored, and the steps that produced them. Empty for a
    #: table straight out of the lakehouse, which is most of them.
    #:
    #: These are what make a version readable on its own. A pipeline writes one
    #: version per operator, and without this record `v0003` would be a table
    #: with three unexplained columns whose only account of itself is that
    #: `v0002` is its parent -- traceable by walking backwards, and unreadable
    #: by anyone holding just the one version they were handed.
    derived_columns: tuple[DerivedColumn, ...] = ()
    lineage: tuple[OperatorStep, ...] = ()

    #: First rows, for a shape check. Never a dataset.
    preview: tuple[dict[str, str | float | None], ...] = ()

    @property
    def active_ref(self) -> ActiveArtifactRef:
        return ActiveArtifactRef(artifact_id=self.artifact_id, version=self.version)


class SqlTableArtifactMetadata(BaseModel):
    """The sidecar for one `sql`-tool-published table version.

    Deliberately not `TableArtifactMetadata`: that record's `columns`/
    `derived_columns` describe a column by its registered series or by a
    named, versioned operator, neither of which a freeform SQL result has.
    Forcing an arbitrary SQL column through `TableColumn`/`DerivedColumn`
    would mean inventing a unit or a measure type nobody confirmed --
    exactly what `Goal_Uygulama_Plani.md` P02 item 10 rules out ("Bilinmeyen
    türetilmiş birim metadata'da unknown olur"). This record keeps only
    plain column names and the exact query + input refs that produced them;
    per-column semantics, when any are actually known, travel separately in
    the version's `runtime_column_semantics` evidence, never invented here.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str
    version: int = Field(ge=1)
    created_at_utc: str
    producer_kind: Literal["tool"] = "tool"
    producer: str = Field(min_length=1, default="sql")

    run_id: str = Field(min_length=1)

    table: ArtifactRef
    evidence: ArtifactRef | None = None
    parent: ActiveArtifactRef | None = None

    row_count: int = Field(ge=0)
    columns: tuple[str, ...] = ()

    #: The exact call that produced this version: the short refs given as
    #: `inputs` and the SQL text itself, recorded together as P02 item 8
    #: requires ("SQL+input ref+output birlikte kaydedilir").
    input_refs: tuple[str, ...] = ()
    query: str = ""

    #: First rows, for a shape check. Never a dataset.
    preview: tuple[dict[str, object], ...] = ()

    @property
    def active_ref(self) -> ActiveArtifactRef:
        return ActiveArtifactRef(artifact_id=self.artifact_id, version=self.version)


class DocumentTableArtifactMetadata(BaseModel):
    """The sidecar for a table extracted from one immutable web document.

    Document tables deliberately do not claim registered-series semantics.  A
    cell can instead carry ``parsed``, ``model_extracted``, ``ambiguous`` or
    ``missing`` provenance in the sibling evidence file.  Keeping that record
    separate from ``TableArtifactMetadata`` prevents a web heading from being
    misrepresented as a catalog series merely to reuse the table store.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str
    version: int = Field(ge=1)
    created_at_utc: str
    producer_kind: Literal["tool"] = "tool"
    producer: str = Field(min_length=1, default="document")
    run_id: str = Field(min_length=1)
    table: ArtifactRef
    evidence: ArtifactRef | None = None
    parent: ActiveArtifactRef | None = None
    row_count: int = Field(ge=0)
    columns: tuple[str, ...] = ()
    source_document: ArtifactRef
    extraction_method: str = Field(min_length=1)
    preview: tuple[dict[str, object], ...] = ()

    @property
    def active_ref(self) -> ActiveArtifactRef:
        return ActiveArtifactRef(artifact_id=self.artifact_id, version=self.version)


class PresentationArtifactMetadata(BaseModel):
    """A non-executable chart or report tied to an immutable input table."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact: ArtifactRef
    run_id: str = Field(min_length=1)
    producer: Literal["visualize"] = "visualize"
    input_table: ActiveArtifactRef
    title_tr: str = Field(min_length=1)
    columns: tuple[str, ...] = ()
