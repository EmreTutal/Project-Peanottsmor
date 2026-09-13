"""Phase state machine, allowed actions and runtime completion policy."""
"""Application orchestration."""

# Import the runtime bootstrap before the public entry point. The W2 adapter
# will import LangGraph, whose checkpoint deserializer must already be strict.
from . import langgraph_adapter as _langgraph_adapter
from .single_pass import answer_question

__all__ = ["answer_question"]
