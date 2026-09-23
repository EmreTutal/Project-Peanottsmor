"""Binding a phrase to a series, and refusing when it cannot be done safely.

The failure this guards against is not "we could not find the series". It is
finding one that is real, authoritative and wrong for the question — the case
the registry already documents, where `evds.consumer_loans_and_cards.total`
would answer a consumer-loans question with a figure that silently includes
credit card balances. Everything here exists to make that answer impossible to
publish and, separately, to make the refusal say why.

So the tests come in three groups: the loader refuses to soften a reviewed
status, the resolver keeps `blocked` distinct from `none` and never breaks a
tie on its own, and the verifier actually goes red when a rejected series
reaches a result.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import CatalogError, fold, load_catalog, resolve_series
from peanottsmor.catalog.acquired import SERIES_REGISTRY_NAME, active_acquired_paths
from peanottsmor.catalog.loader import (
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    REGISTRY_RELATIVE,
)
from peanottsmor.contracts import CatalogStatus, ScriptRef, SeriesMeta
from peanottsmor.contracts.common import (
    AssertionStatus,
    Frequency,
    MeasureType,
    Source,
    TrustLevel,
)
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.series import (
    COMPARISON_ONLY_ALLOWED_SCRIPT_IDS,
    VERIFIER_ID,
    build_series_binding,
)


ROOT = Path(__file__).resolve().parents[2]
TABLE_REF = ScriptRef(script_id="build_registered_series_table", version="1.0.0")


def _series(
    series_id: str,
    *,
    name_tr: str = "Test serisi",
    aliases: tuple[str, ...] = (),
    status: CatalogStatus = CatalogStatus.READY,
    coverage: tuple[str | None, str | None] = ("2021-01", "2026-06"),
    notes: tuple[str, ...] = (),
) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source=Source.EVDS,
        source_series_code="TP.TEST",
        name_tr=name_tr,
        aliases=list(aliases),
        frequency=Frequency.MONTHLY,
        measure_type=MeasureType.STOCK,
        unit="TRY_million",
        coverage_start=coverage[0],
        coverage_end=coverage[1],
        catalog_revision="test@0",
        trust=TrustLevel.AUTHORITATIVE,
        status=status,
        aggregation_rule="last_observation",
        notes=list(notes),
    )


class TheRealCatalogLoadsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog(ROOT)

    def test_every_reviewed_row_becomes_one_series(self) -> None:
        def data_rows(path: Path) -> int:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            return len([line for line in lines if not line.lstrip().startswith("#")]) - 1

        expected = data_rows(ROOT / REGISTRY_RELATIVE) + data_rows(
            ROOT / FULL_V1_REGISTRY_RELATIVE
        )
        acquired_registry = active_acquired_paths(ROOT).get(SERIES_REGISTRY_NAME)
        if acquired_registry is not None:
            expected += data_rows(acquired_registry)
        # After the registry rows come the EVDS admission audit's discoverable
        # but unpublished series: visible, never usable.
        self.assertGreaterEqual(len(self.catalog), expected)
        audit_only = self.catalog[expected:]
        self.assertTrue(
            all(item.source == "evds" and not item.status.usable for item in audit_only)
        )

    def test_the_revision_identifies_the_files_it_was_read_from(self) -> None:
        revisions = {series.catalog_revision for series in self.catalog}
        self.assertEqual(len(revisions), 1)
        self.assertRegex(
            revisions.pop(),
            r"^day1@[0-9a-f]{12}\+full_v1@[0-9a-f]{12}(\+acquired@[0-9a-f]{12})?"
            r"(\+evds_inventory@[0-9a-f]{12})?$",
        )

    def test_a_registration_we_derived_does_not_claim_a_reviewers_standing(self) -> None:
        # The day1 rows were reviewed one by one; the full_v1 rows were derived
        # from a manifest by us. Both are usable, and the difference stays visible.
        by_id = {series.series_id: series for series in self.catalog}
        self.assertIs(by_id["evds.cpi"].trust, TrustLevel.AUTHORITATIVE)
        self.assertIs(by_id["tcmb.policy_rate.one_week_repo"].trust, TrustLevel.VERIFIED)

    def test_a_reviewed_rejection_survives_the_load(self) -> None:
        # The load must not quietly promote anything to usable.
        by_id = {series.series_id: series for series in self.catalog}
        mismatch = by_id["evds.consumer_loans_and_cards.total"]
        self.assertIs(mismatch.status, CatalogStatus.DEFINITION_MISMATCH)
        self.assertFalse(mismatch.status.usable)

    def test_the_series_the_recipes_use_are_all_ready(self) -> None:
        by_id = {series.series_id: series for series in self.catalog}
        for series_id in (
            "bddk.housing_loans.total",
            "evds.housing_loan_rate",
            "evds.cpi",
        ):
            with self.subTest(series=series_id):
                self.assertIs(by_id[series_id].status, CatalogStatus.READY)

    def test_every_alias_is_stored_already_folded(self) -> None:
        # An unfolded alias never matches anything, and nothing would say so.
        for series in self.catalog:
            for alias in series.aliases:
                with self.subTest(alias=alias):
                    self.assertEqual(alias, fold(alias))


class TheLoaderRefusesToGuessTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = ROOT / "runtime" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self._directory = tempfile.TemporaryDirectory(prefix="catalog_", dir=temp_root)
        self.addCleanup(self._directory.cleanup)
        self.tmp = Path(self._directory.name)

    def _copy(self, registry: str | None = None) -> None:
        (self.tmp / REGISTRY_RELATIVE.parent).mkdir(parents=True, exist_ok=True)
        (self.tmp / ALIASES_RELATIVE.parent).mkdir(parents=True, exist_ok=True)
        source = (ROOT / REGISTRY_RELATIVE).read_text(encoding="utf-8-sig")
        (self.tmp / REGISTRY_RELATIVE).write_text(
            registry if registry is not None else source, encoding="utf-8"
        )
        # The catalog is defined by its manifest and source registry, not by a
        # path in code; a copied catalog carries both.
        for relative in ("data/catalog/registries.json", "config/catalog/sources.json"):
            (self.tmp / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / relative).write_bytes((ROOT / relative).read_bytes())

    def test_an_unknown_status_stops_the_load(self) -> None:
        source = (ROOT / REGISTRY_RELATIVE).read_text(encoding="utf-8-sig")
        self._copy(source.replace("definition_mismatch", "probably_fine", 1))
        with self.assertRaises(CatalogError) as caught:
            load_catalog(self.tmp)
        self.assertIn("probably_fine", str(caught.exception))

    def test_an_alias_for_an_unknown_series_stops_the_load(self) -> None:
        self._copy()
        (self.tmp / ALIASES_RELATIVE).write_text(
            "series_id,alias\nevds.does_not_exist,hayali seri\n", encoding="utf-8"
        )
        with self.assertRaises(CatalogError):
            load_catalog(self.tmp)

    def test_a_missing_registry_is_reported_rather_than_emptied(self) -> None:
        with self.assertRaises(CatalogError):
            load_catalog(self.tmp / "nowhere")


class FoldingTests(unittest.TestCase):
    def test_the_turkish_dotted_capital_folds_to_plain_i(self) -> None:
        # Naive .lower() leaves a combining dot behind and the token stops
        # matching the alias file.
        self.assertEqual(fold("İpotekli"), "ipotekli")
        self.assertEqual(fold("IPOTEK"), "ipotek")

    def test_diacritics_and_punctuation_are_removed(self) -> None:
        self.assertEqual(fold("Taşıt kredisi (TL+YP)"), "tasit kredisi tl yp")


class TheResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = load_catalog(ROOT)

    def _verdict(self, phrase: str, period=None):
        return resolve_series(phrase, catalog=self.catalog, period=period)

    def test_a_named_series_resolves_to_exactly_one_id(self) -> None:
        for phrase, expected in (
            ("konut kredisi faizi", "evds.housing_loan_rate"),
            ("ipotekli konut satışı", "evds.housing_sales.mortgaged"),
            ("TÜFE", "evds.cpi"),
        ):
            with self.subTest(phrase=phrase):
                resolution = self._verdict(phrase)
                self.assertEqual(resolution.verdict, "exact")
                self.assertEqual(resolution.series_id, expected)

    def test_the_longer_alias_wins_over_the_broader_one(self) -> None:
        # "konut kredisi" also matches the loan stock; the rate must still win
        # when the question says "faizi", or every rate question lands on stock.
        self.assertEqual(
            self._verdict("konut kredisi faizi").series_id, "evds.housing_loan_rate"
        )
        self.assertEqual(
            self._verdict("konut kredisi stoku").series_id, "bddk.housing_loans.total"
        )

    def test_a_reviewed_rejection_is_blocked_and_says_why(self) -> None:
        resolution = self._verdict("tüketici kredileri ve kredi kartları")
        self.assertEqual(resolution.verdict, "blocked")
        self.assertIsNone(resolution.series_id)
        self.assertIn("definition_mismatch", resolution.reason_tr)
        # The reviewer's own words reach the user, not a generic refusal.
        self.assertIn("kredi kart", resolution.reason_tr.lower())

    def test_blocked_is_not_collapsed_into_none(self) -> None:
        # "taşıt kredisi" used to stand here. It no longer can: the full_v1
        # package registered a vehicle-loan series covering every month, so the
        # honest verdict became `exact`. The distinction under test is unchanged,
        # and a series a reviewer rejected on definition still demonstrates it.
        blocked = self._verdict("tüketici kredileri ve kredi kartları")
        missing = self._verdict("kripto para hacmi")
        self.assertEqual(blocked.verdict, "blocked")
        self.assertEqual(missing.verdict, "none")
        self.assertTrue(blocked.candidates)
        self.assertFalse(missing.candidates)

    def test_a_coverage_gap_that_data_closed_is_now_answerable(self) -> None:
        # The registry's `insufficient_coverage` row for vehicle loans is still
        # there and still blocked; a second, complete series now outranks it.
        resolution = self._verdict("taşıt kredisi")
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "bddk.vehicle_loans.month_end")

    def test_an_exclusion_clause_may_not_create_a_match(self) -> None:
        # "Tüketici kredileri toplam (kredi kartları hariç)" must not answer a
        # question about total credit on the strength of the words excluding
        # cards. Parenthetical text is a qualifier, never the thing itself.
        resolution = self._verdict("toplam kredi")
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "bddk.total_credit.month_end")

    def test_a_single_generic_word_grounds_nothing(self) -> None:
        self.assertEqual(self._verdict("konut").verdict, "none")

    def test_a_tie_between_usable_series_is_asked_rather_than_broken(self) -> None:
        catalog = (
            _series("evds.a", name_tr="A serisi", aliases=("faiz orani",)),
            _series("evds.b", name_tr="B serisi", aliases=("faiz orani",)),
        )
        resolution = resolve_series("faiz orani ne oldu", catalog=catalog)
        self.assertEqual(resolution.verdict, "ambiguous")
        self.assertEqual(len(resolution.candidates), 2)

    def test_an_alias_equal_to_the_whole_phrase_breaks_a_stem_tie(self) -> None:
        # A generated raw-item alias reaches the same score through stems
        # ("kredi" -> "krediler"); the alias written for exactly this wording wins.
        catalog = (
            _series("bddk.raw", name_tr="Krediler - Toplam", aliases=("toplam krediler toplam",)),
            _series("bddk.curated", name_tr="Toplam krediler", aliases=("toplam kredi",)),
        )
        resolution = resolve_series("Toplam kredi", catalog=catalog)
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "bddk.curated")
        self.assertIn("birebir", resolution.candidates[0].why_matched)

    def test_an_inflected_whole_phrase_alias_breaks_the_same_tie(self) -> None:
        catalog = (
            _series("bddk.raw", name_tr="Krediler - Toplam", aliases=("toplam krediler toplam", "krediler toplam")),
            _series("bddk.curated", name_tr="Toplam krediler", aliases=("toplam krediler",)),
        )
        resolution = resolve_series("toplam kredilerin", catalog=catalog)
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "bddk.curated")

    def test_word_order_is_part_of_the_whole_phrase(self) -> None:
        # Both aliases score the same two words; only one says them in the
        # phrase's order, so only that one is the whole phrase.
        catalog = (
            _series("bddk.reversed", name_tr="Krediler - Toplam", aliases=("krediler toplam",)),
            _series("bddk.ordered", name_tr="Toplam kredi", aliases=("toplam kredi",)),
        )
        resolution = resolve_series("toplam kredilerin", catalog=catalog)
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "bddk.ordered")

    def test_two_series_sharing_the_whole_phrase_alias_stay_ambiguous(self) -> None:
        catalog = (
            _series("evds.a", name_tr="A serisi", aliases=("faiz orani",)),
            _series("evds.b", name_tr="B serisi", aliases=("faiz orani",)),
        )
        self.assertEqual(resolve_series("faiz orani", catalog=catalog).verdict, "ambiguous")

    def test_a_blocked_sibling_does_not_create_ambiguity(self) -> None:
        catalog = (
            _series("evds.good", name_tr="Iyi seri", aliases=("faiz orani",)),
            _series(
                "evds.bad",
                name_tr="Kotu seri",
                aliases=("faiz orani",),
                status=CatalogStatus.DEFINITION_MISMATCH,
            ),
        )
        resolution = resolve_series("faiz orani", catalog=catalog)
        self.assertEqual(resolution.verdict, "exact")
        self.assertEqual(resolution.series_id, "evds.good")
        # What was set aside stays visible in the trace.
        self.assertEqual(
            [candidate.series_id for candidate in resolution.candidates],
            ["evds.good", "evds.bad"],
        )

    def test_a_period_outside_the_coverage_is_blocked_with_the_dates(self) -> None:
        catalog = (
            _series(
                "evds.short", aliases=("kisa seri",), coverage=("2024-06", "2026-06")
            ),
        )
        resolution = resolve_series(
            "kisa seri", catalog=catalog, period=("2021-01", "2025-12")
        )
        self.assertEqual(resolution.verdict, "blocked")
        self.assertIn("2024-06", resolution.reason_tr)
        self.assertIn("2021-01", resolution.reason_tr)

    def test_the_phrase_is_hashed_and_never_carried(self) -> None:
        resolution = self._verdict("konut kredisi faizi nedir")
        self.assertRegex(resolution.phrase_sha256, r"^[0-9a-f]{64}$")
        self.assertNotIn("nedir", resolution.model_dump_json())

    def test_the_same_phrase_always_resolves_the_same_way(self) -> None:
        # No model is consulted, so this is replayable from the two CSV files.
        first = self._verdict("Konut Kredisi Faizi")
        second = self._verdict("konut  kredisi   faizi")
        self.assertEqual(first, second)


class TheVerifierGoesRedTests(unittest.TestCase):
    CATALOG = (
        _series("evds.ok", aliases=("iyi seri",)),
        _series(
            "evds.mismatch",
            status=CatalogStatus.DEFINITION_MISMATCH,
            notes=("bireysel kredi kartlarini iceriyor",),
        ),
        _series("evds.late", coverage=("2024-06", "2026-06")),
    )

    def _check(self, series_ids: list[str], *, months=("2021-01", "2021-02")):
        verify = build_series_binding(self.CATALOG)
        return verify(
            VerificationInput(
                run_id="run_test",
                script_ref=TABLE_REF,
                table_rows=tuple({"month_start": f"{month}-01"} for month in months),
                evidence={"series_ids": series_ids},
            )
        )

    def test_a_registered_ready_covering_series_passes(self) -> None:
        check = self._check(["evds.ok"])
        self.assertIs(check.status, AssertionStatus.PASSED)
        self.assertEqual(check.verifier_id, VERIFIER_ID)

    def test_a_rejected_series_fails_and_quotes_the_reason(self) -> None:
        check = self._check(["evds.mismatch"])
        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.severity, "blocking")
        self.assertIn("definition_mismatch", str(check.observed))
        self.assertIn("kredi kart", str(check.observed))

    def test_an_unregistered_series_fails(self) -> None:
        check = self._check(["evds.invented"])
        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertIn("kayitli degil", str(check.observed))

    def test_a_series_that_starts_too_late_fails_on_coverage(self) -> None:
        check = self._check(["evds.late"])
        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertIn("2024-06", str(check.observed))

    def test_missing_series_ids_are_not_testable_rather_than_passed(self) -> None:
        verify = build_series_binding(self.CATALOG)
        check = verify(
            VerificationInput(
                run_id="run_test",
                script_ref=TABLE_REF,
                table_rows=({"month_start": "2021-01-01"},),
                evidence={},
            )
        )
        self.assertIs(check.status, AssertionStatus.NOT_TESTABLE)
        self.assertEqual(check.severity, "blocking")

    def test_no_recipe_may_publish_a_comparison_only_series(self) -> None:
        """The allow-list is empty, so every registered recipe is refused.

        A `comparison_only` series may back a published comparison and nothing
        else. The one recipe that declared such a comparison was the hard-coded
        BIST gold analysis; with it gone the list is empty by construction, and
        a recipe re-entering it has to say what comparison it publishes.
        """

        self.assertEqual(COMPARISON_ONLY_ALLOWED_SCRIPT_IDS, frozenset())
        catalog = (
            _series(
                "evds.gold",
                status=CatalogStatus.COMPARISON_ONLY,
                coverage=("2026-07", "2026-08"),
            ),
        )
        verify = build_series_binding(catalog)
        refused = verify(
            VerificationInput(
                run_id="run_table",
                script_ref=TABLE_REF,
                table_rows=(
                    {"month_start": "2026-07-01"},
                    {"month_start": "2026-08-01"},
                ),
                evidence={"series_ids": ["evds.gold"]},
            )
        )
        self.assertIs(refused.status, AssertionStatus.FAILED)
        self.assertIn("comparison_only", str(refused.observed))


class TheLiveRecipesStillBindTests(unittest.TestCase):
    def test_the_repository_catalog_accepts_what_the_recipes_declare(self) -> None:
        # The check is in both plan templates now, so this is what keeps the
        # existing answers publishable rather than an assumption about them.
        verify = build_series_binding(load_catalog(ROOT))
        for series_ids in (
            ["bddk.housing_loans.total", "evds.housing_loan_rate"],
            ["evds.cpi"],
        ):
            with self.subTest(series=series_ids):
                check = verify(
                    VerificationInput(
                        run_id="run_live",
                        script_ref=TABLE_REF,
                        table_rows=(
                            {"month_start": "2021-01-01"},
                            {"month_start": "2025-12-01"},
                        ),
                        evidence={"series_ids": series_ids},
                    )
                )
                self.assertIs(check.status, AssertionStatus.PASSED)
