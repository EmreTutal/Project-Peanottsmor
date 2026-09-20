"""Tests for Lakehouse Governed Semantic Discovery (C2)."""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.contracts import CatalogStatus, Frequency, TrustLevel
from peanottsmor.lakehouse import (
    LakehouseError,
    discover_series,
    resolve_catalog_series,
)

ROOT = Path(__file__).resolve().parents[1]


class LakehouseDiscoveryTests(unittest.TestCase):
    def test_discover_exact_authoritative_series(self) -> None:
        result = discover_series(ROOT, "takipteki alacaklar")
        self.assertEqual(result.verdict, "exact")
        self.assertFalse(result.requires_confirmation)
        self.assertIsNotNone(result.selected_candidate)

        winner = result.selected_candidate
        self.assertEqual(winner.series_id, "bddk.nonperforming_loans.month_end")
        self.assertEqual(winner.source, "bddk")
        self.assertEqual(winner.origin, "catalog")
        self.assertIn(winner.trust_level, (TrustLevel.AUTHORITATIVE, TrustLevel.VERIFIED))
        self.assertEqual(winner.status, CatalogStatus.READY)
        self.assertTrue(len(winner.match_basis) > 0)
        self.assertTrue(len(winner.catalog_revision) > 0)

    def test_discover_with_source_filter(self) -> None:
        # Filter for EVDS only
        result = discover_series(ROOT, "konut faizi", source="evds")
        self.assertEqual(result.verdict, "exact")
        winner = result.selected_candidate
        self.assertEqual(winner.source, "evds")
        self.assertEqual(winner.series_id, "evds.housing_loan_rate")

        # Filtering BDDK for an EVDS-only term should find none
        result_bddk = discover_series(ROOT, "konut faizi", source="bddk")
        self.assertEqual(result_bddk.verdict, "none")

    def test_discover_with_frequency_filter(self) -> None:
        result = discover_series(ROOT, "toplam kredi", frequency=Frequency.MONTHLY)
        self.assertIn(result.verdict, ("exact", "ambiguous"))
        for c in result.candidates:
            self.assertEqual(c.frequency, Frequency.MONTHLY)

    def test_discover_unknown_query_returns_none(self) -> None:
        result = discover_series(ROOT, "mars kolonisi tarim rekoltesi")
        self.assertEqual(result.verdict, "none")
        self.assertEqual(len(result.candidates), 0)

    def test_discover_ambiguous_phrase(self) -> None:
        from unittest.mock import patch
        from peanottsmor.contracts import SeriesMeta, MeasureType

        s1 = SeriesMeta(
            series_id="mock.s1",
            source="bddk",
            source_series_code="S1",
            name_tr="Seri 1",
            aliases=["ortak seri adi"],
            frequency=Frequency.MONTHLY,
            measure_type=MeasureType.STOCK,
            unit="TRY",
            status=CatalogStatus.READY,
            catalog_revision="1.0",
        )
        s2 = SeriesMeta(
            series_id="mock.s2",
            source="bddk",
            source_series_code="S2",
            name_tr="Seri 2",
            aliases=["ortak seri adi"],
            frequency=Frequency.MONTHLY,
            measure_type=MeasureType.STOCK,
            unit="TRY",
            status=CatalogStatus.READY,
            catalog_revision="1.0",
        )
        with patch("peanottsmor.lakehouse.discovery.load_catalog", return_value=(s1, s2)):
            result = discover_series(ROOT, "ortak seri adi")
            self.assertEqual(result.verdict, "ambiguous")
            self.assertEqual(len(result.candidates), 2)

    def test_discover_inferred_trust_requires_confirmation(self) -> None:
        from unittest.mock import patch
        from peanottsmor.contracts import SeriesMeta, MeasureType

        s_inferred = SeriesMeta(
            series_id="mock.inferred",
            source="bddk",
            source_series_code="INF",
            name_tr="Tahmin Edilen Seri",
            aliases=["tahmin serisi"],
            frequency=Frequency.MONTHLY,
            measure_type=MeasureType.STOCK,
            unit="TRY",
            status=CatalogStatus.READY,
            trust=TrustLevel.INFERRED,
            catalog_revision="1.0",
        )
        with patch("peanottsmor.lakehouse.discovery.load_catalog", return_value=(s_inferred,)):
            result = discover_series(ROOT, "tahmin serisi")
            self.assertEqual(result.verdict, "exact")
            self.assertTrue(result.requires_confirmation)

    def test_discover_unknown_trust_is_blocked(self) -> None:
        from unittest.mock import patch
        from peanottsmor.contracts import SeriesMeta, MeasureType

        s_unknown = SeriesMeta(
            series_id="mock.unknown",
            source="bddk",
            source_series_code="UNK",
            name_tr="Bilinmeyen Seri",
            aliases=["bilinmeyen seri"],
            frequency=Frequency.MONTHLY,
            measure_type=MeasureType.STOCK,
            unit="TRY",
            status=CatalogStatus.READY,
            trust=TrustLevel.UNKNOWN,
            catalog_revision="1.0",
        )
        with patch("peanottsmor.lakehouse.discovery.load_catalog", return_value=(s_unknown,)):
            result = discover_series(ROOT, "bilinmeyen seri")
            self.assertEqual(result.verdict, "blocked")
    def test_resolve_catalog_series_success(self) -> None:
        from peanottsmor.lakehouse import (
            DiscoveryCandidate,
            DiscoveryResult,
            LakehouseError,
            discover_series,
            resolve_catalog_series,
        )
        res = resolve_catalog_series(ROOT, "takipteki alacaklar")
        self.assertEqual(res.matched_series_id, "bddk.nonperforming_loans.month_end")
        self.assertEqual(res.dataset_id, "full_v1.bddk_monthly")
        self.assertEqual(res.origin, "catalog")
        self.assertEqual(len(res.resolution_sha256), 64)

    def test_resolve_catalog_series_unregistered_fails(self) -> None:
        from peanottsmor.lakehouse import resolve_catalog_series
        with self.assertRaises(LakehouseError) as ctx:
            resolve_catalog_series(ROOT, "tamamen_uydurma_ve_olmayan_seri_123")
        self.assertEqual(ctx.exception.error_code, "series_not_registered")


if __name__ == "__main__":
    unittest.main()
