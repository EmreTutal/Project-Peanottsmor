from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs

from peanottsmor.ingestion.bddk import fetch_monthly_raw
from peanottsmor.ingestion.evds import build_series_url, fetch_series_raw
from peanottsmor.ingestion.http import HttpResponse


class IngestionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "data").mkdir()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_evds_url_uses_current_service_shape(self) -> None:
        url = build_series_url(
            base_url="https://evds3.tcmb.gov.tr/igmevdsms-dis",
            series=["TP.KTF12", "TP.KFE.TR"],
            start_date="01-08-2021",
            end_date="31-07-2026",
        )
        self.assertEqual(
            url,
            "https://evds3.tcmb.gov.tr/igmevdsms-dis/"
            "series=TP.KTF12-TP.KFE.TR&startDate=01-08-2021&"
            "endDate=31-07-2026&type=json",
        )

    def test_evds_key_never_enters_manifest(self) -> None:
        def fake_send(request, *, timeout_seconds):
            self.assertEqual(request.get_header("Key"), "very-secret")
            return HttpResponse(b'{"items":[]}', 200, "application/json", request.full_url)

        stored = fetch_series_raw(
            repo_root=self.root,
            dataset_id="housing_rate",
            series=["TP.KTF12"],
            start_date="01-08-2021",
            end_date="31-07-2026",
            api_key="very-secret",
            http_send=fake_send,
        )
        manifest_text = stored.manifest_path.read_text(encoding="utf-8")
        self.assertNotIn("very-secret", manifest_text)
        self.assertEqual(stored.raw_path.read_bytes(), b'{"items":[]}')

    def test_bddk_payload_and_manifest_row_count(self) -> None:
        payload = {
            "success": True,
            "Json": {"data": {"rows": [{"cell": ["Sektör", 2026, 7, 1, 2, 3]}]}},
        }

        def fake_send(request, *, timeout_seconds):
            form = parse_qs(request.data.decode("ascii"))
            self.assertEqual(form["kalemSutun"], ["1534"])
            self.assertEqual(form["taraf"], ["10001"])
            return HttpResponse(
                json.dumps(payload).encode(), 200, "application/json", request.full_url
            )

        stored = fetch_monthly_raw(
            repo_root=self.root,
            dataset_id="housing_credit_monthly",
            start_year=2026,
            start_month=7,
            end_year=2026,
            end_month=7,
            item_column="1534",
            http_send=fake_send,
        )
        manifest = json.loads(stored.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["response"]["validated_row_count"], 1)
        self.assertEqual(manifest["source"], "bddk")
        self.assertEqual(manifest["family"], "monthly")


if __name__ == "__main__":
    unittest.main()

