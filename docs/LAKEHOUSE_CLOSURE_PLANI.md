# Lakehouse closure planı

> **Tamamlandı.** Hackathon closure kapsamı; iki gerçek kaynak adapter'ı, bounded
> discovery, fail-closed schema/join capability kapıları, fiziksel join yürütmesi,
> ortak approval/resume akışı ve görünür adım yaşam döngüsüyle kapatılmıştır.
> Mevcut sistem davranışı için kod, config ve testler esastır.

**Durum tarihi:** 20 Eylül 2026<br>
**Hedef:** KKB jürisinin doğal dilden veri keşfi, kontrollü sorgu ve join, gerçek Bronze → Silver → Gold akışı, bounded agent zinciri ve doğrulanmış kanıt hattını aynı çalışan üründe görebildiği hackathon seviyesinde tamamlanmış bir Lakehouse Tool.

Bu plan `GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md` içindeki doğru yönü korur; DataFoundry, DB-GPT ve DeepAgents incelemesinden çıkan kararlarla closure sırasını ve bitti ölçütünü kesinleştirir.

---

## 1. Closure ne demek?

Plan tamamlandığında aşağıdaki kullanıcı hikâyesi baştan sona çalışmalıdır:

> Kullanıcı doğal dille iki veri serisini ister. Sistem katalogda adayları ve güven seviyelerini gösterir, doğru kayıtlı serileri seçer, kaynak snapshot'larını ve şemayı sabitler, uyumlu aylık tabloyu kurar, açık alignment politikasıyla join eder, kayıtlı dönüşümleri tek prompt içindeki bounded zincirde çalıştırır, her adımı bağımsız doğrular ve yalnız doğrulanmış iddiayı lineage/evidence ile yayımlar.

Closure aşağıdaki yeteneklerin birlikte tamamlanmasıdır:

1. En az iki gerçek kaynak aynı `SourceAdapter` sözleşmesiyle sisteme girebilir.
2. En az bir seri gerçek ve görünür Bronze → Silver → Gold hattından geçer.
3. Silver kalite kararı ve quarantine; Gold admission ve catalog binding'i fail-closed çalışır.
4. Doğal dil keşfi yalnız bounded katalog adayları döndürür; adayın origin, trust, revision ve eşleşme gerekçesi görünürdür.
5. Sorgu, fiziksel dosya veya serbest SQL yerine doğrulanmış `series_id`, pencere ve dataset/schema snapshot referanslarıyla çalışır.
6. Join; anahtar, grain, cardinality, coverage ve alignment politikası doğrulanmadan yürütülmez.
7. Tek doğal dil isteği en az dört kayıtlı adımı çalıştırabilir; model formül veya yeni adım uyduramaz.
8. Her adım `validate → execute → verify → bind evidence → publish` kapısından geçer.
9. Final claim kaynak snapshot'ı, transform sürümü, ara artifact parent zinciri ve verifier raporuna bağlıdır.
10. Aynı çekirdek küçük bir finans-dışı canary üzerinde çalışır.
11. Kullanıcı/jüri medallion katmanlarını, plan adımlarını, doğrulama durumunu ve lineage'ı tek trace üzerinden görebilir.

Bu maddeler geçtiğinde ürün **hackathon kapsamındaki Lakehouse Tool olarak tamamlanmış** sayılır.

Bu tanım şunları içermez: enterprise ölçek, dağıtık compute, serbest ad-hoc SQL, arbitrary Python/shell, onlarca connector, bütün kaynakların medallion'a taşınması veya genel amaçlı açık uçlu ajan platformu.

---

## 2. Araştırmadan çıkan mimari karar

### Alınacak desenler

| Referans | Alınacak parça | Bizdeki yeri |
|---|---|---|
| DataFoundry | Adapter/policy, schema capability, trust/origin, requirement–artifact–claim bağı | Source ve evidence control plane |
| DataFoundry | Confidence taşıyan join adayları | Yalnız discovery; verifier geçmeden executable değil |
| DB-GPT | Connector ergonomisi, büyük katalogda metadata retrieval, typed DAG görünürlüğü | Bounded aday daraltma ve step trace |
| DB-GPT | Preview + persisted output ayrımı | UI/trace; büyük tablo modele taşınmaz |
| DeepAgents | `allow / deny / interrupt`, approve/edit/reject/respond | Typed approval policy ve resume |
| DeepAgents | Context offload ve progressive disclosure | Closure sonrası ürün ergonomisi; çekirdeğe şart değil |

### Alınmayacak desenler

- Modelin serbest SQL veya Python yazması.
- Prompt seviyesinde `SELECT-only` güvenliği.
- Açık uçlu ReAct/todo döngüsünü executable plan saymak.
- Sample overlap veya embedding benzerliğini doğrulanmış join kabul etmek.
- Generic filesystem dosyasını data artifact/lineage yerine kullanmak.
- LLM rubric grader'ı deterministik verifier yerine koymak.
- Çekirdek hesap zincirini subagent'lere bölmek.
- Connector sayısını closure metriği yapmak.

### Hedef mimari

```text
Natural language request
  → deterministic candidate filter
  → bounded selector
  → CatalogResolutionRef + DatasetSchemaSnapshotRef
  → BoundedWorkflowDefinition
  → validate → execute → verify → bind → publish (her adım)
  → verified claims + evidence/lineage trace

SourceAdapter.fetch_raw
  → immutable Bronze
  → normalize + quality
  → typed Silver / quarantine
  → curated Gold
  → catalog binding
  → Lakehouse query/join
```

---

## 3. Bugünkü gerçek durum

| Alan | Durum | Closure boşluğu |
|---|---|---|
| Generic operator continuation | Tamamlandı | Yok; bounded workflow içinde kullanılacak |
| Katalog serisini aktif tabloya ekleme | Tamamlandı | Join kararı schema/cardinality/alignment contract'ına bağlanmalı |
| Typed plan, closed input binding, budget | Altyapı var | Recipe çıktısı adım adım doğrulanmış yeni active artifact olarak devredilmiyor |
| Catalog revision ve trust level | Temel var | Origin/match basis ve snapshot capability execution'a bağlanmalı |
| EVDS medallion dikey dilimi | `6b95e14` ile Bronze → Silver → Gold, catalog binding ve trace card olarak uygulandı | Bağımsız release kanıtı ve kapanış raporuyla kapatılmalı |
| Artifact/checksum/verifier | Güçlü | Step-level requirement ve publication kayıtları tek trace'te birleşmeli |
| Datasource abstraction | Parçalı | Ortak `SourceAdapter` ve policy contract yok |
| Discovery | Deterministik alias resolver var | Bounded candidate API, dataset/schema snapshot ve join candidate contract eksik |
| Dış seri onayı | Tek akışa özel | Genel typed approval policy eksik |
| Core/finance ayrımı | Mantıksal olarak kısmi | Registry ve dosya yapısında fiziksel ayrım eksik |
| Jüri görünürlüğü | Parçalı trace/evidence var | Tek closure trace'i ve medallion/step kartı eksik |

Buradaki önemli sonuç: temel güven çekirdeğini yeniden yazmıyoruz. Eksik olan, mevcut parçaların etrafındaki datasource, semantic discovery, join policy ve görünür control plane'dir.

---

## 4. Uygulama sırası

## C0 — Mevcut tabanı ve medallion dilimini kapat

### Amaç

`6b95e14` ile uygulanan EVDS `TP.KTF12` referans dilimini tekrar üretilebilir ve bağımsız kanıtı bulunan ilk kapalı vertical slice haline getirmek.

### İnşaat

1. Committeki Bronze ingestion manifest/hash, haftalık typed Silver ve `calendar_month_mean@1` Gold davranışını dar acceptance paketiyle doğrula.
2. Silver quality/quarantine ve Gold fail-closed publication davranışının release kanıtını kaydet.
3. Deterministik catalog binding builder ve Gold snapshot evidence bağını clean checkout'ta doğrula.
4. Repo kuralına uygun medallion kapanış raporunu yaz; implemented/partial sınırını açık tut.
5. N47, N35 ve CP11 gibi Faz 0'dan kalan küçük routing açıklarını closure kodundan ayır; yalnız ucuz fixture düzeltmeleriyle kapat.

### Implementation gate

- Aynı Bronze + aynı parser/curation sürümü aynı Silver/Gold byte ve hash'ini üretir.
- Bronze veya Silver tamper edilirse sonraki katman ve binding yayımlanmaz.
- Eksik/duplicate/non-numeric gözlem quality kararını bypass edemez.
- `2026-07-03` Silver'da izlenir, Gold penceresine girmez.
- Gold 66 benzersiz ay üretir ve mevcut reviewed seriyle birebir eşleşir.
- Lakehouse cevabı Gold snapshot id'sini taşır.

### Faz sonunda görünür sonuç

```text
raw EVDS bytes → weekly typed observations → monthly Gold → catalog → recipe answer
```

---

## C1 — SourceAdapter ve dataset/schema snapshot contract'ı

### Amaç

Medallion hattını tek EVDS script'i olmaktan çıkarıp küçük fakat gerçek bir kaynak onboarding sözleşmesine dönüştürmek.

### İnşaat

1. Genel bir `SourceAdapter` protokolü tanımla:
   - `descriptor`
   - `fetch_raw(request)`
   - `normalize(bronze_ref)`
   - `quality_report(silver_ref)`
   - desteklenen source/frequency/policy bilgisi.
2. Adapter çıktıları dosya yolu değil typed snapshot referansları döndürsün.
3. İlk implementasyon olarak EVDS hattını adapter'a al; ikinci gerçek implementasyon için mevcut BDDK akışının en dar güvenilir dilimini kullan.
4. Adapter registry açık ve deterministik olsun; import side-effect/subclass taramasıyla gizli registration yapma.
5. Kaynak policy'si adapter'dan ayrı tanımlansın: izin verilen host, auth türü, fetch limiti, cache/fallback ve onay gereksinimi.
6. `DatasetSchemaSnapshotRef` ekle. Şunları hash'leyip sabitlesin:
   - dataset id ve snapshot id,
   - kolonlar ve veri tipleri,
   - grain/frequency,
   - time keys ve entity keys,
   - series binding'leri,
   - catalog revision,
   - quality/admission durumu.
7. Plan validation sonunda üretilen snapshot capability token execution'da zorunlu olsun; validate edilen veri nesnesi sonradan değiştirilemesin.

### Implementation gate

- İki adapter aynı contract testini geçer.
- Bilinmeyen adapter/source fail-closed reddedilir.
- Source policy dışındaki host veya pencere fetch edilemez.
- Schema snapshot hash'i değişmişse eski validated plan çalışmaz.
- Quality/admission durumu uygun olmayan dataset için capability token verilmez.

### Bilinçli sınır

Bu fazda genel connector marketplace veya 28 kaynak hedeflenmez. İki gerçek adapter, soyutlamanın gerçek olduğunu göstermeye yeterlidir.

---

## C2 — Governed semantic discovery ve join adayları

### Amaç

Kullanıcıya “hangi veri var?” sorusunun güvenilir cevabını vermek ve doğal dil isteğini doğrudan sorguya değil bounded katalog adaylarına çevirmek.

### İnşaat

1. Public `discover_series` capability'si ekle veya mevcut resolver'ı bu contract altında aç.
2. Her aday şunları taşısın:
   - `series_id`, ad ve açıklama,
   - source/dataset,
   - frequency, grain, unit, measure type,
   - coverage,
   - status,
   - `origin` ve `trust_level`,
   - catalog revision,
   - match basis ve bounded score.
3. Aday üretimini katmanla:
   - deterministik domain/status/frequency/coverage filtresi,
   - alias/name metadata eşleşmesi,
   - gerekirse yalnız top-k aday daraltmak için retrieval,
   - son seçim exact/ambiguous/blocked/none sözleşmesi.
4. `authoritative` ve `verified` adaylar otomatik ilerleyebilir; `inferred` kullanıcı onayı ister; `unknown` çalışmaz.
5. `JoinCandidate` sözleşmesi ekle:
   - sol/sağ dataset veya series ref,
   - önerilen time/entity keys,
   - beklenen cardinality,
   - grain/frequency uyumu,
   - coverage/overlap,
   - candidate origin, confidence ve gerekçe.
6. Join candidate kesinlikle executable capability değildir. Execution token yalnız deterministic join validator geçince verilir.

### Join validation gate

- Anahtarlar her iki schema snapshot'ta bulunur.
- Beklenen ve gözlenen cardinality uyuşur.
- Time grain ve frequency dönüşümü açık kayıtlı kurala dayanır.
- Duplicate key veya many-to-many çoğalma varsayılan olarak reddedilir.
- Coverage politikası `require_full_coverage` veya `intersection` olarak açıktır.
- Düşen dönemler ve satır sayısı önceden hesaplanır ve evidence'a yazılır.
- Unit/measure semantics analitik işlemi desteklemiyorsa join sonrası işlem yapılmaz.

### Implementation gate

- Doğal dil discovery bounded aday listesi ve gerekçe üretir.
- Ambiguous ve inferred aday sessizce seçilemez.
- Sample overlap tek başına verified join yapamaz.
- Yanlış grain/cardinality/coverage vakaları join'den önce kapanır.
- Doğrulanmış aday, immutable `CatalogResolutionRef` ve `JoinCapabilityRef` ile execution'a bağlanır.

---

## C3 — Bounded tek-prompt workflow ve step-level publish

### Amaç

Tek istekte çok adımlı agentic davranışı, mevcut güven çekirdeğini gevşetmeden göstermek.

### Referans workflow

> 2021-01–2026-06 arasında takipteki alacakların toplam kredilere oranını kur, aylık yüzde-puan farkını hesapla ve sıra dışı ay olup olmadığını tara; varsa göster.

Kod tarafından sabitlenen adımlar:

1. Kayıtlı serileri keşfet ve validated table capability üret.
2. `build_registered_series_table` ile kaynak tabloyu kur.
3. `apply_operator_to_active_table(operation=ratio)` çalıştır.
4. `apply_operator_to_active_table(operation=delta)` ile oranın aylık farkını yüzde puan cinsinden hesapla. `%2 → %3`, `+1 yüzde puan` olarak kalır; göreli `+%50` üretilmez.
5. `anomaly(transform=none)` çalıştır.

Bu workflow için iki durum ayrı tutulur:

- **Çalışma durumu:** Dört adımın execution, verifier ve publication kapıları geçtiyse üst seviye workflow sonucu `OK · 4/4 verified/completed`.
- **Bulgu durumu:** Eşik üstünde ay varsa liste; yoksa doğrulanmış `aykırı ay saptanmadı` sonucu ve mevcut bilimsel grade/caveat.

Bulgu bulunmaması workflow hatası değildir. Demo sonucunu ilginç göstermek için eşik düşürülmez, pencere sonradan seçilmez ve veri değiştirilmez.

Model yalnız kayıtlı workflow kimliğini ve izin verilen tarih/entity argümanlarını seçer. Adımları, formülü, verifier'ı veya fiziksel kaynağı değiştiremez.

### İnşaat

1. Selector-visible, versioned `BoundedWorkflowDefinition` registry'si oluştur.
2. Workflow definition şunları taşısın:
   - closed params modeli,
   - deterministik step builder,
   - dependency/input binding'leri,
   - step verifier setleri,
   - requirement id'leri,
   - budget ve approval policy.
3. Her recipe adımından sonra ilgili verifier'ları çalıştır.
4. PASS alan adım immutable ara artifact yayımlasın; yeni `ActiveArtifactRef` sonraki adımın tek girdisi olsun.
5. Failed/not-testable kritik verifier durumunda sonraki adım ve final synthesis çalışmasın.
6. Step id, input/output artifact refs, parent, snapshot ids, verifier report ve requirement binding tek execution kaydında tutulsun.
7. Retry/idempotency aynı step output'unu ikinci kez yayımlamasın.
8. Mevcut tek-adımlı recipe yolu aynı runtime sözleşmesini kullanmaya devam etsin.

### Implementation gate

- Tek prompt en az dört completed recipe/tool step üretir.
- Her adım bir önceki doğrulanmış artifact sürümünü gerçekten tüketir.
- Parent ve source lineage final artifact'a kadar kopmaz.
- Orta adım failure enjeksiyonunda sonraki adım, final claim ve publish yoktur.
- Requirement'ların tamamı verified evidence'a bağlanmadan synthesis yoktur.
- Adım sayısı, tool call, retry, clarification ve süre bütçeleri uygulanır.
- Aynı prompt aynı workflow sürümü, kolon şeması ve lineage yapısını üretir.
- Sıfır aykırı ay durumunda workflow completion başarısız görünmez; bilimsel bulgu derecesi ayrıca korunur.

### Kabul edilmeyen kısa yol

Dört işlemi tek composite handler içine gizlemek bounded workflow closure sayılmaz. Jüri ara adımları, verifier'ları ve artifact devrini ayrı ayrı görebilmelidir.

---

## C4 — Typed approval, dış seri ve açık alignment

### Amaç

Riskli veya sonucu değiştiren kararları tek bir external-series script'ine özel olmaktan çıkarıp ortak control-plane politikasına bağlamak.

### İnşaat

1. Ortak `ApprovalPolicy` tanımla:
   - `auto_allow`
   - `deny`
   - `require_confirmation`.
2. Onay gerektiren karar türlerini typed yap:
   - dış kaynağa çıkma,
   - yeni/inferred seri kimliği,
   - intersection nedeniyle dönem düşürme,
   - düşük coverage ile devam,
   - maliyetli refetch,
   - final publish.
3. Karar checkpoint'te `approve / edit / reject / respond` olarak saklansın; aynı run ve plan revision üzerinden devam etsin.
4. `append_external_series_to_active_table` akışını ortak adapter, discovery ve approval contract'larını kullanan proof olarak tamamla.
5. Alignment policy açık parametre olsun:
   - `require_full_coverage`
   - `intersection`
   - `left_join` yalnız kayıtlı kullanım ihtiyacı oluşursa.
6. Eski/yeni pencere, overlap, düşen dönemler ve kullanıcı kararı evidence'a girsin.

### Implementation gate

- Onay gereken işlem kullanıcı kararı olmadan resume edemez.
- Edit kararı yeni plan revision ve yeni validation üretir.
- Reject sonrası fetch/join/publish çalışmaz.
- Sıfır overlap ve izinsiz sessiz inner join fail-closed kapanır.
- Onaylı kısa dış seri generic analytics zincirine devam edebilir.

---

## C5 — Core/finance ayrımı ve görünür closure

### Amaç

Genel amaçlılık iddiasını dosya yapısı, registry ve çalışan canary ile kanıtlamak; aynı zamanda jüriye tek bir anlaşılır execution trace vermek.

### İnşaat: registry ve domain sınırı

1. Her recipe/workflow declarative definition taşısın:
   - spec ve params,
   - handler/step builder,
   - verifier seti,
   - verified-value extractor,
   - answer renderer,
   - capability/domain/input metadata.
2. Merkezi `if/elif` dallarını definition registry'sine geçir.
3. Finans regex'leri, finans series semantics'i ve finans recipe'lerini `domains/finance/` altına taşı.
4. Core yalnız contracts, medallion, catalog/discovery, artifact, orchestration, verification ve genel operator/analytics primitive'lerini içersin.
5. Yeni domain/source config'i startup'ta strict validation'dan geçsin; serbest string ve gizli import registration kullanılmasın.
6. Sentetik aylık enerji/sıcaklık canary'sini aynı çekirdekte çalıştır:

```text
discover → table → append/join → pct_change → anomaly/association → verify
```

### İnşaat: görünür evidence control plane

1. UI/CLI trace'te her adım için şu durumları göster:
   - `planned`
   - `running`
   - `verified`
   - `published`
   - `waiting_for_approval`
   - `refused`.
2. Her step kartında tool/recipe sürümü, input/output artifact, snapshot, verifier özeti ve duration göster.
3. Medallion kartında Bronze/Silver/Gold hash ve quality sonucu görünür olsun.
4. Büyük tablo modele taşınmasın; bounded preview + persisted artifact ref gösterilsin.
5. Final answer'dan lineage/evidence paneline geçilebilsin.
6. Implemented/partial/planned ayrımını koruyan güncel mimari diyagram ekle.

### Implementation gate

- Yeni basit recipe merkezi core dallarını değiştirmeden eklenebilir.
- Finance paketi core tarafından import edilmez; finance core'u kullanır.
- Finans-dışı canary finance bağımlılığı olmadan geçer.
- Tek closure trace'i medallion kaynağından final claim'e kadar tüm referansları açar.
- Kullanıcıya internal verifier/requirement kimliği değil, anlaşılır ret veya uyarı gösterilir.

---

## 5. Bağımlılık ve öncelik

```text
C0 · mevcut medallion vertical slice'ı kapat
  ↓
C1 · SourceAdapter + DatasetSchemaSnapshotRef
  ↓
C2 · governed discovery + verified join capability
  ↓
C3 · bounded tek-prompt workflow + step publish
  ↓
C4 · typed approval + dış seri/alignment proof
  ↓
C5 · core/finance ayrımı + görünür closure trace
```

C3'ün contract/engine işi ile C2'nin discovery contract işi dosya sahipliği ayrıştırılırsa paralel ilerleyebilir; fakat gerçek C3 acceptance senaryosu C2 capability ref'lerini kullanmadan kapanmış sayılmaz.

Closure için kritik yol:

```text
C0 → C1 schema capability → C2 join validation → C3 step verification → C5 closure trace
```

C4 ürün güvenini güçlendirir ve dış kaynak akışını geneller. Zaman daralırsa dış-seri UI polish'i ertelenebilir; ancak ortak approval contract ve sessiz alignment yasağı closure'dan çıkarılamaz.

---

## 6. Test ve handoff politikası

Ana inşaat hattı yalnız pahalıya mal olabilecek hataları anında kapatır.

Her work package için ana hatta:

- 3–8 odak contract/invariant testi,
- bir gerçek happy-path,
- bir fail-closed/tamper/failure-injection testi,
- hash/lineage/parent kontrolü,
- gerekiyorsa approval bypass testi.

Bağımsız doğrulama hattına devredilir:

- tam `pytest tests`,
- clean clone ve yeni venv,
- canlı MIA routing/near-miss probe,
- gerçek ağ/cold fetch provası,
- iki tam demo rehearsal,
- secret scan, capability matrix ve frozen commit hizası,
- browser/UI smoke ve ekran kanıtı.

Bir faz implementation gate'i geçince ana inşaat sonraki faza ilerleyebilir. `release-ready` demek için ilgili bağımsız evidence gate de kapanmalıdır.

---

## 7. Global stop koşulları

Aşağıdakilerden biri görülürse ana inşaat durur ve en yakın hata çözülür:

- Validate edilen schema/catalog snapshot ile execute edilen snapshot farklı.
- Quality failure'a rağmen Silver/Gold veya binding yayımlanıyor.
- Join cardinality, grain veya coverage kararı görünmeden satırlar birleşiyor.
- Inferred/ambiguous seri kullanıcı kararı olmadan çalışıyor.
- Bounded workflow ara adımı doğrulanmadan sonraki adıma geçiyor.
- Başarısız payload final claim'e veya artifact'a giriyor.
- Artifact parent/source lineage kopuyor.
- Model workflow adımı, formül, verifier veya fiziksel yol üretebiliyor.
- Onay gereken dış fetch/alignment/publish kullanıcı eylemi olmadan ilerliyor.
- Aynı run içindeki retry duplicate publication üretiyor.
- Finans-dışı canary finance paketine bağımlı hale geliyor.

Tam suite, canlı probe veya clean-clone sonucu beklenirken bu kırmızı kapılar sağlamsa ana inşaat devam edebilir.

---

## 8. Closure acceptance senaryosu

Tek demo aşağıdaki sırada çalışır:

1. Kullanıcı doğal dille takipteki alacak ve toplam kredi serilerini ister.
2. Discovery adayları source, trust, revision, coverage ve eşleşme gerekçesiyle görünür.
3. Seçilen serilerin `CatalogResolutionRef` ve `DatasetSchemaSnapshotRef` kayıtları açılır.
4. Kaynaklardan biri için Bronze → Silver → Gold zinciri ve hash'ler gösterilir.
5. Join validator ay anahtarını, monthly grain'i, cardinality'yi ve full coverage kararını PASS eder.
6. Tek prompt bounded workflow'u çalıştırır: tablo → oran → aylık yüzde-puan farkı → anomaly taraması.
7. Her adım ayrı immutable artifact ve verifier raporu üretir.
8. Final cevap yalnız verified values ile oluşturulur.
9. Evidence paneli final claim'den Gold/Silver/Bronze ve kaynak manifestine kadar geri gider.
10. Aynı çekirdeğin finans-dışı canary sonucu kısa biçimde gösterilir.

Bu senaryo; veri katmanı, doğal dil discovery, query/join, agentic orchestration, verification, lineage ve genel amaçlılığı tek hikâyede kanıtlar.

---

## 9. Closure sonrası backlog

Aşağıdakiler değerli olmakla birlikte Lakehouse closure'ı bloke etmez:

- Çok sayıda yeni connector.
- Embedding/vector tabanlı büyük katalog retrieval optimizasyonu.
- Graph DB veya geniş semantic relationship graph.
- Serbest SQL için AST allowlist ve read-only credential altyapısı.
- Arbitrary code sandbox.
- Subagent araştırma işçileri.
- Uzun konuşma summarization/context offload.
- Genel planner ve dinamik workflow üretimi.
- Bütün veri kaynaklarının medallion migration'ı.
- Dağıtık compute, object storage, Iceberg/Delta/Hudi entegrasyonu.
- Geniş NL-to-SQL ve benchmark/eval paketi.

Bu backlog ürünün sonraki olgunluk seviyesidir; hackathon closure tanımının parçası değildir.
