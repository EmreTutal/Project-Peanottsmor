T03 açık maddelerini kapatma planı

Bağlam

T03 canlı kabul testleri (36 senaryo, gerçek Qwen/Mia modeli, scripts/evaluate_agent_[live.py](http://live.py)) bu oturumda 7 kez koşuldu. Çekirdek grup (G01–G04, G07, G08, G15, G19) stabilize oldu ama genel terminal-OK oranı %90 hedefinin altında kaldı (23–29/36, yüksek varyans). Bu plan dört açık maddeyi kapatıyor: (1) G14 (PDF alan çıkarımı) 0/3, (2) keşif amaçlı SQL'in teslim adımını yanlış kapatması, (3) plan/revize döngü hataları, (4) EVDS/BDDK kapsamının T01 envanteriyle karşılaştırılması.

Dürüst kapsam beyanı (denetimden sonra eklendi): Son koşudaki 13 başarısızın kök nedenleri şöyle dağılıyor: plan_invalid×2 + plan_step_mismatch×3 → Faz 1; budget_exhausted(G14) → Faz 2; geri kalan 7'si (deliverable_not_verified, execution_failed, requested_source_not_used, summary_too_large, arguments_invalid, sql_statement_not_select, unknown_table_ref) bu planın kapsamı dışında ve %90 hedefine tek başına yetmeyecek. Bu plan gerçekçi olarak terminal-OK'i artırır ama Faz 3 kasıtlı olarak bazı sahte-OK'ları INCONCLUSIVE'e çevirdiği için net etki karışık ölçülecektir — bu beklenen ve istenen bir sonuç. Ayrıca T03'ün kendi iki açık gereği (çekimserlik/abstain oranının ayrı ölçülmesi; en az bir XLSX/HTML/PDF/görsel/düzensiz tablonun elle kaynakla karşılaştırılması) bu planda ele alınmıyor — ayrı bir iş kalemi.

Kullanıcı kuralı: tüm düzeltmeler genel olmalı, hiçbiri belirli bir senaryoyu tanımamalı. Denetim bu açıdan planın tamamını tek tek sorguladı ve ihlal bulmadı — tüm kurallar ya bir şemadan (pydantic model_fields, TOOL_REGISTRY.produces, DeliverableKind, get_args) türetiliyor ya da AST/metin üzerinde yapısal bir özelliğe bakıyor. [AGENTS.md](http://AGENTS.md) kuralına uyularak yeni Markdown rapor yok.

Metodoloji notu: Bu plan üç Explore + bir Plan ajanının bulgularından derlendi, sonra bir Opus denetim ajanı tarafından runtime/evaluations/live/ altındaki 36 gerçek koşu izine karşı doğrulandı. Denetim ~30 somut file:line iddiasının neredeyse tamamını doğruladı ama iki kök-neden iddiasını (aşağıda işaretli) canlı izlerle çürüttü ve bir fazlar-arası çelişki buldu. Aşağıdaki sıralama ve içerik düzeltilmiş hâldir.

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

FAZ 3 — Keşif amaçlı SQL'in teslimi yanlış kapatması (Faz 2'den SONRA yapılmalı — bağımsız değil)

Denetimde bulunan fazlar-arası çelişki (B-9, kritik): Eski kural (is_raw_passthrough_select, WHERE/JOIN/agregasyon/DISTINCT yoksa passthrough) G14'ün kendi amaçlanan çıktısını susturur: G14 tam olarak "tek satırlık belge tablosundan SELECT toplam_islem_hacmi FROM t1 ile düz okuma" yapmalı (planner.py:104-108 sistem promptu modele bunu emrediyor). Bu sorgu WHERE/JOIN/agregasyon içermez → eski kuralla passthrough sayılır → summary teslimi hiç doğrulanamaz.

3.1 Düzeltilmiş yapısal kural

lakehouse/[sql.py](http://sql.py)'ye (_check_output_provenance/_check_offset_window_keys ile aynı yere) reddetmeyen bir yüklem: is_raw_passthrough_select(tree, execution). Sonuç şekli koşulu eklendi: passthrough yalnızca execution.row_count > 1 ve aşağıdaki hiçbiri yoksa True:

- herhangi bir JOIN/WHERE/HAVING/GROUP BY/QUALIFY;

- herhangi bir agregasyon/window fonksiyonu;

- DISTINCT;

- projeksiyonlardan biri düz kolon/yıldız değilse (aritmetik/CASE/fonksiyon/CAST);

- ORDER BY ve LIMIT birlikte (top-N seçimi meşru — "en yüksek ayı bul");

- herhangi bir CTE gövdesi yukarıdakilerden birini içeriyorsa.

row_count > 1 koşulu tamamen yapısaldır (sonuç şekline bakar, soru/senaryo adı geçmez): tek satırlık hedefli okuma "seçim", çok satırlık filtresiz döküm "tablo dökümü". G12/G13'te gözlenen gerçek vaka (SELECT * FROM t1 LIMIT 10/15/5) zaten çok satırlıydı — denetim planner_responses içinde doğruladı.

3.2 Tüketim

agent/[executor.py](http://executor.py)::_sql_outcome: preserve_current_table=false ve is_raw_passthrough_select(tree, execution) ise verified_answer_tr=None (status OK kalır, tablo kullanılabilir, adım üretken sayılır). produced_real_output (deliverables.py:27-43) summary/analysis için yalnız bool(verified_answer_tr) kontrol ettiğinden adım closed_step_ids'e girmez, teslim pending kalır. warnings_tr'ye jenerik açıklama ekle. Üç ayrı yerde yapılan sqlglot.parse_one çağrısını (executor.py:823,934, sql.py:454) tek parse'a indirmek aynı değişiklikte yapılabilir (validate_sql_policy zaten tree döndürüyor).

Diğer SQL kurallarıyla etkileşim temiz (denetimde doğrulandı): *check*output_provenance, *check*offset_window_keys, sql_input_unused hepsi reddedici; yeni yüklem reddetmiyor, yalnız verified_answer_tr'yi düşürüyor.

Yeni testler:

- tests/lakehouse/test_sql_[policy.py](http://policy.py) (parametrize): passthrough tespiti (SELECT  *FROM t1 çok satırlı, SELECT*  FROM t1 LIMIT 10, SELECT a,b FROM t1) → True; tek satırlık düz okuma (SELECT a FROM t1 LIMIT 1 tek satır döndüğünde) → False (yeni istisna); gerçek hesaplama (WHERE/JOIN/COUNT/SUM/GROUP BY/DISTINCT/LAG/ORDER BY x DESC LIMIT 1/CASE/agregasyonlu CTE) → False.

- tests/lakehouse/test_sql_[tool.py](http://tool.py): çok satırlık bir tablo dökümünün summary teslimini doğrulamadığı; G14 tipi tek satırlık hedefli okumanın hâlâ doğruladığı (bu, eski planın atlayıp bu denetimin eklediği regresyon koruması); filtreli/agregasyonlu sorgunun hâlâ doğruladığı; başarısız JOIN'in ardından çok satırlık tablo dökümünün adımı kapatmadığı (G13:3'ün yapısını sabitleyen test).

Faz 3 doğrulama: tam pytest. Faz 2 tamamlanıp birleştirilmeden Faz 3'ü canlı ortamda ölçme — sırasıyla birleştirilmemiş hâlde ölçmek, Faz 2'nin G14 kazanımını Faz 3'ün maskeleyip maskelemediğini ayırt edilemez kılar.

---

FAZ 4 — EVDS/BDDK canlı kapsamı ↔ T01 envanteri

Tamamen bağımsız, canlı model maliyeti yok.

4.1 Önce: bedava tutarsızlık düzeltmesi (doğrulandı)

config/data/coverage.v1.json'daki priority_demo_series (6 id) ile katalogdaki gerçek id'ler:

┌────────────────────────────────┬────────────────────────────────────────────────────────────────┐

│        coverage.v1.json        │                      gerçek katalog id'si                      │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ bddk.housing_credit.monthly    │ bddk.housing_loans.month_end                                   │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ [bddk.total](http://bddk.total)_credit.weekly       │ ✅ zaten doğru                                                 │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ bddk.finturk.credits.quarterly │ [finturk.credits.total](http://finturk.credits.total)_cash (ayrı isim uzayı — bddk. öneki yok) │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ evds.housing_loan_rate.weekly  │ evds.housing_loan_rate                                         │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ [evds.house](http://evds.house)_price_index.monthly │ evds.housing_price_index                                       │

├────────────────────────────────┼────────────────────────────────────────────────────────────────┤

│ evds.usd_try.daily             │ evds.usd_try.buying                                            │

└────────────────────────────────┴────────────────────────────────────────────────────────────────┘

coverage.v1.json'u düzelt. Kalıcı koruma: test_priority_demo_series_all_exist_in_the_loaded_catalog — load_catalog(ROOT) id kümesiyle priority_demo_series'in kesişimi tam olmalı.

4.2 Karşılaştırma modülü — mevcut resume mantığını sarmala, yeniden yazma

Denetimde bulunan tasarım hatası (B-12): sync_full_inventory (evds.py:241) zaten manifest'ten yeniden kurma yolunu içeriyor (evds.py:259-263,280-283,292-295 *completed*chunk_content) ve http_send enjekte edilebilir (evds.py:250). Sıfırdan bir inventory_series_from_manifests yazmak sayfalama/dedup mantığını (evds.py:288-321) çiftler ve drift riski doğurur.

- Yeni src/peanottsmor/ingestion/coverage_[report.py](http://report.py):

  - inventory_series_from_manifests(repo_root, *, dataset_id) = sync_full_inventory(resume=True, http_send=_refuse_network) ince sarmalayıcısı (ağa hiç çıkmayan bir http_send enjekte ederek yalnız diskteki tamamlanmış chunk'ları okur). Sıfır yeni mantık, drift imkânsız.

  - compare_catalog_to_inventory(catalog, inventory) — SeriesMeta.source_series_code == InventorySeries.code join. CoverageComparison: catalog_codes_missing_from_inventory, inventory_only_count, by_source_counts, priority_demo_series_resolution, coverage_window_gaps.

  - (denetimde eklendi, B-11, kritik): CoverageComparison'a zorunlu bir inventory_status: Literal["unavailable","partial","complete"] alanı. Bugün data/manifests/ingestion/ altında envanter manifesti yok (tek manifest var, o da family=None, dataset_id='d02_housing_loan_rate' — envanter değil). Bu durumda inventory_series_from_manifests boş küme döner ve karşılaştırma "53 katalog kodunun tamamı envanterde yok" gibi anlamsız bir sonuç üretir. Envanter manifesti yoksa karşılaştırma üretilmesin; inventory_status="unavailable" ile erken dönülsün. Bu, deponun her yerinde uygulanan "ölçmediğini ölçtüm sanma" disiplininin ([deliverables.py](http://deliverables.py), coverage.v1.json:target_window.note) aynısı — key gelmeden açık madde 4 "kapandı" sayılmamalı.

- Yeni scripts/compare_coverage_[inventory.py](http://inventory.py) (ince kabuk, ~80 satır): PEANOTTSMOR_LIVE_EVDS=1 + EVDS_API_KEY opt-in → canlı sync_full_inventory; --from-manifests (varsayılan) → yukarıdaki sarmalayıcı, inventory_status doğru raporlanır. Çıktı runtime/coverage/inventory_comparison.json (config/ altına asla yazma). Anahtar çıktıya asla yazılmaz. scripts/[README.md](http://README.md)'ye bir satır ekle.

4.3 coverage.v1.json durum testi — muhtemelen gereksiz, denetimde çelişki bulundu

(denetimde bulundu, B-10): Eski planın 4.3'ü (tests/ingestion/test_ingestion_pipeline.py:341-347'nin gevşetilmesi) 4.2 ile çelişiyor: script config/ altına hiç yazmıyorsa, coverage.v1.json:inventory_ref.status zaten "not_run" kalır ve testin gevşetilmesine gerek yoktur. Ayrıca önerilen korumanın bağladığı alan (real_published_window, coverage["sources"] altında, kaynak başına yayın penceresi) inventory_ref (EVDS seri envanteri durumu) ile aynı şey değil — envanter senkronu bir kaynağın yayın penceresini ölçmez.

- Bu maddeyi plandan çıkar. coverage.v1.json, script tarafından yazılmıyor; script kendi inventory_status'unu kendi çıktısında taşıyor (4.2). Elle güncelleme gerekirse (gerçek key gelip gerçek bir senkron yapıldığında) o ayrı, insan kararlı bir adım — bu planın kapsamında değil.

Yeni testler: test_manifest_rebuilt_inventory_matches_the_live_sync_result (sahte http_send ile, tests/ingestion/test_ingestion_pipeline.py:141,175 kalıbı); test_missing_inventory_manifest_reports_unavailable_not_empty (B-11'i sabitleyen test — en kritik); test_catalog_codes_absent_from_the_inventory_are_reported; test_priority_demo_series_resolution_names_every_id; test_comparison_never_writes_under_config; test_live_mode_is_refused_without_the_opt_in_variable.

Faz 4 doğrulama: tam pytest; python scripts/compare_coverage_[inventory.py](http://inventory.py) --from-manifests çalıştırıldığında bugünkü durumda inventory_status="unavailable" dönmesi beklenir (bu doğru davranıştır, hata değil); key geldiğinde PEANOTTSMOR_LIVE_EVDS=1 EVDS_API_KEY=... python scripts/compare_coverage_[inventory.py](http://inventory.py).

---

Sıralama ve genel doğrulama (denetimde düzeltildi)

Faz 1.1 (kind/produces map)         ← en yüksek ölçülmüş kaldıraç, tek başına landing edilebilir

Faz 1.2 (closed/completed plumbing + outputs_for backfill)

Faz 1.3 → 1.4 → 1.5 (zarf, parse_error, menü field-for-field — aynı dosyalara dokunduğu için bu sırayla)

   ↓ tam pytest

Faz 2.1 → 2.2 → 2.3 → 2.4 → 2.5 → 2.6 → (opsiyonel 2.7)   [bağımsız, Faz 1'den sonra da önce de yapılabilir]

   ↓ tam pytest + --only G14:1

Faz 3   [Faz 2 TAMAMLANDIKTAN SONRA — bağımsız değil, B-9 çelişkisi nedeniyle]

   ↓ tam pytest

Faz 4   [tamamen bağımsız, herhangi bir sırada yapılabilir]

Her fazın sonunda .venv/bin/python -m pytest -q -p no:cacheprovider tam paket geçmeden sonrakine geçilmez.

Canlı doğrulama (pahalı, en sona, Faz 1+2+3 birleştikten sonra): varyans yüksek (önceki 6 koşu: 23–29/36), tek koşu yetmez — en az iki tam koşu alınıp t03_summary.json'daki final_status_ok_rate/json_error_count_total/argument_error_count_total önceki koşularla karşılaştırılmalı. Faz 1'in etkisi plan_invalid/plan_step_mismatch/json_error_count_total düşüşünde, Faz 2'ninki G14'ün 0/3'ten çıkmasında, Faz 3'ünki sahte-OK'ların gerçek INCONCLUSIVE'e dönmesinde görülür (bu faz kısa vadede toplam OK sayısını düşürebilir — beklenen). %90 hedefine bu plan tek başına ulaşmaz (yukarıdaki "dürüst kapsam beyanı"na bakın); kalan 7 hata kategorisi ayrı bir iş kalemi olarak açık bırakılmalı. Faz 4 canlı doğrulaması modelden bağımsız, ayrı koşulur.

Kritik dosyalar

- src/peanottsmor/agent/[catalogue.py](http://catalogue.py), agent/[loop.py](http://loop.py), agent/[contracts.py](http://contracts.py), agent/[planner.py](http://planner.py), agent/plan_[validation.py](http://validation.py), ui/agent_[progress.py](http://progress.py) (Faz 1)

- src/peanottsmor/web/[ocr.py](http://ocr.py), tools/[document.py](http://document.py), tools/web_[url.py](http://url.py), web/[parsers.py](http://parsers.py) (Faz 2)

- src/peanottsmor/lakehouse/[sql.py](http://sql.py), agent/[executor.py](http://executor.py), agent/[deliverables.py](http://deliverables.py) (Faz 3)

- src/peanottsmor/ingestion/[evds.py](http://evds.py), ingestion/[sync.py](http://sync.py), catalog/[loader.py](http://loader.py), yeni ingestion/coverage_[report.py](http://report.py), yeni scripts/compare_coverage_[inventory.py](http://inventory.py), config/data/coverage.v1.json (Faz 4)
