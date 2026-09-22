"""Deterministic, non-inventive repair of a model's near-valid JSON reply.

Lives under `llm/` (not `agent/`) so any boundary that parses a small model's
JSON output can reuse it without an `agent/` dependency -- `agent/contracts.py`
(the planner's own action parsing) and `web/ocr.py` (`MiaDocumentExtractor`'s
field-extraction reply) both need exactly this, and neither should have to
import the other's package to get it.
"""

from __future__ import annotations

_CLOSER_FOR = {"{": "}", "[": "]"}
_OPENER_FOR = {"}": "{", "]": "["}


def balance_json_brackets(raw: str) -> str | None:
    """Drop unmatched closing brackets and close what is still open.

    Measured against MIA on 2026-09-20: asked for a five-step `action="plan"`
    object, the model finished its reply cleanly (`finish_reason="stop"`) but
    wrote one closing bracket too many -- `...}]}]}}` where the structure calls
    for `...}]}}`. Nothing else about the reply was wrong; the whole plan was
    there. Handing that to the one-shot LLM repair costs another ~90 s round
    trip against a model that just made the mistake, so the purely syntactic
    case is fixed here instead, deterministically.

    This is normalisation, not interpretation. Only brackets outside string
    literals are touched: a closer that does not match the open stack is
    dropped, and a stack still open at the end is closed. No key, value or
    ordering is invented, and the result goes straight back through the
    caller's own parser and schema validation as an untouched reply would --
    a repair that produces a structurally different object still fails
    validation there.

    Returns `None` when nothing was changed, or when the reply ends inside an
    unterminated string: a value cut mid-token is missing content, not
    punctuation, and guessing the rest would be exactly the invention this
    layer refuses.
    """

    out: list[str] = []
    stack: list[str] = []
    in_string = False
    escaped = False
    changed = False

    for char in raw:
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            out.append(char)
            continue
        if char in _CLOSER_FOR:
            stack.append(char)
            out.append(char)
            continue
        if char in _OPENER_FOR:
            if stack and stack[-1] == _OPENER_FOR[char]:
                stack.pop()
                out.append(char)
            else:
                changed = True
            continue
        out.append(char)

    if in_string:
        return None
    while stack:
        out.append(_CLOSER_FOR[stack.pop()])
        changed = True
    return "".join(out) if changed else None
