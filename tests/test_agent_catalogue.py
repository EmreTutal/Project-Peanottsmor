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

from peanottsmor.agent.catalogue import ACTIONS_TR
from peanottsmor.contracts import WebSearchArgs, WebUrlArgs
from peanottsmor.scripts.registry import build_registry
from peanottsmor.tools import LakehouseToolRequest
from peanottsmor.tools.anomaly import RequestParams as AnomalyParams
from peanottsmor.tools.causality import RequestParams as CausalityParams
from peanottsmor.tools.change_detection import RequestParams as ChangeDetectionParams
from peanottsmor.tools.compute import RequestParams as ComputeParams

#: Every tool action's own request-params model. `answer`/`stop` are control
#: actions the loop resolves itself and carry no `arguments`, so they are not
#: in this table -- `ACTIONS_TR` covers them, this test does not need to.
_PARAMS_MODELS = {
    "lakehouse": LakehouseToolRequest,
    "web_search": WebSearchArgs,
    "web_url": WebUrlArgs,
    "compute": ComputeParams,
    "anomaly": AnomalyParams,
    "change_detection": ChangeDetectionParams,
    "causality": CausalityParams,
}


def test_every_tool_actions_required_fields_are_named_in_the_catalogue() -> None:
    build_registry()  # Fails loudly first if a script's own registration is broken.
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
