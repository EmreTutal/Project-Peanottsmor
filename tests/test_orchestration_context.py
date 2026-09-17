"""The context manifest must be reproducible, sensitive and private.

Reproducible so two runs can be compared, sensitive so a single changed
descriptor is visible, and private so the record can be stored next to the run
without keeping the user's question.
"""

from __future__ import annotations

import json
import unittest

from peanottsmor.llm.selector import selection_output_schema
from peanottsmor.orchestration.context import (
    COMPILER_VERSION,
    compile_selection_context,
)
from peanottsmor.scripts.registry import build_registry


QUESTION = "2021-2025 arası konut kredisi bakiyesi ve faizini aylık göster."
ACTIVE = {
    "producer": {"script_id": "analyze_housing_credit_rate", "version": "1.0.0"},
    "version": 1,
    "columns": ["month_start", "housing_loans_total_try_million"],
    "start_month": "2021-01",
    "end_month": "2025-12",
}


def _descriptors() -> tuple[dict[str, object], ...]:
    return tuple(
        spec.model_dump(mode="json") for spec in build_registry().descriptors()
    )


def _compile(**overrides: object):
    kwargs: dict[str, object] = {
        "run_id": "run_1",
        "node_name": "select_recipe",
        "model": "kkbhackathon2026/Qwen3.8-27B",
        "question_tr": QUESTION,
        "recipe_descriptors": _descriptors(),
        "output_schema": selection_output_schema(),
    }
    kwargs.update(overrides)
    return compile_selection_context(**kwargs)


class PayloadIsStableTests(unittest.TestCase):
    def test_the_same_inputs_produce_byte_identical_payloads(self) -> None:
        first, second = _compile(), _compile()
        self.assertEqual(first.payload, second.payload)
        self.assertEqual(
            first.manifest.exact_payload_sha256, second.manifest.exact_payload_sha256
        )
        self.assertEqual(
            first.manifest.context_package_id, second.manifest.context_package_id
        )

    def test_the_payload_matches_what_the_selector_sends_today(self) -> None:
        # Wiring the compiler into the selector must not change the prompt, or
        # the measured 48/50 routing result would no longer describe the system.
        descriptors = _descriptors()
        schema = selection_output_schema()
        selector_payload = json.dumps(
            {
                "question_tr": QUESTION,
                "active_metadata": None,
                "recipes": list(descriptors),
                "output_schema": schema,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        compiled = _compile(recipe_descriptors=descriptors, output_schema=schema)
        self.assertEqual(compiled.payload, selector_payload)

    def test_the_compiler_version_is_recorded(self) -> None:
        self.assertEqual(_compile().manifest.compiler_version, COMPILER_VERSION)


class HashIsSensitiveTests(unittest.TestCase):
    def _hash(self, **overrides: object) -> str:
        return _compile(**overrides).manifest.exact_payload_sha256

    def test_a_changed_question_changes_the_hash(self) -> None:
        self.assertNotEqual(self._hash(), self._hash(question_tr=QUESTION + "."))

    def test_an_active_table_changes_the_hash(self) -> None:
        self.assertNotEqual(self._hash(), self._hash(active_metadata=ACTIVE))

    def test_a_changed_descriptor_changes_the_hash(self) -> None:
        descriptors = list(_descriptors())
        descriptors[0] = {**descriptors[0], "description_tr": "değişti"}
        self.assertNotEqual(
            self._hash(), self._hash(recipe_descriptors=tuple(descriptors))
        )

    def test_descriptor_order_changes_the_hash(self) -> None:
        reversed_descriptors = tuple(reversed(_descriptors()))
        self.assertNotEqual(
            self._hash(), self._hash(recipe_descriptors=reversed_descriptors)
        )


class ManifestDescribesSourcesTests(unittest.TestCase):
    def test_every_context_piece_is_listed_in_order(self) -> None:
        manifest = _compile(active_metadata=ACTIVE).manifest
        kinds = [item.kind for item in manifest.items]
        self.assertEqual(kinds[0], "question")
        self.assertEqual(kinds[1], "active_artifact")
        self.assertEqual(kinds[-1], "output_schema")
        self.assertEqual(kinds.count("recipe_descriptor"), len(_descriptors()))
        self.assertEqual(
            [item.order for item in manifest.items], list(range(len(manifest.items)))
        )

    def test_descriptors_are_named_by_exact_script_ref(self) -> None:
        manifest = _compile().manifest
        named = [
            item.source_ref
            for item in manifest.items
            if item.kind == "recipe_descriptor"
        ]
        self.assertEqual(
            named,
            [
                "analyze_consumer_loan_composition@1.0.0",
                "analyze_credit_deposit_ratio@1.0.0",
                "analyze_housing_credit_rate@1.0.0",
                "analyze_nonperforming_loan_ratio@1.0.0",
                "analyze_province_credit_deposit@1.0.0",
                "analyze_province_real_per_capita_growth@1.0.0",
                "analyze_province_sector_concentration@1.0.0",
                "anomaly@1.0.0",
                "append_housing_price_index@1.0.0",
                "append_mortgaged_sales_share@1.0.0",
                "change_point@1.0.0",
                "deflate_housing_credit@1.0.0",
                "housing_credit_share@1.0.0",
                "lagged_association@1.0.0",
                "real_housing_credit_index@1.0.0",
            ],
        )

    def test_an_absent_active_table_is_still_recorded(self) -> None:
        kinds = [item.kind for item in _compile().manifest.items]
        self.assertIn("active_artifact", kinds)


class ManifestKeepsNoTextTests(unittest.TestCase):
    def test_the_question_never_reaches_the_manifest(self) -> None:
        manifest = _compile(active_metadata=ACTIVE).manifest
        serialized = manifest.model_dump_json()
        self.assertNotIn("konut kredisi", serialized.lower())
        self.assertNotIn(QUESTION, serialized)

    def test_the_payload_is_not_part_of_the_manifest(self) -> None:
        compiled = _compile()
        self.assertNotIn("payload", compiled.manifest.model_dump())
