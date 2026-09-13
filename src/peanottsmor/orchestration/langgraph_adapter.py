"""LangGraph runtime bootstrap shared by production and executable spikes.

The W2 graph adapter will live in this module. Checkpoint deserialization must
be configured before importing LangGraph checkpoint modules, so the invariant
is enforced at module import rather than exposed as an optional user setting.
"""

from __future__ import annotations

import os


STRICT_MSGPACK_ENV = "LANGGRAPH_STRICT_MSGPACK"


def configure_langgraph_runtime() -> None:
    """Force strict checkpoint deserialization for every orchestration path."""

    os.environ[STRICT_MSGPACK_ENV] = "true"


configure_langgraph_runtime()
