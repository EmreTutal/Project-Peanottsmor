"""Exact-version registry for verified recipes and the operator library."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from ..analytics.operators.deflate import (
    DeflateParams,
    SCRIPT_REF as DEFLATE_REF,
    apply_deflate,
)
from ..analytics.operators.delta import (
    DeltaParams,
    SCRIPT_REF as DELTA_REF,
    apply_delta,
)
from ..analytics.operators.filter_months import (
    FilterMonthsParams,
    SCRIPT_REF as FILTER_MONTHS_REF,
    apply_filter_months,
)
from ..analytics.operators.ratio import (
    RatioParams,
    SCRIPT_REF as RATIO_REF,
    apply_ratio,
)
from ..analytics.operators.pct_change import (
    PctChangeParams,
    SCRIPT_REF as PCT_CHANGE_REF,
    apply_pct_change,
)
from ..analytics.operators.rebase_index import (
    RebaseIndexParams,
    SCRIPT_REF as REBASE_INDEX_REF,
    apply_rebase_index,
)
from ..analytics.recipes.anomaly import (
    DEFINITION as ANOMALY_DEFINITION,
)
from ..analytics.recipes.external_monthly_series import (
    DEFINITION as EXTERNAL_MONTHLY_DEFINITION,
)
from ..analytics.recipes.registered_series_table import (
    DEFINITION as REGISTERED_SERIES_TABLE_DEFINITION,
)
from ..analytics.recipes.append_external_series import (
    DEFINITION as APPEND_EXTERNAL_DEFINITION,
)
from ..analytics.recipes.append_catalog_series import (
    DEFINITION as APPEND_CATALOG_DEFINITION,
)
from ..analytics.recipes.operator_continuation import (
    DEFINITION as OPERATOR_CONTINUATION_DEFINITION,
)
from ..domains.finance.recipes import (
    AnalyzeBistGoldWebParams,
    ConsumerLoanCompositionParams,
    CreditDepositRatioParams,
    CREDIT_DEPOSIT_SCRIPT_REF,
    DeflateHousingCreditParams,
    ExtractBddkMonthlyWebParams,
    HousingCreditRateParams,
    HousingCreditShareParams,
    HousingPriceIndexParams,
    MortgagedSalesShareParams,
    NonperformingLoanRatioParams,
    NPL_RATIO_SCRIPT_REF,
    ProvinceCreditDepositParams,
    ProvinceRealPerCapitaGrowthParams,
    ProvinceSectorConcentrationParams,
    Q01_SCRIPT_REF,
    Q02_SCRIPT_REF,
    Q03_KFE_SCRIPT_REF,
    Q05_SCRIPT_REF,
    Q13_SCRIPT_REF,
    Q14_SCRIPT_REF,
    Q15_SCRIPT_REF,
    Q17_SCRIPT_REF,
    Q18_SCRIPT_REF,
    Q19_SCRIPT_REF,
    Q21_SCRIPT_REF,
    REAL_INDEX_SCRIPT_REF,
    RealHousingCreditIndexParams,
    ReconcileOcrCreditWebParams,
    SHARE_SCRIPT_REF,
    analyze_bist_gold_web,
    analyze_consumer_loan_composition,
    analyze_credit_deposit_ratio,
    analyze_housing_credit_rate,
    analyze_housing_credit_share,
    analyze_nonperforming_loan_ratio,
    analyze_province_credit_deposit,
    analyze_province_real_per_capita_growth,
    analyze_province_sector_concentration,
    analyze_real_housing_credit_index,
    append_housing_price_index,
    append_mortgaged_sales_share,
    deflate_housing_credit,
    extract_bddk_monthly_web,
    reconcile_ocr_credit_web,
)
from ..analytics.recipes.change_point import (
    DEFINITION as CHANGE_POINT_DEFINITION,
)
from ..analytics.recipes.lagged_association import (
    DEFINITION as LAGGED_ASSOCIATION_DEFINITION,
)
from ..contracts import ScriptRef, ToolName
from ..domains.finance.definitions import promote_finance_recipes
from .spec import (
    DomainId,
    InputKind,
    RecipeDefinition,
    RegisteredOperator,
    RegisteredScript,
    RegisteredWorkflow,
    ScriptSpec,
    canonical_json,
)


class RegistryError(RuntimeError):
    """Raised when registry construction or lookup violates the contract."""


class ScriptRegistry:
    def __init__(
        self, entries: tuple[RegisteredScript | RegisteredOperator | RegisteredWorkflow, ...]
    ) -> None:
        by_key: dict[
            tuple[str, str], RegisteredScript | RegisteredOperator | RegisteredWorkflow
        ] = {}
        for entry in entries:
            key = (entry.spec.script_ref.script_id, entry.spec.script_ref.version)
            if key in by_key:
                raise RegistryError(f"Duplicate script registration: {key}")
            by_key[key] = entry
            if entry.spec.kind in ("recipe", "workflow"):
                if entry.spec.public_tool is None:
                    raise RegistryError(f"Selectable script lacks public_tool metadata: {key}")
                if not entry.spec.capability_categories:
                    raise RegistryError(
                        f"Selectable script lacks capability metadata: {key}"
                    )
            elif entry.spec.public_tool is not None:
                raise RegistryError(f"Operator cannot expose a public tool: {key}")
            active_input = entry.spec.input_kind in {
                "active_artifact",
                "active_external_source",
            }
            if entry.spec.requires_active_artifact != active_input:
                raise RegistryError(
                    f"Active-artifact routing metadata disagrees for script: {key}"
                )
        self._by_key = by_key

    def lookup(self, ref: ScriptRef) -> RegisteredScript:
        """A registered recipe, by exact version.

        Operators are refused here rather than returned: the caller is about to
        pass an `ExecutionContext` to a handler that takes a table, and the
        mismatch would surface as a `TypeError` inside the operator.
        """

        entry = self._entry(ref)
        if not isinstance(entry, RegisteredScript):
            raise RegistryError(
                f"{ref.script_id}@{ref.version} bir operatör; recipe olarak çağrılamaz"
            )
        return entry

    def lookup_operator(self, ref: ScriptRef) -> RegisteredOperator:
        """A registered operator, by exact version."""

        entry = self._entry(ref)
        if not isinstance(entry, RegisteredOperator):
            raise RegistryError(
                f"{ref.script_id}@{ref.version} bir recipe; operatör olarak çağrılamaz"
            )
        return entry

    def lookup_workflow(self, ref: ScriptRef) -> RegisteredWorkflow | None:
        """The bounded workflow registered under `ref`, or None if it is not one.

        Returns None rather than raising: callers ask this to decide which path a
        selection takes, and "not a workflow" is the ordinary answer.
        """

        entry = self._by_key.get((ref.script_id, ref.version))
        return entry if isinstance(entry, RegisteredWorkflow) else None

    def resolve_ref(self, script_id: str) -> ScriptRef:
        """The registered ref for `script_id`, version included.

        A caller that needs a specific script by name -- a deterministic
        fallback, say -- must not spell its version itself: a hand-written
        `"1.0.0"` keeps compiling after the script is versioned up and then
        fails at plan compilation with a reference to a script that no longer
        exists under that number.
        """

        matches = sorted(
            {key for key in self._by_key if key[0] == script_id}
        )
        if not matches:
            raise RegistryError(f"Script is not registered: {script_id}")
        if len(matches) > 1:
            versions = ", ".join(version for _, version in matches)
            raise RegistryError(
                f"{script_id} birden fazla sürümle kayıtlı ({versions}); "
                "sürüm açıkça belirtilmeli"
            )
        return ScriptRef(script_id=matches[0][0], version=matches[0][1])

    def selectable(self) -> tuple[ScriptSpec, ...]:
        """The selector's whole menu: recipes and bounded workflows, never operators.

        Kept apart from `descriptors()`, whose recipe-only default other callers
        rely on. A workflow is on the menu because the model may pick it; what it
        runs is still decided by its `build_steps`, not by the model.
        """

        return tuple(
            entry.spec
            for _, entry in sorted(self._by_key.items(), key=lambda item: item[0])
            if entry.spec.kind in ("recipe", "workflow")
        )

    def capability_categories(self) -> tuple[str, ...]:
        """User-facing capability groups declared by registered recipes."""

        categories = {
            category
            for entry in self._by_key.values()
            if isinstance(entry, RecipeDefinition)
            for category in entry.capability_categories
        }
        return tuple(sorted(categories, key=str.casefold))

    def _entry(
        self, ref: ScriptRef
    ) -> RegisteredScript | RegisteredOperator | RegisteredWorkflow:
        key = (ref.script_id, ref.version)
        try:
            return self._by_key[key]
        except KeyError as exc:
            raise RegistryError(f"Script is not registered: {ref.script_id}@{ref.version}") from exc

    def descriptors(
        self, *, kind: Literal["recipe", "operator", "workflow"] | None = "recipe"
    ) -> tuple[ScriptSpec, ...]:
        """Registered specs, recipes only unless asked otherwise.

        The default is not a convenience. Every existing caller feeds this to
        the selector, which must choose exactly one recipe for a question; an
        operator appearing in that list is an option the selector would take and
        the run has no way to execute. Operators are composed by a plan, not
        picked by the selector, so they are opt-in here.
        """

        return tuple(
            entry.spec
            for _, entry in sorted(self._by_key.items(), key=lambda item: item[0])
            if kind is None or entry.spec.kind == kind
        )

    def require_mvp_composition(self) -> None:
        for ref in (
            Q01_SCRIPT_REF,
            Q02_SCRIPT_REF,
            Q03_KFE_SCRIPT_REF,
            Q05_SCRIPT_REF,
            Q13_SCRIPT_REF,
            Q14_SCRIPT_REF,
            Q15_SCRIPT_REF,
            Q21_SCRIPT_REF,
        ):
            self.lookup(ref)

    def export_payload(self) -> dict[str, object]:
        """The committed record of what is registered -- every kind of it.

        `kind=None` rather than the selector's default: this file is the
        registry, and a registry that listed only what the selector may pick
        would leave three executable operators with no written record of their
        exact versions or parameter schemas.
        """

        return {
            "schema_version": "1.0",
            "scripts": [
                spec.model_dump(mode="json", exclude_none=True)
                for spec in self.descriptors(kind=None)
            ],
        }


def _spec(
    *,
    script_ref: ScriptRef,
    name_tr: str,
    description_tr: str,
    params_model: type,
    requires_active_artifact: bool = False,
    public_tool: ToolName = "lakehouse",
    domain: DomainId = "finance",
    input_kind: InputKind | None = None,
) -> ScriptSpec:
    routed_input_kind: InputKind = input_kind or (
        "active_artifact" if requires_active_artifact else "catalog"
    )
    return ScriptSpec(
        script_ref=script_ref,
        name_tr=name_tr,
        description_tr=description_tr,
        allowed_phases=("recipe_execution",),
        parameters_schema=params_model.model_json_schema(mode="validation"),
        public_tool=public_tool,
        domain=domain,
        input_kind=routed_input_kind,
        capability_categories=(),
        requires_active_artifact=requires_active_artifact,
    )


def _operator_spec(
    *,
    script_ref: ScriptRef,
    name_tr: str,
    description_tr: str,
    params_model: type,
) -> ScriptSpec:
    """An operator's spec: same fields, `kind` and never an active artifact.

    `requires_active_artifact` stays False for every operator by construction.
    An operator is handed its table by the step before it in the pipeline; one
    that reached for the session's active artifact instead would read a table
    nobody in this plan produced.
    """

    return ScriptSpec(
        kind="operator",
        script_ref=script_ref,
        name_tr=name_tr,
        description_tr=description_tr,
        allowed_phases=("recipe_execution",),
        parameters_schema=params_model.model_json_schema(mode="validation"),
        public_tool=None,
        domain="core",
        input_kind="step_table",
        capability_categories=(),
    )


def _ratio_change_anomaly_workflow() -> RegisteredWorkflow:
    """Faz 2: table → ratio → monthly change → unusual months, in one question.

    Imported here rather than at module top so workflow registration remains a
    composition-root concern. The workflow reads recipe definitions directly;
    it does not reach back into the orchestration plan registry.
    """

    from ..workflows.ratio_change_anomaly import (
        REQUIREMENT_ID,
        SCRIPT_REF,
        RatioChangeAnomalyParams,
        build_steps,
    )

    return RegisteredWorkflow(
        spec=ScriptSpec(
            kind="workflow",
            script_ref=SCRIPT_REF,
            name_tr="Oran, aylık değişim ve sıra dışı aylar (4 adımlı iş akışı)",
            description_tr=(
                "Tek soruda dört doğrulanmış adımı sırayla çalıştırır: takipteki alacaklar "
                "ile toplam kredileri tek tabloya getirir, takipteki alacakların toplam "
                "kredilere oranını kurar, oranın aylık değişimini (yüzde puan) hesaplar ve "
                "bu değişimde sıra dışı ayları işaretler. Soru oran, değişim ve sıra dışı "
                "ayların üçünü birlikte istiyorsa seçilir; yalnız oran veya yalnız oran "
                "değişimi isteniyorsa ilgili tarif seçilir."
            ),
            allowed_phases=("recipe_execution",),
            parameters_schema=RatioChangeAnomalyParams.model_json_schema(mode="validation"),
            public_tool="anomaly",
            domain="finance",
            input_kind="catalog",
            capability_categories=("bankacılık oranları", "zaman serisi tanılama"),
        ),
        params_model=RatioChangeAnomalyParams,
        build_steps=build_steps,
        requirement_ids=(REQUIREMENT_ID,),
    )


def build_registry() -> ScriptRegistry:
    registry = ScriptRegistry(
        promote_finance_recipes((
            REGISTERED_SERIES_TABLE_DEFINITION,
            EXTERNAL_MONTHLY_DEFINITION,
            OPERATOR_CONTINUATION_DEFINITION,
            APPEND_CATALOG_DEFINITION,
            APPEND_EXTERNAL_DEFINITION,
            RegisteredScript(
                spec=_spec(
                    script_ref=Q15_SCRIPT_REF,
                    name_tr="İllerde turizm ve tarım kredisi yoğunlaşması",
                    description_tr=(
                        "İki FinTürk çeyreği arasında yalnızca turizm ve tarım kredi "
                        "stoklarının "
                        "81 il içindeki paylarını, uç-dönem sıralamalarını, CR10 ve HHI "
                        "yoğunlaşma ölçülerini karşılaştırır. İnşaat dahil başka bir "
                        "sektörün ağırlığını veya yoğunlaşmasını hesaplamaz."
                    ),
                    params_model=ProvinceSectorConcentrationParams,
                ),
                params_model=ProvinceSectorConcentrationParams,
                handler=analyze_province_sector_concentration,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q14_SCRIPT_REF,
                    name_tr="İllerde kişi başına reel kredi ve mevduat büyümesi",
                    description_tr=(
                        "İki FinTürk çeyreği arasında illerin kişi başına kredi ve "
                        "mevduatını ulusal TÜFE ile reel hale getirip ayrı büyüme "
                        "sıralamaları ve kesişimlerini gösterir."
                    ),
                    params_model=ProvinceRealPerCapitaGrowthParams,
                ),
                params_model=ProvinceRealPerCapitaGrowthParams,
                handler=analyze_province_real_per_capita_growth,
            ),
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
                    name_tr="Tüketici kredileri yıl sonu kırılımı ve dağılımı",
                    description_tr=(
                        "Tüketici kredisi kırılımını; konut, taşıt ve ihtiyaç kredilerinin "
                        "ay sonu tüketici kredileri "
                        "içindeki payını ve nominal/reel yıllık değişimini hesaplar. "
                        "Payda toplam tüketici kredileridir; toplam kredi veya toplam kredi "
                        "stoku içindeki pay sorularında bu tarif kullanılmaz."
                    ),
                    params_model=ConsumerLoanCompositionParams,
                ),
                params_model=ConsumerLoanCompositionParams,
                handler=analyze_consumer_loan_composition,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q01_SCRIPT_REF,
                    name_tr="Konut kredisi bakiyesi ve faiz oranı",
                    # "Oran" tek başına iki tarifi birden çağırıyordu: 16 Eylül
                    # ölçümünde "bakiyesi ve oranı" diyen bir soru üç denemede de
                    # paya gitti ve bakiyeyi düşürdü. Düzeltme "stoku"yu "stokunu
                    # (bakiye, TL)" ve "faizini"yi "faiz oranını (%)" yapmaktan
                    # ibaret: eklenen tek şey, döndürülen iki şeyin birimiyle adı.
                    #
                    # Geri kalan her sözcük bilerek olduğu gibi duruyor. Daha
                    # akıcı bir yeniden yazım denendi ve geri alındı: "faiz
                    # düşüşleri" ve "kredi stokunun artmadığı aylar" ifadeleri
                    # değiştirilince, tam o sözcüklerle soran bir varyant beş
                    # denemede de reddedildi. Descriptor bir tarif değil, bir
                    # eşleşme yüzeyidir; soruların kullandığı sözcükleri atmak
                    # yüzeyi daraltır.
                    #
                    # Ayrıca denenip geri alınan: "bu tarif değil, şu kullanılır"
                    # biçiminde bir dışlama cümlesi. Bu modelde yönlendirme değil
                    # ret üretti -- eklendiğinde aynı soru üç denemede de tümden
                    # reddedildi. Yanlış kabulü yanlış retle değişmek düzeltme
                    # sayılmaz; ikisi de cevapsız kalır.
                    description_tr=(
                        "Aylık konut kredisi stokunu (bakiye, TL) ve konut kredisi "
                        "faiz oranını (%) gösterir; faiz düşüşlerini ve kredi stokunun "
                        "artmadığı ayları işaretler."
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
                    script_ref=SHARE_SCRIPT_REF,
                    name_tr="Konut kredisinin toplam kredi içindeki payı",
                    # Dışlama cümlesi burada da denendi ve geri alındı; gerekçe
                    # Q01'in açıklamasındaki notta.
                    description_tr=(
                        "Konut kredisi stokunun toplam kredi stokuna oranını yüzde "
                        "olarak verir ve payın aydan aya farkını yüzde puan olarak "
                        "ekler. Aktif tablo gerektirmez."
                    ),
                    params_model=HousingCreditShareParams,
                ),
                params_model=HousingCreditShareParams,
                handler=analyze_housing_credit_share,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=CREDIT_DEPOSIT_SCRIPT_REF,
                    name_tr="Toplam kredi/mevduat oranı",
                    description_tr=(
                        "BDDK aylık toplam kredi ve toplam mevduat stoklarını, "
                        "kredi/mevduat oranını ve oranın aylık yüzde-puan farkını "
                        "gösterir; en hızlı artış ve düşüş aylarını belirler."
                    ),
                    params_model=CreditDepositRatioParams,
                ),
                params_model=CreditDepositRatioParams,
                handler=analyze_credit_deposit_ratio,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=NPL_RATIO_SCRIPT_REF,
                    name_tr="Takipteki alacakların toplam kredilere oranı",
                    description_tr=(
                        "BDDK aylık takipteki alacak ve toplam kredi stoklarından "
                        "takipteki alacak oranını hesaplar; aylık oran değişimini "
                        "pay ve payda katkılarına tam uzlaştırarak ayırır. Payda yalnız "
                        "toplam kredilerdir; toplam aktif, menkul değer veya başka bir "
                        "paydaya göre pay hesaplamaz."
                    ),
                    params_model=NonperformingLoanRatioParams,
                ),
                params_model=NonperformingLoanRatioParams,
                handler=analyze_nonperforming_loan_ratio,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=REAL_INDEX_SCRIPT_REF,
                    name_tr="Reel konut kredisi endeksi",
                    description_tr=(
                        "Konut kredisi stokunu seçilen baz ayın TÜFE'siyle reel hale "
                        "getirir, baz ay 100 olacak şekilde endeksler ve reel stokun "
                        "aylık yüzde değişimini ekler. Baz ay zorunludur."
                    ),
                    params_model=RealHousingCreditIndexParams,
                ),
                params_model=RealHousingCreditIndexParams,
                handler=analyze_real_housing_credit_index,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=DELTA_REF,
                    name_tr="Dönemlik değişim",
                    description_tr=(
                        "Seçilen kolonun bir önceki döneme göre farkını ekler; "
                        "faiz kolonlarında birim yüzde puandır."
                    ),
                    params_model=DeltaParams,
                ),
                params_model=DeltaParams,
                handler=apply_delta,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=PCT_CHANGE_REF,
                    name_tr="Dönemlik yüzde değişim",
                    description_tr=(
                        "Seçilen seviye kolonunun bir önceki döneme göre yüzde "
                        "değişimini ekler; oran ve faiz kolonlarına uygulanamaz."
                    ),
                    params_model=PctChangeParams,
                ),
                params_model=PctChangeParams,
                handler=apply_pct_change,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=REBASE_INDEX_REF,
                    name_tr="Baz döneme endeksleme",
                    description_tr=(
                        "Seçilen seviye kolonunu verilen baz dönem 100 olacak "
                        "şekilde endeksler; baz dönem tabloda olmalıdır."
                    ),
                    params_model=RebaseIndexParams,
                ),
                params_model=RebaseIndexParams,
                handler=apply_rebase_index,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=RATIO_REF,
                    name_tr="Pay hesaplama",
                    description_tr=(
                        "Bir kolonun diğerine oranını yüzde olarak ekler; "
                        "iki kolon aynı ölçü tipinde ve aynı birimde olmalıdır."
                    ),
                    params_model=RatioParams,
                ),
                params_model=RatioParams,
                handler=apply_ratio,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=DEFLATE_REF,
                    name_tr="Reel hale getirme",
                    description_tr=(
                        "Nominal bir kolonu, tabloda bulunan bir fiyat endeksi "
                        "kolonunu kullanarak seçilen baz dönemin fiyatlarıyla "
                        "ifade eder."
                    ),
                    params_model=DeflateParams,
                ),
                params_model=DeflateParams,
                handler=apply_deflate,
            ),
            RegisteredOperator(
                spec=_operator_spec(
                    script_ref=FILTER_MONTHS_REF,
                    name_tr="Dönem süzme",
                    description_tr=(
                        "Adlandırılmış bir koşulu sağlayan dönemleri tutar; "
                        "koşul kümesi kapalıdır, serbest ifade kabul edilmez."
                    ),
                    params_model=FilterMonthsParams,
                ),
                params_model=FilterMonthsParams,
                handler=apply_filter_months,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q03_KFE_SCRIPT_REF,
                    name_tr="Konut Fiyat Endeksini aktif tabloya ekleme",
                    description_tr=(
                        "Yalnizca aktif Q02 reel konut kredisi tablosuna aylik Konut "
                        "Fiyat Endeksini (KFE) yeni sutun olarak ekler ve onceki butun "
                        "hucreleri korur. Kullanici mevcut tabloya KFE, konut fiyat "
                        "endeksi veya konut fiyatlari sutunu eklemek istediginde bu tarif "
                        "dogrudan ve tam eslesmedir; iliski veya nedensellik testi yapmaz. "
                        "Yalniz Turkiye geneli KFE'yi ekler. Soru bir il, sehir veya bolge "
                        "adi iceriyorsa (or. Istanbul, Ankara, Izmir, Ege) bu tarif secilmez; "
                        "il veya bolge bazli endeks katalogda yoktur."
                    ),
                    params_model=HousingPriceIndexParams,
                    requires_active_artifact=True,
                ),
                params_model=HousingPriceIndexParams,
                handler=append_housing_price_index,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q21_SCRIPT_REF,
                    name_tr="İpotekli konut satış payını ekleme",
                    description_tr=(
                        "Yalnızca aktif Q02 tablosuna ipotekli satışların toplam konut "
                        "satışlarındaki payını, oranını veya yüzdesini yeni sütun olarak "
                        "ekler; faiz düşüş aylarındaki yönü betimsel sayar. Kullanıcı aktif "
                        "tabloya ipotekli satış payı/oranı/yüzdesi eklemeyi istediğinde bu "
                        "tarif doğrudan ve tam eşleşmedir."
                    ),
                    params_model=MortgagedSalesShareParams,
                    requires_active_artifact=True,
                ),
                params_model=MortgagedSalesShareParams,
                handler=append_mortgaged_sales_share,
            ),
            CHANGE_POINT_DEFINITION,
            ANOMALY_DEFINITION,
            LAGGED_ASSOCIATION_DEFINITION,
            RegisteredScript(
                spec=_spec(
                    script_ref=Q17_SCRIPT_REF,
                    name_tr="BDDK aylık konut kredisi stoku (web)",
                    description_tr=(
                        "BDDK Aylık Bülten Excel'inden 2024 konut kredisi ay sonu "
                        "stoklarını hücre konumlarıyla okur; yeni kullandırım "
                        "üretmez, stok/akım sınırını doğrulanmış limitation olarak "
                        "yayımlar."
                    ),
                    params_model=ExtractBddkMonthlyWebParams,
                    public_tool="web_url",
                    input_kind="web_document",
                ),
                params_model=ExtractBddkMonthlyWebParams,
                handler=extract_bddk_monthly_web,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q18_SCRIPT_REF,
                    name_tr="BIST altın işlemleri ve EVDS fiyat yönü",
                    description_tr=(
                        "Borsa İstanbul Altın İşlemleri PDF'inden miktar ve hacimleri "
                        "çıkarır, EVDS BIST altın kapanışı ile örtüşen aylarda yön "
                        "karşılaştırması yapar; nedensellik iddiası yoktur."
                    ),
                    params_model=AnalyzeBistGoldWebParams,
                    public_tool="web_url",
                    input_kind="web_document",
                ),
                params_model=AnalyzeBistGoldWebParams,
                handler=analyze_bist_gold_web,
            ),
            RegisteredScript(
                spec=_spec(
                    script_ref=Q19_SCRIPT_REF,
                    name_tr="OCR toplam kredi ve lakehouse uzlaştırması",
                    description_tr=(
                        "Görselden etiketli toplam kredi stoklarını okur, BDDK aylık "
                        "lakehouse serisiyle uzlaştırır ve eşleşirse yüzde değişimi "
                        "bağımsız hesaplar."
                    ),
                    params_model=ReconcileOcrCreditWebParams,
                    public_tool="web_url",
                    input_kind="web_document",
                ),
                params_model=ReconcileOcrCreditWebParams,
                handler=reconcile_ocr_credit_web,
            ),
            _ratio_change_anomaly_workflow(),
        ))
    )
    registry.require_mvp_composition()
    return registry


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
