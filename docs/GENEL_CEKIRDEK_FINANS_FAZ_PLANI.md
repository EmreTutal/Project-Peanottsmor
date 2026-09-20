# Genel çekirdek + finans paketi: revize faz planı

**Durum tarihi:** 19 Eylül 2026  
**Amaç:** Genel amaçlı analitik çekirdeği, finans paketini ve veri katmanlarını jürinin kodda ve çalışan üründe doğrudan görebileceği hale getirmek.

**Faz durumu (19 Eylül 2026, `main@c419b5a` sonrası çalışma ağacı; bölüm numaraları test docstring'lerinde anıldığı için değiştirilmez):**

| Faz | Bölüm | Durum | Commit |
|---|---|---|---|
| Faz 0: genel operatör devamı + katalog serisi ekleme | §3 | Implementation gate geçti; canlı probe "run 3" açık | `a1182eb` |
| Faz 1: EVDS `TP.KTF12` medallion dilimi | §4 | Implementation gate geçti (`tests/test_medallion_evds_rate.py`) | `6b95e14`, `31b5f7e`, `6e75013` |
| Faz 2: tek promptta bounded dört adımlı workflow | §5 | Implementation gate geçti (`tests/test_bounded_workflow.py`) | `ea9cfd2`, `24bf452` |
| Faz 3: uzun tabloya kısa dış seri ekleme | §6 | Implementation gate geçti (`tests/test_append_external_series.py`); `left_join` politikası bilinçli olarak yok | `4f8ed95` |
| Faz 4: çekirdek/finans ayrımı + finans-dışı canary | §7 | Tamamlandı; release evidence açık | `tests/test_recipe_definitions.py`, `tests/test_domain_canary.py` |
| Faz 5: routing ölçekleme | §8 | Tamamlandı; tam menü korundu, routing ölçekleme kapandı | tamamlandı |

Bütün fazların release evidence gate'leri (canlı MIA probe, temiz klon, UI smoke, iki prova) açıktır; sahipleri ve kabul koşulları [`OPEN_WORK.md`](OPEN_WORK.md) içindedir.

Bu belge, eski sıralamadaki iki kararı değiştirir:

1. Gerçek ve görünür bir medallion dikey dilimi Faz 4'ten öne alınır.
2. Genel ve serbest bir planner yerine, tek promptta çalışan sınırlandırılmış bir çok-adımlı zincir zorunlu teslim olur.

Geniş çekirdek refactor'ı, kısa dış seri join'i ve iki aşamalı routing bu iki teslimin arkasına alınır.

---

## 1. Başarı tanımı

Plan tamamlandığında jüri şu dört iddiayı çalışan kod ve kanıt üzerinden görebilmelidir:

1. Bir gerçek kaynak payload'ı değişmeden Bronze'da saklanır; typed ve kalite kontrollü Silver gözlemlerine, oradan tekrar kullanılabilir Gold veri ürününe dönüşür.
2. Gold veri, vitrin için üretilmiş yetim bir dosya değildir; katalog ve Lakehouse üzerinden gerçek bir kullanıcı cevabında tüketilir.
3. Tek bir doğal dil isteği, kod tarafından sınırları belirlenmiş birden fazla genel aracı sırayla çalıştırır. Model adımları veya formülü uydurmaz.
4. Finans tarifleri genel çekirdeği kullanır; çekirdeğin alan bağımsızlığı küçük bir finans-dışı canary ile kanıtlanır.

Bu planın başarısı, desteklenen soru sayısını tek başına büyütmekle ölçülmez. Ana ölçüt, aynı çekirdek parçalarının veri katmanından doğrulanmış cevaba kadar zincirlenebilmesidir.

---

## 2. Çalışma biçimi: inşaat ve bağımsız doğrulama

Çalışma iki paralel hatta yürür.

### 2.1. Ana inşaat hattı

Ana geliştirici yeni yeteneği ve o yeteneğin ucuz, deterministik güvenlik kapılarını birlikte yazar. Her küçük değişiklikten sonra tam test paketi beklenmez.

Ana hatta hemen koşulacak kontroller:

- Değişen sözleşmenin 3-8 odak testi.
- Bir deterministik happy-path.
- Yanlış verinin Gold'a veya son cevaba çıkamadığı fail-closed testi.
- Artifact parent/lineage ve kaynak hash kontrolü.
- Yeni zincirde adım sırası, ara artifact devri ve verifier başarısızlığında durma.
- Bir bug düzeltiliyorsa yalnız reproducer ve en yakın kritik invariant testleri.

Aşağıdaki alanlardan biri değişiyorsa odak testleri geçmeden sonraki inşaata geçilmez:

- veri hash'i ve immutable Bronze,
- Silver kalite/quarantine kararı,
- Gold publication/binding,
- artifact persistence ve parent zinciri,
- verifier-before-publish,
- kullanıcı onay kapısı,
- web güvenlik sınırı veya claim-language guardrail'i.

### 2.2. Bağımsız doğrulama hattı

Uzun, ağ bağımlı ve bütün-repo kontrolleri ayrı bir hatta devredilir. Bu hat sonucu beklenirken, yukarıdaki kırmızı kapılardan biri bozuk değilse ana inşaat devam eder.

Devredilecek işler:

- Tam `pytest tests` ve subtest koşusu.
- Clean clone, yeni venv, cold start ve iki kurulum yolunun kontrolü.
- Canlı MIA routing/refusal probe'ları.
- BDDK, EVDS, FRED veya mentor URL'siyle canlı ağ provası.
- İki tam demo provası.
- Secret scan, narrow eval, outbound erişim ve RC/tag tekrarları.
- Capability matrix, durum belgesi, test sayısı ve frozen commit hizalaması.

Mevcut ekip rolleri korunursa önerilen handoff:

| İş | Birincil hat |
|---|---|
| Canlı MIA probe, near-miss ve routing regresyonu | orchestration-runtime / Emir |
| Clean clone, tam suite, cold start ve UI smoke | UI-deploy / Can |
| Demo provası ve ekran kanıtı | Ortak: ekipten herkes koşabilir; sonuç `docs/DEMO_SCRIPT.md`'ye işlenir |
| Matrix, durum, test sayısı ve frozen commit hizası | repo/docs / Emre |
| Medallion ve bounded-chain kodu ile dar kritik testler | ana inşaat / Kadir |

Temel kural: **Kodu yazan kişi ucuz ve deterministik doğruluk kapısını geçer; bağımsız rol pahalı, tekrarlı ve ağ bağımlı release kanıtını üretir.**

---

## 3. Faz 0: mevcut genel çekirdeği teslim tabanına almak

### Amaç

Tamamlanan dar T02 ve Faz 2a'yı kaybolmayacak, tekrar incelenebilir bir tabana almak; sonraki mimari işleri kirli ve belgesiz bir worktree üzerinde büyütmemek.

### Ana inşaat

1. `apply_operator_to_active_table@1.0.0` ve `append_catalog_series_to_active_table@1.0.0` değişikliklerini kendi dar testleri ve kayıt snapshot'ıyla kapat.
2. N47, N35 ve CP11 için descriptor/ret davranışını dar fixture testleriyle düzelt.
3. `pyproject.toml` içinde pytest toplama kapsamını `tests/` ile sınırlayarak repo kökündeki runtime artifact klasörlerinin test koleksiyonuna girmesini engelle.
4. Yeni yeteneklerin script kimlikleri, verifier closure'ı ve registry export'u aynı committe olsun.

### Handoff

- N47/N35/CP11 ve mevcut pozitif aileleri içeren birleşik canlı probe.
- Tam suite.
- Capability/status/test-count güncellemesi.

### Implementation gate

- Operatör ve append dar paketleri yeşil.
- Registry/verifier closure yeşil.
- N47 ve N35 offline fixture'da reddediliyor; CP11 `change_point` adayına gidiyor.

### Release evidence gate

- Birleşik canlı probe gerilemesiz.
- Tam suite sonucu bağımsız kayıtta.
- Worktree ve durum belgeleri aynı commit'i tarif ediyor.

---

## 4. Faz 1: görünür ve gerçek medallion dikey dilimi

### Amaç

Tek bir gerçek seriyi kaynak payload'ından kullanıcı cevabına kadar Bronze → Silver → Gold zincirinden geçirmek. İlk dilim geniş bir framework değil, sonraki kaynakların takip edeceği gerçek referans uygulamadır.

### Seçilen ilk dilim

**EVDS `TP.KTF12` konut kredisi faizi** kullanılır.

Bu seri düşük risklidir çünkü:

- Gerçek raw payload ve ingestion manifesti repoda/yerel veri alanında zaten vardır.
- EVDS parser'ı ve typed `Observation` sözleşmesi vardır.
- Onaylı dönüşüm kuralı haftalık gözlemlerden `calendar_month_mean` üretmektir.
- `evds.housing_loan_rate` gerçek ürün akışları tarafından tüketilmektedir.

### Katmanlar

#### Bronze

- Mevcut raw EVDS cevabı byte-for-byte korunur.
- Girdi bir dosya yolu olarak değil ingestion manifest kimliği ve SHA-256 ile tanımlanır.
- Manifest kaynak, fetch zamanı, istek penceresi, payload hash'i ve boyutu taşır.
- Bronze tekrar yazılmaz; yeni fetch yeni kimlik üretir.

#### Silver

- `parse_series_response` typed haftalık `Observation` satırları üretir.
- Kaynak frekansı weekly olarak korunur; Silver aylıklaştırma yapmaz.
- Çıktı `data/normalized/evds/<ingestion_id>/observations.csv` altında materialize edilir.
- Yanında normalization manifesti ve quality raporu bulunur.
- Boş değer sıfıra çevrilmez. Duplicate tarih, şema bozulması, sayısal olmayan değer ve manifest/hash uyuşmazlığı publication'ı durdurur.
- Reddedilen satır varsa ayrı quarantine kaydına gider; başarılı Silver ile karışmaz.

#### Gold

- Küçük ve açık bir `calendar_month_mean@1` curation adımı kullanılır.
- İstek penceresi aylık gruplamadan önce uygulanır. Raw cevaptaki `2026-07-03` boundary gözlemi Silver'da izlenebilir kalır fakat Gold'a girmez.
- Gold tam 66 benzersiz ay, `2021-01–2026-06`, üretir.
- Gerekli yuvarlama `Decimal + ROUND_HALF_UP` ile yapılır; float/banker rounding kullanılmaz.
- Gold manifesti Bronze ve Silver hash'lerini, satır sayılarını, dönüşüm sürümünü, pencereyi ve quality sonucunu taşır.
- `evds.housing_loan_rate` binding'i bu Gold snapshot'a yönlendirilir.

`handoff`, `catalog` ve `data/artifacts` medallion katmanı sayılmaz:

- `handoff` gözden geçirilmiş dağıtım/snapshot paketidir.
- `catalog` metadata ve control plane'dir.
- `artifacts` kullanıcı çalıştırmasının sonucu ve kanıtıdır.

### Kod temas noktaları

- Yeniden kullan: ingestion manifest/hash yazımı, EVDS parser'ı, `Observation`, mevcut D02 validator'ı, Lakehouse dataset/binding/table okuyucuları.
- Yeni dar servis: `normalization/materialize.py` benzeri Bronze → Silver materializer.
- Yeni dar servis: `curation/monthly.py` benzeri Silver → Gold aylıklaştırma adımı.
- Catalog binding üreticisi Gold dataset'i deterministik olarak export eder; CSV dosyaları elle düzenlenmez.
- Temiz clone için bu küçük reviewed Gold slice, manifest ve quality kaydı açık bir sürümleme istisnasıyla repoya girer.

### Jüri görünürlüğü

UI/trace veya demo kanıt kartında tek bakışta şunlar görünür:

```text
Bronze: raw hash
  ↓ parse_series_response@<version>
Silver: snapshot hash · haftalık typed observation · quality PASS
  ↓ calendar_month_mean@1
Gold: snapshot hash · 66 aylık gözlem
  ↓ catalog binding
Kullanıcı cevabı / artifact
```

### Implementation gate

1. Bronze byte hash'i ingestion manifestiyle eşleşir.
2. Silver tekil, typed haftalık gözlemler üretir ve frekansı korur.
3. `2026-07-03` Silver'da izlenebilir, Gold'da yoktur.
4. Gold 66 benzersiz ay üretir ve mevcut reviewed faiz serisiyle birebir eşleşir.
5. Aynı input + aynı pipeline sürümü aynı byte/hash'i üretir.
6. Tamper veya quality failure varsa Gold binding ve publication yapılmaz.
7. Gerçek bir Lakehouse/recipe cevabı Gold snapshot kimliğini evidence'a taşır.

### Release evidence gate

- Temiz clone'da Gold snapshot bulunur ve aynı hash ile okunur.
- Tam suite ve mevcut Q01/Q02 regresyonları bağımsız hatta geçer.
- Demo ekranında katman zinciri ve dönüşüm kuralı görünür.
- Mimari diyagram implemented/partial/planned ayrımıyla güncellenir.

### Kapsam dışı

- İlk turda bütün veri kaynaklarını medallion'a taşımak.
- DuckDB veya yeni bir sorgu motoru kurmak.
- `handoff = Silver` ya da `artifacts = Gold` diye kozmetik yeniden adlandırma yapmak.
- Boş klasörleri yalnız belgeyle tamamlanmış saymak.

---

## 5. Faz 2: tek promptta bounded çok-adımlı zincir

### Amaç

Tek bir kullanıcı isteğinin birden fazla genel çekirdek yeteneğini sırayla çalıştırdığını göstermek. Model yalnızca kayıtlı workflow'u ve izin verilen tarih argümanlarını seçer; adımlar, seriler, formüller ve verifier'lar kod tarafından sabittir.

### Seçilen demo workflow'u

Kullanıcı sorusu:

> 2021-01–2026-06 arasında takipteki alacakların toplam kredilere oranını kur, aylık yüzde-puan farkını hesapla ve sıra dışı ay olup olmadığını tara; varsa göster.

Kod tarafından belirlenen adımlar:

1. `build_registered_series_table`: takipteki alacaklar ve toplam kredi serilerini tek tabloya getir.
2. `apply_operator_to_active_table(operation=ratio)`: oran sütununu üret.
3. `apply_operator_to_active_table(operation=delta)`: oranın aylık farkını yüzde puan cinsinden üret. Oranın göreli yüzde değişimi bilinçli olarak kullanılmaz; `%2 → %3` hareketi `+1 yüzde puan` diye raporlanır, `+%50` diye değil.
4. `anomaly(transform=none)`: ilk değişim satırı boş olduğu için analizi `2021-02`'den başlat ve sıra dışı ayları işaretle.

Workflow'un başarı ölçütü aykırı ay bulunması değil, taramanın kayıtlı eşik ve yöntemle tamamlanıp bağımsız doğrulanmasıdır. Eşik üstünde ay yoksa dört adım yine tamamlanmış ve doğrulanmıştır; üst seviye workflow completion `OK`, içteki anomaly claim grade'i `inconclusive/no finding` ve cevap `aykırı ay saptanmadı` olur. UI/trace bu iki ekseni ayrı gösterir. Demo için eşiği düşürmek veya veriyi değiştirmek kabul edilmez.

Bu akış yeni soru-spesifik hesap kodu yazmaz; mevcut genel tablo, operatör ve analitik recipe'lerini zincirler.

### Mevcut runtime boşluğu

Typed plan ve step-loop altyapısı bulunur, fakat yalnızca plan şablonuna dört adım eklemek yeterli değildir:

- Recipe adımları bugün başlangıçtaki aynı active artifact ile çalışır.
- Recipe `input_bindings` bir sonraki adımın aktif girdisine uygulanmaz.
- Ara payload sonraki payload tarafından ezilir.
- Yalnızca son payload finish aşamasında doğrulanıp yayımlanır.

Bu boşluk kapanmadan çok-adımlı planı "bitti" saymak yasaktır.

### Uygulama kararı

1. Normal recipe registry'sinden ayrı, selector-visible bir `BoundedWorkflowDefinition` veya eşdeğer typed kayıt tanımlanır.
2. Workflow kaydı, modelden gelmeyen deterministik step builder taşır.
3. Her recipe adımından sonra ilgili verifier seti çalışır.
4. Adım yalnızca doğrulama PASS ise immutable ara artifact sürümü yayımlar.
5. Yeni `ActiveArtifactRef`, sonraki adımın girdisi olur.
6. Başarısız adım yayımlanmaz; sonraki adımlar ve final sentez çalışmaz.
7. Daha önce başarıyla doğrulanıp yayımlanan ara sürümler kanıt olarak kalabilir; başarısız adım veya final cevap yoktur.
8. Tek-adımlı mevcut yol aynen korunur.

Composite bir handler içinde dört işlemi gizlemek kabul edilmez. Bu, sabit pipeline recipe'si olur; agentic orchestration kanıtı olmaz.

### Trace ve kanıt

Final trace şunları gösterir:

- Seçilen bounded workflow kimliği ve sürümü.
- Kod tarafından derlenen dört adım.
- Her adımın verifier raporu.
- Artifact sürüm/parent zinciri.
- Her adımın girdi ve çıktı kolonları.
- Modelin yalnızca workflow ve izin verilen pencereyi seçtiği; formül üretmediği.

### Implementation gate

1. Tek prompt dört `completed_step_id` üretir.
2. Her adım bir önceki doğrulanmış artifact sürümünü girdi alır.
3. Parent zinciri kopmaz; kaynak iki kolon, oran, yüzde-puan farkı ve anomaly kolonları final tabloda bulunur.
4. İlk veya orta adım verifier'ı fail olursa sonraki adım ve final cevap yoktur.
5. Aynı prompt aynı kolon şeması ve lineage'ı üretir.
6. Tek-adımlı mevcut recipe akışlarının dar regresyonları geçer.
7. Yeniden deneme/idempotency aynı adımı iki kez yayımlamaz.

Ana geliştiricinin koşacağı testler yalnızca compiler/closed-arguments, ara adım fail-closed, parent chain ve bir gerçek orchestrator happy-path paketidir.

### Release evidence gate

- Workflow'un 10-15 doğal dil varyantı ve negatif yakın örnekleri canlı MIA ile ölçülmüştür.
- Tam suite bağımsız hatta geçmiştir.
- UI'da tek soru, dört adım, verifier'lar ve artifact zinciri gösterilir; workflow completion ile bilimsel bulgu derecesi ayrı görünür.
- İki demo provası aynı beklenen davranışı üretir.

---

## 6. Faz 3: uzun aktif tabloya kısa dış seri ekleme

### Amaç

Kullanıcının onayladığı kısa bir dış seriyi uzun aylık aktif tabloya, hizalama kararını gizlemeden eklemek.

### Plan

1. `external_monthly_series.py` içindeki fetch, parse ve observation validation kodunu ortak, kaynak-bağımsız fonksiyonlara çıkar.
2. `append_external_series_to_active_table@1.0.0` eklenir.
3. Onay kapısı tek script kimliği yerine onay gerektiren capability/script kümesiyle çalışır.
4. Hizalama kararı açık typed parametre olur:
   - `require_full_coverage`
   - `intersection`
   - ileride gerekirse `left_join`
5. Varsayılan davranış sessiz inner join değildir. Kullanıcı sorusu karşılaştırmayı açıkça gerektiriyorsa `intersection`; aksi halde tam kapsam veya netleştirme uygulanır.
6. Düşen aylar, önceki/yeni pencere ve overlap sayısı verified values ile evidence'a girer.
7. Ortak dönem yoksa fail-closed ret verilir.

### Implementation gate

- Her alignment policy deterministik uygulanır.
- Düşen ay sayısı ve parent window evidence'da doğrulanır.
- Sıfır overlap reddedilir.
- Kullanıcı onayı atlanamaz.
- Eklenen seri generic analytics araçlarına devam edebilir.

### Release evidence gate

- Gerçek public HTTPS kaynağıyla UI rehearsal.
- Dış seri + katalog serisi üzerinde `lagged_association` doğrulanmış sonuç veya dürüst evidence-grade üretir.
- Canlı routing ve ret probe'u ayrı hatta geçer.

---

## 7. Faz 4: çekirdeği finans paketinden ayırmak

### Amaç

Jürinin dosya yapısından genel çekirdek ile finans paketini ayırt edebilmesi; yeni recipe eklerken merkezi `if/elif` zincirlerine birden fazla dosyada dokunma ihtiyacını azaltmak.

### Plan

**Uygulama durumu (19 Eylül): Faz 4 tamamlandı.** 4.1'de kaynak/katalog tanımları
config registry'sine ve finans-dışı enerji canary'sine geçirildi. 4.2'de seçilebilir
23 tarifin tamamı yürütme, plan, verifier, doğrulanmış-değer çıkarıcı, claim renderer,
zorunlu caveat ve capability kategorisini tek `RecipeDefinition` sözleşmesinde topladı;
`claims.py`, `verification/registry.py` ve `engine.py` içindeki recipe-kimliğine bağlı
merkezi dallar kaldırıldı. 4.3'te finans semantics config'i, 15 finans recipe
implementasyonu ve 12 finans verifier implementasyonu `domains/finance/` altına
alındı; eski import yolları aynı kanonik modüle yönelen uyumluluk alias'larıdır. 4.4'te
ret metni registry kategorilerinden üretilir. 4.5'te generic katalog append, KFE ve Q21
aynı domain-neutral append primitive'ini kullanır; dar eşdeğerlik testleri korunur.

1. Her recipe modülü import yan etkisi yaratmadan tek bir declarative `RecipeDefinition` beyan eder:
   - spec,
   - params modeli,
   - handler,
   - plan/workflow bilgisi,
   - verifier seti,
   - verified-value extractor,
   - answer renderer.
2. Açık bir loader/discovery katmanı bu tanımları toplar; duplicate kimlik, eksik handler/verifier/renderer ve sürüm uyuşmazlığı startup'ta reddedilir.
3. `claims.py`, `verification/registry.py` ve `engine.py` doğrudan recipe kimliğine göre dallanmak yerine definition kaydını okur.
4. Finans regex'leri, finans series semantics'i ve finans recipe'leri `domains/finance/` altına taşınır.
5. Domain'e özel KFE/Q21 gibi wrapper'lar korunabilir fakat veri ekleme ve operatör davranışı genel çekirdek primitive'ini kullanır. Domain'e özel verifier ve claim ceiling kaybolmaz.
6. Kapalı `Source` enum'u serbest string'e çevrilmez. Bunun yerine config'ten yüklenen, doğrulanan `SourceDescriptor`/`SourceId` registry'si kullanılır; parser/adapter implementasyonları ilgili domain paketinde kalır.
7. Ret metni sabit finans recipe listesi yerine registry capability kategorilerinden üretilir; iç script kimlikleri kullanıcıya sızdırılmaz.

### Finans-dışı canary

Yeni bir ürün alanı açılmaz. Yalnızca küçük sentetik aylık enerji/sıcaklık tablosu ile şu zincir test edilir:

```text
genel tablo → seri ekle → yüzde değişim → anomaly/association
```

Bu testte core import graph'ında finans terimi, finans source enum'u veya finans regex'i bulunmaması gerekir.

### Implementation gate

- Yeni basit recipe yalnızca kendi modülü, testi ve gerekiyorsa domain config'iyle eklenebilir.
- Duplicate veya eksik definition startup'ta kapanır.
- Finance paketi core'a ters import yapmaz.
- Mevcut Q01/Q02/Q21 ve generic operator davranışlarının dar eşdeğerlik testleri geçer.
- Finans-dışı canary aynı core ile geçer.

### Release evidence gate

- Tam suite ve sealed regression bağımsız hatta geçer.
- Mimari diyagram core, medallion/control plane, finance domain ve runtime artifact katmanlarını ayrı gösterir.
- Yeni recipe ekleme walkthrough'u jüriye gösterilebilir.

---

## 8. Faz 5: routing ölçekleme

### Amaç

Recipe menüsü büyürken yakın ailelerin birbirini devralmasını azaltmak; bunu gereksiz model çağrısı eklemeden ölçmek.

### Uygulama durumu (20 Eylül)

Faz 5'in 4 adımı da tamamlandı. Seçilebilir 23 recipe ve bir workflow artık `public_tool`, `domain`,
`input_kind`, `requires_active_artifact` ve capability metadata'sını registry export'unda taşır.
`llm/routing.py`, yalnız açık public-tool niyeti ve açık aktif-tablo devamı için deterministik
aday daraltır. Canlı A/B testinde dar menü ortak kapıyı geçemediği için tam menü korundu.

3. adımda `TwoStageSelector` (`public tool → recipe/workflow`) geliştirildi, test edildi ve canlı
smoke testleri (pozitif 2 çağrı doğru yönlendirme, negatif 1 çağrı erken ret) doğrulandı.

4. adımda varsayılan yöntem kararı verildi: İki aşamalı yöntem pozitif vakalarda kaçınılmaz olarak
2 model çağrısı harcamakta ve gecikmeyi 8,66 saniyeden 18,55 saniyeye (2 kattan fazla) çıkarmaktadır.
Bu nedenle ortak başarı kapısını geçememiş ve **24 adaylık tam menü (`MiaSelector`) üretim varsayılanı
olarak sabitlenmiştir**. `build_default_selector` factory'si ve `MIA_SELECTOR_KIND` ayarı ile sistem
yapılandırılabilir tutulmuştur (`single_stage` varsayılan; `two_stage` deneysel). Ayrıntı:
`config/scripts/registry.v1.json`, selector fixtures and probe scriptleri bu deneyi yeniden üretir.

### Sıra

1. Recipe/workflow tanımlarına `public_tool`, `domain`, `input_kind`, `requires_active_artifact` ve capability metadata'sı eklenir — **tamamlandı**.
2. Deterministik aday daraltma + tek model çağrısı sealed probe üzerinde ölçülür — **tamamlandı**.
3. Ancak bu yöntem yetersiz kalırsa iki aşamalı `public tool → recipe/workflow` selector denenir — **tamamlandı**.
4. İki aşamalı yöntem; doğruluk, false accept, latency ve toplam model çağrısı birlikte daha iyi olmadıkça varsayılan olmaz — **tamamlandı (tam menü korundu, Faz 5 kapandı)**.

Bu faz mimari temizlik için değil, ölçülmüş routing ihtiyacı için açılmış ve ölçümle kapatılmıştır.

---

## 9. Öncelik ve bağımlılık sırası

```text
Faz 0 · mevcut generic işleri stabilize et
  ├─→ Faz 1 · gerçek medallion dikey dilimi
  └─→ Faz 2 · bounded tek-prompt zincir
          ↓
Faz 3 · kısa dış seriyi aktif tabloya hizalı ekle
          ↓
Faz 4 · core / finance fiziksel ayrımı
          ↓
Faz 5 · routing ölçekleme, yalnız benchmark gerekçelendirirse
```

Faz 1 ve Faz 2 farklı dosya alanlarına dokunduğu için, Faz 0 kapandıktan sonra paralel ilerleyebilir. İkisi de jüri kanıtı için zorunludur; biri diğerinin yerine geçmez.

---

## 10. Plan boyunca geçerli stop koşulları

Aşağıdakilerden biri varsa ana inşaat durur ve en yakın hata giderilir:

- Bronze hash'i manifestle uyuşmuyor.
- Quality failure'a rağmen Gold üretiliyor veya katalog binding'i açılıyor.
- Bounded zincir ara adımı doğrulanmadan sonraki adıma geçiyor.
- Başarısız payload publish ediliyor veya final cevapta kullanılıyor.
- Artifact parent/lineage zinciri kopuyor.
- Model, bounded workflow'un kodla sabitlenmiş adımlarını veya formülünü değiştirebiliyor.
- Dış seri onayı kullanıcı eylemi olmadan geçilebiliyor.
- Finans-dışı canary core yerine finance paketine bağımlı hale geliyor.

Aşağıdakiler bağımsız hatta beklerken ana inşaat devam edebilir:

- tam suite henüz bitmedi,
- canlı MIA probe sırada,
- clean-clone/rehearsal henüz koşmadı,
- matrix ve test sayısı frozen commit'e henüz işlenmedi.

Ancak bir faz **release-ready** ilan edilmeden önce kendi release evidence gate'i kapanmalıdır.

---

## 11. Kapsam dışı

- Serbestçe model tarafından yazılan genel planner.
- Aynı anda bütün 21 soruyu aktive etmek.
- İlk medallion turunda bütün veri kaynaklarını taşımak.
- DuckDB/Parquet geçişini medallion için zorunlu saymak.
- Haftalık analitik kapsamını genişletmek.
- Canlı web search backend'i (bu fazın dışındaydı; 19 Eylül'de ayrı kabul koşusuyla kapandı).
- Her küçük değişiklikten sonra ana geliştiricinin tam suite beklemesi.
- Yalnız klasör isimlerini değiştirerek genel amaçlılık veya medallion iddiasında bulunmak.

---

## 12. Nihai demo anlatısı

Jüriye gösterilecek hikâye teknik mimariyle aynı sırada ilerler:

1. EVDS cevabının Bronze hash'ini göster.
2. Typed haftalık Silver gözlemleri ve quality kararını göster.
3. `calendar_month_mean@1` ile üretilen 66 aylık Gold snapshot'ı göster.
4. Aynı Gold snapshot'ın Lakehouse/recipe cevabındaki evidence'a ulaştığını göster.
5. Tek bir doğal dil sorusuyla tablo → oran → aylık yüzde-puan farkı → anomaly taraması zincirini çalıştır.
6. Her ara adımın doğrulandığını ve immutable artifact sürümünün sonraki adıma geçtiğini aç.
7. Son olarak core/finance ayrımını ve finans-dışı canary testini göster.

Bu anlatı, "hazırlanmış bir demo" yerine aynı mekanizmanın veri alımı, kalite, analitik kompozisyon, doğrulama ve kanıt üretme boyunca tekrar kullanıldığını gösterir.
