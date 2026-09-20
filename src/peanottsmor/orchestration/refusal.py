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
        "sonucunu karşılaştırabileceğim bir ölçüt olmaz. Kayıtlı yetenek "
        "başlıklarını kullanarak soruyu daraltırsanız yeniden deneyebilirim."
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
    # --- Agentic mod: adım adım planlayan ikinci bar ------------------------
    "action_invalid": (
        "Ajan bu adımda okunabilir bir sonraki aksiyon üretemedi, o yüzden "
        "adımı çalıştırmadım. Tahminle bir aksiyon seçmek, yanlış aracı yanlış "
        "veride çalıştırıp sessizce hatalı bir sonuç üretebilirdi. Soruyu biraz "
        "daha açık yazarsanız yeniden deneyebilirim."
    ),
    "planner_unavailable": (
        "Ajanın bir sonraki adımı seçmesini sağlayan modele şu an ulaşamıyorum, "
        "bu yüzden çalışma başlatılmadı. Verilerde ya da sorunuzda bir sorun "
        "yok; bağlantı düzeldiğinde aynı soru olduğu gibi çalışır."
    ),
    "plan_unchanged": (
        "Ajan analiz planını değiştirmeden yeniden bildirdi, bu yüzden turu "
        "revizyon saymadım ve adımı çalıştırmadım. Değişmeyen bir planı yeniden "
        "onaylamak, kalan adımları çalıştırmadan bütçeyi tüketirdi. Aynı soruyu "
        "yeniden sorabilirsiniz."
    ),
    "planner_timeout": (
        "Ajanın bir sonraki adımı seçmesi için tanınan süre doldu, bu yüzden "
        "adımı çalıştırmadım. Model yanıt veriyordu ama beklenenden yavaştı; "
        "verilerde ya da sorunuzda bir sorun yok. Aynı soruyu yeniden "
        "sorabilir, ya da kapsamı biraz daraltarak daha kısa bir plan "
        "isteyebilirsiniz."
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
    "rate_limited": (
        "Çok sık işlem başlatıldı, bu yüzden yeni hesaba başlamadım. Kısa bir "
        "süre sonra tekrar deneyin; bekleyen bir hesap varsa önce onun "
        "sonucunu görürsünüz."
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
    "dataset_not_found": (
        "İstenen veri kümesi katalogda kayıtlı değil, bu yüzden okuma yapamadım. "
        "Yalnızca doğrulanmış ve kataloğa alınmış veri kümelerini kullanıyorum; "
        "kayıtlı veri adlarını kontrol ederseniz yeniden deneyebilirim."
    ),
    "policy_denied": (
        "Bu işlem güvenlik ya da onay politikası gereği durduruldu. "
        "Onay gerektiren adımlarda izin almadan ilerlemiyorum; "
        "işlem parametrelerini değiştirerek yeniden deneyebilirsiniz."
    ),
    "schema_tampered_or_drifted": (
        "Veri tablosunun yapısı ya da içeriği doğrulandığı andan sonra değiştiği "
        "için işlem durduruldu. Değişmiş veya müdahale edilmiş veriden hesap "
        "yapmıyorum; verinin yeniden doğrulanması gerekir."
    ),
    "quality_gate_failed": (
        "Veri kümesinin kalite ve doğrulama raporu beklenen standartları sağlamıyor veya bozulmuş görünüyor. "
        "Güvenlik ve veri tutarlılığı ilkeleri gereği doğrulanmamış veriyle işlem yürütülmez."
    ),
    "coverage_incomplete": (
        "Birleştirilmek istenen serilerin dönem kapsamları tam olarak örtüşmüyor. "
        "Tam kapsam kuralı seçildiğinde eksik dönemlerin sessizce düşürülmesine izin verilmez."
    ),
    "join_key_missing": (
        "Tabloları birleştirmek için belirlenen zaman veya varlık anahtarları veri şemasında bulunamadı. "
        "Birleştirme işleminin yapılabilmesi için ortak anahtar kolonlarının tanımlı olması gerekir."
    ),
    "join_cardinality_violation": (
        "Birleştirme yapılacak tablolarda mükerrer anahtarlar tespit edildi ve beklenen bire bir eşleşme sağlanamadı. "
        "Kartezyen çoğalma ve hatalı toplamları önlemek için işlem durduruldu."
    ),
    "series_binding_mismatch": (
        "İstenen seri ilgili veri kümesinin kayıtlı kolon bağlamaları arasında yer almıyor. "
        "Şema ile veri içeriği arasındaki uyumsuzluk nedeniyle işlem güvenli biçimde sonlandırıldı."
    ),
    "mixed_grain_unsupported": (
        "Birleştirilmek istenen serilerin zaman aralıkları ve frekansları birbiriyle örtüşmüyor. "
        "Farklı sıklıktaki serileri dönüştürme kuralı olmadan yan yana getirmek yanıltıcı sonuç doğurur."
    ),
    "join_semantics_incompatible": (
        "Birleştirilecek serilerin birim veya ölçü türleri istenen semantik kurala uymuyor. "
        "Uyumsuz ölçüleri aynı hesapta sessizce kullanmak sonucu yanıltıcı kılacağı için işlemi durdurdum."
    ),
    "multi_dataset_join_unsupported": (
        "Tek adımda ikiden fazla veri kümesini güvenli biçimde birleştiren kayıtlı bir plan yok. "
        "İşlemin ikili ve ayrı ayrı doğrulanabilir join adımlarına bölünmesi gerekir."
    ),
    "multi_series_cross_dataset_unsupported": (
        "Birden fazla veri kümesindeki çoklu seriler için açık bir join planı gerekiyor. "
        "Hangi serilerin hangi anahtarla eşleşeceği belirtilmeden tablo üretmedim."
    ),
    "approval_required": (
        "Bu adım kaynağa canlı bir ağ çağrısı yapacaktı ve bunun için sizin onayınız gerekiyor. "
        "Dışarıya giden isteği onay almadan başlatmıyorum; onaylarsanız aynı adımı kaldığı yerden sürdürebilirim."
    ),
    "source_policy_violation": (
        "İstek, kaynak adaptörünün izin verdiği sınırların dışına çıkıyor; istenen dönem "
        "veya kaynak kimliği politikayla uyuşmuyor. Sınırı aşan bir çağrıyı göndermek yerine "
        "işlemi durdurdum."
    ),
    "source_rate_limited": (
        "Kaynağın hız sınırına takıldığım için veriyi bu denemede alamadım. "
        "Sınır aşılmışken istek yinelemek erişimi büsbütün kapatabileceğinden bir süre sonra tekrar denemek gerekir."
    ),
    # --- Web boundary: what the caller asked for ---------------------------
    "url_invalid": (
        "Verdiğiniz bağlantıyı okuyamadım; adres geçerli bir biçimde değil. "
        "Bağlantıyı olduğu gibi yapıştırırsanız yeniden deneyebilirim."
    ),
    "url_policy_denied": (
        "Bu adres, dışarı çıkmama izin verilen yerler arasında değil, bu yüzden "
        "istek göndermedim. Yalnızca önceden onaylanmış kaynaklara bağlanıyorum; "
        "sınır, veriyi nereden aldığımın izlenebilir kalması için var."
    ),
    "web_url_disabled": (
        "Dış bağlantı okuma özelliği bu ortamda yönetici tarafından kapatılmış, "
        "bu yüzden adrese istek göndermedim. Özellik açılmadan web belgesinden "
        "sonuç üretmiyorum."
    ),
    "unsafe_redirect": (
        "Bağlantı beni izin verilmeyen başka bir adrese yönlendirdi ve "
        "yönlendirmeyi izlemedim. Başladığım yerden farklı bir yere varmak, "
        "kaynağını gösteremeyeceğim bir veri getirmek olurdu."
    ),
    "mime_mismatch": (
        "Adres bir dosya türü vaat ediyor, gelen içerik başka türden. Bu "
        "uyuşmazlıkta içeriği yorumlamayı denemiyorum; yanlış biçimde okunmuş "
        "bir belge, sessizce yanlış sayılar üretir."
    ),
    "unsupported_media_type": (
        "Bu dosya türünü okuyamıyorum. Desteklediklerim Excel, PDF, CSV ve "
        "görsel; bunlardan biri olarak verirseniz işleyebilirim."
    ),
    "unsupported_content_encoding": (
        "Belgenin sıkıştırma ya da kodlama biçimini çözemedim, bu yüzden "
        "içeriğini okumadım. Sıkıştırılmamış bir sürümü işe yarar."
    ),
    "unsupported_active_content": (
        "Belge makro ya da çalıştırılabilir içerik taşıyor; böyle bir dosyayı "
        "açmıyorum. Bu bir güvenlik sınırı ve dosyaya özel bir şüphe değil."
    ),
    "candidate_not_found": (
        "Belgeyi açtım ama içinde aradığınız tabloyu ya da değeri bulamadım. "
        "Belgedeki hangi bölüm ya da sayfa olduğunu söylerseniz oraya bakabilirim."
    ),
    "malformed_document": (
        "Belge açıldı ama yapısı beklediğim gibi değil ve doğru okuduğumdan emin "
        "olamadım. Emin olmadığım bir okumadan sayı türetmiyorum."
    ),
    # --- Web boundary: the source, not the request -------------------------
    "search_backend_unavailable": (
        "Arama servisine şu an ulaşamıyorum, bu yüzden kaynak aramadım. "
        "Sorunuzda bir sorun yok; servis döndüğünde aynı istek çalışır."
    ),
    "search_no_results": (
        "Arama hiçbir sonuç döndürmedi, dolayısıyla dayanacağım bir kaynak "
        "bulamadım. Aradığınız şeyi farklı sözcüklerle tarif ederseniz yeniden "
        "deneyebilirim."
    ),
    "resource_unavailable": (
        "Bağlantıdaki kaynağa ulaşamadım; adres yanıt vermedi ya da içerik "
        "kaldırılmış. Erişebildiğim bir kopyası varsa onunla çalışabilirim."
    ),
    "fetch_timeout": (
        "Kaynak ayrılan sürede yanıt vermedi ve yarım inen bir belgeden sayı "
        "okumadım. Daha küçük bir dosya ya da sonraki bir deneme sonuç verebilir."
    ),
    "content_too_large": (
        "Belge işleyebileceğim boyutun üzerinde, bu yüzden indirmeyi tamamlamadım. "
        "Sınır bilinçli: sınırsız bir indirme, ne aldığımı size gösteremem demek."
    ),
    "ocr_required": (
        "Belgedeki sayılar metin olarak değil, görüntü olarak duruyor. Okumak "
        "için önce görüntüden metin çıkarmam gerekiyor; bu adım atlanırsa "
        "sayfadaki rakamlara hiç erişemem."
    ),
    "ocr_unavailable": (
        "Görüntüden metin çıkarma aracı bu kurulumda yok, dolayısıyla görseldeki "
        "sayıları okuyamadım. Bu bizim tarafımızdaki bir eksiklik."
    ),
    "ocr_failed": (
        "Görüntüden metin çıkarmayı denedim ama sonuca güvenemedim. Yanlış "
        "okunmuş bir rakam, hiç okunmamış olmasından daha zararlıdır."
    ),
    "parser_unavailable": (
        "Bu dosya türünü okuyan bileşen bu kurulumda yok. Bizim tarafımızdaki "
        "bir eksiklik; dosyanızda ya da sorunuzda bir sorun yok."
    ),
    "parser_timeout": (
        "Belgeyi okuma işlemi ayrılan sürede bitmedi ve yarım kalmış bir "
        "çıkarımı kullanmadım. Daha küçük bir belge ya da sonraki bir deneme "
        "sonuç verebilir."
    ),
    "parser_failed": (
        "Belgeyi okurken beklemediğim bir durumla karşılaştım ve eksik "
        "çıkardığım veriyi kullanmadım. Bu bizim tarafımızdaki bir sorun."
    ),
    "extraction_schema_mismatch": (
        "Belgede beklediğim tablo ya da etiket düzenini bulamadım, bu yüzden "
        "konum ezberinden sayı okumadım. Düzen değişince eski satırdan değer "
        "çekmek, size başka bir kalemin sayısını vermek olurdu."
    ),
    "source_reconciliation_failed": (
        "Dış belgeden okuduğum sayı ile kayıtlı veri kaynağındaki değer aynı "
        "dönemi gösteriyor ama birbirini tutmuyor. Birini diğerinin yerine "
        "koymak yerine her iki değeri de durdurup farkı gösteriyorum."
    ),
    "source_policy_unresolved": (
        "Bu adres onaylanmış resmî kaynak listesinde yok, bu yüzden resmî "
        "kaynak gibi işlemedim. Yalnızca kayıtlı alan adları resmî sayılır; "
        "başlıktaki bir ibare bunu değiştirmez."
    ),
    "tls_unverified": (
        "Bağlantının kimliğini güvenilir bir sertifika zinciriyle "
        "doğrulayamadım, bu yüzden indirmeyi başlatmadım. Doğrulaması "
        "kapatılmış bir bağlantıdan sayı okumak, kaynağını gösteremeyeceğim "
        "bir veri almak olurdu."
    ),
    # --- Measure semantics -------------------------------------------------
    "data_limitation_stock_flow": (
        "Sorunuz bir dönem içindeki akışı soruyor, elimdeki seri ise dönem "
        "sonundaki birikmiş bakiyeyi veriyor. İki ardışık bakiyenin farkını yeni "
        "kullandırım gibi sunmak yanlış olurdu: aradaki fark geri ödemeleri ve "
        "silinen alacakları da içerir."
    ),
    "measure_type_mismatch": (
        "Birleştirmek istediğim iki sütun farklı türde ölçüler; örneğin biri "
        "birikmiş bir bakiye, diğeri bir oran. Bunları aynı işleme sokmak sayı "
        "üretir ama anlam üretmez."
    ),
    "period_unit_mismatch": (
        "Karşılaştırılan seriler farklı dönem uzunluklarında; biri aylık, diğeri "
        "çeyreklik. Dönem dönüştürmeyi kendiliğimden yapmıyorum, çünkü hangi "
        "kuralla toplanacağı seriye göre değişir ve tahmin edilecek bir şey değil."
    ),
    "value_invalid": (
        "Hesaba giren değerlerden biri beklediğim aralıkta ya da biçimde değil. "
        "Bu değeri olduğu gibi kullanmak, sonucun nereden geldiğini "
        "savunamayacağım bir sayı üretirdi."
    ),
    "division_by_zero": (
        "Oranın paydası sıfır olduğu için sonuç tanımsız; bu dönem için sayı "
        "üretmedim. Sıfıra bölümü büyük bir sayı gibi göstermek, olmayan bir "
        "hareketi varmış gibi anlatmak olurdu."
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
    "user_declined": (
        "Önerdiğim birim ve ölçü türünü onaylamadınız, bu yüzden dış kaynaktan "
        "veri almadım. Doğru anlamları sorunuzda belirtirseniz yeniden önerebilirim."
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
        # Web refusals name the address or the document the asker handed over,
        # which is theirs and worth repeating back.
        "candidate_not_found",
        "unsupported_media_type",
        "url_policy_denied",
    }
)


def explain_refusal(
    error_code: str,
    detail: str | None = None,
    *,
    capability_categories: tuple[str, ...] = (),
) -> str:
    """Explain a refusal in the asker's terms. Never raises, never leaks a code.

    `detail` is the library's own message. It is appended only for the codes in
    `_DETAIL_CODES`; elsewhere it is dropped, because "why we stopped" is what
    the asker needs and the rest is written for whoever maintains the rule.
    """

    explanation = EXPLANATIONS.get(error_code, GENERIC_EXPLANATION)
    if error_code == "unsupported_question" and capability_categories:
        labels = ", ".join(dict.fromkeys(capability_categories))
        explanation += f" Kayıtlı yetenek başlıkları: {labels}."
    if error_code in _DETAIL_CODES and detail:
        trimmed = " ".join(detail.split()).rstrip(".")
        if trimmed:
            explanation = f"{explanation} Karşılaştığım durum: {trimmed}."
    return explanation


def is_explained(error_code: str) -> bool:
    """Whether this code has its own sentence rather than the generic one."""

    return error_code in EXPLANATIONS
