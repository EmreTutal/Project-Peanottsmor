"""The refusal layer's two promises, asserted rather than trusted.

These tests are about wording, which is unusual here, but the wording is the
feature: the codes already worked as routing signals and still reached the
screen as the answer. What is pinned is not a particular sentence -- those will
be rewritten -- but the properties that made the old text wrong.
"""

from __future__ import annotations

import ast
import inspect
import re
from typing import get_args

import pytest

from peanottsmor.agent import completion as completion_module
from peanottsmor.agent import loop as loop_module
from peanottsmor.agent.contracts import RevisePlanAgentAction, StopAgentAction
from peanottsmor.agent.refusal import (
    EXPLANATIONS,
    GENERIC_EXPLANATION,
    explain_refusal,
    is_explained,
)
from peanottsmor.tools.boundary import _STATUS_BY_ERROR_CODE


def test_an_unknown_code_gets_an_explanation_and_never_its_own_name():
    """The old fallback printed the code. This one must not, ever."""

    text = explain_refusal("some_code_nobody_mapped_yet")

    assert text == GENERIC_EXPLANATION
    assert "some_code_nobody_mapped_yet" not in text
    assert not is_explained("some_code_nobody_mapped_yet")


@pytest.mark.parametrize("code", sorted(EXPLANATIONS))
def test_no_explanation_contains_a_code_shaped_token(code: str):
    """No snake_case identifier, no dotted series id, no backticked name.

    The rule is structural rather than a blocklist: anything shaped like an
    internal name is something the asker cannot act on, whatever it is called.
    """

    text = EXPLANATIONS[code]

    assert code not in text
    assert not re.search(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+){1,}\b", text), text
    assert not re.search(r"\b[a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*\b", text), text
    assert "`" not in text


@pytest.mark.parametrize("code", sorted(EXPLANATIONS))
def test_every_explanation_is_more_than_an_announcement(code: str):
    """The replaced text was one clause: what stopped. These carry two.

    Asserting "it says why" by keyword matching does not work in Turkish --
    several of these give the reason through a subordinate clause and no
    connective at all. Sentence count is the proxy that survives rewording:
    one sentence can only announce, and the second is where the reason or the
    way forward lives.
    """

    text = EXPLANATIONS[code]
    sentences = [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part]

    assert len(sentences) >= 2, text
    assert len(text) > 80, text
    assert text[0].isupper() and text.rstrip().endswith("."), text


def test_every_routed_refusal_code_has_its_own_sentence():
    """The boundary's table is the inventory of what a run can refuse with.

    A code that reaches the boundary but not this layer would fall back to the
    generic sentence -- correct, but less than the asker could have been told.
    This is the check that keeps the two tables from drifting apart.
    """

    missing = sorted(code for code in _STATUS_BY_ERROR_CODE if not is_explained(code))

    assert missing == [], f"açıklaması olmayan kodlar: {missing}"


def test_detail_is_appended_only_where_it_names_the_asker_s_own_request():
    """`series_not_ready` names the series; `execution_failed` names our bug."""

    with_detail = explain_refusal(
        "series_not_ready", "bddk.sme_loans durumu review_pending"
    )
    without_detail = explain_refusal(
        "execution_failed", "KeyError: 'month_start' at row 12"
    )

    assert "bddk.sme_loans" in with_detail
    assert "KeyError" not in without_detail
    assert without_detail == EXPLANATIONS["execution_failed"]


def test_detail_is_ignored_when_empty_so_no_dangling_clause():
    assert explain_refusal("series_not_ready", "") == EXPLANATIONS["series_not_ready"]
    assert explain_refusal("series_not_ready", "   ") == EXPLANATIONS["series_not_ready"]
    assert explain_refusal("series_not_ready") == EXPLANATIONS["series_not_ready"]


def test_unsupported_question_lists_registry_capabilities_not_a_finance_topic_menu():
    text = explain_refusal(
        "unsupported_question",
        capability_categories=("enerji tabloları", "zaman serisi tanılama"),
    )

    assert "enerji tabloları" in text
    assert "zaman serisi tanılama" in text
    assert "konut kredisi ve faizi" not in EXPLANATIONS["unsupported_question"]


def _string_error_code_literals(module: object) -> set[str]:
    """Every string literal `loop.py`/`completion.py` can hand to
    `explain_refusal`, either directly (`error_code="..."`,
    `fallback_error_code="..."`) or by returning it from a helper whose
    result becomes an `error_code` (`_missing_required_error_code`'s `return
    "..."` statements). Static, not a hand-maintained list: a new refusal
    code added to either module and left unexplained fails this test the
    moment it lands, the same way `test_every_routed_refusal_code_has_its_own_sentence`
    already does for `tools/boundary.py`.
    """

    tree = ast.parse(inspect.getsource(module))
    codes: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.keyword)
            and node.arg in ("error_code", "fallback_error_code")
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            codes.add(node.value.value)
        if (
            isinstance(node, ast.Return)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            codes.add(node.value.value)
    return codes


def test_every_code_the_loop_and_gate_can_emit_has_an_explanation():
    """The companion to `test_every_routed_refusal_code_has_its_own_sentence`
    for the agent layer: every `error_code` the plan-first loop or the
    completion gate can produce, plus every closed `reason_code` a `stop` or
    `revise_plan` action may declare (`agent/contracts.py`), must have its
    own sentence -- not the generic one that cannot name what happened.
    """

    codes = _string_error_code_literals(loop_module) | _string_error_code_literals(
        completion_module
    )
    codes |= set(get_args(StopAgentAction.model_fields["reason_code"].annotation))
    codes |= set(get_args(RevisePlanAgentAction.model_fields["reason_code"].annotation))

    missing = sorted(code for code in codes if not is_explained(code))
    assert missing == [], f"açıklaması olmayan kodlar: {missing}"
