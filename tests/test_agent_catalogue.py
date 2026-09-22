"""`ACTIONS_TR` must name every field its own params model requires.

This is the gap that let `causality` become unreachable: `LaggedAssociationParams`
requires `claim_level`, `ACTIONS_TR["causality"]["alanlar"]` never mentioned it,
and the model -- doing everything it was told correctly -- had every `causality`
call refused with `arguments_invalid` forever, no repair possible from the
prompt alone. This test pins the contract that closed that gap so the same
class of drift (a params model grows a required field the catalogue forgets)
fails here instead of surfacing as a live run stuck in a loop.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from peanottsmor.agent.catalogue import ACTIONS_TR, ready_series_catalogue
from peanottsmor.contracts import ToolName
from peanottsmor.tools.boundary import invalid_arguments_summary
from peanottsmor.tools.compute import RequestParams
from peanottsmor.tools.registry import TOOL_REGISTRY

ROOT = Path(__file__).resolve().parents[1]

def test_every_tool_actions_required_fields_are_named_in_the_catalogue() -> None:
    for action_name, spec in TOOL_REGISTRY.items():
        model = spec.params_model
        schema = model.model_json_schema()
        required = set(schema.get("required", ()))
        told = set(ACTIONS_TR[action_name]["alanlar"])
        missing = required - told
        assert not missing, (
            f"{action_name}: {model.__name__} zorunlu kılıyor ama ACTIONS_TR "
            f"modele hiç söylemiyor: {sorted(missing)}"
        )


def test_causality_names_claim_level_specifically() -> None:
    """The exact field that was missing, pinned by name so a future refactor
    of the loop above can't accidentally stop covering this one."""

    assert "claim_level" in ACTIONS_TR["causality"]["alanlar"]


def test_menu_enums_and_defaults_match_pydantic_schema() -> None:
    """Every enum option and default value declared in a Pydantic params model
    must be programmatically reflected in ACTIONS_TR['alanlar']."""

    for action_name, spec in TOOL_REGISTRY.items():
        model = spec.params_model
        schema = model.model_json_schema()
        properties = schema.get("properties", {})
        required_fields = set(schema.get("required", ()))
        fields_menu = ACTIONS_TR[action_name]["alanlar"]

        for field_name, prop_schema in properties.items():
            assert field_name in fields_menu, f"{action_name}.{field_name} menüde bulunamadı"
            desc = fields_menu[field_name]

            # 1. Enums
            enums = prop_schema.get("enum")
            if not enums and "anyOf" in prop_schema:
                for branch in prop_schema["anyOf"]:
                    if "enum" in branch:
                        enums = branch["enum"]
                        break

            if enums:
                enum_str = " | ".join(str(e) for e in enums)
                assert enum_str in desc, (
                    f"{action_name}.{field_name} enum değerleri menüde eksik veya hatalı: "
                    f"Beklenen: {enum_str!r}, Alan Açıklaması: {desc!r}"
                )

            # 2. Defaults
            default_val = prop_schema.get("default")
            if default_val is not None:
                assert f"varsayılan {default_val}" in desc, (
                    f"{action_name}.{field_name} varsayılan değeri menüde eksik: "
                    f"Beklenen: 'varsayılan {default_val}', Alan Açıklaması: {desc!r}"
                )

            # 3. Required
            if field_name in required_fields:
                assert "zorunlu" in desc, (
                    f"{action_name}.{field_name} zorunlu alanı menüde 'zorunlu' olarak belirtilmemiş: {desc!r}"
                )


def test_registry_and_public_tool_contract_have_the_same_names() -> None:
    """The typed public boundary and the executable registry stay in lockstep."""

    assert set(TOOL_REGISTRY) == set(get_args(ToolName))



def test_every_tool_entry_states_the_envelope_fields_not_only_its_arguments() -> None:
    """`alanlar` lists what belongs inside `arguments`. Read alone it describes
    a flat action whose fields are these -- and that is what MIA produced live
    on Q1 (2026-09-20): a `compute` call with neither `planned_step_id` nor
    `satisfies`, refused by `ToolAgentAction` before any tool ran, twice in a
    row after a plan revision, which ended the run. The envelope has to be on
    the menu the model actually reads."""

    from peanottsmor.agent.contracts import TOOL_ACTION_NAMES

    for action_name in TOOL_ACTION_NAMES:
        envelope = ACTIONS_TR[action_name]["zarf_alanlari"]
        assert "planned_step_id" in envelope, action_name
        assert "outputs_for" in envelope, action_name
        assert "arguments" in envelope, action_name
        # The tool's own parameters stay where they belong: inside `arguments`,
        # never promoted into the envelope.
        assert not (set(envelope) & set(ACTIONS_TR[action_name]["alanlar"])), action_name


def test_control_actions_carry_no_tool_envelope() -> None:
    """`plan`, `answer` and `stop` take no `planned_step_id`: they are the
    loop's own actions, not a step of the plan."""

    for action_name in ("plan", "revise_plan", "answer", "stop"):
        assert "zarf_alanlari" not in ACTIONS_TR[action_name]


def test_the_menu_states_the_column_name_compute_will_actually_produce() -> None:
    """A plan declares a `column`/`flag` deliverable before the step runs, and
    `completion.py` only counts it verified when `acceptance.output_column`
    equals the produced name. Measured live on Q1 (2026-09-20): a revision
    swapped `pct_change` for `delta` in the step but left the deliverable
    naming `..._pct_change`, and a run whose every step succeeded finished
    `data_limitation`. The rule is read off the operators, so it cannot drift
    from `derived_name`."""

    from peanottsmor.analytics.operators import base as operator_base

    rules = ACTIONS_TR["compute"]["uretilen_sutun_adi"]
    assert {
        "delta", "pct_change", "ratio", "rebase_index", "deflate", "conditional_flag"
    } <= set(rules)
    assert rules["delta"] == operator_base.derived_name("<column>", "delta")
    assert rules["pct_change"] == operator_base.derived_name("<column>", "pct_change")
    # Every operator the menu offers has a naming rule, so no operation can be
    # chosen without the model knowing what column it will get.
    offered = set(ACTIONS_TR["compute"]["alanlar"]["operation"].split(";")[0].split(" | "))
    assert offered <= set(rules), sorted(offered - set(rules))


def test_the_menu_states_which_measure_types_each_compute_operator_accepts() -> None:
    """Read off `analytics/operators/measures.py` so the menu cannot promise
    what the operator refuses. Measured live on Q1 (2026-09-20): every run
    opened by applying `pct_change` to a rate column, took
    `measure_type_unsupported`, and spent a plan revision and ~90 s arriving at
    `delta` -- the same detour each time, over a rule that is a constant."""

    from peanottsmor.analytics.operators import measures

    rules = ACTIONS_TR["compute"]["kabul_edilen_olcu_tipleri"]
    assert "rate" not in rules["pct_change"]
    assert "rate" in rules["delta"]
    for measure in measures._LEVEL_ONLY:
        assert measure.value in rules["pct_change"], measure
    for measure in measures._DELTA_ACCEPTS:
        assert measure.value in rules["delta"], measure


def test_the_menu_states_conditional_flag_comparison_rules() -> None:
    """`conditional_flag` has no measure-type restriction on the operator as
    a whole (unlike `pct_change`/`delta`), but every comparison inside its
    predicate is still constrained -- and the old text here ("ölçü tipi
    kısıtı yok") said the opposite. Measured live on Q1 (2026-09-20): a
    predicate compared a rate column to its own delta column instead of the
    delta to a literal zero, and nothing in the menu described the rule that
    would have flagged that before the call was ever made."""

    rules = ACTIONS_TR["compute"]["karsilastirma_kurallari"]
    assert "measure_type" in rules["sutun_sutun"]
    assert "unit" in rules["sutun_sutun"] or "birim" in rules["sutun_sutun"]
    assert "true/false" in rules["sutun_literal"]
    assert "delta" in rules["kendi_kaynagi_veya_turevi"]

    pointer = ACTIONS_TR["compute"]["kabul_edilen_olcu_tipleri"]["conditional_flag"]
    assert "karsilastirma_kurallari" in pointer


def test_compute_operation_argument_lists_share_the_runtime_contract() -> None:
    """The flat schema must still tell the planner each operation's exact subset."""

    from peanottsmor.analytics.compute import (
        OPERATION_OPTIONAL_FIELDS,
        OPERATION_REQUIRED_FIELDS,
    )

    rules = ACTIONS_TR["compute"]["operasyon_argumanlari"]
    assert set(rules) == set(OPERATION_REQUIRED_FIELDS)
    for operation, required in OPERATION_REQUIRED_FIELDS.items():
        assert rules[operation]["zorunlu"] == ["operation", *required]
        assert rules[operation]["opsiyonel"] == list(OPERATION_OPTIONAL_FIELDS[operation])
        assert not (
            set(rules[operation]["gonderme"])
            & set(rules[operation]["zorunlu"])
        )


def test_the_series_catalogue_names_the_measure_type_not_only_the_unit() -> None:
    """The unit ("percent") does not say a rate is not a level; the measure
    type does, and it is what decides which operators the column accepts."""

    catalogue = ready_series_catalogue(ROOT)
    assert catalogue, "katalogda ready seri yok"
    for entry in catalogue:
        assert entry["olcu_tipi"], entry["id"]
    by_id = {entry["id"]: entry for entry in catalogue}
    assert by_id["evds.housing_loan_rate"]["olcu_tipi"] == "rate"
    assert by_id["bddk.housing_loans.total"]["olcu_tipi"] == "stock"


def test_nested_argument_types_are_rendered_from_the_params_schema() -> None:
    """A nested argument's shape reaches the planner from the schema itself."""

    for action_name, capability in TOOL_REGISTRY.items():
        defs = capability.params_model.model_json_schema().get("$defs", {})
        assert set(ACTIONS_TR[action_name].get("tipler", {})) == set(defs)

    types = ACTIONS_TR["compute"]["tipler"]
    assert types["ComparisonPredicate"].startswith('{kind: "comparison", op: lt|lte|gt|gte|eq|ne,')
    assert "ComparisonPredicate | BooleanPredicate | NotPredicate" in ACTIONS_TR["compute"]["alanlar"]["predicate"]


def test_invalid_arguments_summary_echoes_the_value_that_failed() -> None:
    try:
        RequestParams.model_validate(
            {
                "operation": "conditional_flag",
                "output_column": "flag",
                "predicate": {
                    "kind": "comparison",
                    "op": "<",
                    "left": {"kind": "column", "name": "x"},
                    "right": {"kind": "literal", "value": 0},
                },
            }
        )
    except ValidationError as exc:
        fields = invalid_arguments_summary(exc)["invalid_fields"]
    else:
        raise AssertionError("predicate with '<' must be refused")

    op_error = next(field for field in fields if field["field"].endswith(".op"))
    assert op_error["received"] == '"<"'


def test_every_tool_states_the_deliverable_kinds_it_can_produce() -> None:
    from peanottsmor.tools.registry import TOOL_REGISTRY

    for action_name, spec in TOOL_REGISTRY.items():
        assert ACTIONS_TR[action_name]["uretebilecegi_teslim_turleri"] == sorted(spec.produces)


def test_plan_menu_names_every_producer_of_each_deliverable_kind() -> None:
    from typing import get_args

    from peanottsmor.agent.contracts import DeliverableKind
    from peanottsmor.tools.registry import TOOL_REGISTRY

    producers = ACTIONS_TR["plan"]["teslim_turu_ureticileri"]
    assert set(producers) == set(get_args(DeliverableKind))
    for kind, tools in producers.items():
        expected = sorted(name for name, spec in TOOL_REGISTRY.items() if kind in spec.produces)
        assert tools == expected


def test_deliverable_kinds_come_from_the_typed_contract() -> None:
    from typing import get_args

    from peanottsmor.agent.contracts import DeliverableKind

    kinds = "|".join(get_args(DeliverableKind))
    assert ACTIONS_TR["plan"]["alanlar"]["deliverables"].count(f"kind={kinds}") == 1

    from peanottsmor.agent.planner import _SYSTEM_PROMPT

    assert f"kind={kinds}" in _SYSTEM_PROMPT


def test_control_action_menus_match_their_pydantic_models_field_for_field() -> None:
    """`revise_plan`/`answer`/`stop` have no field of their own that is not
    listed here. `plan` is excepted: its `ust_duzey_alanlar` covers its own
    envelope, but the plan's *content* shape (what the nested `plan` field
    holds) is documented by `alanlar`/`tipler`, not by naively regenerating
    `PlanAgentAction`'s one-field envelope over it (that would drop the
    prose limits -- "en çok 6 teslim" -- the hand-written `alanlar` gives)."""

    from peanottsmor.agent.catalogue import _CONTROL_ACTION_MODELS

    for action_name in ("revise_plan", "answer", "stop"):
        model = _CONTROL_ACTION_MODELS[action_name]
        assert set(ACTIONS_TR[action_name]["ust_duzey_alanlar"]) == set(model.model_fields)


def test_control_actions_do_not_use_the_arguments_key_name() -> None:
    for action_name in ("plan", "revise_plan", "answer", "stop"):
        assert "arguments" not in ACTIONS_TR[action_name].get("ust_duzey_alanlar", {})
        assert "alanlar" not in ACTIONS_TR[action_name] or "arguments" not in ACTIONS_TR[
            action_name
        ].get("alanlar", {})
        assert "zarf_yok" in ACTIONS_TR[action_name]


def test_plan_menu_still_documents_the_analysis_plan_shape_via_nested_types() -> None:
    assert "AnalysisPlan" in ACTIONS_TR["plan"]["tipler"]
    assert "DeliverableSpec" in ACTIONS_TR["plan"]["tipler"]
    assert "PlannedStep" in ACTIONS_TR["plan"]["tipler"]
    # The prose limits a naive field-for-field render would drop.
    assert "en çok 6 teslim" in ACTIONS_TR["plan"]["alanlar"]["deliverables"]
    assert "en çok 8 planlanan adım" in ACTIONS_TR["plan"]["alanlar"]["steps"]


def test_reason_codes_come_from_the_action_models() -> None:
    from typing import get_args

    from peanottsmor.agent.contracts import RevisePlanAgentAction, StopAgentAction

    revise_reason = get_args(RevisePlanAgentAction.model_fields["reason_code"].annotation)
    stop_reason = get_args(StopAgentAction.model_fields["reason_code"].annotation)
    assert " | ".join(revise_reason) in ACTIONS_TR["revise_plan"]["ust_duzey_alanlar"]["reason_code"]
    assert " | ".join(stop_reason) in ACTIONS_TR["stop"]["ust_duzey_alanlar"]["reason_code"]


def test_action_menu_json_size_stays_bounded() -> None:
    """No hard requirement pins this; it exists so a menu addition that
    meaningfully grows the planner's context is a deliberate choice, not a
    silent one -- measured live, the menu alone was already ~40% of an
    average planner call's context."""

    size = len(json.dumps(ACTIONS_TR, ensure_ascii=False))
    assert size < 30_000, f"ACTIONS_TR grew to {size} bytes; check the growth is intended"
