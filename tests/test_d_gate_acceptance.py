"""Repository evidence for the inexpensive D01-D05 opening gates."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from peanottsmor.ingestion.cli import parser


ROOT = Path(__file__).resolve().parents[1]


def test_d01_acceptance_record_matches_the_curated_table() -> None:
    record = json.loads(
        (ROOT / "docs" / "analysis" / "D01_BDDK_ACCEPTANCE.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["gate_id"] == "D01"
    assert record["status"] == "pass"
    assert record["response_success"] is True
    assert record["row_count"] == record["unique_month_count"] == 66
    assert record["coverage"] == {"start": "2021-01", "end": "2026-06"}
    identity = record["tp_yp_total"]
    assert identity["checked_months"] == 66
    assert Decimal(identity["maximum_absolute_delta_try_million"]) <= Decimal(
        identity["rounding_tolerance_try_million"]
    )
    assert record["credential_recorded"] is False
    assert len(record["raw_sha256"]) == 64

    with (
        ROOT
        / "data"
        / "handoff"
        / "agent_questions_full_v1"
        / "bddk_monthly.csv"
    ).open("r", encoding="utf-8-sig", newline="") as handle:
        curated = {
            row["month_start"][:7]: row["housing_loans_try_million"]
            for row in csv.DictReader(handle)
        }
    for anchor in record["anchor_comparisons"]:
        assert anchor["match"] is True
        assert Decimal(anchor["total"]) == Decimal(anchor["curated_total"])
        assert Decimal(anchor["curated_total"]) == Decimal(curated[anchor["month"]])


def test_d02_acceptance_record_proves_live_header_only_evds_access() -> None:
    record = json.loads(
        (ROOT / "docs" / "analysis" / "D02_EVDS_ACCEPTANCE.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["gate_id"] == "D02"
    assert record["status"] == "pass"
    assert record["series_code"] == "TP.KTF12"
    assert record["http_status"] == 200
    assert record["request_period"] == {
        "start": "2021-01-01",
        "end": "2026-06-30",
    }
    assert record["observed_period"]["start"] <= record["request_period"]["start"]
    assert record["observed_period"]["end"] >= record["request_period"]["end"]
    assert record["observation_count"] == record["unique_observation_count"]
    assert record["observation_count"] == record["nonempty_value_count"]
    assert record["credential_transport"] == "request_header"
    assert record["credential_in_url"] is False
    assert record["credential_recorded"] is False
    assert len(record["raw_sha256"]) == 64


def test_d03_records_measured_capabilities_without_claiming_unknown_limits() -> None:
    record = json.loads(
        (ROOT / "docs" / "analysis" / "D03_MIA_CAPABILITIES.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["gate_id"] == "D03"
    assert record["status"] == "provider_limits_pending"
    assert record["embedding"]["succeeded"] is True
    assert record["embedding"]["dimension"] == 4096
    assert record["vision"]["succeeded"] is True
    assert record["ocr"]["succeeded"] is True
    assert record["ocr"]["contains_layout_tokens"] is True
    assert record["concurrency"]["attempted"] == 2
    assert record["concurrency"]["succeeded"] == 2
    assert all(value is None for key, value in record["provider_limits"].items() if key.startswith("exact_"))
    assert record["secrets_recorded"] is False
    assert record["raw_model_outputs_recorded"] is False


def test_d04_data_window_is_consistent_across_config_and_cli_defaults() -> None:
    config = json.loads(
        (ROOT / "config" / "metrics" / "housing_first_slice.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["requested_period"] == {
        "start_month": "2021-01",
        "end_month": "2026-06",
        "expected_months": 66,
    }

    cli = parser()
    for command in ("bddk-monthly", "first-slice"):
        args = cli.parse_args([command])
        assert args.start == (2021, 1)
        assert args.end == (2026, 6)

    decision = (ROOT / "docs" / "analysis" / "D04_SCOPE_ACCEPTANCE.md").read_text(
        encoding="utf-8"
    )
    assert "2021-01–2026-06" in decision
    assert "dış yanıt bekliyor" in decision
    assert "Bekleniyor" in decision


def test_d05_contract_index_and_review_rules_are_present() -> None:
    contracts = (ROOT / "docs" / "SOZLESMELER.md").read_text(encoding="utf-8")
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    for required in (
        "ToolName",
        "ScriptRef",
        "SeriesMeta",
        "DerivedColumn",
        "ArtifactRef",
        "VerificationReport",
        "Params.model_json_schema",
    ):
        assert required in contracts

    assert "en az bir ekip arkadaşı" in contributing.lower()
    assert "farklı olmalıdır" in contributing
    assert "tests/test_mvp_recipes.py" in contributing
    assert "python -m pytest tests -q -p no:cacheprovider" in contributing


def test_gate_status_does_not_claim_external_dependencies_are_closed() -> None:
    status = (ROOT / "docs" / "D_GATE_STATUS.md").read_text(encoding="utf-8")
    assert "| D01 BDDK gerçek çekim | **PASS** |" in status
    assert "| D02 EVDS erişimi | **PASS** |" in status
    assert "| D03 MIA yetenekleri | **WAITING_EXTERNAL** |" in status
    assert "| D04 kapsam/pencere | **WAITING_EXTERNAL** |" in status
    assert "| D05 sözleşme/çalışma | **PASS** |" in status
