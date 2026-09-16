"""Turn a refusal code into a sentence the person who asked can act on.

Error codes are routing signals: the graph branches on them, the boundary maps
them to a status, tests assert on them. None of that makes them an answer. Up
to now they were also the user-facing text -- `answer_tr=str(exc)` handed the
library's own words straight to the screen, and the UI printed the code after
them in a red box. Someone who asked about SME loan rates read
"bddk.sme_loans katalogda kayitli degil" and a parenthesised
`series_not_registered`.

Not answering is a legitimate outcome here, not a malfunction. The product
refuses on purpose: it will not report a number it cannot verify. A refusal
that reads like a crash hides that on-purpose-ness, so this module says what
was not done and why, in the voice Q20 already used -- the one place that got
it right before this existed.

Two rules hold the layer honest:

- The explanation never contains the error code, an internal identifier, or an
  exception's repr. `explain_refusal` is total: an unknown code gets a generic
  refusal sentence, never the code itself.
- The explanation is a fixed template, not generated prose. Everything else in
  this system refuses to let a model author what it cannot verify; the text
  around a refusal is held to the same rule.

Where the library's own message names something the asker chose -- a series, a
period, a column -- that message is appended as a second sentence. The set is
curated in `_DETAIL_CODES` rather than open, because most refusal messages end
in a policy clause written for whoever maintains the rule, and pasting those
back into the answer is what this module exists to stop.
"""

from __future__ import annotations

#: The sentence used when a code reaches here without an entry. It still
#: explains rather than reports: an unmapped code is our gap, not the asker's.
GENERIC_EXPLANATION = (
    "Bu soruyu şu an cevaplayamıyorum ve nedenini tam olarak adlandıramıyorum. "
    "Doğrulayamadığım bir sayı üretmektense durmayı tercih ediyorum; soruyu "
    "biraz daha dar bir biçimde sorarsanız yeniden deneyebilirim."
)

#: Refusal code -> what was not done, why, and what would move it forward.
#: Wording rule: name the limit, then the way around it. No code, no id, and
#: never "sistem" as the subject of the sentence.
EXPLANATIONS: dict[str, str] = {
    # --- Selection and planning -------------------------------------------
    "unsupported_question": (
        "Sorunuzu anladım ama bu hesabı yapan kayıtlı bir tarifim yok. "
        "Yalnızca önceden yazılmış ve doğrulanmış tarifleri çalıştırıyorum; "
        "soru başına yeni bir hesap uydurmuyorum, çünkü uydurduğum bir hesabın "
        "sonucunu karşılaştırabileceğim bir ölçüt olmaz. Elimdeki tarifler "
        "konut kredisi ve faizi, reelleştirme, tüketici kredisi dağılımı, il "
        "bazında kredi-mevduat ve ipotekli satış payı konularını kapsıyor."
    ),
    "missing_context": (
        "Bu işlem mevcut bir tablonun üzerine ekleme yapıyor, elimde ise henüz "
        "bir tablo yok. Önce tabloyu oluşturan soruyu sorun, ardından bu isteği "
        "tekrarlayın; o zaman aynı satırların üzerine çalışabilirim."
    ),
    "selection_invalid": (
        "Sorunuzu hangi tarife yönlendireceğimi belirleyemedim. Seçim adımı "
        "okunabilir bir sonuç vermedi ve tahminle bir tarif çalıştırmıyorum, "
        "çünkü yanlış tarif sessizce yanlış bir sayı üretir. Soruyu biraz daha "
        "açık yazarsanız yeniden deneyebilirim."
    ),
    "selector_unavailable": (
        "Soruyu yönlendiren modele şu an ulaşamıyorum, bu yüzden hiçbir hesap "
        "başlatılmadı. Verilerde ya da sorunuzda bir sorun yok; bağlantı "
        "düzeldiğinde aynı soru olduğu gibi çalışır."
    ),
    "script_not_registered": (
        "Bu soru için seçilen tarif kayıtlı tarifler arasında bulunmuyor, o "
        "yüzden çalıştırmadım. Kayıt dışı bir hesabı çalıştırmak, sonucunu "
        "doğrulayacak kuralın da olmaması demek olurdu."
    ),
    "arguments_invalid": (
        "Sorudan çıkardığım parametreler seçilen tarifin kabul ettiği aralığa "
        "uymuyor, bu yüzden hesabı başlatmadım. Dönemi ya da kapsamı daha açık "
        "belirtirseniz doğru parametrelerle çalıştırabilirim."
    ),
    # --- Catalogue and coverage -------------------------------------------
    "series_not_registered": (
        "Sorunuzun gerektirdiği seri veri kataloğumda kayıtlı değil, bu yüzden "
        "hesap yapmadım. Yalnızca kaynağı, birimi ve kapsamı önceden kayda "
        "geçmiş serilerle çalışıyorum; benzer bir seriyle yaklaşık sonuç "
        "üretmek, size doğruluğunu savunamayacağım bir sayı vermek olurdu."
    ),
    "series_not_ready": (
        "Sorunuzun gerektirdiği seri katalogda var ama henüz yayımlanmış "
        "durumda değil. İncelemesi tamamlanmadan üzerinden sayı üretmiyorum."
    ),
    "series_not_materialised": (
        "Seri kayıtlı ve yayımlanmış görünüyor, ancak sayıları tutan dosyaya "
        "ulaşamadım. Bu bizim tarafımızdaki bir eksiklik, sorunuzda bir sorun "
        "yok; veri yerine konduğunda aynı soru çalışır."
    ),
    "data_out_of_range": (
        "İstediğiniz dönem elimdeki verinin kapsadığı aralığın dışında kalıyor, "
        "bu yüzden o dönem için sayı üretmedim. Kapsam içindeki bir aralık "
        "sorarsanız hesaplayabilirim."
    ),
    "panel_requires_entity": (
        "Bu veri il bazında tutuluyor, yani her dönem için tek bir satır yok. "
        "Hangi ili istediğinizi söylerseniz o ilin serisini çıkarabilirim."
    ),
    "panel_entity_unknown": (
        "Adını verdiğiniz birimi il listesinde bulamadım, bu yüzden en yakın "
        "ismi seçmek yerine durdum. Yanlış il üzerinden üretilmiş bir sayı, hiç "
        "sayı vermemekten daha yanıltıcı olurdu."
    ),
    #: Keyed on what happened rather than on a routing code: the store raises
    #: several codes here and the asker's situation is the same in all of them.
    "active_artifact_unavailable": (
        "Üzerine çalışmam gereken tabloyu açamadım, bu yüzden eklemeyi "
        "yapmadım. Tabloyu oluşturan soruyu yeniden sorarsanız devam edebiliriz."
    ),
    # --- Operator refusals -------------------------------------------------
    "column_not_found": (
        "Hesabın dayandığı sütun tabloda yok, bu yüzden işlemi yapmadım. "
        "Tablodaki mevcut sütunlardan biriyle sorarsanız devam edebilirim."
    ),
    "column_already_exists": (
        "Üretilecek sütunun adı tabloda zaten kullanılıyor. Var olan bir sütunun "
        "üzerine yazmıyorum, çünkü o sütuna dayanan önceki sonuçların izi "
        "kaybolurdu."
    ),
    "measure_type_unsupported": (
        "Bu işlem seçilen sütunun ölçü tipine uygun değil; örneğin bir stok ile "
        "bir oran aynı biçimde toplanmaz. Uygun tipte bir sütun belirtirseniz "
        "hesaplayabilirim."
    ),
    "base_period_out_of_range": (
        "Baz olarak verdiğiniz dönem tablonun kapsadığı aralıkta değil, bu "
        "yüzden endeksi kurmadım. Aralık içindeki bir ayı baz alırsanız "
        "hesaplayabilirim."
    ),
    "unit_mismatch": (
        "Birleştirilecek sütunların birimleri birbirini tutmuyor. Farklı "
        "birimdeki sayıları dönüştürmeden bir araya getirmiyorum; sonuç doğru "
        "görünür ama yanlış olurdu."
    ),
    "predicate_unknown": (
        "Filtre koşulunu tanıyamadım, bu yüzden hiçbir satırı elemedim. "
        "Tanımadığım bir koşulu yorumlamaya çalışmak, sessizce yanlış satırları "
        "atmak anlamına gelirdi."
    ),
    "filter_matched_no_period": (
        "Koşul incelenen dönemlerin hiçbirinde sağlanmadı. Bu bir hata değil, "
        "sonucun kendisi: aradığınız durum bu aralıkta hiç oluşmamış. Daha geniş "
        "bir aralık ya da daha gevşek bir eşik farklı bir cevap verebilir."
    ),
    # --- Run-level gates ---------------------------------------------------
    "data_limitation": (
        "Bu soruyu cevaplamak için gereken verinin bir kısmı elimde yok, bu "
        "yüzden eksik veriyle bir sonuç üretmedim. Eksik parçayı tahminle "
        "doldurmak, size doğruluğunu gösteremeyeceğim bir sayı vermek olurdu."
    ),
    "claim_rendering_blocked": (
        "Hesap tamamlandı ama sonucun bağımsız doğrulaması geçmedi, bu yüzden "
        "sayıları göstermiyorum. Doğrulamayı geçmemiş bir sonucu sunmak, bu "
        "ürünün tek güvencesini ortadan kaldırırdı."
    ),
    "verifier_not_registered": (
        "Bu sonucu kontrol edecek doğrulama kuralı kayıtlı değil, dolayısıyla "
        "sonucu yayımlamadım. Kontrolden geçmemiş bir sayı, doğrulanmış bir sayı "
        "gibi görünmemeli."
    ),
    "plan_cannot_be_validated": (
        "Kurduğum adım planı kendi kurallarımdan geçmedi, bu yüzden hiçbir adımı "
        "çalıştırmadım. Planı doğrulamadan yürütmek, sonucun nereden geldiğini "
        "gösteremem demek olurdu."
    ),
    "no_registered_remediation": (
        "Çalışma bir kontrolde durdu ve bu durum için kayıtlı bir düzeltme yolum "
        "yok. Kural dışına çıkıp devam etmek yerine durdum."
    ),
    "budget_exhausted": (
        "Bu soru için ayrılan çalıştırma bütçesi doldu ve kalan adımlar "
        "yürütülmedi. Soruyu daha dar bir kapsamda sorarsanız bütçe içinde "
        "tamamlanabilir."
    ),
    #: Both are `budget_exhausted` to the router, and two different situations
    #: to the asker: one ran out of questions, the other out of retries.
    "clarification_budget_exhausted": (
        "Bu soru için ayrılan netleştirme hakkı doldu; aynı şeyi ikinci kez "
        "sormuyorum. Eksik kalan noktayı sorunuzun içinde belirtirseniz baştan "
        "çalıştırabilirim."
    ),
    "revision_budget_exhausted": (
        "Sonuç bir kontrolde takıldı ve düzeltmeyi deneme hakkım doldu. "
        "Elimde kalan doğrulanmamış sayıyı size vermektense durdum; sorunun "
        "kapsamını daraltırsanız yeniden deneyebiliriz."
    ),
    "data_precondition_failed": (
        "Okuduğum veri dosyası beklediğim yapıya uymuyor, bu yüzden üzerinden "
        "hesap yapmadım. Bu bizim tarafımızdaki bir sorun, sorunuzda değil."
    ),
    "execution_failed": (
        "Hesap sırasında beklemediğim bir durumla karşılaştım ve yarım kalmış bir "
        "sonucu size vermedim. Bu bizim tarafımızdaki bir sorun; düzeltildikten "
        "sonra aynı soru çalışır."
    ),
    # --- Clarification protocol -------------------------------------------
    "clarification_required": (
        "Devam etmeden önce bir seçim yapmanız gerekiyor. Sizin adınıza "
        "seçseydim, hangi varsayımla çalıştığımı göremezdiniz."
    ),
    "clarification_invalid": (
        "Gelen seçim beklediğim seçeneklerle eşleşmedi, bu yüzden işleme "
        "almadım. Seçeneklerden birini işaretleyip tekrar gönderin."
    ),
    "clarification_not_pending": (
        "Şu an bekleyen bir seçim yok, dolayısıyla gönderilen yanıtı "
        "uygulayacak bir yer bulamadım. Sorunuzu doğrudan yazarsanız baştan "
        "çalıştırabilirim."
    ),
    "clarification_already_pending": (
        "Zaten cevabını beklediğim bir seçim var. Önce onu sonuçlandıralım, "
        "sonra yeni isteğe geçelim."
    ),
    "duplicate_command": (
        "Bu isteği daha önce almıştım ve ikinci kez çalıştırmadım. Aynı komutun "
        "tekrarı, ilk çalıştırmanın sonucunu sessizce değiştirebilirdi."
    ),
}

#: Codes whose library message names something the asker chose -- a series, a
#: period, a column -- and is therefore worth repeating after the explanation.
#: Every other code's message ends in a rule written for maintainers, and that
#: is exactly what this module keeps off the screen.
_DETAIL_CODES = frozenset(
    {
        "series_not_registered",
        "series_not_ready",
        "data_out_of_range",
        "panel_entity_unknown",
        "column_not_found",
        "base_period_out_of_range",
        "filter_matched_no_period",
    }
)


def explain_refusal(error_code: str, detail: str | None = None) -> str:
    """Explain a refusal in the asker's terms. Never raises, never leaks a code.

    `detail` is the library's own message. It is appended only for the codes in
    `_DETAIL_CODES`; elsewhere it is dropped, because "why we stopped" is what
    the asker needs and the rest is written for whoever maintains the rule.
    """

    explanation = EXPLANATIONS.get(error_code, GENERIC_EXPLANATION)
    if error_code in _DETAIL_CODES and detail:
        trimmed = " ".join(detail.split()).rstrip(".")
        if trimmed:
            explanation = f"{explanation} Karşılaştığım durum: {trimmed}."
    return explanation


def is_explained(error_code: str) -> bool:
    """Whether this code has its own sentence rather than the generic one."""

    return error_code in EXPLANATIONS
