from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data" / "handoff" / "agent_questions_v1"
DATASET = PACKAGE / "locked_housing_demo_2021_2025.csv"
MANIFEST = PACKAGE / "question_data_manifest.json"
CHECKSUMS = PACKAGE / "CHECKSUMS.sha256"
BUILDER = ROOT / "scripts" / "build_agent_question_handoff.py"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalised(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _rows() -> list[dict[str, str]]:
    with DATASET.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_locked_question_package_is_reproducible() -> None:
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "agent_questions_v1"
        subprocess.run(
            [sys.executable, str(BUILDER), "--output-dir", str(target)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        # The builder writes text through the platform's newline, so on Windows
        # the built bytes carry CRLF and its checksum file hashes those bytes.
        # Reproducibility is judged on content: each built file must equal the
        # committed one once line endings are normalised, and the committed
        # checksums must be the hashes of that normalised content.
        for name in (
            "README.md",
            "locked_housing_demo_2021_2025.csv",
            "question_data_manifest.json",
        ):
            assert _normalised(target / name) == _normalised(PACKAGE / name)
        committed = {
            line.split(None, 1)[1].strip(): line.split(None, 1)[0]
            for line in CHECKSUMS.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        built = {
            line.split(None, 1)[1].strip(): line.split(None, 1)[0]
            for line in (target / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        assert set(built) == set(committed)
        for relative, digest in committed.items():
            built_file = target / Path(relative).name
            assert hashlib.sha256(_normalised(built_file)).hexdigest() == digest, relative


def test_locked_question_dataset_has_exact_scope_and_quality() -> None:
    rows = _rows()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    assert len(rows) == 60
    assert rows[0]["month_start"] == "2021-01-01"
    assert rows[-1]["month_start"] == "2025-12-01"
    assert len({row["month_start"] for row in rows}) == 60
    assert manifest["quality"]["status"] == "pass"
    assert manifest["question_suite"]["locked_ids"] == ["Q01", "Q02", "Q20", "Q21"]
    assert manifest["question_coverage"]["Q20"]["status"] == "no_dataset_required"
    assert manifest["question_coverage"]["Q03"]["status"] == "gated"
    assert manifest["dataset"]["sha256"] == _sha256(DATASET)


def test_q01_q02_and_q21_derived_values_match_their_declared_formulas() -> None:
    rows = _rows()
    reference_cpi = Decimal(rows[-1]["cpi_2025_100"])

    rate_down = [row for row in rows if row["rate_decreased"] == "true"]
    exceptions = [
        row["month_start"][:7]
        for row in rows
        if row["rate_down_credit_not_increased"] == "true"
    ]
    assert len(rate_down) == 32
    assert exceptions == ["2021-02", "2021-05", "2023-12", "2024-01"]

    for row in rows:
        nominal = Decimal(row["housing_loans_total_try_million"])
        cpi = Decimal(row["cpi_2025_100"])
        expected_real = (nominal * reference_cpi / cpi).quantize(Decimal("0.01"))
        assert Decimal(row["housing_loans_real_2025_12_try_million"]) == expected_real

        total = Decimal(row["housing_sales_total_count"])
        mortgaged = Decimal(row["housing_sales_mortgaged_count"])
        expected_share = (mortgaged / total * Decimal("100")).quantize(
            Decimal("0.0001")
        )
        assert Decimal(row["mortgaged_sales_share_percent"]) == expected_share

    assert (
        rows[-1]["housing_loans_real_2025_12_try_million"]
        == rows[-1]["housing_loans_total_try_million"]
    )


def test_package_checksums_cover_every_versioned_payload() -> None:
    entries: dict[str, str] = {}
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        digest, relative_path = line.split(None, 1)
        entries[relative_path.strip()] = digest

    expected_paths = {
        "data/handoff/agent_questions_v1/README.md",
        "data/handoff/agent_questions_v1/locked_housing_demo_2021_2025.csv",
        "data/handoff/agent_questions_v1/question_data_manifest.json",
    }
    assert set(entries) == expected_paths
    for relative_path, digest in entries.items():
        assert _sha256(ROOT / relative_path) == digest
