"""T01 source shapes: immutable Bronze, native Silver and restart-safe sync."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs

from peanottsmor.contracts import Frequency
from peanottsmor.ingestion.bddk import fetch_finturk_raw, fetch_weekly_raw
from peanottsmor.ingestion.cli import parser as cli_parser
from peanottsmor.ingestion.common import write_raw_and_manifest
from peanottsmor.ingestion.evds import sync_full_inventory
from peanottsmor.ingestion.http import HttpResponse
from peanottsmor.ingestion.sync import completed_chunk_keys, iter_month_chunks
from peanottsmor.lakehouse.adapters.bddk_adapter import BddkSourceAdapter
from peanottsmor.lakehouse.adapters.protocol import BronzeRef
from peanottsmor.normalization.materialize import (
    MedallionError,
    materialize_bddk_silver,
    materialize_bddk_weekly_silver,
    materialize_evds_silver,
    materialize_finturk_silver,
)
from peanottsmor.normalization.parsers import parse_finturk_report, parse_weekly_report
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS, parquet_rows


FIXTURES = Path(__file__).parent / "fixtures"
STARTED_AT = datetime(2026, 9, 21, tzinfo=timezone.utc)


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class T01SourceShapeTests(unittest.TestCase):
    def test_existing_and_extended_ingestion_cli_commands_are_available(self) -> None:
        parsed = [
            cli_parser().parse_args(["bddk-monthly"]),
            cli_parser().parse_args(["evds", "--dataset-id", "fixture", "--series", "TP.TEST", "--start", "01-01-2026", "--end", "02-01-2026"]),
            cli_parser().parse_args(["bddk-weekly", "--start", "2026-01-01", "--end", "2026-01-02"]),
            cli_parser().parse_args(["bddk-finturk", "--dataset-id", "fixture", "--table-id", "1", "--period", "2026-06"]),
            cli_parser().parse_args(["evds-inventory"]),
        ]
        self.assertEqual([item.command for item in parsed], ["bddk-monthly", "evds", "bddk-weekly", "bddk-finturk", "evds-inventory"])

    def test_weekly_and_finturk_keep_native_frequency_and_entity_dimensions(self) -> None:
        weekly = parse_weekly_report(
            content=fixture("bddk_weekly_sample.html"),
            ingest_id="20260921T000000Z_weekly01",
            snapshot_id="bronze:weekly",
            series_id="bddk.total_credit.weekly",
            unit="million_try",
            item_column="5687",
        )
        self.assertEqual(weekly[0].frequency, Frequency.WEEKLY)
        self.assertEqual((weekly[0].period_start, weekly[0].period_end), ("2025-12-28", "2026-01-03"))
        self.assertEqual(weekly[0].value, 1234.5)

        finturk = parse_finturk_report(
            content=fixture("bddk_finturk_sample.json"),
            ingest_id="20260921T000000Z_finturk1",
            snapshot_id="bronze:finturk",
            series_id="bddk.finturk.credits.quarterly",
            unit="thousand_try",
            table_id="1",
            value_column="toplam_nakdi_krediler",
        )
        self.assertEqual(finturk[0].frequency, Frequency.QUARTERLY)
        self.assertEqual((finturk[0].period_start, finturk[0].period_end), ("2026-04-01", "2026-06-30"))
        self.assertEqual(finturk[0].dimensions["entity"], "HEPSİ")
        self.assertEqual(finturk[0].dimensions["entity_kind"], "aggregate")
        self.assertEqual(finturk[1].dimensions["entity_key"], "ankara")
        self.assertEqual(finturk[1].dimensions["entity_kind"], "province")


class T01RawIngestionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_weekly_token_is_sent_but_never_persisted(self) -> None:
        calls: list[str] = []

        def fake_send(request, *, timeout_seconds):
            calls.append(request.get_method())
            if request.get_method() == "GET":
                return HttpResponse(
                    b'<input value="short-lived-token" name="__RequestVerificationToken" type="hidden">',
                    200,
                    "text/html",
                    request.full_url,
                )
            form = parse_qs(request.data.decode("utf-8"))
            self.assertEqual(form["__RequestVerificationToken"], ["short-lived-token"])
            self.assertEqual(form["BaslangicTarihi"], ["03.01.2026"])
            return HttpResponse(fixture("bddk_weekly_sample.html"), 200, "text/html", request.full_url)

        stored = fetch_weekly_raw(
            repo_root=self.root,
            dataset_id="bddk_weekly_fixture",
            start_date="2026-01-03",
            end_date="2026-01-10",
            item_column="5687",
            http_send=fake_send,
            chunk_key="2026-01-03_2026-01-10",
        )
        manifest_text = stored.manifest_path.read_text(encoding="utf-8")
        self.assertEqual(calls, ["GET", "POST"])
        self.assertNotIn("short-lived-token", manifest_text)
        self.assertEqual(json.loads(manifest_text)["family"], "weekly")

    def test_finturk_request_keeps_city_filter_and_raw_family(self) -> None:
        def fake_send(request, *, timeout_seconds):
            form = parse_qs(request.data.decode("utf-8"))
            self.assertEqual(form["tabloNo"], ["1"])
            self.assertEqual(form["sehirList[0]"], ["HEPSİ"])
            return HttpResponse(fixture("bddk_finturk_sample.json"), 200, "application/json", request.full_url)

        stored = fetch_finturk_raw(
            repo_root=self.root,
            dataset_id="bddk_finturk_fixture",
            table_id="1",
            period="2026-06",
            http_send=fake_send,
        )
        manifest = json.loads(stored.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["family"], "finturk")
        self.assertEqual(stored.raw_path.relative_to(self.root.resolve()).parts[:3], ("data", "raw", "bddk"))

    def test_inventory_sync_resumes_completed_group_chunks_without_api_key_in_manifest(self) -> None:
        calls: list[str] = []

        def fake_send(request, *, timeout_seconds):
            self.assertEqual(request.get_header("Key"), "not-in-manifest")
            calls.append(request.full_url)
            if "/datagroups/" in request.full_url:
                content = b'{"items":[{"DATAGROUP_CODE":"bie_test"}]}'
            else:
                self.assertIn("code=bie_test", request.full_url)
                content = b'{"items":[{"SERIE_CODE":"TP.TEST","SERIE_NAME":"Fixture"}]}'
            return HttpResponse(content, 200, "application/json", request.full_url)

        first = sync_full_inventory(
            repo_root=self.root,
            dataset_id="evds_inventory_fixture",
            api_key="not-in-manifest",
            http_send=fake_send,
        )
        second = sync_full_inventory(
            repo_root=self.root,
            dataset_id="evds_inventory_fixture",
            api_key="not-in-manifest",
            http_send=fake_send,
        )
        manifests = list((self.root / "data" / "manifests" / "ingestion").glob("*.json"))
        self.assertEqual(first.data_group_codes, ("bie_test",))
        self.assertEqual(first.series[0].code, "TP.TEST")
        self.assertEqual(len(first.pages), 2)
        self.assertEqual(second.pages, ())
        self.assertEqual(second.series[0].title, "Fixture")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("not-in-manifest" not in path.read_text(encoding="utf-8") for path in manifests))

    def test_inventory_sync_reads_explicitly_paginated_series_lists(self) -> None:
        def fake_send(request, *, timeout_seconds):
            if "/datagroups/" in request.full_url:
                content = b'{"items":[{"DATAGROUP_CODE":"bie_page"}]}'
            elif "page=1" in request.full_url:
                content = b'{"totalCount":2,"items":[{"SERIE_CODE":"TP.PAGE1"}]}'
            elif "page=2" in request.full_url:
                content = b'{"totalCount":2,"items":[{"SERIE_CODE":"TP.PAGE2"}]}'
            else:
                self.fail(f"Beklenmeyen envanter URL'si: {request.full_url}")
            return HttpResponse(content, 200, "application/json", request.full_url)

        result = sync_full_inventory(
            repo_root=self.root,
            dataset_id="evds_inventory_pages",
            api_key="fixture-key",
            page_size=1,
            http_send=fake_send,
        )
        self.assertEqual([item.code for item in result.series], ["TP.PAGE1", "TP.PAGE2"])
        self.assertEqual(len(result.pages), 3)

    def test_completed_month_chunk_is_discovered_only_from_complete_manifest(self) -> None:
        raw = b'{"success":true,"Json":{"data":{"rows":[{"cell":["S",2026,1,1]}]}}}'
        write_raw_and_manifest(
            repo_root=self.root,
            source="bddk",
            family="monthly",
            dataset_id="resume_fixture",
            content=raw,
            extension=".json",
            request_record={"parameters": {"chunk_key": "2026-01_2026-01"}},
            response_record={},
            started_at=STARTED_AT,
            ingest_id="20260921T000000Z_resume01",
        )
        chunks = list(iter_month_chunks(2026, 1, 2026, 2, months_per_chunk=1))
        completed = completed_chunk_keys(
            self.root, source="bddk", family="monthly", dataset_id="resume_fixture"
        )
        self.assertEqual(completed, {"2026-01_2026-01"})
        self.assertEqual([chunk.key for chunk in chunks if chunk.key not in completed], ["2026-02_2026-02"])


class T01MedallionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _bronze(self, *, ingest_id: str, source: str, family: str | None, content: bytes) -> None:
        write_raw_and_manifest(
            repo_root=self.root,
            source=source,
            family=family,
            dataset_id=f"fixture_{ingest_id[-4:]}",
            content=content,
            extension=".json" if family != "weekly" else ".html",
            request_record={"url": "https://fixture.invalid", "parameters": {}},
            response_record={},
            started_at=STARTED_AT,
            ingest_id=ingest_id,
        )

    def test_all_required_source_fixtures_materialize_deterministically(self) -> None:
        monthly_id = "20260921T000000Z_monthly1"
        weekly_id = "20260921T000000Z_weekly01"
        finturk_id = "20260921T000000Z_finturk1"
        self._bronze(ingest_id=monthly_id, source="bddk", family="monthly", content=fixture("bddk_monthly_sample.json"))
        self._bronze(ingest_id=weekly_id, source="bddk", family="weekly", content=fixture("bddk_weekly_sample.html"))
        self._bronze(ingest_id=finturk_id, source="bddk", family="finturk", content=fixture("bddk_finturk_sample.json"))

        monthly = materialize_bddk_silver(self.root, monthly_id, series_id="bddk.monthly", unit="million_try")
        same_monthly = materialize_bddk_silver(self.root, monthly_id, series_id="bddk.monthly", unit="million_try")
        weekly = materialize_bddk_weekly_silver(self.root, weekly_id, series_id="bddk.weekly", unit="million_try", item_column="5687")
        finturk = materialize_finturk_silver(
            self.root,
            finturk_id,
            series_id="bddk.finturk",
            unit="thousand_try",
            table_id="1",
            value_column="toplam_nakdi_krediler",
        )
        self.assertEqual(monthly.observations_sha256, same_monthly.observations_sha256)
        self.assertEqual(weekly.manifest["native_frequency"], "weekly")
        self.assertEqual(finturk.manifest["native_frequency"], "quarterly")
        # Silver is Parquet; the panel's entity keys are typed `dim_<name>` columns.
        _, rows = parquet_rows(finturk.directory / SILVER_OBSERVATIONS)
        self.assertEqual(rows[0]["dim_entity"], "HEPSİ")
        self.assertEqual(rows[0]["dim_entity_kind"], "aggregate")

        for ingest_id, code, frequency, name in (
            ("20260921T000000Z_evdsday1", "TP.DK.USD.A.YTL", Frequency.DAILY, "evds_daily_sample.json"),
            ("20260921T000000Z_evdsweek", "TP.KTF12", Frequency.WEEKLY, "evds_weekly_sample.json"),
            ("20260921T000000Z_evdsmonth", "TP.KFE.TR", Frequency.MONTHLY, "evds_monthly_sample.json"),
        ):
            self._bronze(ingest_id=ingest_id, source="evds", family=None, content=fixture(name))
            silver = materialize_evds_silver(
                self.root,
                ingest_id,
                series_id=f"evds.{frequency.value}",
                series_code=code,
                unit="unit",
                frequency=frequency,
            )
            self.assertEqual(silver.manifest["native_frequency"], frequency.value)

    def test_malformed_weekly_bronze_is_quarantined_not_published(self) -> None:
        ingest_id = "20260921T000000Z_badweek1"
        self._bronze(ingest_id=ingest_id, source="bddk", family="weekly", content=b"<html>wrong table</html>")
        with self.assertRaises(MedallionError) as caught:
            materialize_bddk_weekly_silver(
                self.root, ingest_id, series_id="bddk.weekly", unit="million_try", item_column="5687"
            )
        self.assertEqual(caught.exception.error_code, "parse_failed")
        self.assertTrue((self.root / "data" / "quarantine" / "bddk" / ingest_id / "silver.json").is_file())
        self.assertFalse((self.root / "data" / "normalized" / "bddk" / ingest_id).exists())

    def test_bddk_adapter_normalizes_weekly_and_finturk_by_report_family(self) -> None:
        adapter = BddkSourceAdapter()
        weekly_id = "20260921T000000Z_adaptweek"
        finturk_id = "20260921T000000Z_adaptfint"
        self._bronze(ingest_id=weekly_id, source="bddk", family="weekly", content=fixture("bddk_weekly_sample.html"))
        self._bronze(ingest_id=finturk_id, source="bddk", family="finturk", content=fixture("bddk_finturk_sample.json"))

        def bronze_ref(ingest_id: str, frequency: Frequency, dimensions: dict[str, str]) -> BronzeRef:
            raw_path = next((self.root / "data" / "raw" / "bddk").glob(f"**/{ingest_id}/*"))
            content = raw_path.read_bytes()
            return BronzeRef(
                ingest_id=ingest_id,
                dataset_id=f"fixture_{ingest_id[-4:]}",
                raw_sha256=hashlib.sha256(content).hexdigest(),
                raw_path=raw_path.resolve().relative_to(self.root.resolve()).as_posix(),
                manifest_path=f"data/manifests/ingestion/{ingest_id}.json",
                size_bytes=len(content),
                fetched_at="",
                request_url="https://fixture.invalid",
                series_id=f"bddk.{frequency.value}",
                series_code="1",
                unit="unit",
                frequency=frequency,
                dimensions=dimensions,
            )

        weekly = adapter.normalize(
            self.root,
            bronze_ref(
                weekly_id,
                Frequency.WEEKLY,
                {"family": "weekly", "item_column": "5687", "party": "10001", "currency": "TOPLAM"},
            ),
        )
        finturk = adapter.normalize(
            self.root,
            bronze_ref(
                finturk_id,
                Frequency.QUARTERLY,
                {"family": "finturk", "table_id": "1", "value_column": "toplam_nakdi_krediler"},
            ),
        )
        self.assertEqual(weekly.frequency, Frequency.WEEKLY)
        self.assertEqual(finturk.frequency, Frequency.QUARTERLY)


class T01CoverageConfigTests(unittest.TestCase):
    def _coverage(self) -> dict:
        path = Path(__file__).parents[1] / "config" / "data" / "coverage.v1.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_coverage_separates_fixture_validation_from_live_coverage(self) -> None:
        coverage = self._coverage()
        self.assertEqual(coverage["target_window"]["target_month_count"], 66)
        allowed = {"fixture_validated", "not_run_live", *coverage["status_values"]}
        for item in coverage["sources"]:
            with self.subTest(family=item["family"]):
                self.assertLessEqual(set(item["status"].values()), allowed)
                live = item["status"]["downloaded"].startswith("live_")
                # A live claim names the report it was measured from and the
                # window actually observed; a fixture-only source claims neither.
                self.assertEqual(item["real_published_window"] is not None, live)
                self.assertEqual(bool(item.get("measured", {}).get("report")), live)
                ready = item.get("measured", {}).get("catalog_ready_series", 0)
                if item["status"]["analysis_ready"] == "not_admitted":
                    self.assertEqual(ready, 0)
                if item["status"]["analysis_ready"].startswith("live_"):
                    self.assertGreater(ready, 0)

    def test_priority_demo_series_are_registered(self) -> None:
        from peanottsmor.catalog import load_catalog

        registered = {item.series_id for item in load_catalog(Path(__file__).parents[1])}
        coverage = self._coverage()
        self.assertLessEqual(set(coverage["priority_demo_series"]), registered)
        self.assertLessEqual({gap["available"] for gap in coverage["priority_demo_gaps"]}, registered)


if __name__ == "__main__":
    unittest.main()
