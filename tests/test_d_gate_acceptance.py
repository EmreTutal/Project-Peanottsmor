"""Repository evidence for the inexpensive D01-D05 opening gates."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from pydantic import TypeAdapter

from peanottsmor.contracts import (
    ArtifactRef,
    DerivedColumn,
    ScriptRef,
    SeriesMeta,
    ToolName,
    VerificationReport,
)
from peanottsmor.ingestion.cli import parser


ROOT = Path(__file__).resolve().parents[1]


def test_d01_acceptance_record_matches_the_curated_table() -> None:
    config = json.loads(
        (ROOT / "config" / "metrics" / "housing_first_slice.json").read_text(
            encoding="utf-8"
        )
    )
    requested = config["requested_period"]
    expected_months = requested["expected_months"]
    record = json.loads(
        (ROOT / "docs" / "analysis" / "D01_BDDK_ACCEPTANCE.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["gate_id"] == "D01"
    assert record["status"] == "pass"
    assert record["series_id"] == "bddk.housing_loans.month_end"
    assert record["scope"]["verified_series_ids"] == [record["series_id"]]
    assert "bddk.housing_loans.total" in record["scope"]["not_verified_series_ids"]
    assert record["response_success"] is True
    assert record["row_count"] == record["unique_month_count"] == expected_months
    assert record["coverage"] == {
        "start": requested["start_month"],
        "end": requested["end_month"],
    }
    identity = record["tp_yp_total"]
    assert identity["checked_months"] == expected_months
    assert Decimal(identity["maximum_absolute_delta_try_million"]) <= Decimal(
        identity["rounding_tolerance_try_million"]
    )
    assert record["credential_recorded"] is False
    assert len(record["raw_sha256"]) == 64
    signed_counts = identity["signed_delta_counts"]
    assert sum(signed_counts.values()) == expected_months
    assert signed_counts["zero"] == max(signed_counts.values())
    assert signed_counts["minus_one"] > 0
    assert signed_counts["plus_one"] > 0
    assert identity["zero_is_mode"] is True
    assert identity["both_nonzero_signs_present"] is True
    assert identity["sign_balance_status"] == "pass"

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


def test_d01_q01_weekly_acceptance_proves_the_published_series() -> None:
    record = json.loads(
        (
            ROOT
            / "docs"
            / "analysis"
            / "D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json"
        ).read_text(encoding="utf-8")
    )
    config = json.loads(
        (ROOT / "config" / "metrics" / "housing_first_slice.json").read_text(
            encoding="utf-8"
        )
    )
    expected_months = config["requested_period"]["expected_months"]
    assert record["gate_id"] == "D01-Q01"
    assert record["status"] == "pass"
    assert record["series_id"] == "bddk.housing_loans.total"
    assert record["request"] == {
        "start_date": "2021-01-08",
        "end_date": "2026-06-26",
        "item_id": "5690",
        "item_label": "Krediler / a) Konut",
        "party": "10001",
        "party_label": "Sektör",
        "currency": "TL",
        "value_column": "Toplam",
    }
    weekly = record["weekly_reconciliation"]
    assert weekly["source_rows"] == weekly["packaged_rows"] == 286
    assert weekly["exact_matches_after_rounding"] == weekly["source_rows"]
    assert Decimal(weekly["maximum_pre_rounding_delta_try_million"]) <= Decimal(
        "0.005"
    )
    assert weekly["status"] == "pass"
    monthly = record["monthly_reconciliation"]
    assert monthly["expected_months"] == expected_months
    assert monthly["source_months"] == expected_months
    assert monthly["matches_bddk_monthly"] == expected_months
    assert monthly["matches_p0_monthly"] == expected_months
    assert monthly["status"] == "pass"
    assert len(record["raw_sha256"]) == 64
    assert record["credential_recorded"] is False

    checksums = {}
    with (ROOT / "data" / "handoff" / "day1" / "CHECKSUMS.sha256").open(
        encoding="utf-8"
    ) as handle:
        for line in handle:
            digest, path = line.strip().split(maxsplit=1)
            checksums[path] = digest
    assert record["curated_hashes"] == {
        "weekly_sha256": checksums[
            "data/handoff/day1/bddk_credit_stocks_weekly.csv"
        ],
        "monthly_sha256": checksums[
            "data/handoff/day1/bddk_credit_stocks_monthly.csv"
        ],
        "p0_sha256": checksums["data/handoff/day1/p0_monthly_dataset.csv"],
    }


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
    boundary = record["boundary_extension"]
    assert boundary["present"] is True
    assert boundary["overflow_observation_count"] == len(boundary["overflow_dates"])
    assert boundary["overflow_dates"] == ["2026-07-03"]
    assert all(date > record["request_period"]["end"] for date in boundary["overflow_dates"])
    assert boundary["monthly_reduction_policy"] == "calendar_month_mean"
    assert boundary["drop_after_requested_end_before_grouping"] is True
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

    gates = json.loads(
        (ROOT / "docs" / "analysis" / "D_GATE_STATUS.json").read_text(
            encoding="utf-8"
        )
    )["gates"]
    assert gates["D04"]["status"] == "waiting_external"
    assert gates["D04"]["scope"] == {
        "requested_start_month": config["requested_period"]["start_month"],
        "requested_end_month": config["requested_period"]["end_month"],
        "expected_months": config["requested_period"]["expected_months"],
        "evds_all_series_acceptance_defined": False,
    }


def test_d05_typed_contracts_expose_machine_readable_json_schemas() -> None:
    tool_name_schema = TypeAdapter(ToolName).json_schema()
    assert set(tool_name_schema["enum"]) == {
        "lakehouse",
        "web_search",
        "web_url",
        "anomaly",
        "causality",
        "change_detection",
        # Agentic loop (src/peanottsmor/agent/): the public name for applying
        # one registered operator to the active table. See `contracts/tool.py`.
        "compute",
    }
    contract_models = (
        ScriptRef,
        SeriesMeta,
        DerivedColumn,
        ArtifactRef,
        VerificationReport,
    )
    for model in contract_models:
        schema = model.model_json_schema()
        assert schema["type"] in {"object", "string"}
        assert schema.get("title")


def test_gate_status_does_not_claim_external_dependencies_are_closed() -> None:
    record = json.loads(
        (ROOT / "docs" / "analysis" / "D_GATE_STATUS.json").read_text(
            encoding="utf-8"
        )
    )
    gates = record["gates"]
    assert {gate: value["status"] for gate, value in gates.items()} == {
        "D01": "pass",
        "D02": "pass",
        "D03": "waiting_external",
        "D04": "waiting_external",
        "D05": "pass",
    }
    assert gates["D01"]["scope"]["verified_series_ids"] == [
        "bddk.housing_loans.month_end",
        "bddk.housing_loans.total"
    ]
    assert gates["D01"]["scope"]["not_verified_series_ids"] == []
    assert gates["D01"]["remaining_actions"] == []
    assert gates["D02"]["scope"]["boundary_extension_guard_recorded"] is True
