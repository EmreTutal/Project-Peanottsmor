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

from pathlib import Path

from peanottsmor.agent.catalogue import ACTIONS_TR, ready_series_catalogue
from peanottsmor.contracts import WebSearchArgs, WebUrlArgs
from peanottsmor.tools import CatalogSearchRequest, IngestSeriesRequest, LakehouseToolRequest
from peanottsmor.tools.anomaly import RequestParams as AnomalyParams
from peanottsmor.tools.causality import RequestParams as CausalityParams
from peanottsmor.tools.change_detection import RequestParams as ChangeDetectionParams
from peanottsmor.tools.compute import RequestParams as ComputeParams

ROOT = Path(__file__).resolve().parents[1]

#: Every tool action's own request-params model. `answer`/`stop` are control
#: actions the loop resolves itself and carry no `arguments`, so they are not
#: in this table -- `ACTIONS_TR` covers them, this test does not need to.
_PARAMS_MODELS = {
    "catalog_search": CatalogSearchRequest,
    "lakehouse": LakehouseToolRequest,
    "web_search": WebSearchArgs,
    "web_url": WebUrlArgs,
    "ingest_series": IngestSeriesRequest,
    "compute": ComputeParams,
    "anomaly": AnomalyParams,
    "change_detection": ChangeDetectionParams,
    "causality": CausalityParams,
}


def test_every_tool_actions_required_fields_are_named_in_the_catalogue() -> None:
    for action_name, model in _PARAMS_MODELS.items():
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

    for action_name, model in _PARAMS_MODELS.items():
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
        assert "satisfies" in envelope, action_name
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
