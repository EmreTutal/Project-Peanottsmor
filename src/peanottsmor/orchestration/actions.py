"""The registered actions, and the checks that keep them honest.

`contracts/action.py` says what an action *is*. This module says which nine
exist and, more importantly, refuses a declaration that disagrees with the
tables the runtime already enforces:

* a tool or internal backend must be permitted by `phases.ALLOWED_ACTIONS` in
  every phase the action claims, so an action cannot grant itself a phase the
  guard would deny at dispatch;
* a recipe backend must name a script the registry actually holds, and
  `run_recipe` must be allowed in those phases;
* a verifier id must be one `verification.registry` can run;
* a recovery must name a real failure code from the tool boundary, and a
  `single_remediation` must point at a registered script;
* every artifact kind an action produces must be consumed by some other
  action, unless it is terminal. An orphan output is a chain that cannot be
  continued, and finding that out while compiling a plan is too late.

`validate_action_registry` runs at import, so a declaration that drifts from
the phase guard is a boot failure rather than a surprise mid-run.

Nothing here dispatches. The registry is declarative until the plan compiler
type-checks bindings against it and the tool dispatcher executes against it;
until then it is the single written source for what the runtime already does
in six places.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Mapping, get_args

from pydantic import TypeAdapter

from ..contracts import DecisionKind, Phase
from ..contracts.action import (
    TERMINAL_ARTIFACT_KINDS,
    ActionInput,
    ActionRecovery,
    ActionSpec,
    InternalBackend,
    PlanActionName,
    RecipeBackend,
    RuntimeBackend,
    ToolBackend,
)
from ..scripts.spec import canonical_json
from .phases import ALLOWED_ACTIONS

#: Generic ceiling for a step that produces a table. Mirrors the generic web
#: extractor's cap (`web/extractors/_generic.py`) so one number governs both.
MAX_TABLE_ROWS = 10_000


class ActionRegistryError(RuntimeError):
    """Raised when a declared action disagrees with a table the runtime enforces."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


ACTION_SPECS: tuple[ActionSpec, ...] = (
    ActionSpec(
        action_name="acquire_from_adapter",
        description_tr=(
            "Kayıtlı bir kaynak adaptöründen seri çeker ve doğrulanmış bir veri "
            "kümesi referansı üretir."
        ),
        backends=(ToolBackend(tool_name="acquire_source_series"),),
        output="verified_dataset_ref",
        allowed_phases=(Phase.DATA_ACQUISITION,),
        cost_class="external_call",
        max_rows=MAX_TABLE_ROWS,
        max_external_calls=1,
        approval=DecisionKind.EXTERNAL_FETCH,
        postconditions=(
            "output_pointer_present",
            "row_limit_respected",
            "quality_status_pass",
            "source_policy_allowed",
        ),
        recoveries=(
            ActionRecovery(failure_code="approval_required", strategy="ask_user"),
            ActionRecovery(failure_code="acquisition_unavailable", strategy="stop"),
            ActionRecovery(failure_code="acquisition_quality_failed", strategy="stop"),
            ActionRecovery(failure_code="policy_denied", strategy="stop"),
        ),
    ),
    ActionSpec(
        action_name="fetch_url",
        description_tr=(
            "Politikaya uygun tek bir belgeyi indirir ve belge artefaktı referansı "
            "üretir; ayrıştırma yapmaz."
        ),
        backends=(ToolBackend(tool_name="web_url"),),
        inputs=(
            ActionInput(argument="candidate_id", kind="candidate_id", required=False),
        ),
        output="document_artifact_ref",
        allowed_phases=(Phase.RECIPE_EXECUTION,),
        cost_class="external_call",
        max_external_calls=1,
        approval=DecisionKind.EXTERNAL_FETCH,
        postconditions=("output_pointer_present", "source_policy_allowed"),
        recoveries=(
            ActionRecovery(failure_code="clarification_required", strategy="ask_user"),
            ActionRecovery(failure_code="url_policy_denied", strategy="stop"),
            ActionRecovery(failure_code="unsafe_redirect", strategy="stop"),
            ActionRecovery(failure_code="tls_unverified", strategy="stop"),
        ),
    ),
    ActionSpec(
        action_name="extract_dataset",
        description_tr=(
            "İndirilmiş bir belgeden kayıtlı bir çıkarıcıyla tabloyu okur ve "
            "doğrulanmış veri kümesi referansı üretir."
        ),
        backends=(RecipeBackend(script_id="extract_bddk_monthly_web"),),
        inputs=(ActionInput(argument="document", kind="document_artifact_ref"),),
        output="verified_dataset_ref",
        allowed_phases=(Phase.RECIPE_EXECUTION,),
        cost_class="local_compute",
        max_rows=MAX_TABLE_ROWS,
        postconditions=(
            "output_pointer_present",
            "row_limit_respected",
            "quality_status_pass",
        ),
        recoveries=(
            # A parser that cannot tell which table it is reading is the one
            # failure the user settles, not the runtime: picking for them would
            # publish a number nobody chose.
            ActionRecovery(
                failure_code="extraction_schema_mismatch", strategy="ask_user"
            ),
            ActionRecovery(failure_code="ocr_required", strategy="ask_user"),
            ActionRecovery(failure_code="malformed_document", strategy="stop"),
            ActionRecovery(failure_code="parser_failed", strategy="stop"),
        ),
    ),
    ActionSpec(
        action_name="resolve_catalog",
        description_tr=(
            "Soruyu katalogdaki kayıtlı serilere bağlar ve anlamsal kontrolden "
            "geçmiş seri referansları üretir."
        ),
        backends=(InternalBackend(action_name="resolve_series"),),
        inputs=(
            ActionInput(
                argument="acquired_dataset",
                kind="verified_dataset_ref",
                required=False,
            ),
        ),
        output="series_ref_list",
        allowed_phases=(
            Phase.SERIES_GROUNDING,
            Phase.DATA_ACQUISITION,
            Phase.METHOD_GROUNDING,
        ),
        cost_class="free",
        postconditions=("output_pointer_present", "catalog_status_ready"),
        recoveries=(
            # The gap this whole chain exists to close: a series the catalog
            # does not hold is a reason to go and get it, exactly once.
            ActionRecovery(
                failure_code="series_not_registered",
                strategy="insert_action",
                insert_action="acquire_from_adapter",
            ),
            ActionRecovery(failure_code="series_not_ready", strategy="ask_user"),
            ActionRecovery(failure_code="series_not_materialised", strategy="stop"),
        ),
    ),
    ActionSpec(
        action_name="build_table",
        description_tr=(
            "Çözümlenmiş serilerden tek bir dönem ızgarasında materyalize tablo "
            "üretir ve sürümünü yayımlar."
        ),
        backends=(ToolBackend(tool_name="lakehouse"),),
        inputs=(ActionInput(argument="series", kind="series_ref_list"),),
        output="table_artifact_ref",
        allowed_phases=(
            Phase.SERIES_GROUNDING,
            Phase.DATA_ACQUISITION,
            Phase.RECIPE_EXECUTION,
        ),
        cost_class="local_compute",
        max_rows=MAX_TABLE_ROWS,
        postconditions=(
            "output_pointer_present",
            "row_limit_respected",
            "grain_matches_target",
        ),
        recoveries=(
            # Grain is the one join failure with no honest automatic repair:
            # anything the runtime could do to make the keys line up would
            # change what the number means.
            ActionRecovery(failure_code="mixed_grain_unsupported", strategy="stop"),
            ActionRecovery(failure_code="join_cardinality_violation", strategy="stop"),
            ActionRecovery(failure_code="join_key_missing", strategy="stop"),
            ActionRecovery(failure_code="data_out_of_range", strategy="ask_user"),
        ),
    ),
    ActionSpec(
        action_name="append_series",
        description_tr=(
            "Var olan aktif tabloya yeni bir seri sütunu ekler; önceki sütunları "
            "ve satır anahtarlarını korur."
        ),
        backends=(
            RecipeBackend(script_id="append_catalog_series_to_active_table"),
            RecipeBackend(script_id="append_external_series_to_active_table"),
        ),
        inputs=(
            ActionInput(argument="active_artifact", kind="table_artifact_ref"),
            ActionInput(argument="series", kind="series_ref_list", required=False),
        ),
        output="table_artifact_ref",
        allowed_phases=(Phase.RECIPE_EXECUTION,),
        cost_class="local_compute",
        max_rows=MAX_TABLE_ROWS,
        postconditions=(
            "output_pointer_present",
            "row_limit_respected",
            "parent_columns_preserved",
        ),
        recoveries=(
            ActionRecovery(failure_code="series_binding_mismatch", strategy="stop"),
            ActionRecovery(failure_code="unit_mismatch", strategy="ask_user"),
        ),
    ),
    ActionSpec(
        action_name="apply_analysis",
        description_tr=(
            "Kayıtlı bir analiz aracını veya operatörünü aktif tabloya uygular ve "
            "türetilmiş analiz artefaktı üretir."
        ),
        backends=(
            InternalBackend(action_name="apply_operator"),
            ToolBackend(tool_name="anomaly"),
            ToolBackend(tool_name="causality"),
            ToolBackend(tool_name="change_detection"),
        ),
        inputs=(ActionInput(argument="active_artifact", kind="table_artifact_ref"),),
        output="analysis_artifact_ref",
        allowed_phases=(Phase.RECIPE_EXECUTION,),
        cost_class="local_compute",
        max_rows=MAX_TABLE_ROWS,
        postconditions=(
            "output_pointer_present",
            "row_limit_respected",
            "parent_columns_preserved",
        ),
        recoveries=(
            ActionRecovery(failure_code="column_not_found", strategy="stop"),
            ActionRecovery(failure_code="measure_type_unsupported", strategy="stop"),
            ActionRecovery(failure_code="division_by_zero", strategy="stop"),
        ),
    ),
    ActionSpec(
        action_name="verify_result",
        description_tr=(
            "Bir adımın çıktısını kayıtlı doğrulayıcılardan geçirir ve yalnızca "
            "temiz rapordan doğrulanmış olgu paketi üretir."
        ),
        backends=(
            RuntimeBackend(stage="verification"),
            InternalBackend(action_name="verify"),
        ),
        inputs=(
            ActionInput(
                argument="analysis_artifact",
                kind="analysis_artifact_ref",
                required=False,
            ),
            ActionInput(
                argument="table_artifact",
                kind="table_artifact_ref",
                required=False,
            ),
        ),
        output="verified_fact_bundle",
        allowed_phases=(Phase.RESULT_VERIFICATION,),
        cost_class="local_compute",
        postconditions=("output_pointer_present", "verification_report_clean"),
    ),
    ActionSpec(
        action_name="render_answer",
        description_tr=(
            "Yalnızca doğrulanmış değerlerden yanıtı üretir; doğrulanmamış hiçbir "
            "sayı yayımlanmaz."
        ),
        backends=(
            RuntimeBackend(stage="synthesis"),
            InternalBackend(action_name="build_chart"),
        ),
        inputs=(ActionInput(argument="facts", kind="verified_fact_bundle"),),
        output="published_answer",
        allowed_phases=(Phase.SYNTHESIS,),
        cost_class="free",
        postconditions=("output_pointer_present", "claims_bound_to_verified_values"),
    ),
)


def _by_name() -> Mapping[str, ActionSpec]:
    return {spec.action_name: spec for spec in ACTION_SPECS}


def lookup_action(action_name: str) -> ActionSpec:
    """The one spec for `action_name`, or a registry error naming it."""

    try:
        return _by_name()[action_name]
    except KeyError as exc:
        raise ActionRegistryError(
            "unregistered_action", f"{action_name!r} kayıtlı bir aksiyon değil"
        ) from exc


def _require_phase_permits(spec: ActionSpec, action_name: str) -> None:
    for phase in spec.allowed_phases:
        if action_name not in ALLOWED_ACTIONS[phase]:
            raise ActionRegistryError(
                "phase_not_permitted",
                f"{spec.action_name!r} {phase.value!r} fazını istiyor ama "
                f"{action_name!r} o fazda ALLOWED_ACTIONS tarafından reddediliyor",
            )


def validate_action_registry(specs: tuple[ActionSpec, ...] = ACTION_SPECS) -> None:
    """Refuse a declaration that disagrees with a table the runtime enforces."""

    # Imported here for the same reason `engine._registered_plan_templates`
    # does it: the script registry imports the orchestration package.
    from ..scripts.registry import build_registry
    from ..tools.boundary import status_for_error_code
    from ..verification.registry import VERIFIERS

    names = [spec.action_name for spec in specs]
    if len(names) != len(set(names)):
        raise ActionRegistryError(
            "duplicate_action", "Aksiyon kaydı yinelenen aksiyon adı taşıyor"
        )
    missing = sorted(set(get_args(PlanActionName)) - set(names))
    if missing:
        raise ActionRegistryError(
            "incomplete_registry",
            "Bildirilmiş ama kaydedilmemiş aksiyon: " + ", ".join(missing),
        )

    registry = build_registry()
    known_script_ids = {
        spec.script_ref.script_id for spec in registry.descriptors(kind=None)
    }
    known_script_refs = {
        (spec.script_ref.script_id, spec.script_ref.version)
        for spec in registry.descriptors(kind=None)
    }

    for spec in specs:
        for backend in spec.backends:
            if isinstance(backend, ToolBackend):
                _require_phase_permits(spec, backend.tool_name)
            elif isinstance(backend, InternalBackend):
                _require_phase_permits(spec, backend.action_name)
            elif isinstance(backend, RecipeBackend):
                if backend.script_id not in known_script_ids:
                    raise ActionRegistryError(
                        "unregistered_script",
                        f"{spec.action_name!r} kayıtlı olmayan script'e dayanıyor: "
                        f"{backend.script_id!r}",
                    )
                _require_phase_permits(spec, "run_recipe")

        unknown_verifiers = sorted(set(spec.verifier_ids) - VERIFIERS.keys())
        if unknown_verifiers:
            raise ActionRegistryError(
                "unregistered_verifier",
                f"{spec.action_name!r} kayıtlı olmayan doğrulayıcı istiyor: "
                + ", ".join(unknown_verifiers),
            )

        for recovery in spec.recoveries:
            if status_for_error_code(recovery.failure_code) is None:
                raise ActionRegistryError(
                    "unknown_failure_code",
                    f"{spec.action_name!r} araç sınırında tanımsız bir hata koduna "
                    f"kurtarma bağlıyor: {recovery.failure_code!r}",
                )
            if recovery.insert_action is not None:
                lookup_action(recovery.insert_action)
            if recovery.remediation is not None:
                candidate = recovery.remediation
                if (candidate.script_id, candidate.version) not in known_script_refs:
                    raise ActionRegistryError(
                        "unknown_remediation",
                        f"{spec.action_name!r} registry'de olmayan script'e çözüm "
                        f"bağlıyor: {candidate.script_id}@{candidate.version}",
                    )

    produced = {spec.output for spec in specs}
    consumed = {item.kind for spec in specs for item in spec.inputs}
    orphans = sorted(produced - consumed - TERMINAL_ARTIFACT_KINDS)
    if orphans:
        raise ActionRegistryError(
            "orphan_output",
            "Hiçbir aksiyonun tüketmediği çıktı türü: " + ", ".join(orphans),
        )


def export_payload(specs: tuple[ActionSpec, ...] = ACTION_SPECS) -> dict[str, object]:
    """The committed record of what is registered, in declaration order."""

    return {
        "schema_version": "1.0",
        "actions": [spec.model_dump(mode="json", exclude_none=True) for spec in specs],
    }


def _atomic_write_text(destination: Path, value: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="\n",
        dir=destination.parent,
        delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(value)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def export_actions(destination: Path) -> None:
    """Write `config/actions.v1.json`. Byte-identical on repeated runs."""

    _atomic_write_text(destination, canonical_json(export_payload()))


def export_actions_schema(destination: Path) -> None:
    """Write the JSON Schema the committed action file must satisfy.

    The item schema's `$defs` are hoisted to the document root. Pydantic emits
    them beside the model, where a nested `#/$defs/Phase` pointer resolves
    against the wrong document and every reference dangles -- a schema that
    validates nothing while looking complete.
    """

    item = TypeAdapter(ActionSpec).json_schema(mode="validation")
    definitions = item.pop("$defs", {})
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "actions"],
        "properties": {
            "schema_version": {"const": "1.0"},
            "actions": {
                "type": "array",
                "minItems": len(get_args(PlanActionName)),
                "items": item,
            },
        },
    }
    if definitions:
        schema["$defs"] = definitions
    _atomic_write_text(destination, canonical_json(schema))


validate_action_registry()
