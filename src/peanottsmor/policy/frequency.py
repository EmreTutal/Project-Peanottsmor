"""The reviewed frequency-conversion policy: `config/policy/frequency.v1.json`.

This module never picks a conversion method by itself. `SeriesMeta.aggregation_rule`
is the reviewed, per-series declaration (`contracts/catalog.py`: "not the model's
choice"); this policy only says which declarations are *legal* for a given
measure_type/cumulation pair, and which native-to-target frequency transitions
exist at all. "SQL can GROUP BY" is not a reviewed declaration, so a caller that
has not read a series' `aggregation_rule` cannot resolve a method here.

Three refusals matter most:
* A transition not in `allowed_transitions` -- including every upsampling
  direction, which the loader itself refuses to accept as valid config.
* A measure_type/cumulation pair with no `allowed_methods` entry (e.g. `flag`,
  which is a predicate result and must never be averaged or summed).
* A declared `aggregation_rule` that resolves to a method outside the allowed
  set for its measure_type/cumulation -- the registry and this policy disagree,
  and disagreement is refused rather than guessed away.
"""

from __future__ import annotations

import json
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..contracts.common import CumulationType, Frequency, MeasureType

DEFAULT_POLICY_RELATIVE = Path("config") / "policy" / "frequency.v1.json"

#: Coarseness order. A transition is upsampling -- forbidden everywhere in this
#: policy -- when the target is not strictly coarser than the native frequency.
_FREQUENCY_RANK: dict[Frequency, int] = {
    Frequency.DAILY: 0,
    Frequency.WEEKLY: 1,
    Frequency.MONTHLY: 2,
    Frequency.QUARTERLY: 3,
    Frequency.YEARLY: 4,
}


class FrequencyMethod(StrEnum):
    """A reviewed conversion method, named the way scripts/operators are: `name@version`."""

    CALENDAR_PERIOD_END = "calendar_period_end@1"
    CALENDAR_PERIOD_MEAN = "calendar_period_mean@1"
    CALENDAR_PERIOD_SUM = "calendar_period_sum@1"
    YTD_SUCCESSIVE_DIFFERENCE = "ytd_successive_difference@1"
    SINCE_INCEPTION_DIFFERENCE = "since_inception_difference@1"


class FrequencyPolicyError(RuntimeError):
    """A typed refusal from the frequency policy, in the repo's `error_code` idiom."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class _AllowedMethodsRule(BaseModel):
    """Which declared methods are legal for one measure_type/cumulation pair."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    measure_type: MeasureType
    cumulation: CumulationType
    methods: tuple[FrequencyMethod, ...] = Field(min_length=1)


class _FrequencyTransition(BaseModel):
    """One legal (native, target) frequency pair. Never upsampling, never identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    native: Frequency
    target: Frequency

    @model_validator(mode="after")
    def _target_is_strictly_coarser(self) -> "_FrequencyTransition":
        if _FREQUENCY_RANK[self.target] <= _FREQUENCY_RANK[self.native]:
            raise ValueError(
                f"{self.native} -> {self.target} is not a downsampling transition"
            )
        return self


class FrequencyPolicyDocument(BaseModel):
    """The validated contents of `config/policy/frequency.v1.json`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str
    policy_id: str
    policy_version: str
    comment: str = Field(default="", alias="_comment")
    methods: dict[FrequencyMethod, str] = Field(min_length=1)
    legacy_aggregation_rule_aliases: dict[str, FrequencyMethod | None]
    allowed_methods: tuple[_AllowedMethodsRule, ...] = Field(min_length=1)
    allowed_transitions: tuple[_FrequencyTransition, ...] = Field(min_length=1)
    seasonal_periods: dict[Frequency, int]

    @field_validator("schema_version")
    @classmethod
    def _schema_version_is_1_0(cls, value: str) -> str:
        if value != "1.0":
            raise ValueError("schema_version must be 1.0")
        return value

    @field_validator("allowed_methods")
    @classmethod
    def _no_duplicate_measure_cumulation(
        cls, value: tuple[_AllowedMethodsRule, ...]
    ) -> tuple[_AllowedMethodsRule, ...]:
        seen = set()
        for rule in value:
            key = (rule.measure_type, rule.cumulation)
            if key in seen:
                raise ValueError(f"duplicate allowed_methods rule for {key}")
            seen.add(key)
        return value

    @field_validator("allowed_transitions")
    @classmethod
    def _no_duplicate_transitions(
        cls, value: tuple[_FrequencyTransition, ...]
    ) -> tuple[_FrequencyTransition, ...]:
        seen = set()
        for transition in value:
            key = (transition.native, transition.target)
            if key in seen:
                raise ValueError(f"duplicate allowed_transitions entry for {key}")
            seen.add(key)
        return value


class FrequencyPolicy:
    """The loaded policy plus the lookups `resolve` and `seasonal_period` need."""

    def __init__(self, document: FrequencyPolicyDocument) -> None:
        self.document = document
        self._allowed_methods: dict[tuple[MeasureType, CumulationType], tuple[FrequencyMethod, ...]] = {
            (rule.measure_type, rule.cumulation): rule.methods for rule in document.allowed_methods
        }
        self._allowed_transitions: set[tuple[Frequency, Frequency]] = {
            (transition.native, transition.target) for transition in document.allowed_transitions
        }

    def allowed_methods(
        self, measure_type: MeasureType, cumulation: CumulationType
    ) -> tuple[FrequencyMethod, ...]:
        """The reviewed methods a series of this kind may declare; empty if none."""

        return self._allowed_methods.get((measure_type, cumulation), ())

    def seasonal_period(self, frequency: Frequency) -> int | None:
        """Observation count of one full season at `frequency`, or `None` if there is none.

        `None` means "no calendar-derived season" -- e.g. weekly or daily -- and
        callers must not invent one; see `config/policy/frequency.v1.json`'s
        `seasonal_periods`.
        """

        return self.document.seasonal_periods.get(frequency)

    def resolve(
        self,
        *,
        measure_type: MeasureType,
        cumulation: CumulationType,
        native: Frequency | None,
        target: Frequency,
        declared_rule: str,
    ) -> FrequencyMethod:
        """The reviewed method for converting `native` -> `target`, or a typed refusal.

        `declared_rule` is the series' own `SeriesMeta.aggregation_rule`; this
        never substitutes a method the series has not declared.
        """

        if native is None:
            raise FrequencyPolicyError(
                "native_frequency_unknown",
                "Serinin dogal frekansi bilinmiyor; donusum onaylanamaz",
            )
        if native == target:
            raise FrequencyPolicyError(
                "no_conversion_needed", "Kaynak ve hedef frekans ayni; donusum gereksiz"
            )
        if (native, target) not in self._allowed_transitions:
            raise FrequencyPolicyError(
                "frequency_conversion_refused",
                f"{native.value} -> {target.value} politika tarafindan taninan bir donusum degil",
            )
        allowed = self._allowed_methods.get((measure_type, cumulation))
        if not allowed:
            raise FrequencyPolicyError(
                "frequency_conversion_refused",
                f"{measure_type.value}/{cumulation.value} icin onayli donusum yontemi yok",
            )
        rule = declared_rule.strip()
        if rule not in self.document.legacy_aggregation_rule_aliases:
            raise FrequencyPolicyError(
                "frequency_policy_declared_rule_unrecognized",
                f"aggregation_rule taninmiyor: {declared_rule!r}",
            )
        method = self.document.legacy_aggregation_rule_aliases[rule]
        if method is None:
            raise FrequencyPolicyError(
                "frequency_conversion_refused",
                f"Seri {rule!r} olarak isaretli (donusum yok); frekans donusumu onaylanmadi",
            )
        if method not in allowed:
            raise FrequencyPolicyError(
                "frequency_policy_conflict",
                f"{declared_rule!r} -> {method.value}, {measure_type.value}/{cumulation.value} "
                f"icin onayli yontemlerle ({', '.join(m.value for m in allowed)}) celisiyor",
            )
        return method


@lru_cache(maxsize=4)
def _load_cached(path: str) -> FrequencyPolicy:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        document = FrequencyPolicyDocument.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise FrequencyPolicyError(
            "frequency_policy_invalid", f"Frekans politikasi okunamadi veya gecersiz: {exc}"
        ) from exc
    return FrequencyPolicy(document)


def load_frequency_policy(repo_root: Path) -> FrequencyPolicy:
    """Load and validate the frozen v1 frequency policy."""

    path = (repo_root / DEFAULT_POLICY_RELATIVE).resolve()
    return _load_cached(str(path))
