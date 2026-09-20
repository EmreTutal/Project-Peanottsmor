"""Lakehouse Approval Policy engine and evaluator (C4).

Evaluates risky operations against approval policies and prepares typed
ApprovalRequests for the confirmation gate.
"""

from __future__ import annotations

from ..contracts.approval import (
    ApprovalPolicy,
    ApprovalRequest,
    DecisionKind,
    UserDecision,
)
from ..contracts.mvp import ClarificationOption
from .datasets import LakehouseError

DEFAULT_APPROVAL_POLICIES: dict[DecisionKind, ApprovalPolicy] = {
    DecisionKind.EXTERNAL_FETCH: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.INFERRED_SERIES: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.DROPPED_PERIODS: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.LOW_COVERAGE: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.COSTLY_FETCH: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.CATALOG_WRITE: ApprovalPolicy.REQUIRE_CONFIRMATION,
    DecisionKind.FINAL_PUBLISH: ApprovalPolicy.AUTO_ALLOW,
}

DEFAULT_APPROVAL_OPTIONS: tuple[ClarificationOption, ...] = (
    ClarificationOption(choice_id=UserDecision.APPROVE.value, label_tr="Onayla ve devam et"),
    ClarificationOption(choice_id=UserDecision.EDIT.value, label_tr="Düzenleyip devam et"),
    ClarificationOption(choice_id=UserDecision.REJECT.value, label_tr="Reddet ve iptal et"),
    ClarificationOption(choice_id=UserDecision.RESPOND.value, label_tr="Ek bilgiyle yanıtla"),
)


def evaluate_approval(
    decision_kind: DecisionKind,
    *,
    policy: ApprovalPolicy | None = None,
    impact_details: dict[str, object] | None = None,
    custom_title: str | None = None,
    custom_summary: str | None = None,
) -> ApprovalRequest | None:
    """Evaluate whether an action may proceed automatically or requires user confirmation."""
    effective_policy = policy or DEFAULT_APPROVAL_POLICIES.get(
        decision_kind, ApprovalPolicy.REQUIRE_CONFIRMATION
    )
    details = dict(impact_details or {})

    if effective_policy is ApprovalPolicy.DENY:
        raise LakehouseError(
            "policy_denied",
            f"İşlem sistem onay politikası gereği engellendi: {decision_kind.value}",
        )

    if effective_policy is ApprovalPolicy.AUTO_ALLOW:
        return None

    # Construct request when confirmation is required
    titles = {
        DecisionKind.EXTERNAL_FETCH: "Harici Kaynaktan Veri Çekme Onayı",
        DecisionKind.INFERRED_SERIES: "Tahmin Edilen Seri Kimliği Onayı",
        DecisionKind.DROPPED_PERIODS: "Ortak Dönem Kırpma (Dönem Kaybı) Onayı",
        DecisionKind.LOW_COVERAGE: "Düşük Kapsam ile Devam Etme Onayı",
        DecisionKind.COSTLY_FETCH: "Yüksek Maliyetli Yeniden Çekim Onayı",
        DecisionKind.CATALOG_WRITE: "Kataloga Harici Seri Terfisi ve Yazma Onayı",
        DecisionKind.FINAL_PUBLISH: "Nihai Yanıt Yayımlama Onayı",
    }
    title = custom_title or titles.get(decision_kind, "Kullanıcı Onayı Gerekiyor")

    summaries = {
        DecisionKind.EXTERNAL_FETCH: f"Harici adrese ağ isteği yapılacak: {details.get('target_url', 'belirtilmemiş')}",
        DecisionKind.INFERRED_SERIES: f"Seri doğrudan katalog eşleşmesi değil, model/tahmin ile seçildi: {details.get('series_id', '')}",
        DecisionKind.DROPPED_PERIODS: f"Kesişim join işlemi nedeniyle {len(details.get('dropped_periods', []))} dönem tablodan düşecek",
        DecisionKind.LOW_COVERAGE: f"Serinin dönem kapsamı hedeflenen analizin altında: {details.get('coverage', '')}",
        DecisionKind.COSTLY_FETCH: "Önbellek yerine yeni ağ sorgusu çalıştırılacak",
        DecisionKind.CATALOG_WRITE: f"Harici seri kalıcı olarak kataloga ve lakehouse'a kaydedilecek: {details.get('series_id', '')}",
        DecisionKind.FINAL_PUBLISH: "Sonuçlar kullanıcıya yayımlanacak",
    }
    summary = custom_summary or summaries.get(decision_kind, "Bu işlem için onayınız gerekmektedir.")

    return ApprovalRequest(
        decision_kind=decision_kind,
        policy=effective_policy,
        title_tr=title,
        summary_tr=summary,
        impact_details=details,
        options=DEFAULT_APPROVAL_OPTIONS,
    )
