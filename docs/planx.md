T03 açık maddelerini kapatma planı

Bağlam

T03 canlı kabul testleri (36 senaryo, gerçek Qwen/Mia modeli, `scripts/evaluate_agent_live.py`) ilk plan hazırlanırken 7 kez koşuldu. Çekirdek grup (G01–G04, G07, G08, G15, G19) stabilize oldu ama genel terminal-OK oranı %90 hedefinin altında kaldı (23–29/36, yüksek varyans). Plan başlangıçta dört açık maddeyi hedefliyordu: (1) G14 (PDF alan çıkarımı) 0/3, (2) keşif amaçlı SQL'in teslim adımını yanlış kapatması, (3) plan/revize döngü hataları, (4) EVDS/BDDK kapsamının T01 envanteriyle karşılaştırılması.

Güncel durum (2026-09-22): Faz 1 ve Faz 2 `2b0d559` ile uygulanmış, ardından `d9015e9`, `5ca9824`, `234f712` ve diğer merge/pull değişiklikleri ilgili ajan, SQL, katalog ve ingestion sınırlarını değiştirmiştir. Aşağıdaki Faz 1–2 metni tarihsel uygulama kaydı olarak korunur; kalan uygulanabilir iş, güncel koda karşı yeniden denetlenmiş Faz 3 ve revize Faz 4'tür.

Dürüst kapsam beyanı (denetimden sonra eklendi): Son koşudaki 13 başarısızın kök nedenleri şöyle dağılıyor: plan_invalid×2 + plan_step_mismatch×3 → Faz 1; budget_exhausted(G14) → Faz 2; geri kalan 7'si (deliverable_not_verified, execution_failed, requested_source_not_used, summary_too_large, arguments_invalid, sql_statement_not_select, unknown_table_ref) bu planın kapsamı dışında ve %90 hedefine tek başına yetmeyecek. Bu plan gerçekçi olarak terminal-OK'i artırır ama Faz 3 kasıtlı olarak bazı sahte-OK'ları INCONCLUSIVE'e çevirdiği için net etki karışık ölçülecektir — bu beklenen ve istenen bir sonuç. Ayrıca T03'ün kendi iki açık gereği (çekimserlik/abstain oranının ayrı ölçülmesi; en az bir XLSX/HTML/PDF/görsel/düzensiz tablonun elle kaynakla karşılaştırılması) bu planda ele alınmıyor — ayrı bir iş kalemi.

Kullanıcı kuralı: tüm düzeltmeler genel olmalı, hiçbiri belirli bir senaryoyu tanımamalı. Denetim bu açıdan planın tamamını tek tek sorguladı ve ihlal bulmadı — tüm kurallar ya bir şemadan (pydantic model_fields, TOOL_REGISTRY.produces, DeliverableKind, get_args) türetiliyor ya da AST/metin üzerinde yapısal bir özelliğe bakıyor. [AGENTS.md](http://AGENTS.md) kuralına uyularak yeni Markdown rapor yok.

Metodoloji notu: İlk plan üç Explore + bir Plan ajanının bulgularından derlendi, sonra bir Opus denetim ajanı tarafından `runtime/evaluations/live/` altındaki 36 gerçek koşu izine karşı doğrulandı. 2026-09-22 yeniden denetiminde güncel git geçmişi, SQL yürütme/teslim zinciri, iki kanonik kaynak envanteri, katalog yükleyicisi, coverage config'i ve mevcut offline testler tekrar karşılaştırıldı. Faz 3'ün açığı hâlâ üretilebilir bulundu; eski Faz 4'ün varsayımları ise güncel veri artifact'leri nedeniyle değiştirildi.

---

FAZ 1 — Planlayıcı protokolü (tamamen offline)

1.1 Teslim türü (kind) ↔ araç (produces) uyuşmazlığı — en yüksek ölçülmüş kaldıraç, önce bu

Ölçülmüş etki: son koşudaki 7 plan_invalid'in 4'ü tam olarak "bu araç bu kind'ı üretemez" (G02:1×2, G11:1, G13:1) ve hepsi ilk turda olup koşuyu baştan sakatlıyor. plan_validation.py:160-168 bu kuralı zaten çalışma anında uyguluyor; eksik olan yalnız modelin bunu önceden görmesi.

- agent/[catalogue.py](http://catalogue.py)::_build_action_menu tool döngüsüne "uretebilecegi_teslim_turleri": sorted(capability.produces) ekle (TOOL_REGISTRY[...].produces, [registry.py](http://registry.py)).

- Tersini de aynı commit'te ekle: ACTIONS_TR["plan"]["teslim_turu_ureticileri"] = {kind: [tools]} — yalnız plan altında tut (kind→araç haritası zaten uretebilecegi_teslim_turleri'nin tersi; ikisini de tüm menüde tekrarlamak context'i büyütür, bkz. 1.5 C-5).

- chart/report kind'lerini DeliverableKind'a bağlamayla (aşağıda 1.5) AYNI COMMIT'TE yap, ayrı değil. Denetim canlı izde şunu buldu: G13:1'de model planner.py:75'teki sistem promptundan (kind listesini zaten chart|report dahil yazıyor) report'u öğrenip sql adımına atamış ve reddedilmiş. Kind listesini menüye de eklemek, üretici haritası olmadan yapılırsa bu hatayı yaygınlaştırır. contracts.py:66 civarındaki "no tool produces them yet" yorumu da artık yanlış (visualize {chart,report} üretiyor, registry.py:133,142) — düzelt.

Testler: test_every_tool_states_the_deliverable_kinds_it_can_produce (ACTIONS_TR[t]["uretebilecegi_teslim_turleri"] == sorted(TOOL_REGISTRY[t].produces), tüm araçlar); test_deliverable_kinds_come_from_the_typed_contract (menü kind kümesi == set(get_args(DeliverableKind))).

1.2 closed_step_ids/completed_step_ids plumbing + üçüncü belirsizlik dalı

Doğrulanmış regresyon (bu oturumda eklendi): agent/loop.py:803'teki validate_plan_step doğru şekilde closed_step_ids kullanıyor, ama agent/loop.py:467 planlayıcıya hâlâ eski, daha geniş completed_step_ids'i gönderiyor ve agent/planner.py:97'deki prompt cümlesi bu yanlış kümeye işaret ediyor.

Denetimde bulunan uygulanabilirlik hatası (düzeltildi): *bind*missing_tool_plan_fields'i tek parametreyle closed_step_ids'e çevirmek, "hiç çalışmamış adım" dalını hesaplanamaz kılar (o bilgi hiç gelmiyor). Doğru çözüm: tek parametre yerine iki parametre birden taşı.

- agent/loop.py:467: planlayıcıya hem closed_step_ids=tuple(sorted(closed_step_ids)) hem completed_step_ids=tuple(sorted(completed_step_ids)) gönder (ikisi de zaten loop içinde mevcut, loop.py:362-363).

- agent/[planner.py](http://planner.py)'nin AgentPlanner Protocol'üne (~46-56) ve MiaAgentPlanner.plan'a ikinci bir kwarg ekle (ScriptedPlanner dahil tüm test sahteleri **kwargs aldığı için kırılmaz — denetim grep'le doğruladı, 13 dosya). Prompt context'ine (_messages) yalnız closed_step_ids yaz ("closed_step_ids içindeki adım tekrar seçilemez"); completed_step_ids yalnız context bilgisi olarak kalabilir, kural cümlesi ondan bahsetmesin.

- agent/contracts.py:404-450 *bind*missing_tool_plan_fields (ve onu çağıran parse_agent_action, :503-507) ikisini de alsın; seçim üç kademeli:

  a. hiç çalışmamış (ne completed ne closed) tek adım varsa onu bağla;

  b. yoksa "hâlâ açık" (completed içinde, closed içinde değil) tek adım varsa onu bağla;

  c. (denetimde eklendi, B-3) yoksa ve birden fazla açık/çalışmış adım varsa (contracts.py:441'in bugünkü len(eligible)==1 sınırının ötesi): otomatik bağlama yapma, ama reddi (action_invalid) validate_plan_step'in hint kalıbına (plan_validation.py:119-124, "açık adım(lar): s2, s3") benzer biçimde, hangi id'lerin yazılabileceğini listeleyen bir gözleme çevir. Bugün bu durumda mesajda hiç aday listesi yok, model aynı hatayı üç kez tekrarlıyor (G14:1 izinde gözlendi).

- plan_[validation.py](http://validation.py)::validate_plan_step'in parametre adı da closed_step_ids olsun (tüm katmanda tek isim).

- (denetimde eklendi, C-4, ucuz ek): contracts.py:445 if "outputs_for" not in bound yalnız alan hiç yokken dolduruyor; model açıkça outputs_for: [] gönderdiğinde doldurmuyor. outputs_for sunucuya ait plan metadatasıdır (plan_validation.py:151 zaten planla birebir eşitlik istiyor); adım id'si geçerliyse modelin verdiği boş/yanlış değerin üzerine planındaki gerçek değeri yaz — icat değil, kopyalama. Canlı izde 2 vaka (G14:2, G12:2) bunu doğruluyor.

Kırılacak/güncellenecek testler: tests/agent/test_agent_planner.py:177,495,501,512; tests/agent/test_plan_validation.py:200-288.

Yeni testler: test_the_prompt_marks_only_closed_steps_as_off_limits; test_envelope_binding_prefers_the_never_run_step_over_the_still_open_one; test_envelope_binding_falls_back_to_the_single_open_step; test_envelope_binding_with_multiple_open_steps_lists_them_in_the_refusal (yeni 3. kademe); test_outputs_for_empty_list_is_still_backfilled_from_the_plan.

1.3 Kontrol aksiyonları için deterministik zarf düzleştirme

contracts.py:377-401 *normalise*plan_envelope'u genelleştir → *normalise*control_envelope: aksiyon {"plan","revise_plan","answer","stop"} ve arguments dict ise — boşsa sil; tüm anahtarları hedef modelin gerçek alanlarıysa üst düzeye taşı; tek yabancı anahtar varsa hiçbir şey yapma (icat yok). (denetimde eklendi, C-6): çakışma kuralını açıkça yaz — arguments içindeki bir anahtar üst düzeyde zaten varsa, üzerine asla yazma; çakışma varsa hiçbir şey yapma (contracts.py:215-227'deki duplicate-key reddi disiplininin aynısı).

Yeni testler: test_answer_with_an_empty_arguments_object_is_accepted; test_stop_with_reason_code_inside_arguments_is_flattened; test_revise_plan_with_both_fields_inside_arguments_is_flattened; test_control_envelope_with_an_unknown_argument_key_is_still_refused; test_control_envelope_does_not_overwrite_an_existing_top_level_field.

1.4 Parse hatası gözleminin doğru etiketlenmesi

loop.py:208-229 parse hatasını action="stop" diye etiketliyor, İngilizce mesaj taşıyor.

- [contracts.py](http://contracts.py): ObservationActionName = AgentActionName | Literal["parse_error"]; AgentObservation.action/AgentProgressEvent.action bu tipi kullansın.

- loop.py:54 *ACTION*NAMES'e "parse_error" ekle; :208-229'da action="parse_error" + Türkçe, eyleme dönük mesaj.

- ui/agent_[progress.py](http://progress.py)'ye "parse_error" etiketi ekle.

1.5 Kontrol aksiyonları için menü/şema uyuşmazlığı (ikincil önem — düzeltilmiş kapsam)

Denetimde düzeltilen gerekçe: Bu maddenin "ölçülen action_invalid'in ana kaynağı" iddiası canlı izlerle çürütüldü. Gerçek dağılım (7 action_invalid): 5'i tool aksiyonunda planned_step_id eksikliği (1.2'nin kapsamı — çok-açık-adım belirsizliği), 1'i plan aksiyonuna yanlışlıkla reason_code eklenmesi, 1'i duplicate JSON key. Kontrol-aksiyonu arguments/alanlar karışıklığı izlerin hiçbirinde yok. Yine de gerçek ve genel bir tutarlılık kusuru — sadece önceliği düşük, tam kapsamıyla yapılmalı:

- Kontrol aksiyonlarına (plan/revise_plan/answer/stop) zarf_alanlari benzeri bir ust_duzey_alanlar ekle. (denetimde eklendi, C-2): uyarı cümlesini ("arguments bu aksiyonda yoktur") ust_duzey_alanlar'ın içine bir anahtar olarak koyma — bu, kaçınılmak istenen "arguments" sözcüğünü tam da alan listesine sokar ve aşağıdaki eşitlik testini bozar. Ayrı bir kardeş anahtara koy (örn. "zarf_yok": true + ayrı bir açıklama cümlesi).

- (denetimde eklendi, C-3, kritik): plan aksiyonu için ACTIONS_TR["plan"]["alanlar"] bugün PlanAgentAction'ın kendi alanları (thought_tr,goal_tr,action,plan) değil, AnalysisPlan'ın içeriğini (question_summary_tr,deliverables,steps) anlatıyor — bu, modele deliverable/step şemasını öğreten tek metin. "Field-for-field pydantic'ten üret" kuralını plan'a naif uygulama; bunun yerine mevcut *nested*types_tr (catalogue.py:207-218, $defs'ten tip render eden, araç aksiyonlarındaki tipler kalıbı) kullanılarak AnalysisPlan/DeliverableSpec/PlannedStep içeriği korunsun, yalnız zarf (thought_tr/goal_tr/action) ust_duzey_alanlar'a taşınsın.

- revise_plan/answer/stop için gerçekten field-for-field üretim uygulanabilir (bunların alanlar'ı zaten zarfın kendisi).

- reason_code enum değerleri stop/revise_plan için elle değil get_args(Literal[...])'tan.

- Görünmeyen kuralları context'e taşı: ACTIONS_TR["revise_plan"]["kurallar"] (plan_unchanged, zorunlu teslim silinemez/opsiyonel yapılamaz, tamamlanmış adıma yeni teslim bağlanamaz). [planner.py](http://planner.py)::_messages'a yeni "tur_kurallari" bloğu: current_plan is None iken {"zorunlu_aksiyon":"plan"}; aksi halde {"acik_adimlar":[...],"kapali_adimlar":[...],"kalan_plan_revizyonu":N,"ayni_plani_tekrar_gonderme":true}.

Yeni testler: test_control_action_menus_match_their_pydantic_models_field_for_field (yalnız revise_plan/answer/stop için — plan istisna, C-3 nedeniyle); test_control_actions_do_not_use_the_arguments_key_name; test_plan_menu_still_documents_the_analysis_plan_shape_via_nested_types; test_reason_codes_come_from_the_action_models.

(denetimde eklendi, C-5): ACTIONS_TR'nin JSON boyutu için bir üst sınır testi ekle (len(json.dumps(ACTIONS_TR, ensure_ascii=False))). Ölçüm: menü bugün ~17.4 KB, ortalama planlayıcı context'i ~42.7 KB (36 koşudan ölçüldü, en yüksek G14 ~47.7 KB) — yani menü context'in ~%41'i. tests/agent/test_agent_planner.py:399,415 bu büyümeyi yakalamıyor (biri max_tokens'ı, biri timeout'u ölçüyor) — plan bunları referans göstermesin, yeni bir boyut testi eklensin.

Faz 1 doğrulama: .venv/bin/python -m pytest -q -p no:cacheprovider — test_agent_[planner.py](http://planner.py), test_agent_[catalogue.py](http://catalogue.py), test_plan_[validation.py](http://validation.py), test_agent_[contracts.py](http://contracts.py), test_agent_[progress.py](http://progress.py) birlikte kontrol edilmeli.

---

FAZ 2 — G14 / PDF alan çıkarımı (sıralama denetimde tamamen değiştirildi)

Denetimde çürütülen iddia: Eski Faz 2.1'in ("pasajlar hedefe göre sıralanmıyor, hedef ilk 20 bloğun dışında kalıyor") kök-neden olduğu iddiası G14:1'in gerçek cevabıyla çelişiyor — üretilen cevaptaki alıntılar page[1]/text[14]–text[20], yani MAX_INSPECT_PARTS=20 penceresinin içinde. G14'ün ölçülmüş gerçek batma noktaları: G14:1 st20 document.py:463 (fields dict değil, ilk doğrulama döngüsünde); G14:2 st9 web/ocr.py:171 ("Belge çıkarımı okunabilir JSON döndürmedi"). Yani kök neden aşağıdaki 2.1 (extractor sağlamlaştırma), pasaj sıralaması değil. Sıra buna göre değiştirildi.

2.1 (eski 2.5) MiaDocumentExtractor sağlamlaştırma — ölçülmüş kök neden, önce bu (web/ocr.py:107-175)

- JSON ayrıştırma: fence temizlemeden sonra ilk [/{ – son ]/} arasını al; başarısızsa agent.contracts.balance_json_brackets ile bir kez dene (planner'ın kullandığı deterministik onarım, burada hiç kullanılmıyor); kök dict ise sarmalları aç.

- Prompt (:135-147): fields anahtarlarının target'tan türemesi gerektiği; bulunamayan alan hiç yazılmasın; tek minimal jenerik few-shot örneği; source_text'in pasajın kendisi olması gerektiği.

- max_tokens: 1024→2048 — ama bunu 2.5'teki pasaj bütçesi büyütmesinden (eski 2.1, aşağıda opsiyonel) ayrı, tek başına ölç. Denetim uyarısı: ikisini birlikte yapmak, küçük modele iki kat pasaj + iki kat uzun JSON istemek demek, tam da burada düzeltilen "okunabilir JSON döndürmedi" hatasının olasılığını artırabilir.

- CircuitBreaker ekle (llm/circuit_[breaker.py](http://breaker.py), MiaAgentPlanner'daki kalıp).

2.2 (eski 2.3, genişletilmiş) Hepsi-veya-hiç davranışının kaldırılması — iki döngüde

Denetimde bulunan kapsam eksikliği (B-6): Eski plan yalnız document.py:483-497'yi (ikinci, alıntı doğrulama döngüsü) ele alıyordu. Ama G14:1'in gerçek hatası document.py:460-468'deki ilk döngüde: bir adayın fields'i dict değilse (kolon adları toplanırken, doğrulamaya gelmeden) raise DocumentError("extraction_schema_mismatch", ...). Kısmi kabul disiplini her iki döngüye uygulanmalı, yoksa G14'ün ölçülmüş vakası kurtarılmaz.

- Her iki döngüyü continue + rejected: list[dict] (source_ref/adayın kimliği + red nedeni) biriktirecek şekilde değiştir.

- Hiç aday kabul edilmediyse eski hatayı at (gerekçe listesiyle); kısmen kabul edildiyse tabloyu yayımla, warnings_tr'ye "N aday kaynakta doğrulanamadığı için alınmadı" ekle, özete rejected_candidates sayısı koy (_ambiguous_cell_summary ile aynı kalıp). Disiplin gevşemez: kabul edilen her adayın alıntı/locator kontrolü aynı kalır.

2.3 (eski 2.2) Türkçe I ve boşluk normalizasyonu

document.py:458,482,493 .casefold() kullanıyor; *fold (İ/I/ı→i) zaten var. Üç yerde de* fold kullan. (denetimde düzeltilen gerekçe, C-9): Python'da '\xa0'.isspace() True olduğu için " ".join(x.split()) NBSP'yi zaten yutuyor — normal_source/normal_quote tarafında NBSP sorunu yok. Gerçek sessiz hata yalnız satır 493: raw hiç normalize edilmeden normal_quote'la karşılaştırılıyor. Yeni *comparable(value) yardımcısı:* fold + zero-width space (U+200B)/soft hyphen (U+00AD) temizliği (bunlar .split() tarafından yutulmuyor), üçü de bu fonksiyonu kullansın.

2.4 Model fallback'in "<2 satırlı tablo" halini kapsaması

document.py:354-363: fallback yalnız structured_table_missing'de tetikleniyor; len(table.rows) < 2 kontrolü try dışında. Bu kontrolü try içine al. (denetimde eklendi, C-12): taşırken model_extractor is None korumasını da kopyala (document.py:357'de zaten var, unutulmasın); hata kodu structured_table_missing olarak kalır (document_table_not_found ile karıştırılmasın — bu, açık table_id verilip tablo bulunamadığında kullanılan ayrı bir koddur). Açık table_id verilmişse fallback yapma.

2.5 OCR'lanmış sayfaların text_blocks'a girmesi — gerekçesi düzeltildi

(denetimde düzeltildi, B-8): Eski gerekçe ("taranmış PDF'te tek başına G14'ü öldürür") yanlış — *text*parts (document.py:45-65) text_blocks boşsa parsed.text.splitlines()'a düşüyor ve tam taranmış bir PDF'te parse_pdf zaten text_blocks: [] üretiyor, yani fallback devreye giriyor. Gerçek boşluk karışık (bazı sayfası metin katmanlı, bazısı taranmış) PDF: text_blocks dolu olduğu için fallback'e hiç düşülmüyor ve OCR'lanan sayfaların içeriği *text*parts'ta hiç görünmüyor.

- tools/web_url.py:76-110: OCR birleştirmesinde her sayfanın temizlenmiş metnini {"locator": f"page[{page}]/ocr[{n}]", "text": ..., "page": page} olarak text_blocks'a ekle; görsel (kind=="image") dalı için de aynısı.

- (denetimde eklendi, risk): *bounded*text_blocks (parsers.py:130-144) sınırı listenin başından uyguluyor; OCR bloklarını sona eklemek büyük bir PDF'te tamamen budanmalarına yol açabilir. Bloğu page numarasına göre doğru konuma araya yerleştir, sona ekleme.

2.6 (yeni, denetimde bulundu — B-7, budget_exhausted'in doğrudan sebebi)

G14:1'in 24 turunun 10'u aynı landing page'de inspect(section="links") sayfalamasında harcandı (doc1:link:1→:21→:41→...→:181, sonunda budget_exhausted). Sebep yapısal: *match*score(value, None) (document.py:125-126) sorgu verilmediğinde her zaman 1 dönüyor — filtreleme yok, 200+ link 20'şerli sayfalar hâlinde geliyor.

- [document.py](http://document.py)::_inspect: section=="links" ve request.query is None iken, total_matching bir eşiği (örn. 40) aşıyorsa gözleme/uyarıya "çok sayıda bağlantı var, query ile daraltın" ipucu ekle. Şema-türevi: yalnız request.query alanının varlığına bakıyor, hiçbir senaryo/site tanımıyor.

Yeni testler (tests/web/test_document_[tool.py](http://tool.py)): G14:1'in gerçek batma noktalarını yeniden üreten (fields dict değil → kısmi kabul; JSON parse hatası → balance_json_brackets kurtarması); Türkçe büyük I eşleşmesi; ZWSP/SHY'li değer eşleşmesi; tek satırlık tablonun model fallback'ine düşmesi; açık table_id'nin fallback'e düşmemesi; sorgusuz büyük link listesinin daraltma ipucu ürettiği.

Yeni dosya tests/web/test_web_ocr_[extractor.py](http://extractor.py): MiaDocumentExtractor'ın kendi parse'ı için (fence, önsözlü, kesik JSON, dict kök, sarmal).

tests/web/test_web_[tools.py](http://tools.py): karışık (kısmen taranmış) bir PDF'te OCR sayfalarının text_blocks'a doğru sırada girdiğini doğrulayan test.

2.7 (opsiyonel, en son) Pasaj sıralama

(denetimde düzeltilen gerekçe, C-10, sonuç yine de geçerli): *extract*model_fields'te pasajları *match*score(part["text"], [request.target](http://request.target)) ile stabil sırala. Not: [request.target](http://request.target) or "" ile skor hesaplanırsa *fold("") in text her zaman True olduğundan skor 0 değil 1 olur (eski gerekçedeki "skor 0" yanlıştı) — ama tüm pasajlar eşit skor aldığından stabil sıralama zaten belge sırasını korur, davranış değişmez. source*ref doğrulamasının valid_locators bir küme olduğu (document.py:481) ve *text*parts ordinal'larının sıralama öncesi enumerate edildiği doğrulandı (document.py:138) — bu değişiklik doc1:passage:N referanslarını bozmaz, güvenli.

Bu madde G14'ün ölçülmüş kök nedeni olmadığı için opsiyonel/düşük öncelikli bırakıldı; yine de genel ve zararsız bir iyileştirme, 2.1–2.6 tamamlanıp ölçüldükten sonra ayrı değerlendirilsin.

Faz 2 doğrulama: tam pytest, sonra PEANOTTSMOR_LIVE_MODEL=1 .venv/bin/python scripts/evaluate_agent_[live.py](http://live.py) --only G14:1 ile tek senaryo kontrolü.

---

FAZ 3 — Keşif amaçlı SQL'in teslimi yanlış kapatması

2026-09-22 yeniden denetim kararı: **Hâlâ geçerli ve uygulanmamış.** Faz 1–2 sonrasındaki merge'ler SQL güvenliğini ve belirsiz hücre/JOIN kontrollerini genişletti, fakat bu açık davranışı kapatmadı. Güncel `agent/executor.py::_sql_outcome`, `preserve_current_table=false` olan her başarılı ve kesin SQL sonucuna `_render_sql_summary_tr(execution)` veriyor. Bu nedenle `SELECT * FROM t1 LIMIT 10` veya `SELECT period, value FROM t1` gibi çok satırlı, filtresiz bir keşif dökümü `verified_answer_tr` üretiyor; `agent/deliverables.py::produced_real_output` bunu `summary`/`analysis` teslimi için gerçek çıktı sayıyor ve adım kapanabiliyor.

Bu faz artık Faz 2'ye kod bağımlılığı taşımıyor; Faz 2 uygulanmış olduğundan G14 regresyonu yalnız testle korunacak. Kural soru metnine, senaryo adına veya sütun adına bakmayacak.

3.1 Yapısal sınıflandırıcı

`src/peanottsmor/verification/sql.py` içine reddetmeyen, saf bir yardımcı ekle: `is_raw_passthrough_select(tree, execution)`. Bu bir SQL güvenlik politikası değildir; sorgu başarıyla çalıştıktan sonra sonucun bir `summary`/`analysis` teslimini kanıtlayıp kanıtlamadığını sınıflandırır.

Yalnız aşağıdaki koşulların tamamında `True` dönsün:

- `execution.row_count > 1`; tek satırlık belge alanı okuması veya tek satırlık hedefli seçim korunur.

- AST'nin hiçbir `SELECT` katmanında `WHERE`, `JOIN`, `GROUP BY`, `HAVING`, `QUALIFY` veya `DISTINCT` yoktur.

- Agregasyon, pencere, `CASE`, `CAST`, fonksiyon veya aritmetik ifade yoktur.

- Her projeksiyon yalnız `*`, düz kolon veya düz kolonun alias'ıdır. Alias, hesaplama sayılmaz; `SELECT value AS amount` hâlâ ham projeksiyondur.

- Aynı `SELECT` üzerinde `ORDER BY` + `LIMIT` çifti yoktur. Bu çift top-N/ekstrem seçimidir; tek başına `ORDER BY` veya tek başına `LIMIT` çok satırlı ham dökümü kanıta dönüştürmez.

- CTE ve alt sorgular da aynı kurala tabidir. Örneğin `WITH x AS (SELECT * FROM t1 WHERE ...) SELECT * FROM x` ham passthrough değildir; `WITH x AS (SELECT * FROM t1) SELECT * FROM x` ise sonuç çok satırlıysa ham passthrough'tur.

`QUALIFY` bugün SQL allow-list'inde desteklenmiyor; burada anılması gelecekte allow-list genişlerse sınıflandırıcının sessizce gevşememesi içindir. Mevcut `_check_output_provenance`, `_check_offset_window_keys`, input kullanımı ve many-to-many kontrolleri aynen kalır. Yeni yardımcı hiçbir sorguyu reddetmez.

3.2 Yürütme ve teslim kapısı

`src/peanottsmor/agent/executor.py::_sql_outcome` içinde, `preserve_current_table=false` ve `is_raw_passthrough_select(...)` doğruysa:

- gözlem `status=OK` kalır; sorgu çalışmıştır ve önizleme keşif için kullanılabilir;

- `verified_answer_tr=None` olur ve hiçbir `VerifiedClaimRef` üretilmez;

- `warnings_tr` içine "çok satırlı filtresiz SQL önizlemesi teslim kanıtı sayılmadı; filtre, hesaplama, agregasyon veya hedefli seçim yapın" anlamında genel bir düzeltme ipucu eklenir;

- adım `completed_step_ids` içinde görünür ama gerçek teslim üretmediği için `closed_step_ids` içine girmez; aynı plan adımı düzeltilmiş SQL ile yeniden çalıştırılabilir.

Güncel `compute_deliverable_statuses` semantiğinde bu gözlem teslimi `pending` değil, **`failed`** yapar (`OK` çalıştı ama gereken çıktı türünü üretmedi). Eski planın "teslim pending kalır" iddiası merge sonrası kodla yanlıştı. Bu durum terminal başarı sağlamaz; aynı açık adımın sonraki başarılı, kanıt taşıyan gözlemi teslimi `verified` yapabilir.

`preserve_current_table=true` yolu değişmez: onun teslimi özet cümlesiyle değil, parent-preservation kontrolünden geçen yayımlanmış tablo artifact'iyle doğrulanır. Kullanıcı gerçekten ham satırları tablo olarak istiyorsa doğru sözleşme `table` teslimi/artifact yoludur; filtresiz önizlemeyi `summary` diye kapatmak değildir.

3.3 Parse-tree taşıma — kapsamı daraltılmış performans/uyum düzeltmesi

Merge sonrası aynı sorgu güncel akışta birden fazla kez parse ediliyor: `verify_sql_execution` politika ağacını alıyor, `execute_sql` yeniden doğruluyor, executor JOIN ve belirsiz hücre kontrolleri için tekrar parse ediyor. Doğruluk düzeltmesi sırasında yeni bir parse daha ekleme.

- `VerifiedSqlResult` model-yüzlü olmayan `tree: exp.Select` alanını taşısın; `verify_sql_execution` zaten ürettiği doğrulanmış ağacı buraya koysun.

- `_sql_outcome`, boş JOIN kontrolü, `_uncertain_cells_used` ve yeni passthrough sınıflandırıcısı için `call.verified.tree` kullansın.

- `execute_sql` içindeki ikinci politika doğrulamasını ve `_check_offset_window_keys` parse'ını bu fazda kaldırmak zorunlu değildir. Bunları kaldırmak public yürütme sınırının "her doğrudan çağrıda doğrula" garantisini etkiler; ayrı refactor ve ayrı test ister. Eski planın "üç parse'ı aynı değişiklikte tek parse'a indir" önerisi bu nedenle çıkarıldı.

3.4 Regresyon testleri

`tests/lakehouse/test_sql_policy.py` veya yeni, dar bir `tests/verification/test_sql_evidence.py` içinde tablo güdümlü sınıflandırıcı testleri:

- çok satırlı `SELECT * FROM t1`, `SELECT * FROM t1 LIMIT 10`, `SELECT a, b FROM t1`, `SELECT a AS x FROM t1`, yalnız `ORDER BY` → `True`;

- aynı düz sorgunun tek satırlık sonucu → `False`;

- `WHERE`, `JOIN`, `COUNT/SUM`, `GROUP BY`, `DISTINCT`, `LAG`, aritmetik, `CASE`, `CAST`, `ORDER BY ... LIMIT`, hesaplamalı CTE/alt sorgu → `False`;

- yalnız passthrough yapan CTE/alt sorgu ve çok satırlı sonuç → `True`.

`tests/lakehouse/test_sql_tool.py` ve ajan sınırında:

- çok satırlı ham döküm `OK` olur fakat `verified_answer_tr` üretmez, uyarı verir ve summary teslimini doğrulamaz;

- aynı açık SQL adımının ardından agregasyonlu/filtreli tekrar teslimi doğrular ve adımı kapatır;

- G14 biçimindeki tek satırlık belge alanı okuması doğrulanmaya devam eder;

- mevcut çok satırlı hesaplanmış sonuç testi (`period, artis`) doğrulanmaya devam eder;

- `preserve_current_table=true` tablo üretimi etkilenmez.

Faz 3 doğrulama: önce SQL/verification/agent odaklı testler, sonra `.venv/bin/python -m pytest -q -p no:cacheprovider`. Canlı model ölçümü ancak kullanıcı açıkça canlı çalıştırmayı istediğinde, Faz 1–3 birlikte mevcutken yapılır; beklenen etki bazı eski sahte-OK sonuçların dürüst `INCONCLUSIVE` sonucuna dönmesidir.

---

FAZ 4 — EVDS/BDDK kapsam–envanter tutarlılık raporu

2026-09-22 yeniden denetim kararı: **Eski Faz 4 büyük ölçüde geçersiz; hedefin önemli kısmı merge'lerle zaten uygulanmış.** Kalan iş canlı envanteri yeniden çekmek değil, mevcut T01 artifact'leri ile katalog/kapsam beyanı arasındaki drift'i çevrimdışı ve dürüst biçimde raporlamaktır. Bu faz Faz 3'ten tamamen bağımsızdır ve canlı model maliyeti yoktur.

Güncel durumun doğrulanmış kanıtları:

- `234f712` ile `config/data/coverage.v1.json` gerçek canlı ölçümlerle güncellenmiş; `inventory_ref.status="complete"`, EVDS seri sayısı 53.985 ve kaynak bazlı gerçek yayın pencereleri kaydedilmiş.

- `priority_demo_series` güncel katalog kimliklerine çevrilmiş ve `tests/ingestion/test_ingestion_pipeline.py::test_priority_demo_series_are_registered` kalıcı korumayı zaten sağlıyor. Eski 4.1'i yeniden uygulama.

- Yeni kanonik snapshot hatları `src/peanottsmor/ingestion/evds_inventory.py` ve `bddk_inventory.py`. Yerel tam veri paketinde `data/catalog/evds_source_inventory.csv` + manifest (53.985 satır) ve `bddk_source_inventory.csv` + manifest (916 satır) mevcut. Bu dosyalar `.gitignore` altında veri paketi artifact'idir; temiz klonda bulunmamaları olağandır.

- Eski planın `ingestion/evds.py::sync_full_inventory` manifestlerini yeniden oynatarak rapor üretme önerisi artık yanlış katmana bağlıdır. O yol eski raw sayfalı sync hattıdır; bugünkü karşılaştırma kanonik, checksum'lı CSV snapshot'larını okumalıdır.

- Güncel katalogda denetim anında 15 EVDS kaydının 15'i de `source_series_code` ile EVDS envanterinde bulundu. BDDK tarafında yeni edinilmiş seriler `inventory_id` kökenini taşırken eski day1/full_v1 satırlarının bir kısmı boş veya `BultenAylik/...`/`FinTurk/...` gibi sembolik kod taşır. Bunları "envanterde eksik" diye saymak yanlış negatif üretir; **eşleştirilemeyen** ile **açık kimliği envanterde bulunmayan** ayrı durumlar olmalıdır.

4.1 Salt-okunur snapshot doğrulayıcı

Yeni `src/peanottsmor/ingestion/coverage_report.py` içinde typed sınırlar ekle:

- `InventoryAudit`: `source_id`, `status: Literal["unavailable", "invalid", "complete"]`, `snapshot_id`, `row_count`, `manifest_path`, `inventory_path`, `warnings`.

- `CoverageComparison`: iki kaynak denetimi, katalog eşleşme sayıları, `catalog_missing_from_inventory`, `catalog_unlinked_to_inventory`, `inventory_only_count`, `priority_demo_series_resolution` ve `coverage_claims`.

Her kaynak için kendi modülündeki `INVENTORY_PATH`/`MANIFEST_PATH` sabitlerini kullan. Okuyucu:

- dosya veya manifest yoksa `unavailable` döndürsün; boş envanter gibi davranmasın;

- manifestteki inventory path, SHA-256 ve `row_count` değerlerini gerçek CSV ile doğrulasın;

- CSV'deki her `metadata_snapshot_id` değerinin manifest `snapshot_id` ile aynı olduğunu doğrulasın;

- checksum/satır/snapshot uyuşmazlığında `invalid` döndürsün ve bu veriyi katalog karşılaştırmasına sokmasın;

- hiçbir durumda ağ çağrısı yapmasın veya `config/` altında dosya değiştirmesin.

`coverage.v1.json` içindeki `inventory_ref.status="complete"` ölçülmüş veri paketine ait kalıcı bir beyan, yerel dosyanın bu klonda bulunduğu iddiası değildir. Rapor `configured_status` ile `local_artifact_status` değerlerini ayrı göstermeli; temiz klondaki `unavailable`, config'i otomatik olarak geriye yazmamalıdır.

4.2 Kaynağa özgü, muhafazakâr katalog eşleştirmesi

`load_catalog(repo_root)` çıktısını yalnız açık ve yeniden üretilebilir bağlarla eşleştir:

- EVDS: dolu `SeriesMeta.source_series_code` ↔ envanter `series_code` birebir eşleşmesi.

- BDDK acquired serileri: katalog `series_id`, envanterde gerçekten bulunan bir `inventory_id` ile aynıysa veya `inventory_id + "."` önekiyle başlıyorsa eşleşme. Bu, mevcut backfill/publish sözleşmesinin ürettiği kimliktir; `notes` metninden regex ile kimlik çıkarma.

- Diğer BDDK kayıtları: `source_series_code` açık sayısal kalem kodları taşıyorsa bunları envanter `item_code` alanındaki virgülle ayrılmış kodlarla karşılaştır. Boş veya sembolik (`BultenAylik/...`, `BultenHaftalik/...`, `FinTurk/...`) kodları tahmin ederek bağlama; `catalog_unlinked_to_inventory` altında raporla.

- Yalnız açık bir EVDS kodu, BDDK inventory-id'si veya ayrıştırılabilir BDDK kalem kodu bulunup snapshot'ta yoksa `catalog_missing_from_inventory` say. Eşleştirilemeyen legacy kayıtlar eksik sayılmaz.

Rapor sayıları kaynak ve BDDK ailesi (`monthly`, `weekly`, `finturk`) bazında ayırsın. `priority_demo_series` ve `priority_demo_gaps[].available` kimliklerinin yüklü katalogda çözülmesini de raporlasın; mevcut testin yaptığını değiştirmesin, makine-okunur çıktıda görünür kılsın.

4.3 Coverage beyanı ile karşılaştırma ve CLI

`coverage.v1.json` yeniden hesaplanıp otomatik yazılmayacak. Rapor:

- EVDS `inventory_ref.series_count` değerini geçerli yerel EVDS manifest satır sayısıyla karşılaştırsın;

- her `sources[]` kaydı için `discovered/downloaded/normalized/analysis_ready`, gerçek yayın penceresi ve `measured` sayaçlarını aynen `coverage_claims` altında taşısın;

- envanter keşfi, Silver'a indirme/normalizasyon ve kataloğa kabul sayılarını aynı şey gibi toplamasın; bunları ayrı funnel aşamaları olarak sunsun;

- config beyanı ile doğrulanmış yerel artifact farklıysa drift uyarısı üretsin, config'i kendisi düzeltmesin.

Yeni `scripts/compare_coverage_inventory.py` yalnız ince CLI kabuğu olsun. Varsayılan davranış ağsız denetimi JSON olarak stdout'a yazmak; opsiyonel `--output runtime/coverage/inventory_comparison.json` yalnız `runtime/` altına yazmak. Canlı fetch modu ekleme: snapshot yenileme zaten `python -m peanottsmor.ingestion.evds_inventory` ve `python -m peanottsmor.ingestion.bddk_inventory` yollarının sorumluluğudur ve ancak açık kullanıcı talebiyle çalıştırılır. `scripts/README.md` mevcut dosyada bu ayrımı kısaca belgelendir.

4.4 Testler ve kabul

Testler yalnız `tmp_path` altındaki küçük CSV/manifest fixture'larını kullansın; git dışı tam veri paketine veya ağa bağımlı olmasın:

- geçerli manifest + CSV → `complete`; eksik çift → `unavailable`; checksum, satır sayısı veya snapshot id uyuşmazlığı → `invalid`;

- EVDS exact kod eşleşmesi ve gerçekten eksik kod ayrımı;

- BDDK acquired inventory-id eşleşmesi, sayısal kalem kodu eşleşmesi ve legacy sembolik kodun `unlinked` kalması;

- `unlinked` kayıtların `missing` sayılmaması;

- priority demo kimliklerinin raporda tek tek görünmesi;

- config/local count drift uyarısı ve hiçbir testte `config/` altına yazılmaması;

- CLI varsayılanının yalnız stdout üretmesi, `--output` hedefinin `runtime/` dışına çıkmayı reddetmesi.

Faz 4 doğrulama: odaklı ingestion/script testleri, ardından `.venv/bin/python -m pytest -q -p no:cacheprovider`. Tam veri paketi mevcutsa ayrıca ağsız `python scripts/compare_coverage_inventory.py` çalıştırılır; kabul, iki snapshot'ın manifestleriyle tutarlı raporlanması ve gerçek drift varsa bunun açıkça listelenmesidir. Sabit 53.985/916 sayılarını teste gömme; snapshot yenilendiğinde manifest gerçeği belirler.

---

Sıralama ve genel doğrulama (2026-09-22 yeniden denetimi)

Faz 1 ve Faz 2 uygulanmış durumdadır (`2b0d559` ve sonraki merge düzeltmeleri). Bu plan onları yeniden açmaz; yalnız Faz 3 testlerinde tek satırlık G14 davranışı regresyon korumasıdır.

Faz 3.1 → 3.2 → 3.3 → 3.4

   ↓ odaklı testler + tam pytest

Faz 4.1 → 4.2 → 4.3 → 4.4   [Faz 3'ten bağımsız; ayrı commit olarak geliştirilebilir]

   ↓ odaklı testler + tam pytest + mevcut veri paketiyle ağsız rapor

Her fazın sonunda `.venv/bin/python -m pytest -q -p no:cacheprovider` tam paket geçmeden faz tamamlanmış sayılmaz. Çalışma ağacındaki çözülmemiş merge ve kullanıcı değişiklikleri korunur; Faz 3/4 commitleri bunlarla karıştırılmaz.

Canlı doğrulama pahalı ve opt-in'dir. Kullanıcı açıkça istediğinde, Faz 1–3 birlikte mevcutken en az iki tam T03 koşusu alınır ve `t03_summary.json` içindeki `final_status_ok_rate`, `json_error_count_total` ve `argument_error_count_total` önceki koşularla karşılaştırılır. Faz 3 kısa vadede toplam OK oranını düşürebilir; amaç filtresiz keşif dökümünü doğrulanmış cevap sayan sahte-OK'ları kaldırmaktır. Faz 4 canlı modelden bağımsızdır; varsayılan doğrulaması tamamen çevrimdışıdır.

Kritik dosyalar

- src/peanottsmor/agent/[catalogue.py](http://catalogue.py), agent/[loop.py](http://loop.py), agent/[contracts.py](http://contracts.py), agent/[planner.py](http://planner.py), agent/plan_[validation.py](http://validation.py), ui/agent_[progress.py](http://progress.py) (Faz 1)

- src/peanottsmor/web/[ocr.py](http://ocr.py), tools/[document.py](http://document.py), tools/web_[url.py](http://url.py), web/[parsers.py](http://parsers.py) (Faz 2)

- `src/peanottsmor/verification/sql.py`, `agent/executor.py`, `agent/deliverables.py`, `agent/loop.py`, `tests/lakehouse/test_sql_policy.py`, `tests/lakehouse/test_sql_tool.py` (Faz 3)

- `src/peanottsmor/ingestion/evds_inventory.py`, `ingestion/bddk_inventory.py`, yeni `ingestion/coverage_report.py`, `catalog/loader.py`, yeni `scripts/compare_coverage_inventory.py`, `scripts/README.md`, `config/data/coverage.v1.json`, ingestion testleri (Faz 4; config salt okunur girdi)
