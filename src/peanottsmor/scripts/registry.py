"""Exact-version registry for the verified staged recipes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from pydantic import TypeAdapter

from ..analytics.recipes.deflate_housing_credit import (
    DeflateHousingCreditParams,
    SCRIPT_REF as Q02_SCRIPT_REF,
    deflate_housing_credit,
)
from ..analytics.recipes.housing_credit_rate import (
    HousingCreditRateParams,
    SCRIPT_REF as Q01_SCRIPT_REF,
    analyze_housing_credit_rate,
)
from ..analytics.recipes.consumer_loan_composition import (
    ConsumerLoanCompositionParams,
    SCRIPT_REF as Q05_SCRIPT_REF,
    analyze_consumer_loan_composition,
)
from ..analytics.recipes.mortgaged_sales_share import (
    MortgagedSalesShareParams,
    SCRIPT_REF as Q21_SCRIPT_REF,
    append_mortgaged_sales_share,
)
from ..analytics.recipes.province_credit_deposit import (
    ProvinceCreditDepositParams,
    SCRIPT_REF as Q13_SCRIPT_REF,
    analyze_province_credit_deposit,
)
from ..contracts import ScriptRef
from .spec import RegisteredScript, ScriptSpec


class RegistryError(RuntimeError):
    """Raised when registry construction or lookup violates the contract."""


class ScriptRegistry:
    def __init__(self, entries: tuple[RegisteredScript, ...]) -> None:
        by_key: dict[tuple[str, str], RegisteredScript] = {}
        for entry in entries:
            key = (entry.spec.script_ref.script_id, entry.spec.script_ref.version)
            if key in by_key:
                raise RegistryError(f"Duplicate script registration: {key}")
            by_key[key] = entry
        self._by_key = by_key

    def lookup(self, ref: ScriptRef) -> RegisteredScript:
        key = (ref.script_id, ref.version)
        try:
            return self._by_key[key]
        except KeyError as exc:
            raise RegistryError(f"Script is not registered: {ref.script_id}@{ref.version}") from exc

    def descriptors(self) -> tuple[ScriptSpec, ...]:
        return tuple(
            entry.spec
            for _, entry in sorted(self._by_key.items(), key=lambda item: item[0])
        )

    def require_mvp_composition(self) -> None:
        for ref in (
            Q01_SCRIPT_REF,
            Q02_SCRIPT_REF,
            Q05_SCRIPT_REF,
            Q13_SCRIPT_REF,
            Q21_SCRIPT_REF,
        ):
            self.lookup(ref)

    def export_payload(self) -> dict[str, object]:
        return {
            "schema_version": "1.0",
            "scripts": [
                spec.model_dump(mode="json", exclude_none=True)
                for spec in self.descriptors()
            ],
        }


def _spec(
    *,
    script_ref: ScriptRef,
    name_tr: str,
    description_tr: str,
    params_model: type,
    requires_active_artifact: bool = False,
) -> ScriptSpec:
    return ScriptSpec(
        script_ref=script_ref,
        name_tr=name_tr,
        description_tr=description_tr,
        allowed_phases=("recipe_execution",),
        parameters_schema=params_model.model_json_schema(mode="validation"),
        requires_active_artifact=requires_active_artifact,
    )


def build_registry() -> ScriptRegistry:
    registry = ScriptRegistry(
        (
            RegisteredScript(
                spec=_spec(
                    script_ref=Q13_SCRIPT_REF,
                    name_tr="İllere göre kredi/mevduat dengesi",
                    description_tr=(
                        "Bir FinTürk çeyreğinde il bazında toplam nakdi kredi, toplam "
                        "mevduat ve kredi/mevduat oranını hesaplayıp ilk ve son grupları gösterir."
                    ),
                    params_model=ProvinceCreditDepositParams,
                ),
                params_model=ProvinceCreditDepositParams,
                handler=analyze_province_credit_deposit,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q05_SCRIPT_REF,
                    name_tr="Tüketici kredileri yıl sonu dağılımı",
                    description_tr=(
                        "Konut, taşıt ve ihtiyaç kredilerinin ay sonu tüketici kredileri "
                        "içindeki payını ve nominal/reel yıllık değişimini hesaplar."
                    ),
                    params_model=ConsumerLoanCompositionParams,
                ),
                params_model=ConsumerLoanCompositionParams,
                handler=analyze_consumer_loan_composition,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q01_SCRIPT_REF,
                    name_tr="Konut kredisi ve faiz değişimi",
                    description_tr=(
                        "Aylık konut kredisi stoku ile konut kredisi faizini gösterir; "
                        "faiz düşüşlerini ve kredi stokunun artmadığı ayları işaretler."
                    ),
                    params_model=HousingCreditRateParams,
                ),
                params_model=HousingCreditRateParams,
                handler=analyze_housing_credit_rate,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q02_SCRIPT_REF,
                    name_tr="Konut kredisini reel hale getirme",
                    description_tr=(
                        "Aktif Q01 tablosunun nominal kolonlarını korur ve seçilen referans "
                        "ay TÜFE'siyle reel konut kredisi kolonu ekler."
                    ),
                    params_model=DeflateHousingCreditParams,
                    requires_active_artifact=True,
                ),
                params_model=DeflateHousingCreditParams,
                handler=deflate_housing_credit,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q21_SCRIPT_REF,
                    name_tr="Ipotekli konut satis payini ekleme",
                    description_tr=(
                        "Aktif Q02 tablosunu degistirmeden ipotekli satislarin toplam "
                        "konut satislarindaki yuzde payini ekler ve faiz dusus aylarindaki "
                        "yonu betimsel olarak sayar."
                    ),
                    params_model=MortgagedSalesShareParams,
                    requires_active_artifact=True,
                ),
                params_model=MortgagedSalesShareParams,
                handler=append_mortgaged_sales_share,
            ),
        )
    )
    registry.require_mvp_composition()
    return registry


def canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
        separators=(",", ": "),
    ) + "\n"


def _atomic_write_text(destination: Path, value: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(value)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def export_registry(registry: ScriptRegistry, destination: Path) -> None:
    _atomic_write_text(destination, canonical_json(registry.export_payload()))


def export_registry_schema(destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "scripts"],
        "properties": {
            "schema_version": {"const": "1.0"},
            "scripts": {
                "type": "array",
                "minItems": 5,
                "items": TypeAdapter(ScriptSpec).json_schema(mode="validation"),
            },
        },
    }
    _atomic_write_text(destination, canonical_json(schema))
