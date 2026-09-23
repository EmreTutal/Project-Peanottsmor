"""Classify BDDK inventory rows with source semantics and boundary probes.

Metadata rules provide the semantic decision.  Numeric probes are deliberately
limited to validating the annual reset expected for monthly income-statement
flows; a price or balance drop is never treated as proof of cumulation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import urlencode
from urllib.request import Request

from .bddk_inventory import MONTHLY_URL
from .common import default_repo_root, repo_root_type
from .http import HttpResponse, send


REPORT_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"
RULES_PATH = Path("config") / "catalog" / "bddk_semantic_rules.v1.json"
INVENTORY_PATH = Path("data") / "catalog" / "bddk_source_inventory.csv"
OUTPUT_PATH = Path("data") / "catalog" / "bddk_source_classification.csv"
MANIFEST_PATH = Path("data") / "catalog" / "bddk_source_classification_manifest.json"
RAW_ROOT = Path("data") / "raw" / "bddk" / "classification"

CLASSIFICATION_COLUMNS = (
    "classification_revision",
    "semantic_rule_id",
    "classification_confidence",
    "classification_evidence",
    "probe_status",
    "probe_evidence",
)


class ClassificationError(RuntimeError):
    """Classification inputs or a source probe failed validation."""


@dataclass(frozen=True)
class SemanticDecision:
    measure_type: str
    cumulation: str
    reset_frequency: str
    requires_prior_period: str
    unit: str
    review_status: str
    rule_id: str
    confidence: str
    evidence: str


@dataclass(frozen=True)
class ClassificationSnapshot:
    snapshot_id: str
    output_path: Path
    manifest_path: Path
    raw_directory: Path
    row_count: int
    review_status_counts: dict[str, int]
    probe_status_counts: dict[str, int]


def load_rules(path: Path) -> dict[str, object]:
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClassificationError(f"BDDK semantic rule file could not be read: {path}") from exc
    required = {"classification_revision", "authoritative_metadata_url", "probe", "monthly", "weekly", "finturk"}
    missing = sorted(required - set(rules)) if isinstance(rules, dict) else sorted(required)
    if missing:
        raise ClassificationError(f"BDDK semantic rule fields missing: {', '.join(missing)}")
    return rules


def _contains_term(value: str, terms: Sequence[str]) -> bool:
    folded = value.casefold()
    return any(term.casefold() in folded for term in terms)


def _ratio_unit(item_name: str) -> str:
    folded = item_name.casefold()
    if "(gün)" in folded:
        return "day"
    if "(bin tl)" in folded:
        return "TRY_thousand"
    if "(kişi)" in folded:
        return "person"
    return "percent"


def classify_row(row: Mapping[str, str], rules: Mapping[str, object]) -> SemanticDecision | None:
    """Return a rule-backed proposal; dimensions keep their existing metadata."""

    if row.get("item_role") != "metric":
        return None
    family = row.get("source_family", "")
    table = row.get("table_name", "")
    item_name = row.get("item_name", "")
    item_code = row.get("item_code", "")
    metadata_url = str(rules["authoritative_metadata_url"])

    if family == "monthly":
        monthly = rules["monthly"]
        assert isinstance(monthly, dict)
        ratio_tables = set(monthly["ratio_tables"])
        ratio_terms = list(monthly["ratio_name_terms"])
        if table in ratio_tables or _contains_term(item_name, ratio_terms):
            return SemanticDecision(
                "ratio", "none", "none", "false", _ratio_unit(item_name), "reviewed",
                "monthly.ratio", "authoritative",
                f"Official table/item semantics identify a ratio; {metadata_url}",
            )
        if table in set(monthly["year_to_date_flow_tables"]):
            return SemanticDecision(
                "flow", "year_to_date", "yearly", "false", "TRY_million", "needs_review",
                "monthly.income_statement_ytd", "probe_required",
                f"Income-statement flow; annual reset must be confirmed by two boundary probes; {metadata_url}",
            )
        if table in set(monthly["stock_tables"]):
            if table in set(monthly["count_tables"]):
                unit = "count"
            elif table in set(monthly["thousand_try_tables"]):
                unit = "TRY_thousand"
            else:
                unit = "TRY_million"
            return SemanticDecision(
                "stock", "none", "none", "false", unit, "reviewed",
                "monthly.period_end_stock", "authoritative",
                f"Official table family describes a period-end balance/position/count; {metadata_url}",
            )

    if family == "weekly":
        weekly = rules["weekly"]
        assert isinstance(weekly, dict)
        if table in set(weekly["stock_tables"]):
            return SemanticDecision(
                "stock", "none", "none", "false", "TRY_million", "reviewed",
                "weekly.period_end_stock", "authoritative",
                "Weekly bulletin balance/position table; values are snapshots, not additive flows",
            )

    if family == "finturk":
        finturk = rules["finturk"]
        assert isinstance(finturk, dict)
        table_code = row.get("table_code", "")
        if table_code in set(finturk["stock_table_codes"]):
            return SemanticDecision(
                "stock", "none", "none", "false", "TRY_thousand", "reviewed",
                "finturk.period_end_stock", "authoritative",
                "FinTurk quarterly credit/deposit position table",
            )
        if table_code in set(finturk["ratio_table_codes"]):
            return SemanticDecision(
                "ratio", "none", "none", "false", "percent", "reviewed",
                "finturk.ratio", "authoritative", "FinTurk ratio table",
            )
        if table_code == str(finturk["mixed_table_code"]):
            if item_code in set(finturk["mixed_stock_item_codes"]):
                return SemanticDecision(
                    "stock", "none", "none", "false", "count", "reviewed",
                    "finturk.branch_count", "authoritative", "Quarter-end domestic branch count",
                )
            mixed_units = finturk["mixed_ratio_item_units"]
            assert isinstance(mixed_units, dict)
            if item_code in mixed_units:
                return SemanticDecision(
                    "ratio", "none", "none", "false", str(mixed_units[item_code]), "reviewed",
                    "finturk.per_capita_or_per_branch", "authoritative",
                    "FinTurk per-capita/per-branch derived measure",
                )
    return SemanticDecision(
        "unknown", "unknown", "unknown", "unknown", row.get("unit", "unknown"), "needs_review",
        "unmatched", "none", "No reviewed semantic rule matches this item",
    )


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text or text.casefold() in {"null", "none", "nan", "-"}:
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        result = float(text)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def parse_monthly_probe(payload: bytes | Mapping[str, object]) -> dict[str, dict[str, float]]:
    """Extract target-period numeric columns from one official report response."""

    try:
        parsed = json.loads(payload) if isinstance(payload, bytes) else dict(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClassificationError("Monthly probe is not valid JSON") from exc
    if parsed.get("success") is not True:
        raise ClassificationError(f"Monthly probe failed: {parsed.get('error', 'unknown error')}")
    body = parsed.get("Json")
    if not isinstance(body, dict):
        raise ClassificationError("Monthly probe has no Json object")
    names = body.get("colNames")
    data = body.get("data")
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(names, list) or not isinstance(rows, list):
        raise ClassificationError("Monthly probe has no column/row schema")
    output: dict[str, dict[str, float]] = {}
    for record in rows:
        cells = record.get("cell") if isinstance(record, dict) else None
        if not isinstance(cells, list) or len(cells) != len(names) or len(cells) < 4:
            continue
        try:
            period = f"{int(cells[1]):04d}-{int(cells[2]):02d}"
        except (TypeError, ValueError):
            continue
        values: dict[str, float] = {}
        for index in range(3, len(cells)):
            label = str(names[index])
            if label.casefold() in {"sira", "sıra"}:
                continue
            numeric = _number(cells[index])
            if numeric is not None:
                values[label] = numeric
        if values:
            output[period] = values
    return output


def evaluate_boundary_probe(
    observations: Mapping[str, Mapping[str, float]],
    *,
    max_ratio: float,
    required_transitions: int,
) -> tuple[str, str]:
    """Evaluate repeated annual resets without inferring semantics from them."""

    transitions = (("2024-12", "2025-01", "2025-02"), ("2025-12", "2026-01", "2026-02"))
    evidence: list[dict[str, object]] = []
    support = 0
    usable = 0
    for december, january, february in transitions:
        shared = set(observations.get(december, {})) & set(observations.get(january, {})) & set(observations.get(february, {}))
        preferred = next((name for name in ("Toplam", "Rasyo", "Adet") if name in shared), None)
        column = preferred or (sorted(shared)[0] if shared else None)
        if column is None:
            evidence.append({"transition": f"{december}/{january}", "status": "missing"})
            continue
        dec_value = observations[december][column]
        jan_value = observations[january][column]
        feb_value = observations[february][column]
        if abs(dec_value) < 1e-12:
            evidence.append({"transition": f"{december}/{january}", "column": column, "status": "zero_december"})
            continue
        ratio = abs(jan_value) / abs(dec_value)
        reset = ratio <= max_ratio
        usable += 1
        support += int(reset)
        evidence.append(
            {
                "transition": f"{december}/{january}/{february}",
                "column": column,
                "december": dec_value,
                "january": jan_value,
                "february": feb_value,
                "january_to_december_abs_ratio": round(ratio, 6),
                "reset_signal": reset,
            }
        )
    if usable < required_transitions:
        status = "insufficient_data"
    elif support >= required_transitions:
        status = "supports_yearly_reset"
    else:
        status = "does_not_support_yearly_reset"
    return status, json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))


def _request_for(row: Mapping[str, str]) -> Request:
    current_code = row["item_code"].split(",", 1)[0].strip()
    if not current_code.isdigit():
        raise ClassificationError(f"Monthly item code is not numeric: {row['item_code']}")
    form = {
        "baslangicYil": "2024", "baslangicAy": "12", "bitisYil": "2026", "bitisAy": "2",
        "periyot": "1", "paraBirimi": "TL", "taraf": "10001", "kalemSutun": current_code,
        "gosterimTuru": "grid",
    }
    return Request(
        REPORT_URL,
        data=urlencode(form).encode("ascii"),
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+semantic-classification)",
        },
    )


def fetch_monthly_probes(
    rows: Sequence[Mapping[str, str]],
    *,
    inventory_ids: set[str] | None = None,
    workers: int = 4,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
) -> dict[str, bytes]:
    if not 1 <= workers <= 8:
        raise ValueError("Probe worker count must be between 1 and 8")
    targets = [
        row
        for row in rows
        if row.get("source_family") == "monthly"
        and row.get("item_role") == "metric"
        and (inventory_ids is None or row.get("inventory_id") in inventory_ids)
    ]

    def fetch(row: Mapping[str, str]) -> tuple[str, bytes]:
        request = _request_for(row)
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = http_send(request, timeout_seconds=timeout_seconds)
                if response.status != 200:
                    raise ClassificationError(f"Monthly probe HTTP {response.status}")
                parse_monthly_probe(response.content)
                return row["inventory_id"], response.content
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
        raise ClassificationError(f"Monthly probe failed for {row['inventory_id']}: {last_error}") from last_error

    responses: dict[str, bytes] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, row): row for row in targets}
        for future in as_completed(futures):
            inventory_id, content = future.result()
            responses[inventory_id] = content
    return responses


def apply_classification(
    rows: Sequence[Mapping[str, str]],
    rules: Mapping[str, object],
    probes: Mapping[str, bytes | Mapping[str, object]],
) -> list[dict[str, str]]:
    probe_rule = rules["probe"]
    assert isinstance(probe_rule, dict)
    output: list[dict[str, str]] = []
    for source in rows:
        row = dict(source)
        decision = classify_row(row, rules)
        if decision is None:
            row.update({column: "not_applicable" for column in CLASSIFICATION_COLUMNS})
            output.append(row)
            continue
        probe_status = "not_applicable"
        probe_evidence = "[]"
        payload = probes.get(row["inventory_id"])
        if row["source_family"] == "monthly" and payload is not None:
            observations = parse_monthly_probe(payload)
            probe_status, probe_evidence = evaluate_boundary_probe(
                observations,
                max_ratio=float(probe_rule["yearly_reset_max_january_to_december_ratio"]),
                required_transitions=int(probe_rule["required_supporting_transitions"]),
            )
        review_status = decision.review_status
        notes = row.get("notes", "")
        if decision.cumulation == "year_to_date":
            if probe_status == "supports_yearly_reset":
                review_status = "reviewed"
            else:
                review_status = "needs_review"
                reason = f"YTD candidate probe result: {probe_status}"
                notes = f"{notes}; {reason}".strip("; ")
        row.update(
            {
                "measure_type": decision.measure_type,
                "cumulation": decision.cumulation,
                "reset_frequency": decision.reset_frequency,
                "requires_prior_period": decision.requires_prior_period,
                "unit": decision.unit,
                "review_status": review_status,
                "notes": notes,
                "classification_revision": str(rules["classification_revision"]),
                "semantic_rule_id": decision.rule_id,
                "classification_confidence": decision.confidence,
                "classification_evidence": decision.evidence,
                "probe_status": probe_status,
                "probe_evidence": probe_evidence,
            }
        )
        output.append(row)
    return output


def _csv_bytes(rows: Sequence[Mapping[str, str]]) -> bytes:
    if not rows:
        raise ClassificationError("BDDK classification input is empty")
    fieldnames = list(rows[0])
    for column in CLASSIFICATION_COLUMNS:
        if column not in fieldnames:
            fieldnames.append(column)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def classify_bddk_inventory(
    repo_root: Path,
    *,
    workers: int = 4,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    raw_probe_path: Path | None = None,
    generated_at: datetime | None = None,
) -> ClassificationSnapshot:
    repo_root = repo_root.resolve()
    inventory_path = repo_root / INVENTORY_PATH
    rules_path = repo_root / RULES_PATH
    inventory_bytes = inventory_path.read_bytes()
    rules_bytes = rules_path.read_bytes()
    with io.StringIO(inventory_bytes.decode("utf-8")) as handle:
        rows = list(csv.DictReader(handle))
    rules = load_rules(rules_path)
    probe_targets = {
        row["inventory_id"]
        for row in rows
        if (decision := classify_row(row, rules)) is not None
        and decision.cumulation == "year_to_date"
    }
    probe_hashes: dict[str, str] = {}
    if raw_probe_path is None:
        probes = fetch_monthly_probes(
            rows,
            inventory_ids=probe_targets,
            workers=workers,
            timeout_seconds=timeout_seconds,
            http_send=http_send,
        )
        probe_hashes = {
            inventory_id: hashlib.sha256(payload).hexdigest()
            for inventory_id, payload in probes.items()
        }
    else:
        try:
            records = json.loads(raw_probe_path.read_text(encoding="utf-8"))
            probes = {
                str(record["inventory_id"]): json.dumps(record["response"], ensure_ascii=False).encode("utf-8")
                for record in records
            }
            probe_hashes = {
                str(record["inventory_id"]): str(record["response_sha256"])
                for record in records
            }
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ClassificationError(f"Raw probe snapshot could not be reused: {raw_probe_path}") from exc
        missing = sorted(probe_targets - set(probes))
        if missing:
            raise ClassificationError(f"Raw probe snapshot misses {len(missing)} YTD candidates; first: {missing[0]}")
    classified = apply_classification(rows, rules, probes)

    raw_records = []
    for row in rows:
        payload = probes.get(row["inventory_id"])
        if payload is not None:
            raw_records.append(
                {
                    "inventory_id": row["inventory_id"],
                    "item_code": row["item_code"],
                    "response_sha256": probe_hashes[row["inventory_id"]],
                    "response": json.loads(payload),
                }
            )
    raw_bytes = (json.dumps(raw_records, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    digest = hashlib.sha256(inventory_bytes + b"\0" + rules_bytes + b"\0" + raw_bytes).hexdigest()
    snapshot_id = f"bddk_classification_{digest[:16]}"
    raw_directory = repo_root / RAW_ROOT / snapshot_id
    raw_directory.mkdir(parents=True, exist_ok=True)
    raw_path = raw_directory / "monthly_boundary_probes.json"
    if raw_path.exists() and raw_path.read_bytes() != raw_bytes:
        raise ClassificationError("Classification snapshot id collided with different raw bytes")
    if not raw_path.exists():
        raw_path.write_bytes(raw_bytes)

    output_bytes = _csv_bytes(classified)
    review_counts = {
        status: sum(row["review_status"] == status for row in classified)
        for status in sorted({row["review_status"] for row in classified})
    }
    probe_counts = {
        status: sum(row["probe_status"] == status for row in classified)
        for status in sorted({row["probe_status"] for row in classified})
    }
    manifest = {
        "schema_version": "1.0",
        "snapshot_id": snapshot_id,
        "classification_revision": rules["classification_revision"],
        "generated_at_utc": (generated_at or datetime.now(timezone.utc)).isoformat(),
        "source_inventory": {"path": INVENTORY_PATH.as_posix(), "sha256": hashlib.sha256(inventory_bytes).hexdigest()},
        "rules": {"path": RULES_PATH.as_posix(), "sha256": hashlib.sha256(rules_bytes).hexdigest()},
        "probe_scope": {
            "source_url": REPORT_URL,
            "landing_page_url": MONTHLY_URL,
            "periods": rules["probe"]["periods"],
            "party": "10001",
            "currency": "TL",
            "monthly_item_count": len(probes),
        },
        "raw_probe": {"path": raw_path.relative_to(repo_root).as_posix(), "sha256": hashlib.sha256(raw_bytes).hexdigest()},
        "output": {"path": OUTPUT_PATH.as_posix(), "sha256": hashlib.sha256(output_bytes).hexdigest()},
        "row_count": len(classified),
        "review_status_counts": review_counts,
        "probe_status_counts": probe_counts,
    }
    output_path = repo_root / OUTPUT_PATH
    manifest_path = repo_root / MANIFEST_PATH
    _replace(output_path, output_bytes)
    _replace(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return ClassificationSnapshot(snapshot_id, output_path, manifest_path, raw_directory, len(classified), review_counts, probe_counts)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Classify BDDK inventory semantics and validate annual resets")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--reuse-raw-probes", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = classify_bddk_inventory(
            args.repo_root,
            workers=args.workers,
            timeout_seconds=args.timeout,
            raw_probe_path=args.reuse_raw_probes,
        )
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps({
        "snapshot_id": result.snapshot_id,
        "row_count": result.row_count,
        "review_status_counts": result.review_status_counts,
        "probe_status_counts": result.probe_status_counts,
        "output_path": str(result.output_path),
        "manifest_path": str(result.manifest_path),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
