from __future__ import annotations

import subprocess
import sys


def test_public_orchestration_import_forces_strict_deserialization() -> None:
    program = (
        "import os; "
        "os.environ['LANGGRAPH_STRICT_MSGPACK'] = 'false'; "
        "import peanottsmor.orchestration; "
        "print(os.environ['LANGGRAPH_STRICT_MSGPACK'])"
    )
    completed = subprocess.run(
        [sys.executable, "-c", program],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert completed.stdout.strip() == "true"
