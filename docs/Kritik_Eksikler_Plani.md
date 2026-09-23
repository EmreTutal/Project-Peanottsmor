# Kritik eksikler ve düzeltme planı

İnceleme tarihi: 2026-09-23 · Taban: `main` @ `1df46f2` (temiz çalışma ağacı)
Dayanak: `Goal.md` (davranış kaynağı), `docs/Vision/Acilis_Konusmasi.md` (kapsam ve demo beklentisi), kod, `config/` ve `runtime/evaluations/` altındaki canlı ölçüm kayıtları.

## Özet

Çekirdek veri hattı (BDDK aylık/haftalık/FinTürk, EVDS; Bronze→Silver→Gold, kümülatif ayrıştırma, frekans politikası) ve plan→araç→doğrulama→cevap döngüsü büyük ölçüde yerinde. Açıklar veri hazırlamada değil. Sorun, demoda sorulacak **canlı, zincirleme ve dış kaynaklı** sorulara kadar olan son kısımda. En kritik beş eksik, demo akışını bozma riskine göre sıralandı:

| # | Eksik | Goal / açılış dayanağı | Demo riski |
|---|---|---|---|
| 1 | Dış kaynak yolu (web arama + URL/PDF/görsel) demoda çalışmıyor | Goal §2 "Harici Veri Entegrasyonu"; açılış "Web Search / Web URL Agent Tool", Borsa İstanbul PDF örneği | Çok yüksek |
| 2 | 54.202 serilik katalogda seri keşfi ölçeklenmiyor | Açılış "doğru veriyi seçmeli"; plan T04.3–T04.4 | Çok yüksek |
| 3 | Oturum bağlamı yalnız son tablodan ibaret | Goal §2 "Session-Awareness"; açılış zincirleme demo soruları | Yüksek |
| 4 | Dış veri kalıcı kataloğa yazılıyor, oturum sonunda temizlenmiyor | Goal §3 "Dinamik / Oturum Verisi (Geçici)" | Yüksek (kural ihlali, kod incelemesinde görünür) |
| 5 | Karşılaştırmalı/çok eksenli grafik ve dashboard yok | Goal §2 "Karar Destek Çıktıları"; açılıştaki örnek grafik | Orta–yüksek |

Beşinin de altındaki ortak sorun şu: **son canlı Qwen ölçümü güncel sistemde yapılmadı.** Son 6 canlı koşu `35dc62b+dirty` üzerinde, yani 56 commit önce ve katalog ~163 seriden 54.202 seriye büyümeden önce alındı. Başarı oranları %64–81 arasında; hedef %90. T04.0 `catalog_binding` grubu canlıda hiç koşmadı. Her düzeltmenin kabulü bu yüzden offline testle bitmez, canlı ölçümle kapanır (bkz. "Ortak kabul kapısı").

---

## 1. Dış kaynak yolu (web arama + URL/belge) demoda çalışmıyor

**Durum**

- Web araması varsayılan olarak kapalı: `.env.example:23` → `WEB_SEARCH_BACKEND=unavailable`. Repoda SearXNG'yi ayağa kaldıracak bir compose dosyası, script veya kurulum adımı yok. KKB ortamında kurulan sistem `search_backend_unavailable` ile başlayacak.
- Canlı ölçümde belge senaryoları sürekli başarısız (her koşuda 3 denemeden OK sayısı):

  | Senaryo | run2 | run3 | run4 | run5 | run6 | son |
  |---|---|---|---|---|---|---|
  | G11 search→fetch→excerpt | 0 | 2 | 2 | 3 | 3 | 1 |
  | G12 CSV/XLSX/HTML tablo→SQL | 1 | 2 | 1 | 1 | 1 | 0 |
  | G13 OCR görsel | 1 | 2 | 2 | 2 | 1 | 0 |
  | G14 landing page→PDF | 0 | 0 | 0 | 0 | 0 | 0 |

  G14 açılıştaki demo örneğinin birebir karşılığı (Borsa İstanbul sayfasındaki Altın İşlemleri PDF'i). Hiçbir koşuda geçmedi. Bilinen neden: PDF'ten model destekli alan çıkarımı bozuk JSON veya boş sonuç veriyor.
- `ingest_series` yalnız **aylık** seri alıyor (`web/monthly_series.py:49`). "BIST endeksinin günlük değişimi" gibi günlük bir dış seri kalıcı hatta giremiyor.

**Düzeltme planı**

1. **Arama backend'ini kurulabilir yap.** `deploy/searxng/` altına sürümü sabitlenmiş bir SearXNG compose dosyası ve ayarları ekle. `scripts/` altına backend'e ping atan ve `.env` değerlerini kontrol eden bir doğrulama komutu ekle. README'deki kurulum adımını bu komutla bitir. SearXNG açık kaynak ve yerelde çalıştığı için Goal §4'teki 3. taraf kısıtını ihlal etmez.
2. **G14 hata zincirini ölç, sonra düzelt.** Canlı kayıtlarda (`runtime/evaluations/live*/t03_G14_*.json`) hangi adımın düştüğünü sınıflandır: link bulma, PDF indirme, metin/tablo çıkarımı, model JSON'u, doğrulama. Önce deterministik yolu güçlendir: `pypdf`/tablo çıkarımıyla elde edilen hücreler, modele yalnız sütun/etiket seçimi bırakılarak kullanılsın. Model çıkarımı yalnız taranmış PDF'e yedek olarak kalsın. Bozuk JSON'da tek biçim onarımı yap (`llm/json_repair.py` mevcut), sonra dürüst `INCONCLUSIVE` dön.
3. **G12/G13 için çıktı sözleşmesini sadeleştir.** `document`→`sql` arasında modelin doldurması gereken alanları azalt. Tablo hücreleri deterministik olarak tipli bir tablo artifact'ına dönsün, model yalnız hangi tabloyu ve sütunu kullanacağını seçsin.
4. **Frekans kısıtını kaldır.** Dış seri çıkarımını `MonthlySeriesExtractionRequest` yerine frekans parametreli genel bir isteğe taşı (günlük/haftalık/aylık). Mevcut frekans politikası (`config/policy/frequency.v1.json`) hizalamada yeniden kullanılsın. Madde 4'teki oturum alanıyla birlikte yapılmalı.

**Kabul**

- Taze klonda README adımlarıyla SearXNG ayağa kalkar ve doğrulama komutu geçer.
- G11–G14 canlıda her biri en az 2/3; G14 en az bir kez tam.
- Borsa İstanbul Altın PDF'i ve bir XLSX için çıkarılan değerler kaynakla elle karşılaştırılır.
- Offline: taranmış/metinli PDF, bozuk model JSON'u ve backend yokluğu için regresyon testleri.

---

## 2. 54.202 serilik katalogda seri keşfi ölçeklenmiyor

**Durum**

- Etkin katalog revizyonu `ea97920c…` 54.202 seri içeriyor (`series_registry_acquired_v1.csv`). T04.1 (Türkçe kök) ve T04.2 (BDDK kalem yapısı) yapıldı. **T04.3 (embedding) ve T04.4 (planner protokolü) yapılmadı**: `src/` içinde embedding çağrısı yok. Goal §4 Qwen embedding modelini açıkça listeliyor.
- Planner hâlâ "yalnız exact" kuralında: `agent/planner.py:119` "exact adayıyla lakehouse kullan", `:181` "ambiguous sonucunda … yeni bir search yap veya [sor]". `catalog` aracı tek bir `query` alıyor (`tools/catalog.py:39`).
- **Gerileme şimdiden görünüyor:** `main` üzerinde tam offline suite `1 failed, 1721 passed, 3 skipped`. Başarısız test `tests/lakehouse/test_series_resolution.py::test_an_exclusion_clause_may_not_create_a_match`. BDDK aylık kalemleri kataloğa alındıktan sonra "toplam kredi" sorgusu artık `exact` değil, 3 adaylı `ambiguous` dönüyor: `bddk.total_credit.month_end` ile ham "Krediler - Toplam Krediler - Toplam" ve "Bilanço - Krediler - Toplam" kalemleri. En temel demo ifadelerinden biri artık tek adımda çözülemiyor.
- Sonuç: katalog büyüdükçe `ambiguous` sonucu artıyor. Model ya tur bütçesini tekrar aramaya harcıyor ya da `no_matching_data` ile duruyor. Plandaki ölçüm bunu doğruluyor: "enflasyon" `none`, "tüketici kredisinin toplamı" yanlış kalemlerle `ambiguous`. Demonun ilk sorusu (konut kredisi + faiz) doğrudan bu yola bağlı.

**Düzeltme planı**

1. **T04.4 önce (ağ gerektirmez, en ucuz kazanç):**
   - `catalog search` birden fazla ifade alabilsin (yalın hâl, eşanlam, katalog terimi) ve sonuçlar birleşsin.
   - Prompt kuralını değiştir: belirsizlik kullanıcıya ait bir tercih değilse model gösterilen adaylardan birini gerekçesiyle seçsin. Seçim iz kaydına yazılsın ve cevapta açıkça görünsün ("X serisini kullandım; başka bir seriyi kastettiyseniz söyleyin"). Kamu mı özel banka mı gibi sonucu kökten değiştiren tercihte önce kullanıcıya sorulsun (`NEEDS_INPUT`).
2. **T04.3 embedding:** `Embedder` protokolü, seri başına ad + alias + tablo bağlamından oluşan ve çevrimdışı üretilen bir indeks. İndeks katalog revizyon hash'ine bağlansın ve `data_bundle` ile dağıtılsın. Kelime ve anlamsal sıralama RRF ile birleşsin. Anlamsal eşleşme tek başına `exact` üretmesin. Servis yoksa kelime+kök yoluna açık gerekçeyle dönülsün.
3. **Ölçüm:** T04.0 tam katalog ölçümünü (top-1/5/10, yanlış `exact`, `none` doğruluğu) etkin revizyonda yeniden al. `catalog_binding` canlı grubunu ilk kez koştur.

**Kabul**

- `test_an_exclusion_clause_may_not_create_a_match` yeniden geçer. Beklenen `exact` değiştirilerek değil, kürate seri ile aynı kalemin ham kopyası arasındaki beraberlik izlenebilir biçimde çözülerek geçmeli (T04.2'deki kalem/varsayılan mantığının kürate seriye genişletilmesi).
- Yanlış `exact` sayısı artmadan top-5 isabet ölçülerek yükselir.
- "enflasyon", "takipteki alacak oranı" ve ekli hâller `none` dönmez.
- Canlı `catalog_binding` grubunda seriye bağlanana kadar geçen tur sayısı raporlanır.
- Embedding kapalıyken bütün offline suite geçer.

---

## 3. Oturum bağlamı yalnız son tablodan ibaret

**Durum**

- UI her soruda yeni bir `run_id` ve yeni bir `ToolRuntime` açıyor (`ui/app.py:376`). Önceki çalışmadan yalnız `agent_active_artifact`, yani son tablo referansı, taşınıyor (`ui/app.py:294–311`).
- Planner'a önceki sorular, verilen cevaplar, bulunan dönemler, anomali/kırılma sonuçları ya da okunan web belgeleri gitmiyor. `advance_conversation_state` (`agent/loop.py:277`) yalnız testlerde kullanılıyor, UI'a bağlı değil.
- UI yalnız son cevabı gösteriyor, sohbet geçmişi yok (`agent_last_result` her soruda üzerine yazılıyor).
- Açılıştaki demo zinciri bu yüzden kırılıyor. "Faiz düştüğü hâlde kredinin artmadığı dönemler" sorusundan sonra gelen "bu dönemlerde dünya piyasalarında ne oldu?" sorusu, önceki cevabın bulduğu dönemleri bilmeden planlanamaz. Tablo korunarak sütun ekleme (G03/G04) çalışıyor, ama analiz bulgularına dayanan devam soruları çalışmıyor.

**Düzeltme planı**

1. Streamlit `session_state` içinde tek bir `AgentConversationState` tut ve her koşudan sonra `advance_conversation_state` ile ilerlet.
2. Duruma, her tur için kısa ve tipli bir özet ekle: soru, sonuç durumu, doğrulanmış cevap cümleleri (`render_verified_payload` çıktısı), üretilen artifact referansları (tablo, analiz sonucu, belge). Planner bağlamına bundan yalnız son N turun sıkıştırılmış özeti girsin (bağlam bütçesi korunur, ham tablo girmez).
3. Önceki turların analiz artifact'ları (ör. anomali/kırılma dönemleri, belge tabloları) yeni koşuda `t1…` gibi referanslarla adreslenebilir olsun. Model önceki bulguyu yeniden hesaplamadan kullanabilsin.
4. UI'da sohbet geçmişi (`st.chat_message`) göster. "Yeni analiz" bütün konuşma durumunu ve oturumun geçici verisini (madde 4) temizlesin.

**Kabul**

- Offline, `ScriptedPlanner` ile üç turlu zincir testi: tablo → koşullu dönem bulgusu → bu dönemlere dayanan web/nitel soru. İkinci turun dönemleri üçüncü turun planında görünür.
- "Yeni analiz" sonrası önceki bağlamın planner'a sızmadığını doğrulayan test.
- Canlıda açılıştaki konut kredisi demo zinciri uçtan uca en az bir kez tamamlanır.

---

## 4. Dış veri kalıcı kataloğa yazılıyor, oturum sonunda temizlenmiyor

**Durum**

- Goal §3: dış kaynaklardan gelen veri "çekirdek veri deposuna yazılmaz; ayrı bir geçici alanda tutulur … oturum sona erdiğinde temizlenir."
- Kod bunun tersini yapıyor: `ingest_series` → `promote_external_monthly_series` (`lakehouse/promotion.py:123`) veriyi `data/raw` (Bronze) ve `data/normalized/web/` (Silver) altına yazıyor, sonra `admit_acquired_series` (`catalog/registration.py:305`) ile **kalıcı acquired kataloğa** alıyor. Modele verilen talimat da açık: `tools/registry.py:100` "aylık bir seriyi kalıcı kataloğa almak için ingest_series kullan."
- Artifact deposu repo kökünde (`data/artifacts/`, `agent/runtime.py:115`) ve oturumdan bağımsız. Şu an 28 artifact dizini birikmiş durumda, temizleyen bir mekanizma yok.
- Değerlendirme kodu da inceleyeceği için bu, Goal'a doğrudan aykırı ve kolay fark edilen bir ihlal.

**Düzeltme planı**

1. `runtime/sessions/<session_id>/` altında oturuma özel bir alan tanımla: geçici Bronze/Silver, oturum kataloğu (overlay) ve artifact'lar burada dursun.
2. `ToolRuntime`, katalog yüklerken çekirdek katalog + oturum overlay'ini birleştirsin. Oturum serileri `session.` önekiyle ayrışsın, çekirdek kataloğa asla yazılmasın.
3. `ingest_series`'i "oturuma al" semantiğine çevir. Onay metninden "kalıcı kataloğa yazılacak" ifadesini kaldır, registry açıklamasını güncelle. Çekirdeğe kalıcı alma gerekiyorsa bu model aracı değil, ayrı ve insan onaylı bir `scripts/` komutu olsun.
4. Temizlik: "Yeni analiz" ve oturum kapanışı alanı silsin. Uygulama başlarken TTL'i geçmiş oturum dizinlerini süpürsün (Streamlit'te oturum kapanışı güvenilir bir olay değil).
5. Mevcut `data/normalized/web/` kayıtlarını ve acquired katalogdaki `web.*` serilerini tespit edecek, silmeden önce listeleyecek bir tek seferlik temizlik komutu yaz.

**Kabul**

- Offline: `ingest_series` sonrası çekirdek katalog hash'i değişmez, seri yalnız o oturumun katalogunda görünür, başka oturumda görünmez; temizlik sonrası oturum dizini yoktur.
- Bir web serisi aynı oturumda lakehouse serisiyle SQL/join içinde kullanılabilir (G12 akışı bozulmaz).

---

## 5. Karşılaştırmalı/çok eksenli grafik ve dashboard yok

**Durum**

- `visualize` aracı tek bir `y` sütunu alıyor, türleri `line/bar/scatter` (`tools/visualize.py:29–31`). Elle çizilen SVG'de ikinci eksen yok, geniş tablodan çoklu seri çizilemiyor, dashboard veya çok panel yok.
- Açılıştaki referans grafik dört seriden oluşuyor (endekslenmiş konut kredisi ve KFE sol eksende 0–450, faiz ve ipotekli satış payı sağ eksende %0–60). Bu grafik şu an üretilemiyor. UI'daki `st.line_chart` da bütün sayısal sütunları tek eksene basıyor. Faiz (%) ile tutarı aynı eksende göstermek okunamaz bir sonuç veriyor.
- `compute` içinde `rebase_index` var, ancak grafik tarafı bunu kullanamıyor.

**Düzeltme planı**

1. `VisualizeToolRequest`'i genişlet: `y: list[str]` (1–6), sütun başına `axis: left|right`, isteğe bağlı `title`. Eksen ataması verilmezse birim metadata'sından deterministik olarak çıkarılsın (yüzde/oran sağ eksen, tutar/endeks sol eksen).
2. Çizimi Plotly'ye taşı (açılışta önerilen açık kaynak kütüphane). Etkileşimli HTML rapor ve UI'da `st.plotly_chart` kullan. Veriyi yine yalnız doğrulanmış tablo artifact'ından oku; grafik sayı üretmez.
3. `dashboard` sunumu: aynı konuşmanın birden fazla doğrulanmış artifact'ını (tablo + 2–4 grafik + doğrulanmış bulgu cümleleri) tek bir HTML panelde birleştir. Madde 3'teki konuşma durumuna dayanır.
4. Grafikte kaynak ve sürüm etiketi (artifact id/version, seri kaynakları) her zaman görünsün (G20).

**Kabul**

- Offline: iki eksenli dört seri grafiği; birim metadata'sından eksen ataması; sütun eksikse ret; aynı artifact sürümünden tablo/grafik/HTML/CSV tutarlılığı (G20).
- Canlıda açılıştaki "Konut Kredileri, Konut Fiyatları, Faiz Oranları …" benzeri grafik doğal dil isteğiyle üretilir.

---

## Ortak kabul kapısı: güncel sistemde canlı ölçüm

- Her madde bittiğinde `PEANOTTSMOR_LIVE_MODEL=1 python scripts/evaluate_agent_live.py` bu sefer **güncel katalogla** ve `--group catalog_binding` ile birlikte koşulur. Terminal OK tek başına doğruluk sayılmaz, OK cevaplar kaynağa karşı elle kontrol edilir.
- Hedef, plandaki T03 hedefiyle aynı: sabit grupta en az %90 doğru son durum, yanlış sayıyı doğrulanmış diye sunan örnek sıfır.
- Açılıştaki demo zinciri (konut kredisi + faiz → faiz düşüp kredinin artmadığı dönemler → dünya piyasaları → reel kredi → KFE sütunu → grafik) ve Borsa İstanbul PDF/XLSX URL senaryosu ayrı bir canlı senaryo grubu olarak eklenir.

## Önerilen sıra

0. **Kırmızı testi kapat** (madde 2'deki "toplam kredi" gerilemesi). Suite yeşile dönmeden başka değişiklik ölçülemez.
1. **Madde 4** (oturum alanı): 1 ve 3'ün üzerine kurulacağı temel, ayrıca kural ihlalini kapatır.
2. **Madde 2 / T04.4** (ağsız planner protokolü): en ucuz ve en geniş etki.
3. **Madde 3** (konuşma durumu): madde 4'ün oturum alanını kullanır.
4. **Madde 1** (SearXNG kurulumu, PDF/tablo çıkarımı, frekans genelleme).
5. **Madde 2 / T04.3** (embedding) ve **madde 5** (grafik/dashboard). Birbirinden bağımsız oldukları için paralel yürütülebilir.
6. Ortak canlı kabul kapısı.

## Kritik olmayan ama izlenmesi gereken açıklar

- **EVDS kapsamı kısmi:** 36.796 Silver serinin 22.863'ü hazır. Birimi boş veya sınıflandırılamayan seriler ile kümülatif aday isimli seriler `needs_review` durumunda ve ajan bunları göremiyor (`config/data/coverage.v1.json`).
- **BDDK Kâr/Zarar:** 8 yıl-içi kümülatif kalem `needs_review`; ocak sıfırlama testi 3'ünde desteklenmiyor, 5'inde yetersiz veri var. Ayrıştırma bunlarda yapılmıyor.
- **Demo serisi boşlukları:** haftalık konut kredisi faizi ve günlük USD/TRY katalogda yok (`priority_demo_gaps`).
- **Takvim:** açılışa göre repo freeze ayrıca duyurulacak ve demo son commit üzerinden yapılacak. Bu plan geliştirmenin hâlâ açık olduğunu varsayar; freeze duyurusu kontrol edilmeli.

---

## Uygulama durumu (2026-09-23)

| Madde | Durum | Yapılan | Açık kalan |
|---|---|---|---|
| 0. Kırmızı test | Kapandı | İfadenin tamamına birebir eşit alias'ı olan tek seri, kök eşleşmesiyle oluşan beraberliği gerekçeli olarak kazanır (`catalog/resolve.py::_whole_phrase_alias`). | — |
| 4. Oturum alanı | Kapandı | `catalog/session.py`: `runtime/sessions/<id>/` altında Bronze/Silver, oturum kataloğu ve artifact'lar. Katalog/binding/dataset yükleyicileri oturum katmanını çekirdeğin üstüne ekler (ayrı önbellek, çekirdek yeniden hash'lenmez). `ingest_series` yalnız oturuma yazar; oturum yoksa `session_required`. "Yeni analiz" oturumu siler, süresi dolanlar açılışta ve `scripts/clean_session_data.py` ile temizlenir. | Eski `data/artifacts/` birikintisi: `clean_session_data.py --legacy-artifacts --apply` ile silinebilir (çalıştırılmadı). |
| 2. Seri keşfi | Kod kapandı, ölçüm açık | T04.4: `catalog search` `queries` ile en çok 4 ifade alır, sonuçlar birleşir. Planner belirsizlikte gösterilen adaylardan birini gerekçeyle seçebilir; seçim trace'e (`model_secimi`) ve cevaba deterministik olarak yazılır. T04.3: `catalog/embedding.py` (Embedder protokolü, MIA embedder, katalog özetine bağlı indeks, RRF). Anlamsal eşleşme hiçbir zaman `exact` üretmez; servis yoksa bu durum gerekçede söylenir. | İndeks üretildi (2026-09-23): `data/catalog/embeddings/series_2d2601e476dec44e.npz`, 30.795 seri, 1024 boyut, ~37 dk. Anlamsal adaylar seri ailesine göre (BDDK kalemi, EVDS veri grubu) tekilleştiriliyor. Yoklama: 'cari açık', 'işsizlik oranı' artık doğru aileyi getiriyor; 'enflasyon' ve 'mevduat faizi' tek başına TÜFE'yi veya faiz serisini ilk sıraya koymuyor, `queries` eşanlamı gerekiyor. Veri paketine henüz eklenmedi (`data_bundle.py pack/publish`). T04.0 tam katalog ölçümü ve canlı `catalog_binding` grubu koşulmadı. |
| 3. Oturum bağlamı | Kapandı | `ConversationTurn` (soru, durum, doğrulanmış ifadeler, tablo/belge ref'leri). Önceki tablolar ve belgeler yeni koşuda `t`/`doc` ref'leriyle kullanılabilir; planner `oturum_gecmisi` görür. UI sohbet geçmişini gösterir. | Canlı demo zinciri: `evaluate_agent_live.py --group demo_chain` (koşulmadı). |
| 1. Dış kaynak yolu | Kod kapandı, canlı ölçüm açık | `deploy/searxng/` ile yerel SearXNG ve `scripts/check_web_search.py` (yerel örnek 2026.8.22 sürümüyle doğrulandı). Plan dışı salt-okunur keşif çağrıları (`document inspect`, `catalog`) `plan_step_mismatch` yerine keşif olarak çalışır. Çizgisiz PDF tabloları metin hizasından ve kelime konumlarından deterministik olarak okunur; resmî BIST altın PDF'i model çağrısı olmadan tabloya dönüşür. `ingest_series` günlük/haftalık/aylık seri alır. | G11–G14 canlı ölçümü koşulmadı. |
| 5. Grafik ve pano | Kapandı | `visualize`: en çok 6 seri, birime göre sol/sağ eksen, eksik değerde kırılan çizgi, ikiden fazla birimde gerekçeli ret. SVG (çevrimdışı rapor) yanında Vega-Lite spec'i üretilir ve UI bunu etkileşimli çizer. Oturum panosu (`evidence/dashboard.py`) tek HTML olarak indirilebilir. | — |

**Plandan sapan kararlar**

- Plotly yerine Vega-Lite seçildi. Yeni bir bağımlılık eklemeden Streamlit'in yerleşik `st.vega_lite_chart` fonksiyonuyla etkileşim sağlanıyor; indirilebilir rapor ise ağsız çalışsın diye SVG olarak kaldı.
- Pano, ajanın çağırdığı bir araç olarak değil, UI'da oturum geçmişinden deterministik olarak üretiliyor. Böylece hiçbir model çıktısı panoya girmiyor.
- Embedding indeksi, BDDK aylık kalemleri için yalnız varsayılan varyantı tutuyor (54 bin yerine yaklaşık 31 bin vektör). Diğer grup ve kolon varyantlarına aday satırındaki `gruplar`/`kolonlar` alanları üzerinden ulaşılıyor.

## Canlı ölçüm (2026-09-23, Qwen3.8-27B, commit 21b82d0 + çalışma ağacı)

| Ölçüm | Önce | Düzeltmelerden sonra | Not |
|---|---|---|---|
| Hedef bataryası (36 koşu) | 23/36 OK (%64) | G11 0→2/3, G12 0→2/3, G14 0→3/3 (elle kontrolde 2/3) | Kalanlar ilk koşudan: G01–G03, G07, G08, G15 3/3; G13 2/3, G19 2/3; G04 1/3 (tek başına koşulduğunda önceki tablo yok, tasarım gereği) |
| Demo zinciri (6 tur, tek oturum) | 4/6 → 3/6 | 5/6 | Tur 3 (dünya piyasaları) web aramasıyla planlanıyor, açılan haber sayfaları indirme sınırını aşıyor |
| Katalog bağlama (51 ifade) | 31/51 doğru, medyan 3 tur | (alias düzeltmeleri canlıda tekrar ölçülmedi) | Offline: incelenmiş ifadelerde tek adımda doğru `exact` 19 → 27 |

Elle kontrol: G14 v2/v3 toplamları (614.671.873.305 TL, 258.809 kg) PDF'in "TOPLAM / TOTAL" satırıyla aynı; G14 v1 "en güncel rapor dönemi" yerine Şubat satırını verdi (yanlış pozitif). G11 v1 Borsa İstanbul kural setinden doğru alıntı yaptı.

Canlı ölçümlerin bulduğu ve düzeltilen genel hatalar:

- **Aktif tablo kaybı:** `catalog`, `web_search`, `web_url` ya da reddedilen bir lakehouse çağrısı çalışma tablosunu siliyordu (demo tur 4–5).
- **İki ihtiyaçlı arama:** Farklı serilere tam eşleşen ifadeler "belirsiz" sayılıyor ve cevaba gereksiz seçim notu ekleniyordu.
- **Kapsam dışı cevap:** Oturumdaki devam sorusu kapsam dışı sohbet diye cevaplanıyordu.
- **Kaynak zinciri:** Adı geçen sayfanın linkinden ya da arama adayı üzerinden açılan belge, o kaynaktan türemiş sayılmıyordu (`requested_source_not_used`).
- **Çift sayım:** PDF'teki kaynak toplam satırı toplamaya dahil ediliyordu. Artık `toplam_satirlari` alanı ve uyarısı var.
- **`http://` adayları:** Arama sonuçlarındaki `http://` adresleri reddediliyordu. Artık yalnız HTTPS'e yükseltilerek isteniyor; `http`'ye yönlendirme hâlâ reddediliyor.
- **`ingest_series` tercihi:** URL verilen sorularda model gereksiz yere `ingest_series`'i seçip onayda bekliyordu.
- **Tür düşürme:** Teslim türü reddinde hangi aracın o türü ürettiği söylenmiyordu, model de teslimin türünü düşürüyordu.
- **Değerlendirici hatası:** Katalog-bağlama puanlayıcısı lakehouse tablolarında seri göremiyor, her vakayı "yanlış" sayıyordu.
- **`catalog` kaynakları:** `catalog` gözlemine araç kaynakları (katalog kaydı) aktarılmıyordu.

Veri paketi: `data-20260923b` yayında (güncel embedding indeksi `series_2623c1e0b2ec6c29.npz`, artımlı yeniden üretim: 6 seri yeniden gömüldü).

Açık kalan: tur 3 için büyük haber sayfaları, G14 v1 türü "en güncel dönem" yorum hatası, katalog bağlamada V01/V02 (banka grubu adı geçen ifadelerin çeyreklik FinTürk'e bağlanması; sıklık filtresi kuralı eklendi, canlıda ölçülmedi) ve N01 gibi eskimiş etiketler (işsizlik oranı artık katalogda var).
