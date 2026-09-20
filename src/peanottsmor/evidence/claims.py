"""Closed answer templates built only from verified values and fixed caveats."""

from __future__ import annotations

import re
import unicodedata

from ..contracts import (
    AssertionStatus, EvidenceGrade, RecipePayload, ReportedClaim,
    VerificationReport, VerifiedValue, verification_subject_sha256,
)
from ..scripts.spec import ClaimMaterial, RecipeDefinition


RENDERER_VERSION = "q01_q02_q05_q13_q14_q15_q17_q18_q19_q21@1.6.0"
NOMINAL_CAVEAT_TR = (
    "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."
)
GRADE_CAVEATS = {
    EvidenceGrade.DESCRIPTIVE: "Bu betimsel karşılaştırma nedensellik kanıtı değildir.",
    EvidenceGrade.NOT_TESTABLE: "Bu iddia mevcut veriyle test edilemedi.",
    EvidenceGrade.INCONCLUSIVE: "Analiz bu iddia için yeterli kanıt üretmedi.",
    EvidenceGrade.WEAK_ASSOCIATION: "Bu zayıf birliktelik nedensellik kanıtı değildir.",
    EvidenceGrade.HYPOTHESIS_SUPPORTED: "Hipotez desteklenmektedir; nedensellik kanıtı değildir.",
    EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED: "Nedensellik bu analizle belirlenemedi.",
}

# No current EvidenceGrade authorises a positive causal claim. This policy also
# applies when Q03 arrives; adding a causal grade requires a separate contract.
_CAUSAL_PATTERNS = (
    r"\bneden\s+ol(?:du|ur|mus|makta|acaktir|uyor)\w*\b",
    r"\byol\s+ac(?:ti|ar|mis|maktadir|acaktir|iyor)\w*\b",
    r"\bsebep\s+ol(?:du|ur|mus|uyor)\w*\b",
    r"\bnedensellik\s+kanitlan(?:di|mistir)\b",
    r"\bcaus(?:e[ds]?|ed|es)\b",
    r"\bled\s+to\b",
    r"\bcausal\s+(?:effect|proof)\b",
)


class UnsafeSynthesis(RuntimeError):
    """The material result or proposed output does not authorise publication."""


def enforce_grade_language(text_tr: str, grade: EvidenceGrade) -> None:
    """Refuse positive causal language for every currently supported grade."""

    if grade not in GRADE_CAVEATS:
        raise UnsafeSynthesis("Kayıtlı olmayan evidence grade")
    normalised = unicodedata.normalize("NFKD", text_tr.casefold())
    normalised = "".join(
        character for character in normalised
        if not unicodedata.combining(character)
    ).translate(str.maketrans("ı", "i"))
    if any(re.search(pattern, normalised) for pattern in _CAUSAL_PATTERNS):
        raise UnsafeSynthesis(f"{grade.value} grade'i nedensellik iddiasına izin vermiyor")


def add_required_caveats(payload: RecipePayload) -> RecipePayload:
    """Supply mandatory nonnumeric caveats before property verification.

    A recipe forgetting its warning should not destroy a valid calculation.
    The warning verifier still checks the material that will be published.
    """

    from ..scripts.registry import RegistryError, build_registry

    try:
        registered = build_registry().lookup(payload.result.script_ref)
    except RegistryError as exc:
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok") from exc
    if not isinstance(registered, RecipeDefinition):
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok")
    required = registered.caveat_provider(payload)
    # Staleness is not something a recipe can be relied on to remember: it is a
    # property of the data it happened to read, discovered several layers below
    # it. Collecting the verdicts here means a stale number cannot reach a
    # reader unlabelled because one recipe forgot to ask.
    from ..lakehouse.freshness import observed_stale_caveats

    warnings = list(
        dict.fromkeys(
            [*payload.result.warnings_tr, *required, *observed_stale_caveats()]
        )
    )
    result = payload.result.model_copy(update={"warnings_tr": warnings})
    return payload.model_copy(update={"result": result})


def _verified_values(
    payload: RecipePayload, report: VerificationReport,
    *, requirement_id: str, required_verifiers: set[str],
) -> dict[str, VerifiedValue]:
    if not report.safe_to_synthesize:
        raise UnsafeSynthesis(
            "Doğrulama raporu senteze izin vermedi: "
            + ", ".join(report.blocking_failure_codes)
        )
    if report.script_ref != payload.result.script_ref:
        raise UnsafeSynthesis("Doğrulama raporu başka bir script'e ait")
    if report.subject_sha256 != verification_subject_sha256(payload):
        raise UnsafeSynthesis("Sonuç doğrulamadan sonra değişti")
    if requirement_id not in report.covered_requirement_ids:
        raise UnsafeSynthesis("Claim gereksinimi doğrulama raporunda kapsanmıyor")
    checks = {check.verifier_id: check for check in report.checks}
    if len(checks) != len(report.checks):
        raise UnsafeSynthesis("Doğrulama raporu yinelenen kontrol içeriyor")
    for verifier_id in required_verifiers:
        check = checks.get(verifier_id)
        allowed = {AssertionStatus.PASSED}
        if verifier_id == "deflate.reference_month_matches_request":
            allowed.add(AssertionStatus.NOT_APPLICABLE)
        if check is None or check.status not in allowed:
            raise UnsafeSynthesis(f"Claim için zorunlu kontrol eksik: {verifier_id}")
    values = {value.name: value for value in report.verified_values}
    if len(values) != len(report.verified_values):
        raise UnsafeSynthesis("Yinelenen verified value adı")
    evidence_id = payload.evidence.get("evidence_id")
    if evidence_id not in payload.result.evidence_ids:
        raise UnsafeSynthesis("Claim evidence kimliği script sonucu ile uyuşmuyor")
    expected_producer = (
        f"{payload.result.script_ref.script_id}@{payload.result.script_ref.version}"
    )
    if any(
        value.artifact_ref != evidence_id or value.computed_by != expected_producer
        for value in values.values()
    ):
        raise UnsafeSynthesis("Verified value provenance bağı uyuşmuyor")
    return values


#: A number as a reader sees it: digits, optionally joined by a separator that
#: keeps them one token — `2024-06`, `1.234,56`, `2025=100`.
_NUMBER = re.compile(r"\d+(?:[.,:/=-]\d+)*")


def _unverified_numbers(text_tr: str, values: dict[str, VerifiedValue]) -> list[str]:
    """Return the numbers in `text_tr` that no verified value accounts for.

    Verified values are removed whole and longest-first, so `2025=100` is
    recognised as one index base rather than as the digits 2025 and 100.
    """

    residue = text_tr
    for rendered in sorted(
        (str(value.value) for value in values.values()), key=len, reverse=True
    ):
        residue = residue.replace(rendered, " ")
    return _NUMBER.findall(residue)


def _count(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(item.value, int):
        raise UnsafeSynthesis(f"Doğrulanmış sayaç eksik: {name}")
    if item.value < 0:
        raise UnsafeSynthesis(f"Doğrulanmış sayaç negatif: {name}")
    return item.value


def _number(values: dict[str, VerifiedValue], name: str) -> float:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(
        item.value, (int, float)
    ):
        raise UnsafeSynthesis(f"Doğrulanmış sayı eksik: {name}")
    return float(item.value)


def _months_text(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not re.fullmatch(
        r"\d{4}-(0[1-9]|1[0-2])(?:, \d{4}-(0[1-9]|1[0-2]))*", item.value
    ):
        raise UnsafeSynthesis(f"Doğrulanmış ay listesi eksik: {name}")
    return item.value


def _month(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not re.fullmatch(
        r"\d{4}-(0[1-9]|1[0-2])", item.value
    ):
        raise UnsafeSynthesis(f"Doğrulanmış ay eksik: {name}")
    return item.value


def _year(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if (
        item is None
        or isinstance(item.value, bool)
        or not isinstance(item.value, int)
        or not 1900 <= item.value <= 2100
    ):
        raise UnsafeSynthesis(f"Doğrulanmış yıl eksik: {name}")
    return item.value


def _text(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not item.value.strip():
        raise UnsafeSynthesis(f"Doğrulanmış metin eksik: {name}")
    return item.value


def _direction_tr(direction: str) -> str:
    mapping = {"up": "yükseldi", "down": "geriledi", "unchanged": "değişmedi"}
    text = mapping.get(direction)
    if text is None:
        raise UnsafeSynthesis(f"Doğrulanmış yön geçersiz: {direction}")
    return text


#: What each continuation operation computed, as the answer states it.
_CONTINUATION_PHRASES: dict[str, str] = {
    "ratio": "{column} sütununun {other_column} sütununa oranı (yüzde)",
    "pct_change": "{column} sütununun aylık yüzde değişimi",
    "delta": "{column} sütununun aylık farkı",
    "rebase_index": "{column} sütununun {base_period} = 100 endeksi",
    "deflate": (
        "{column} sütununun {other_column} fiyat endeksiyle {base_period} "
        "fiyatlarına çevrilmiş reel değeri"
    ),
}


def _continuation_answer(values: dict[str, VerifiedValue]) -> tuple[str, tuple[str, ...]]:
    """The continuation sentence, from verified names and counts only."""

    operation = str(values["operation"].value)
    fields = {
        name: str(values[name].value)
        for name in ("column", "other_column", "base_period")
        if name in values
    }
    try:
        computed = _CONTINUATION_PHRASES[operation].format(**fields)
    except KeyError as exc:
        raise UnsafeSynthesis(f"İşlem için doğrulanmış değer eksik: {exc}") from exc
    start, end = _month(values, "start_month"), _month(values, "end_month")
    rows, empty = _count(values, "row_count"), _count(values, "empty_cell_count")
    new_column = values["new_column"].value
    answer = (
        f"{computed}, {new_column} sütunu olarak eklendi; {start}–{end} dönemindeki "
        f"{rows} aylık satır ve önceki sütunlar korundu."
    )
    if empty:
        answer += f" Tanımsız veya girdisi eksik {empty} hücre boş bırakıldı."
    used = ["operation", "new_column", "start_month", "end_month", "row_count", "empty_cell_count"]
    used.extend(fields)
    return answer, tuple(used)


def _publish_claim_material(
    payload: RecipePayload,
    report: VerificationReport,
    *,
    requirement_id: str,
    values: dict[str, VerifiedValue],
    material: ClaimMaterial,
) -> RecipePayload:
    """Apply the shared warning, grade and evidence guards to recipe-owned text."""

    extra_warnings: list[str] = []
    for warning in payload.result.warnings_tr:
        if warning in material.caveats_tr:
            continue
        unverified = _unverified_numbers(warning, values)
        if unverified:
            raise UnsafeSynthesis(
                "Uyarıdaki sayılar doğrulanmış değerlere bağlı değil: "
                + ", ".join(unverified)
            )
        extra_warnings.append(warning)
    warnings = list(dict.fromkeys([*material.caveats_tr, *extra_warnings]))
    for text in (material.answer_tr, *warnings):
        enforce_grade_language(text, material.grade)
    try:
        value_ids = [values[name].value_id for name in material.used_value_names]
    except KeyError as exc:
        raise UnsafeSynthesis(f"Claim doğrulanmamış değer istedi: {exc}") from exc
    claim = ReportedClaim(
        claim_id=f"{report.run_id}:answer",
        requirement_id=requirement_id,
        text_tr=material.answer_tr,
        grade=material.grade,
        verified_value_ids=value_ids,
        evidence_id=str(payload.evidence["evidence_id"]),
        caveats_tr=list(material.caveats_tr),
    )
    evidence = {
        **payload.evidence,
        "verification": report.model_dump(mode="json"),
        "verified_values": [value.model_dump(mode="json") for value in values.values()],
        "claims": [claim.model_dump(mode="json")],
        "grade": material.grade.value,
        "renderer_version": RENDERER_VERSION,
    }
    result = payload.result.model_copy(update={"warnings_tr": warnings})
    return payload.model_copy(
        update={"answer_tr": material.answer_tr, "result": result, "evidence": evidence}
    )


def render_verified_payload(
    payload: RecipePayload, report: VerificationReport
) -> RecipePayload:
    """Build registered answer text from VerifiedValue records; never pass recipe prose."""

    script = payload.result.script_ref
    if script.version != "1.0.0":
        raise UnsafeSynthesis("Bu script sürümü için kayıtlı claim renderer yok")
    from ..scripts.registry import RegistryError, build_registry

    try:
        registered = build_registry().lookup(script)
    except RegistryError as exc:
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok") from exc
    if not isinstance(registered, RecipeDefinition):
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok")
    if (
        payload.result.status not in registered.claimable_statuses
        or payload.result.error_code
    ):
        raise UnsafeSynthesis("Başarılı olmayan recipe sonucu claim olarak yayımlanamaz")
    values = _verified_values(
        payload,
        report,
        requirement_id=registered.requirement_ids[0],
        required_verifiers=set(registered.claim_verifier_ids(payload)),
    )
    try:
        material = registered.claim_renderer(values, payload)
    except (KeyError, TypeError, ValueError) as exc:
        raise UnsafeSynthesis(str(exc)) from exc
    return _publish_claim_material(
        payload,
        report,
        requirement_id=registered.requirement_ids[0],
        values=values,
        material=material,
    )
