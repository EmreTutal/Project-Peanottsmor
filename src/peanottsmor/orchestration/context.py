"""Compile what the model sees, and record a manifest of it.

The selector currently assembles its prompt inline, which makes one question
impossible to answer after the fact: *did two runs see the same context, and
which change moved the routing?* The measured selector is right 48 times out of
50, so that question will be asked.

This module answers it without keeping the text. `compile_selection_context`
produces one canonical payload and a manifest of hashes. The payload lives only
in memory for the duration of the call; the manifest is safe to persist, because
a hash identifies a context without reproducing the user's question or the
prompt.

Deliberately absent: token budgets and truncation. In this slice the context is
a question, two recipe descriptors, small active-table metadata and a schema —
measured at 65 prompt tokens against a model with a far larger window. Nothing
is ever dropped, so a budget field would only ever record `null`, and a test for
it could only pass by shrinking the budget artificially. Budgeting arrives with
the first context that can actually overflow.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


#: Bump when the canonical layout changes, so old manifests stay comparable.
COMPILER_VERSION = "1.0.0"

ItemKind = Literal["question", "active_artifact", "recipe_descriptor", "output_schema"]


def _canonical(value: object) -> str:
    """Serialise deterministically, matching what the selector sends today.

    Sorted keys make the bytes reproducible. The separators are Python's
    defaults on purpose: the selector already serialises its context this way,
    so wiring this compiler in does not quietly change the prompt the model
    reads — a change that would invalidate the measured routing numbers.
    """
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ContextItem(BaseModel):
    """One piece of the context, identified by hash rather than by content."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ItemKind
    #: What this piece is, in identifiers only: a script ref, a field name.
    source_ref: str = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    order: int = Field(ge=0)
    character_count: int = Field(ge=0)


class ContextPackageManifest(BaseModel):
    """A persistable record of one model call's context.

    Every field is an identifier, a hash or a count. Reading a manifest tells you
    which sources were used and in what order; it never tells you what the user
    asked, which is what makes it safe to store next to the run.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    context_package_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    node_name: str = Field(min_length=1)
    state_revision: int = Field(ge=0)
    model: str = Field(min_length=1)
    registry_revision: str | None = None
    items: tuple[ContextItem, ...] = Field(min_length=1)
    exact_payload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_schema_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    compiler_version: str = COMPILER_VERSION


class CompiledContext(BaseModel):
    """The payload to send, plus the manifest to keep.

    These travel together and are separated at the call site: `payload` goes to
    the model and is then discarded, `manifest` is written to the run.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    payload: str = Field(min_length=1)
    manifest: ContextPackageManifest


def compile_selection_context(
    *,
    run_id: str,
    node_name: str,
    model: str,
    question_tr: str,
    recipe_descriptors: tuple[dict[str, object], ...],
    output_schema: dict[str, object],
    active_metadata: dict[str, object] | None = None,
    state_revision: int = 0,
    registry_revision: str | None = None,
) -> CompiledContext:
    """Assemble the selector context in a fixed order and describe it.

    The payload keeps the shape the selector already sends, so this can replace
    the inline assembly without changing what the model reads. Ordering is fixed
    here rather than left to the caller: two runs that pass the same inputs must
    produce the same bytes, or the hash would answer nothing.
    """

    payload_value = {
        "question_tr": question_tr,
        "active_metadata": active_metadata,
        "recipes": list(recipe_descriptors),
        "output_schema": output_schema,
    }
    payload = _canonical(payload_value)
    payload_hash = _sha256(payload)

    items: list[ContextItem] = []

    def _add(kind: ItemKind, source_ref: str, value: object) -> None:
        serialized = _canonical(value)
        items.append(
            ContextItem(
                kind=kind,
                source_ref=source_ref,
                content_hash=_sha256(serialized),
                order=len(items),
                character_count=len(serialized),
            )
        )

    _add("question", "question_tr", question_tr)
    # Absence is a fact about the context too: a run without an active table saw
    # a different context from one that had it, and the manifest must say so.
    _add("active_artifact", "active_metadata", active_metadata)
    for descriptor in recipe_descriptors:
        script_ref = descriptor.get("script_ref", {})
        source_ref = "unknown"
        if isinstance(script_ref, dict):
            source_ref = (
                f"{script_ref.get('script_id', 'unknown')}@"
                f"{script_ref.get('version', 'unknown')}"
            )
        _add("recipe_descriptor", source_ref, descriptor)
    _add("output_schema", "selection_envelope", output_schema)

    return CompiledContext(
        payload=payload,
        manifest=ContextPackageManifest(
            # Derived from the payload, so an identical context in another run
            # carries an identical id and the two are trivially comparable.
            context_package_id=f"ctx_{payload_hash[:16]}",
            run_id=run_id,
            node_name=node_name,
            state_revision=state_revision,
            model=model,
            registry_revision=registry_revision,
            items=tuple(items),
            exact_payload_sha256=payload_hash,
            output_schema_sha256=_sha256(_canonical(output_schema)),
        ),
    )
