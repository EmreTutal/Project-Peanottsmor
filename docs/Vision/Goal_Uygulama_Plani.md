# Goal.md hedefi için uygulama planı

## 1. Amaç, dayanak ve eleştirilerin değerlendirilmesi

Hedef davranış: kullanıcı sorar; Qwen gerekli veriyi, araçları ve sırayı planlar; araçlar gerçekten çalışır; Qwen sonuçları gözler, gerektiğinde planını değiştirir ve araçların ürettiği sonuçlardan cevap verir. Hesaplama modelin hafızasına veya kendi aritmetiğine bırakılmaz. Planlama ve sonuçların soruya yeterliliğini değerlendirme ise modelin sorumluluğudur.

Davranış kaynağı `docs/Vision/Goal.md`, kapsam kaynağı `docs/Vision/Acilis_Konusmasi.md`, çalışma kuralları `AGENTS.md` dosyasıdır. Başka Markdown dosyası yönerge olarak kullanılmaz. Mevcut uygulamanın kaynağı kod, yapılandırma ve offline testlerdir. Önceki inceleme tabanı `bafc331`; başlangıç sonucu **952 passed, 3 skipped, 225 subtests passed**. Bu sayı ürünün hedefi karşıladığı anlamına gelmez. API'ler çalışmadığı için canlı Qwen/OCR/veri sağlayıcısı başarısı varsayılmaz.

Bu sürüm önceki planın yerine geçer. Önceki P00–P12 sırası, geniş model sözleşmeleri ve özel tablo DSL'i artık uygulanmayacak. Aşağıdaki değerlendirme sonucu bazı kararlar değiştirildi:

| Yorum | Bağımsız değerlendirme | Karar |
|---|---|---|
| Aşırı katılık | Büyük aksiyon şeması, tekrarlanan acceptance bilgileri ve henüz keşfedilmemiş girdileri ilk planda kesinleştirme gerçekten gereksiz yük. Fakat sunucuda hash/sürüm tutmak modele yük olmak zorunda değil. Doğrulama tek başına ajanı kural motoruna dönüştürmez. 27B modelin başarısızlık oranı canlı ölçüm olmadan bilinmiyor. | Model arayüzünü küçült; araç çıktısına bağlama ve veri bütünlüğünü uygulamada koru. Genel predicate dilini büyütme; modelden hash, verifier adı veya yürütme kimliği isteme. |
| Kapsam ve süre | Sorun faz veya test sayısının kendisi değil; veri hattı göçü, dosya yeniden adlandırma ve tüm özellikleri ilk çalışan akışın önkoşulu yapmak. “2–3 ay” ekip/kapasite bilgisi olmadan doğrulanamaz. | Önce çalışan ürün dilimi; sonra kapsam tamamlama. Veri kapsamı hedefini silme, ertelenenleri tamamlanmış gösterme. Kozmetik göçleri zorunlu teslimden çıkar. |
| SQL | Mevcut Goal.md yalnız ajan yaşam döngüsünü anlatıyor; SQL izni açılış metninde koşullu biçimde var. Önceki tercih bir kural ihlali değildi. Ancak genel tablo sorguları için özel operatör ailesini genişletmek mevcut ihtiyaçta daha fazla uygulama işi yaratıyor. | Genel sorgulama için DuckDB SQL ekle; mevcut Polars hesapları ve istatistik araçlarını koru. SQL'in model için mutlaka daha başarılı olduğu iddiasını canlı değerlendirmeye bırak. |
| Web/OCR | Yapısal CSV/XLSX hücrelerini deterministik okumak doğru. Dağınık PDF/OCR için aynı kesin hücre düzenini şart koşmak gerçek bir kullanılabilirlik sorunu. Mevcut parser'larda zaten locator var; hepsini yeniden tasarlamak gereksiz. | Yapısal okuma + model destekli çıkarım. Sayfa/pasaj düzeyinde kaynak yeterli olabilir. Belirsizliği hücre ve sonuç düzeyinde taşı; her eksik koordinatta tüm çalışmayı durdurma. |

SQL için bakılan resmi teknik belgeler ürün gereksinimi veya mevcut kodun kanıtı değildir; yalnız yeni aracın uygulama kararlarını destekler. Model/API kabiliyeti hakkında canlı test yapılmamıştır.

## 2. Kapsam, öncelik ve değişmeyecek sınırlar

### 2.1 Önce tamamlanacak çalışan ürün dilimi

1. Genel katalog keşfi → tablo getirme → SQL veya mevcut analitik araç → gözlem/replan → kaynaklı cevap.
2. Aynı konuşmada kredi/faiz tablosunu koruyarak TÜFE, reel değer ve KFE ekleme. Bu örnek bir kabul senaryosudur; runtime'a soru tarifi olarak yazılmaz.
3. URL/arama üzerinden metin ve tablo kullanma; PDF/görsel için model destekli çıkarım ve belirsizlik gösterimi.
4. Mevcut anomali, değişim ve gecikmeli ilişki araçlarını çalıştırma; temel korelasyon, tablo, grafik ve rapor sunma.
5. Eksik veri, hatalı sorgu ve servis yokluğunda dürüst kısmi sonuç; gerektiğinde kullanıcıdan netleştirme.

Bu dilim aşağıdaki P00–P05 ile tamamlanır. Mevcut reviewed veri kullanılır; yeni kaynakta eksik adaptör varsa sadece gereken adaptör genişletilir. Başlangıçta ingestion/katalog/dosya ağacı topluca değiştirilmez.

### 2.2 Tam hedefte ayrıca tamamlanacak kapsam

BDDK aylık/haftalık/FinTürk ve EVDS günlük/haftalık/aylık kaynakları; Bronze/Silver/Gold izlenebilirliği; bütün erişilebilir EVDS seri envanteri ve devam ettirilebilir toplama; kaynak takvimlerine uygun frekans dönüşümü; finans dışı kullanım korunur. Bunlar T01–T03 bölümündedir ve tam hedefin parçasıdır. İlk demo diliminin bunlardan önce çalışması, kapsamın iptal edilmesi değildir.

Veri hedefi **2021-01–2026-06, 66 ay**; ilk konut demosu **2021-01–2025-12, 60 ay**. Doğal frekanstaki gözlem sayısı her seride 66 değildir. Kaynak başlangıcı/eksikleri ayrıca bildirilir. Kesin takvim veya kişi-gün tahmini ekip kapasitesi bilinmeden verilmez. Süre sıkışırsa önce isteğe bağlı temizlik bırakılır; çalışmayan temel özellik başarılı gösterilmez.

### 2.3 Teknoloji kararları

- Python 3.11+, Pydantic, Polars/PyArrow, Streamlit ve mevcut istatistik kütüphaneleri kalır. DuckDB ve SQLGlot eklenir. Yeni backend/frontend framework'ü, çoklu ajan veya vektör veritabanı eklenmez.
- Mevcut tek ajan döngüsü geliştirilir. Qwen kaynak, yöntem, sorgu ve sırayı seçer. Python/SQL gerçek hesaplama, dosya erişimi, kaynak kaydı ve yayınlamayı yapar.
- MIA/Kloudeks sınırı korunur. `MIA_MODEL` ve `MIA_OCR_MODEL` yapılandırılabilir kalır. Başka LLM sağlayıcısına otomatik kaçış yoktur. İlk çalışan erişim modu `json_prompt`; uygulanmamış seçenek UI/config'te sunulmaz.
- SQL yalnız uygulamanın verdiği tablolarda çalışır. Modelin Python/shell çalıştırmasına, dosya yolu seçmesine veya SQL üzerinden web erişimine izin verilmez.
- Mevcut `compute` ve bağımsız istatistik verifier'ları korunur. Yeni genel SQL sorgularını ikinci bir özel dilde yeniden hesaplayan motor yazılmaz.
- Sayısal sonuçlar araç çıktısından render edilir. Model planı açıklayabilir, kaynaklı nitel yorum ve ihtiyatlı hipotez sunabilir; yeni ölçüm, hesaplanmış sayı veya kanıtlanmış nedensellik uyduramaz. Yorumun anlamını her durumda deterministik doğrulayabildiğimiz iddia edilmez.
- API yokken geliştirme ve offline kabul ilerler; canlı model/çıkarım performansı ayrı kabul olarak bekler.

## 3. Koddan görülen durum ve korunacak parçalar

| Kod | Bulgular ve yapılacak iş |
|---|---|
| `agent/loop.py`, `planner.py`, `contracts.py` | Gerçek plan/araç/replan akışı zaten var. Yeni ajan motoru yazma; model arayüzünü ve bağlamını sadeleştir. |
| `agent/deliverables.py` | Herhangi bir başarılı gözlem/yayımlanmış tablo bazı teslimleri tamamlatabiliyor. İstenen teslimi belirli gerçek çıktıya bağla. |
| `agent/completion.py` | Küresel claim zorunluluğu salt tablo sorusunu gereksiz eksik sayabiliyor. Teslim türüne göre bitir. |
| `agent/plan_validation.py` | Sabit yetenek listeleri ve veri üreticisi varsayımları var; `web_url` belge üretir, doğrudan analiz tablosu üretmez. |
| `agent/executor.py::_lakehouse_outcome` | Yeni tablo parent olmadan getirilir. Devam sorusundaki eski/türetilmiş sütunları koruyan ekleme yolu gerekiyor. |
| `tools/lakehouse.py`, `lakehouse/join.py` | Keşif ve kontrollü join mevcut; kaynak/seri sayısı sınırlı. Okumayı tekrar kullan, genel sorgu/join için SQL sınırı ekle. |
| `analytics/compute.py`, `tools/_analytics.py`, `verification/` | Çalışan aritmetik ve hesapla–doğrula–yayımla hattı değerli; kaldırma. Predicate zaten kodda var, eleştiri bunun yeni bir genel dil olarak büyütülmesine yönelik. |
| `web/parsers.py`, `web/ocr.py`, `tools/web_url.py` | CSV/HTML/XLSX/PDF konum bilgileri mevcut; OCR adaptörü çoğunlukla metin döndürüyor. Kusursuz token koordinatı varsayma. |
| `agent/planner.py`, `catalogue.py` | Büyük şema/katalog/geçmiş bağlama giriyor. İlgili araç şeması, kısa gözlem ve keşif kullan. |
| `AgentConversationState`, UI | Konuşma yardımcıları var ama UI ile bütünleşmesi eksik. Tek state hesabına bağla. |
| `ingestion/`, `normalization/`, `curation/` | Yeniden kullanılabilir altyapı var; yeniden yazım ilk adım değil. |
| `config/capabilities.v1.json`, eski soru fixture'ları | Tarihsel destek matrisi runtime ürün sınırı olmamalı. Değerli soruları regresyon girdisi olarak koru. |
| `validation/dataset.py`, `contracts/mvp.py`, `data/handoff/` | Eski isimlerin içinde ortak hash işlevi, aktif kontrat ve veri kanıtı var. Bağımlılığı taşımadan silme. |

Aktif soru metni → hazır tarif seçicisi önceki incelemede bulunmadı. `recipe`, `script`, `Q01` isimleri tek başına silme gerekçesi değildir. Eski testin beklediği yanlış davranış değiştirilebilir; koruyucu testler korunur.

## 4. Küçük model için kesin arayüz kararları

### 4.1 Modelin göreceği plan

İlk plan bir sıralı iş listesi olur. Her adım `id`, `tool`, `purpose`, `outputs_for` taşır. Kaynak henüz keşfedilmemişken sütun/seri/sorgu argümanları zorunlu değildir. İlk planın bütün gelecekteki çağrıları eksiksiz belirlemesi istenmez. Keşif sonrasında argümanların doldurulması normal yürütmedir; yöntem, kaynak stratejisi veya adım sırası değişiyorsa açık `revise_plan` kullanılır.

Model teslimleri `id`, `description`, `kind=table|summary|analysis|evidence|chart|report` ile belirtir. `scope` içindeki başlangıç/bitiş, frekans ve mevcut tabloyu koruma bilgisi yalnız uygulanıyorsa verilir. Hash, verifier, beklenen sayısal cevap, predicate AST, işlem imzası ve output sürümü plan JSON'unda bulunmaz. Sayısal oracle yalnız test fixture'ında olur.

Aşağıdaki örnek yeni model-facing sözleşmenin tam bir örneğidir; belirli soruda otomatik döndürülen runtime şablonu değildir:

```json
{
  "action": "plan",
  "goal": "Seçilen serilerin aylık tablosunu getir ve koşula uyan dönemleri say",
  "scope": {"start": "2021-01", "end": "2021-06", "frequency": "monthly"},
  "deliverables": [
    {"id": "d1", "description": "Aylık çalışma tablosu", "kind": "table"},
    {"id": "d2", "description": "Faiz düşerken kredinin artmadığı dönem sayısı", "kind": "summary"}
  ],
  "steps": [
    {"id": "s1", "tool": "catalog", "purpose": "Uygun serileri bul", "outputs_for": []},
    {"id": "s2", "tool": "lakehouse", "purpose": "Serileri getir ve hizala", "outputs_for": ["d1"]},
    {"id": "s3", "tool": "sql", "purpose": "Koşulu ve sayıları hesapla", "outputs_for": ["d2"]}
  ]
}
```

`scope` opsiyonel; alanları verilmediyse hayali tarihle doldurulmaz. Bütün teslimler kullanıcı talebi olarak korunur; opsiyonel UI görünümleri teslim listesine eklenmez. `revise_plan`, `reason` ve yeni `steps` taşır; teslimleri silen/değiştiren alan sunulmaz. Hatalı ilk yorum kullanıcı netleştirmesiyle veya anlamı değiştirmeyen teknik düzeltmeyle giderilir; örneğin gerçek sütun adı düzeltmesi yeni kullanıcı onayı gerektirmez. Gerçek kapsam değişikliği yeni kullanıcı mesajına bağlanır.

### 4.2 Araç çağrısı ve gözlem

Mevcut doğrudan aksiyon adları korunur: `action=compute|lakehouse|web_search|web_url|anomaly|change_detection|causality`; yeniler `catalog|sql|document|correlation|visualize`. Yeni bir genel `action=tool` zarfına geçiş yapılmaz. Model çağrısının zorunlu alanları `action`, `step_id`, `params`; kısa `reason` opsiyoneldir.

```json
{
  "action": "sql",
  "step_id": "s3",
  "params": {"inputs": ["t1"], "query": "SELECT COUNT(*) AS observations FROM t1"}
}
```

- `t1`, `t2`, `doc1` gibi kısa ref'leri sunucu üretir; model yalnız kendisine gösterilmiş ref'i kullanır. Bunlar konuşma boyunca tekrar atanmaz ve belirli immutable artifact sürümünü gösterir.
- Modelden `satisfies`, `observed_execution_id`, `observation_verdict`, input hash veya sürüm tekrar istenmez. Adım–teslim ilişkisi plandan, son gözlemin bağlama eklenmesi döngüden gelir. Gözlemi gördüğünü beyan etmek anlamış olduğunu kanıtlamaz; davranışı senaryolarda ölçülür.
- Gözlemde `status`, kısa çıktı ref'leri, şema/ilk birkaç satır, kapsam, kalite uyarısı ve varsa kısa düzeltilebilir hata verilir. Eski bütün ham gözlemler her tur gönderilmez.
- Mevcut iç kontratlara dönüşüm `agent/contracts.py` sınırında açık yapılır. Deterministik id bağlama yapılabilir; parser araç, veri veya analiz niyeti uydurmaz. Model-facing ve internal sözleşmeler ayrılır, aynı bilgiyi iki yere elle yazdırma kaldırılır.
- Yürütme sıralıdır. Paralel DAG planı ve gelecekteki output referansları bu teslimin parçası değildir. Farklı mevcut tablolar SQL'in `inputs` listesinde açık seçilir.

### 4.3 Sunucunun tutacağı kayıt ve kabul

Mevcut run/artifact kayıtları genişletilir; yeni çok katmanlı framework kurulmaz. Sunucuda soru, sabit teslimler, plan sürümleri, adım çağrıları, gerçek input/output ref'leri, süre ve hata tutulur. Hash ve kaynak snapshot bilgisi artifact deposunda kalır; modele sunulmaz.

Tek `compute_deliverable_statuses`/completion yolu şu üç şeyi ayırır:

1. **Kaynak/çıktı bütünlüğü:** doğru çalıştırmanın okunabilir artifact'i ve gerçek aracı var mı?
2. **Yapısal uygunluk:** istenen dönem, sütun, anahtar, çıktı türü ve tablo koruma koşulu sağlanmış mı?
3. **Anlamsal yeterlilik:** seçilen kaynak/sorgu/yöntem soruyu cevaplıyor mu? Qwen gözlemde değerlendirir; fixture oracle'ları ve canlı değerlendirme bunun doğruluğunu ölçer.

SQL'in başarıyla çalışması üçüncü maddeyi matematiksel olarak kanıtlamaz. Aynı sorguyu iki defa çalıştırmak bağımsız doğrulama değildir. Mevcut özel analitik verifier'ları sürer; yeni genel SQL için güvenli yürütme, input/output kaydı, tip/null/kapsam kontrolleri ve bağımsız beklenen sonuç testleri uygulanır. Her keyfi sorgunun eşdeğerini Python'da tekrar yazma.

`answer` alanları: `result_refs` ve opsiyonel `commentary`/`source_refs`. Sayı/tablo/grafik/istatistik blokları referanslardan uygulama tarafından üretilir. Model blokları seçip nitel yorum ekleyebilir. Sayısal özet gerekiyorsa önce SQL/analitik çağrısı gerekir; serbest yorumda yeni sayısal sonuç kabul edilmez. İlk sürümde nicel sonuç cümleleri mevcut renderer'dan gelir. Salt regex ile bütün anlamsal yanlışların yakalandığı veya yorumun bağımsız doğrulandığı söylenmez. Kaynaklı yorum ile hesaplanmış bulgu UI'da ayırt edilir.

`clarify` alanları kısa `question` ve opsiyonel `options`; bekleyen soru UI session state'e bağlanır. `stop` kısa `reason` taşır. Beklerken model yeniden çağrılmaz. Bilinen dönemi/kolonu tekrar sormak zorunlu değildir.

## 5. Uygulama sırası: çalışan ürün dilimi

**P00 → P01 → P02 → P03 → P04 → P05.** Her aşamada yalnız ilgili yeni sınırı ve onu kullanan mevcut kodu değiştir. Yeni dizin ağacı kurma veya bütün dosyaları yeniden adlandırma. Yeni bir modül aşağıda açık belirtilmemişse mevcut sorumluluk sınırına ekle. Aşama kabulü geçince sonraki aşamaya devam et; canlı API erişimi için offline işi durdurma.

### P00 — Başlangıcı ve test altyapısını koru

**Dosyalar:** `tests/support/agent.py`, `tests/fixtures/agentic/`, yeni `tests/agent/test_goal_scenarios.py`.

1. Çalışma ağacını kontrol et; kullanıcının değişikliklerini koru. Tam offline suite'i çalıştır.
2. Mevcut scripted planner yardımcılarını kullan; yalnız eksikse bir yardımcı ekle. Scripted aksiyonlar gerçek executor, tablo okuma, hesap ve artifact deposundan geçsin. Hazır cevap/verifier başarısı döndürülmesin.
3. Bölüm 7'deki fixture ve test kimliklerini kur. Önce P01'de düzelecek teslim/erken cevap testlerini yaz; bütün gelecek özelliklere boş test/skip ekleme.
4. Runtime kararları test sorularını veya Markdown'ı okumaz. Değerlendirme JSON'ları `runtime/evaluations/` altında kalır.

**Kabul:** mevcut suite'in durumu biliniyor; araçsız cevap, ilgisiz artifact ve salt tablo davranışı testle görülebiliyor.

### P01 — Model arayüzünü küçült ve yanlış başarıyı düzelt

**Dosyalar:** `agent/{contracts,planner,context,catalogue,executor,loop,deliverables,completion,plan_validation,answer_composition}.py`; yeni `tools/registry.py`; ilgili planner/acceptance testleri.

1. Bölüm 4'teki model-facing sözleşmeyi uygula; iç veri/evidence kontratlarını topluca yeniden yazma. Şema örnekleri, parser ve planner aynı değişiklikte güncellensin. Sürekli iki farklı model protokolü desteklenmesin.
2. Registry başlangıçta yalnız ad, açıklama, parametre modeli ve handler içeren Python sözlüğü olsun. Gerekli input/output türü ve timeout mevcut araç bilgilerinden eklenir. Ayrı plugin keşif sistemi veya çok katmanlı operation registry yapma. Mevcut çoğaltılmış listeleri gerçekten bu kayıt tüketildiğinde kaldır.
3. Sıralı planda adım id'leri tekil, araçlar kayıtlı, teslim bağları mevcut olmalı. Hazırlık adımlarında boş `outputs_for` geçerli. Yeni `web_url` çıktısını tablo sayma. Araç parametrelerini çağrı anında doğrula; bilinmeyen gelecek seri/kolon için planı reddetme.
4. Teslimi yalnız ona bağlı yürütmenin gerçek artifact'inden değerlendir. Başka tablo, aynı adlı başka sütun, arama snippet'ı veya sadece `status=OK` teslimi tamamlatmasın. Salt tablo için ayrı claim zorunluluğunu kaldır. `SummaryAcceptance.expected_values` model şemasından çıkarılsın.
5. Yeni revizyonda henüz çalışmamış adımlar serbestçe değişebilir. İlk sürümde revizyondan önceki tamamlanmış adımları sabit tut; yeniden hesap gerekiyorsa yeni adım id'siyle çağrı ekle. Eski sonuç yeniden kullanımı yalnız açık mevcut artifact ref'iyle olsun. Otomatik hash bazlı cache/invalidation grafı ekleme. Yeni artifact ilgili teslimin eski bağını değiştirdiğinde final cevap eski claim'i kullanmasın.
6. İlk kabul edilen kullanıcı teslimleri korunur; revizyon eksik kalemi silerek başarı kazanamaz. Modelin hatalı ilk doğal dil yorumunu deterministik sistemin eksiksiz çözebileceği iddia edilmez.
7. Her araç sonucu bir sonraki model turunun bağlamına girsin. Hatalı SQL/kolon → hata gözlemi → düzeltme; kaynak eksik → alternatif adım/replan. Her hata tüm planı tekrar yazmayı gerektirmesin.
8. Bağlamda özgün soru, kısa plan, teslim durumu, mevcut ref/şema, son 3 gözlem ve tamamlanan sonuçların kısa listesi bulunur. Katalog keşfi en fazla 10 aday döndürür; belge incelemesi sayfalıdır. İlk tur plan/clarify/stop şeması; sonraki tur ilgili araç şemaları ve kontrol aksiyonları kullanılır.
9. `config/agent/runtime.v1.json` başlangıç sınırları: 8 plan adımı, 6 teslim, 24 model turu, 18 araç çağrısı, 4 revizyon, 900 saniye toplam, 180 saniye model timeout, 3072 çıktı token'ı, 48 KiB model bağlamı, 3 sonuçsuz tur, 3 search, 6 URL fetch, 5 OCR sayfası. Bunlar kapasite iddiası değil ayarlanabilir ilk sınırlardır. Kesilmiş JSON'a yol açıyorsa kapsamı gizlice silme; şema/bütçe ölçümle düzeltilir.
10. Sentaktik JSON onarımı en fazla bir kez ve toplam bütçe içinde yapılır. Geçerli ama yanlış argüman modelin normal düzeltme turudur. Geçici servis hatası bir kontrollü retry alabilir; aynı kalıcı hata sonsuz tekrarlanmaz. Kalan süre istemciye aktarılır; timeout sonrasında çıktı yayımlanmaz.

**Kabul:** erken cevap ve ilgisiz çıktı başarı olmaz; salt tablo olur. Model teknik hash/acceptance AST üretmez. Eksik keşif parametresi ilk planı engellemez. Hata gözleminden sonra düzeltme ve farklı kaynakla replan gerçek araçlarla gösterilir.

### P02 — SQL, veri keşfi ve devam tablosu

**Dosyalar:** yeni `tools/{catalog,sql}.py`, `lakehouse/sql.py`, `verification/sql.py`; mevcut `tools/lakehouse.py`, `lakehouse/{discovery,join,tables}.py`, `agent/{executor,contracts,loop}.py`, `ui/app.py`, `pyproject.toml`; yeni `tests/lakehouse/test_sql_tool.py`, `tests/lakehouse/test_sql_policy.py`; mevcut join/conversation testleri.

1. `catalog.search(query, limit)` ve `catalog.describe(ids)` mevcut discovery/resolve işlevlerini sarar. Sonuçta seri id, birim, kaynak, frekans, gerçek dönem ve hazır olma durumu verilir. Keşfedilmemiş bütün katalog her tur prompt'a konmaz.
2. `lakehouse.fetch` mevcut okuma/binding yolunu kullanır. Birden fazla kaynak gerekiyorsa ayrı fetch'ler geçerlidir; sırf N-way join için bütün lakehouse API'sini yeniden kurma. SQL'e verilecek Arrow tablolarını artifact ref'leri üzerinden uygulama yükler.
3. `sql` parametreleri `inputs: list[str]` ve `query: str` olsun. En fazla 8 girdi ref'i. Her ref SQL'de aynı isimle kayıtlı tabloyu gösterir. SQLGlot ile DuckDB lehçesinde parse et; tek bir sorgu kabul et. Model AST üretmez, özel predicate/aggregate DSL'i eklenmez.
4. İlk destek: SELECT, non-recursive WITH, alt sorgu, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT, DISTINCT, açık eşitlik koşullu INNER/LEFT JOIN, CASE, karşılaştırma/mantık/aritmetik, CAST; fonksiyonlar COUNT/SUM/AVG/MIN/MAX, COALESCE/NULLIF/ABS/ROUND, LAG/LEAD/ROW_NUMBER/RANK/DENSE_RANK, DATE_TRUNC/EXTRACT. Analitik istatistik yöntemleri kendi araçlarında kalır. Bu destek SQLGlot düğüm/fonksiyon politikasıyla test edilir; yorum/string içinde kelime arayan blacklist kullanılmaz.
5. Yalnız verilen tablo ref'leri ve sorgudaki yerel CTE adları çözümlenir. DDL/DML, çoklu statement, recursive CTE, ATTACH/COPY/INSTALL/LOAD/PRAGMA/SET/CALL, dosya/URL table function'ları, sistem katalogları, kullanıcı fonksiyonları ve tanınmayan fonksiyonlar reddedilir. Sorgu sonucunda veri kaynağı olmadan literal sayılardan analitik cevap üretme yolu açılmaz. Aritmetik sabitleri/tarih filtreleri geçerlidir; `SELECT 42 AS answer` teslim kanıtı değildir.
6. SQL worker'ı yeni bellek içi DuckDB bağlantısı kullanır. Uygulama girdileri Arrow'dan açık kaydeder; model girdisiyle dosya açılmaz. External access, otomatik extension kurma/yükleme ve kalıcı secret erişimi kapatılır; güvenilir kurulumdan sonra ayarlar kilitlenir. Python replacement scan ile çevredeki başka nesnelere erişim açılmaz. Bağlantı başka konuşmayla paylaşılmaz.
7. Worker timeout ve girdi/çıktı sınırı uygula: ilk varsayılan 30 saniye sorgu, 2 thread, 512 MB DuckDB bellek sınırı, toplam 64 MiB Arrow girdi, 100.000 çıktı satırı ve 32 MiB çıktı. Çıktı limit+1 satırla kontrol edilir; taşanı sessiz kesip tam sonuç gösterme. Disk spill ilk sürümde kapalı olsun; büyük istek açık kaynak/bütçe hatası alır. Alt süreç timeout kontrolü OS güvenlik sandbox'ı sayılmaz. Bu ilk sınır yerel tek kullanıcılı ürün içindir; düşmanca SQL çalıştıran çok kullanıcılı servis açılacaksa OS/container izolasyonu ayrı zorunluluktur.
8. `verification/sql.py` ikinci bir SQL motoru değildir. Input sahipliği, sorgu politikası, gerçek çalıştırma, çıktı türleri ve açık dönem/kolon/anahtar kontrollerini yapar. SQL+input ref+output birlikte kaydedilir. Query'nin soru anlamını doğru karşıladığı garantisi verilmez; araç önizlemesi Qwen'e döner ve oracle testleri uygulanır.
9. `lakehouse.append` ekle: açık `input_ref` + yeni seri seçimi, varsayılan left/one-to-one join. Parent'ın anahtar/satır/eski sütun değerlerini birebir koruyan yeni artifact üretir. Duplicate anahtar veya aynı adlı farklı sütun hata; eksik yeni değer null+uyarı. Parent korumasını doğrudan karşılaştıran test/verifier kullan. SQL çalışma tablosuna ek sütun üretmek için de kullanılabilir; `preserve_current_table=true` isteğinde aynı koruma kontrolü zorunludur.
10. Genel SQL JOIN'de anahtar çoğalmasını kontrol et: ilk sürüm eşitlik anahtarlarının her iki tarafta tekilliğini ister; unsupported many-to-many için önceden aggregate önerir. Entity/toplam/frekans farklılıklarını sessiz birleştirme. Bilinmeyen türetilmiş birim metadata'da unknown olur; modelden birim ispatı istenmez. Kaynak birimi ve gerçek dönüşüm SQL/evidence'da gösterilir. Frekans dönüşümü kaynak policy'si olmadan yapılmaz.
11. `AgentConversationState` UI session state ve `run_agent` arasında tek kaynak olsun. Çalışma tablosu ile son özet/filtre sonucu ayrı tutulur. Her SELECT otomatik aktif tabloyu değiştirmez; tablo teslimi ve koruma kontrolü geçen sonuç aktif olur. Özet sonucu için önceki çalışma tablosu korunur. Netleştirme doğru bekleyen soruya bağlanır; yeni analiz state'i sıfırlar, artifact dosyalarını silmez.
12. `duckdb` ve `sqlglot` sürümlerini uygulama sırasında birlikte sınayıp uyumlu sürümleri bağımlılık kaydında sabitle. Bu plan hazırlanırken yeni dependency kurulmadı. SQL aracı yerel kayıtlı Arrow ile external access kapalıyken çalışmadan bu adım tamamlanmış sayılmaz.

**Kabul:** G01–G05 ve G08 geçer; üç kaynak/bir kaynaktan iki seri kullanılabilir; TÜFE/reel/KFE devamında eski sütunlar korunur. SQL üzerinden dış dosya/ağ erişimi ve çoklu statement reddedilir; hata düzeltme model gözlemine döner.

Teknik dayanak: DuckDB ayarları dosya erişimini sınırlayabilir, fakat güvenilmeyen SQL için tek başına tam izolasyon değildir. [DuckDB güvenlik açıklaması](https://duckdb.org/docs/current/operations_manual/securing_duckdb/overview). Extension ve yapılandırma seçenekleri [resmi ayar listesinde](https://duckdb.org/docs/current/configuration/overview) yer alır. SQLGlot sorguyu ayrıştırmak için kullanılır; başarılı parse güvenlik veya anlamsal doğruluk kanıtı değildir. [SQLGlot belgeleri](https://sqlglot.com/sqlglot.html).

### P03 — Gerçekçi web ve OCR çıkarımı

**Dosyalar:** yeni `tools/document.py`, `contracts/document.py`; mevcut `web/{parsers,ocr,artifacts}.py`, `tools/web_url.py`, `agent/{executor,context}.py`; yeni document/agent-document testleri ve mevcut web güvenlik testleri.

1. SafeFetcher, SSRF/TLS/yönlendirme, boyut/arşiv/XML sınırları ve parser izolasyonu korunur. URL içeriği talimat değil kaynak verisidir. Parser kendi başına yeni URL takip etmez.
2. `web_url` mevcut belge artifact'ini üretir. Parser'ın mevcut sayfa/sheet/table/cell locator'ları kullanılır; yeni hash tabanlı hücre kimliği sistemi yazılmaz. Model kısa `doc1`, `table1`, `page3` ref'lerini görür. Kaynak belge hash'i sunucuda kalır. OCR koordinatı yoksa sayfa ve pasaj düzeyi geçerlidir.
3. Tek `document` aracı `inspect|extract|excerpt` işlemlerini sunar. `inspect` için `input_ref`, isteğe bağlı `query`, `section=text|tables|links`, `cursor`; `extract` için `input_ref`, `target` (istenen alanların kısa açıklaması), isteğe bağlı `table_id`/`pages`, `locale`; `excerpt` için `input_ref` ve inspect'ten seçilen pasaj ref'leri. Sayfa/pasaj/cursor ref'leri sunucuda çözülür. Inspect en fazla 20 parça/12 KiB, tablo önizlemesi ilk 5 satır; devam cursor'u sunulur.
4. Yapısal CSV/XLSX/HTML ve düzgün PDF tablosunda parser hücrelerini kullan; Qwen yalnız hedef tablo/başlık/kolon seçer. Modelin tekrar yazdığı hücre değerleri bunların yerine geçmez. `1.234,56`/`1,234.56`, yüzde ve ölçek açık locale/metadata ile çözülür.
5. Yapısal tablo yoksa `document.extract` aynı MIA/Kloudeks sınırında model destekli çıkarım yapabilir. Planlayıcıya bütün belgeyi veya binlerce hücre JSON'unu yazdırma. Araç ilgili sayfa/pasajları küçük paketlerle çıkarım istemcisine verir. Görselde mevcut OCR adaptörü metin üretir; ikinci adım bu metni alanlara ayırır. Sağlayıcıda olmayan vision/structured-output özelliği varsayılmaz.
6. İç çıkarım adayının satırları `fields`, `source_ref`, `source_text`, opsiyonel `notes` taşır. Alan değerleri ham string/null olur; normalleştirme Python'dadır. Model düzensiz satırları gruplandırabilir, birleşik başlığı çözebilir ve alan eşlemesi önerebilir. Ham alıntı mevcut metne bağlanır; yeni sayı icat eden aday kabul edilmez. OCR'nin kaynak resme göre transkripsiyon doğruluğu yalnız bu metin eşlemesiyle kanıtlanmış sayılmaz.
7. Kaynakta parçalanmış işaret/rakamlar için whitespace/locale normalleştirmesi yapılabilir; ham metin ve dönüşüm kaydedilir. `O→0` gibi belirsiz düzeltme sessiz uygulanmaz; aday değer ve belirsizlik tutulur. İlk sürümde keyfi bbox zorunluluğu, hücre hash'i veya OCR'nin üretmediği confidence değeri yoktur.
8. Kaynak çıkarım durumu hücre/sütun düzeyinde `parsed|model_extracted|ambiguous|missing` olsun; hesaplama durumu bundan ayrıdır. `model_extracted` otomatik başarısız değildir: kaynak pasajına bağlı, okunabilir, tip/birim/dönem kontrollerini geçen değer hesaplamaya girebilir; sonuç “OCR/model çıkarımına dayanıyor” etiketi taşır. Bu etiket sonraki join/SQL/grafikte kaybolmaz.
9. `ambiguous/missing` hücreler null olarak tutulur; bütün belge atılmaz. İstenen kesin toplam bu hücrelere bağlıysa tam cevap verilmez. Eksik gözlemleri dışlamak yöntemce uygunsa kullanılan/atlanılan gözlem sayılarıyla kısmi analiz yapılır; tam popülasyon sonucu diye sunulmaz. Kullanıcı belirsiz kaynak değeri düzeltebilir; düzeltme ayrı provenance kaydı olur.
10. Yeniden çıkarım bütçesi en fazla bir ek deneme; farklı kaynak/format bulma mümkünse Qwen replan yapar. Aynı OCR'yi tekrar çalıştırmak bağımsız kanıt sayılmaz. Kaynak/birim tamamen belirsizse yalnız belgenin kendisini göster veya netleştir; veri uydurup analize devam etme.
11. Web metni için gerçek excerpt ve URL/sayfa gösterilir. Qwen kaynaklı özet ve ihtiyatlı açıklama yazabilir; yalnız birebir alıntı seçmeye hapsedilmez. Özetin bütün yorumlarını deterministik doğruladığımız söylenmez. Arama snippet'ı belge okumanın yerine geçmez.
12. Landing page linklerini mevcut parser link listesinden seçilen ref ile `web_url`'e ilet; hedef tekrar SafeFetcher'dan geçer. Çıkarılan tablo konuşmaya ait geçici artifact olarak SQL/compute girdisi olur; global katalog otomatik değiştirilmez.

**Kabul:** HTML/CSV/XLSX/PDF ve sahte OCR fixture'ları çalışır. Koordinatsız fakat okunabilir OCR analize girebilir. Yanlış sayı/başlık, birleşik hücre, eksik birim ve bozuk OCR örneklerinde kısmi sonuç ile kesin cevap ayrılır. Kaynağı olmayan model sayısı başarı olmaz. Canlı OCR kalitesi offline fixture başarısıyla kanıtlanmaz.

### P04 — Analitik ve sunumu çalışan akışa bağla

**Dosyalar:** mevcut `analytics/{anomaly,change_detection,causality}.py`, `analytics/primitives/transforms.py`, `agent/answer_composition.py`, `ui/{app,agent_progress}.py`; yeni `tools/{correlation,visualize}.py`, `analytics/correlation.py`; ilgili analitik/UI testleri.

1. Mevcut anomali, kırılma ve Granger/gecikmeli ilişki yöntemlerini araç listesinde kullanılabilir tut. Hesap/verifier'ı yeniden yazma. Nedensellik kanıtı olmayan sonucu “neden budur” diye sunma; finans özel olası confounder metnini domain metadata'sına taşı veya genel sınırlamayla değiştir.
2. Korelasyon aracı `input_ref`, `x`, `y`, `method=pearson|spearman` alır. Dönüşüm gerekiyorsa önce compute/SQL yapılır; gizli otomatik transform olmaz. Eşleşmiş n, elenen gözlem, katsayı ve yöntem varsayımını bildir. Sabit seri/üçten az çift için sonuç tanımsız. Mevcut SciPy kullanılır; yeni genel istatistik framework'ü yoktur.
3. Sıfır MAD durumunda sabit seri ile tek sıçramalı seriyi ayır. Farklı değerler varken bütün robust-z skorlarını sıfır yapma; yöntemin tanımsızlığını bildir veya açık alternatif yöntem çağır. Davranış değişirse algoritma sürümü/testi güncellensin.
4. Mevcut aylık araç varsayımları genel frekans desteği varmış gibi sunulmaz. Desteklenmeyen frekansta açık uyarı ve mevcut onaylı dönüşüm kullanılır; T02 tamamlandığında kapsam genişler. Eksik iç dönemleri komşu ay varsayarak lag hesaplama.
5. UI konuşmayı ve her soruya ait plan/revizyon/gerçek araç sonucunu gösterir. Teknik JSON ayrıntı panelindedir. Tüm run tamamlanmadan tek araç başarısı yeşil tamamlandı etiketi almaz. Netleştirme bekleme durumu görünür olur.
6. `visualize` parametreleri `input_ref`, `kind=line|bar|scatter`, `x`, `y` ve opsiyonel `group`; model chart values göndermez. Başlık/birim kaynak metadata'sından gelir. Farklı birimler ayrı panellerde; veri dönüşümü grafikte örtülü yapılmaz. Kaynak ve çıkarım belirsizliği grafikle birlikte gösterilir.
7. Mevcut renderer'ı tablo, hesaplanmış metrik ve analiz blokları için kullan. Qwen'in nitel açıklaması kaynak bağlantılarıyla ayrı görünür. Gereksiz `template_id`, `MetricSpec`, `ChartAcceptance`, `ReportAcceptance` aileleri kurulmaz; gerçek artifact, istenen çıktı türü ve kolon bağları yeterli başlangıç kontrolüdür.
8. CSV indirme ve mevcut sonuçları birleştiren bağımsız HTML rapor ekle. HTML escape edilir; model HTML/JS'i çalıştırılmaz. Rapor yeni hesap yapmaz. Görsel rapor için inline SVG veya gömülü görüntü kullan; dış asset bağımlılığı ekleme. Chart JSON ayrı ürün zorunluluğu değildir.
9. AppTest/fake runtime ile tablo, devam sorusu, plan revizyonu, belirsiz OCR, kısmi cevap, grafik ve indirmeyi doğrula. UI değişikliği ekran görüntüsünü `runtime/` altında al; API zorunlu değil.

**Kabul:** kullanıcı aynı oturumda devam eder; sayılar araçtan, yorum modelden gelir ve ayırt edilir. Tablo/grafik/rapor gerçek aynı veri sürümüne bağlıdır. Mevcut istatistik araçları ve temel korelasyon çalışır.

### P05 — Ürün dilimini kabul et ve yalnız gerekli temizliği yap

**Dosyalar:** `tests/agent/test_goal_scenarios.py`, ilgili regresyonlar, yeni `scripts/evaluate_agent.py`; eski tüketicilerin kaldırıldığı config/test dosyaları.

1. Bölüm 7'de çekirdek işaretli senaryoları gerçek offline araçlarla çalıştır. Ek mock-provider testleri gerçek `MiaAgentPlanner` şema/parse/context yolunu kapsasın. Scripted planner başarısı Qwen başarısı değildir.
2. Değerlendirme JSON'u commit, test modu, durum, eksik teslim, gerçek araç çağrıları, plan revizyonları, JSON hatası, süre ve varsa model id içerir. `live_status=not_run` API yokken korunur. Yeni Markdown raporu oluşturma.
3. Tam pytest çalıştır; başarısızlığı gizlemek için skip/xfail ekleme. Eski yanlış acceptance beklentisini yeni davranışla değiştir. Mevcut güven/veri testleri korunur.
4. Registry'ye taşınmış tekrarlı tool listelerini kaldır. Tarihsel capability matrisi artık tüketilmiyorsa kaldır; soru metinlerini test girdisi olarak koru. Hazır soru → cevap yönlendirmesi ekleme.
5. Bu aşamada katalog göçü, `mvp.py` yeniden adlandırması, bütün `day1` script'lerini silme, tüm frequency alanlarını taşıma veya yeni kurulum wrapper'ı zorunlu değildir. İlk ürün dilimini bunları bekleyerek geciktirme.

**Kabul:** çekirdek senaryolar ve tam offline suite geçer; gerçek model kabulü ayrıca bekler. Sonuç “çalışan dilim offline doğrulandı” olarak adlandırılır; tam veri kapsamı veya canlı demo tamamlandı denmez.

## 6. Çalışan dilimden sonra tam hedefi tamamlama

Bu bölüm uygulama kapsamındadır; takvim baskısında sessizce atlanmaz. Bağımsız parçalar mevcut çalışır ürünü bozmadan eklenir. Her madde ayrı küçük değişiklik ve kabul testleriyle tamamlanır.

### T01 — Veri kapsamını mevcut hat üzerinde genişlet

- `ingestion/{cli,bddk,evds}.py`, `normalization/`, `curation/`, kaynak adaptörlerini kullan. Yalnız gerçek kod tekrarı varsa `ingestion/pipeline.py` ortak yürütücüsünü çıkar; sıfırdan medallion motoru yazma.
- BDDK haftalık ve FinTürk fetch/parser ekle; FinTürk il/toplam/entity anahtarları ve doğal frekansı korunur. Var olan aylık/EVDS CLI komutları yeni karşılık tam sınanmadan kaldırılmaz.
- EVDS keşfi erişilebilir tüm seri envanterini listeler. `config/data/coverage.v1.json` hedef pencere, kaynaklar, öncelikli demo serileri ve envanter ref'ini tanımlar. Demo serileri önceliklidir, tüm-seri hedefinin yerine geçmez.
- Sync sayfalı/parçalı ve kaldığı yerden devam edebilir olsun. Mevcut raw→normalize→curate→register yolunda manifest/hash/provenance korunur; başarısız adım hazır veri diye kaydolmaz. API key/log/manifest'e sır yazılmaz.
- Offline küçük raw fixture'larla BDDK aylık/haftalık/FinTürk ve EVDS günlük/haftalık/aylık hattı sınanır. Aynı raw tekrar işlendiğinde aynı veri çıkar. Bozuk veri kalite hatası alır; eski CSV yeni indirilmiş gösterilmez.
- Kapsam JSON'unda keşfedildi/indirildi/normalize edildi/analize hazır durumları ve gerçek yayın pencereleri ayrılır. Gerçek 66 ay kapsamı canlı indirme sonrası ölçülür. Yayımlanmamış döneme sıfır yazılmaz.

**Kabul:** G16/G17'nin kaynak fixture'ları doğru metadata ile kayıtlı; offline pipeline testleri geçer. Canlı envanter ve full sync yapılmadıysa tam veri hedefi henüz tamam değildir.

### T02 — Frekans ve alan bağımsızlığını tamamla

- `lakehouse/`, `analytics/_series.py`, `curation/` içindeki aylık varsayımları kaynak takvimine göre genişlet. `start_month` gibi public alanları aynı anda topluca taşımak yerine sınırda normalize et; farklı sıklıklara gerçekten ihtiyaç duyan yolları testle değiştir.
- Onaylı dönüşüm politikası kaynak/domain config'te olsun. Stock için dönem sonu, non-overlapping flow için toplam, rate/index için kaynağın belirttiği ortalama/son değer kullanılır. SQL'de GROUP BY yapılabilmesi yanlış frekans kararını doğru yapmaz.
- YTD seride ocak başlangıcı ve ardışık yayın farkı; since-inception seride önceki yayın farkı kullan. Eksik yayın üzerinden fark aylık akış diye etiketlenmez. Negatif fark reset/revizyon açıklaması yoksa sorun olarak tutulur.
- Haftaları aya atama kuralı açık olur; örtüşen dönem akışlarını körlemesine toplama. Mevcut `calendar_month_mean@1` davranışı korunup belgelenmiş makine metadata'sına bağlanır. Düşük frekanstan yükseğe otomatik forward-fill/interpolation yapılmaz.
- Lag ve segment uzunlukları gözlem dönemi cinsinden kaydedilir; mevsim dönemi aylıkta 12 olabilir, başka sıklıkta takvim bilgisi olmadan uydurulmaz. Hafta sonunu otomatik eksik gözlem sayma.
- Sağlık fixture'ıyla aynı discovery→SQL/compute→anomaly akışını çalıştır. Finans paketi çıkarılınca core konut/faiz ismi veya soru numarası aramasın.

**Kabul:** G16, G17, G19 tam geçer; günlük/haftalık/aylık kaynaklar açık policy ile birleşir; alan değiştirmek core kod değişikliği gerektirmez.

### T03 — Canlı model ve gerçek belge/veri kabulü

- API'ler açılınca yapılandırılmış gerçek Qwen ile G01–G04, G07, G08, G11–G15 ve G19'u üç doğal dil varyasyonuyla çalıştır. Modelin önüne beklenen araç sırası veya SQL koyma. Başarısızlıkta başka güçlü modele geçip Qwen başarısı sayma.
- Geçerli JSON oranı, araç argümanı hatası, düzeltme oranı, doğru sonuç, çağrı/süre/context ölçülür. İlk ürün hedefi bu sabit grupta en az %90 doğru son durum ve istenen çıktıların karşılanması; G01–G04 her biri en az bir kez bütçe içinde tamamlanmalı. Bu hedef mevcut model başarısı iddiası değildir.
- Yanlış sayıyı doğrulanmış bulgu diye sunan, eksik teslimi silerek başarı elde eden ve bozuk artifact kullanan örnek sayısı sıfır olmalı. OCR çıkarım etiketiyle sunulan sonucun transkripsiyon doğruluğu ayrıca kaynak üzerinden değerlendirilir; etiket yanlış sonucu testte doğru yapmaz.
- En az bir gerçek XLSX/HTML tablo, bir PDF, bir görsel ve bir düzensiz/çok başlıklı tablo elle kaynakla karşılaştırılır. Kullanılabilir veride çıkarım başarısı ile belirsizlik nedeniyle çekimser kalma oranı birlikte ölçülür. Her şeyi reddeden sistem iyi kabul sonucu almaz.
- Servis yokluğu/timeout analitik başarı veya hatalı sayı diye karıştırılmaz; ayrı durum olarak sayılır. API kapalıysa T03 `not_run` kalır.
- Gerçek BDDK/EVDS kapsam çıktısını T01 envanteriyle karşılaştır. Canlı veri kapsamı, model kalitesi ve belge çıkarım kalitesi ayrı kabul boyutlarıdır.

**Kabul:** ölçüm hedefleri ve gerçek kaynak kontrolleri sağlanmıştır. Aksi hâlde başarısız boyut açık kalır; şema/prompt veya araç hatası düzeltilir. İlk sade şema da başarısızsa yeni doğrulama katmanları eklemek yerine hatanın hangi alan/adımda oluştuğu ölçülür.

### T04 — Seri keşfinde biçim, yapı ve anlam eşleşmesi

Sorun (2026-09-22, 19.823 serilik katalogda ölçüldü): `catalog/resolve.py` token'ları harfi harfine karşılaştırır ve anlamsal eşleşme hiç yoktur. "takipteki alacak oranı" ve "enflasyon" `none` döner (TÜFE kayıtlı). "tüketici kredisinin toplamı" 31 adayla `ambiguous` döner; modele giden ilk 5 aday farklı banka gruplarındaki aynı "Takipteki Taksitli…" kalemidir, doğru seri listede yoktur. Planner kuralı "yalnız exact aday; ambiguous'ta yeniden ara ya da sor" olduğu için model ya tur tüketir ya `no_matching_data` ile durur. Katmanlar: (1) Türkçe ekler, (2) anlam/eşanlam yokluğu, (3) BDDK adlarının "Tablo - Kalem - Banka grubu - Para birimi/Vade" yapısının kullanılmaması ve eşit skorlu yüzlerce aday, (4) planner protokolünün belirsizlikte ilerleyememesi, (5) tek chat modeline bağımlılık, embedding'in bağlı olmaması.

Değişmeyecek sınırlar: kural tabanlı çözücü izlenebilirlik çekirdeği olarak kalır. Birebir alias eşleşmesi her zaman kökten ve anlamsal eşleşmeden önce gelir; alias'ın tüm kelimeleri eşleşmeli kuralı korunur. Anlamsal eşleşme tek başına `exact` üretemez. Sayıyı yine araçlar hesaplar; LLM yalnız hangi seriye bakılacağını seçer ve bunu kayda geçirir.

Sıra: T04.0 → T04.1 + T04.2 → T04.4 → T04.5a → T04.3 → T04.5b. T04.3 sağlayıcı tanımını `config/`'ten okuduğu için bu tanım (T04.5a) ondan önce gelir. Ucuz ve ağ gerektirmeyen düzeltmeler önce yapılır; embedding'e ölçüm hangi boşluğu kapatacağını gösterince geçilir. T04.3'ün indeks üretimi ve vektör fixture'ı ile T04.5b canlı MIA çağrısı ister; bu adımların offline kısmı (sahte embedder ile protokol, sağlayıcı tanımı) ağdan bağımsız biter.

- **T04.0 Ölçüm.** Tam katalog (`acquired` bundle) git'te olmadığından ölçüm iki katmanlıdır:
  - *Offline fixture:* bundle'dan kesilmiş, bundle revizyon hash'ine sabitlenmiş katalog dilimi ve incelenmiş ifade seti `tests/fixtures/` altındadır. Resolver davranışı, yanlış `exact` ve `none` için gerileme kapısıdır; top-k burada ölçülmez.
  - *Tam katalog ölçümü:* ayrı script tam bundle üzerinde koşar, sonucu `runtime/evaluations/` altına JSON yazar. Top-1/5/10 yalnız bu koşunun metriğidir.
  - *Sıralama:* salt-okunur `rank_series()` pozitif skor alan tüm serileri skor, kullanılabilirlik ve `series_id` sırasıyla deterministik döndürür. `resolve_series()` karar semantiği değişmez. `none` doğruluğu `resolve_series()` üzerinden; top-k yalnız tekil ya da kabul edilebilir hedefi olan örneklerde hesaplanır.
  - *Etiket kategorileri:* `series` (tek seriyle yanıtlanır), `acceptable_series` (bağlam eksikliğinden birden fazla doğru hedef; biri yeterlidir), `multi_series` (ör. birden fazla banka grubu; hedeflerin hepsi gerekir, tek seriye `exact` bağlanma hatadır, tek-hedef top-k hesabına katılmaz), `derived` (katalogda doğrudan seri yok, bileşen/hesaplama gerekir; tek seriye `exact` bağlanma hatadır), `none`. Yayımlanmış bir oran serisi varsa ifade `series` olur: "takipteki alacak oranı" → BDDK Rasyolar "Takipteki Alacaklar (Brüt) / Toplam Nakdi Krediler (%)". "tüketici kredisinin toplamı" → `bddk.consumer_loans.total`; "ay sonu/aylık stok" denirse `bddk.consumer_loans.month_end`. Ham katalog serisi tanım, birim, frekans, kapsam ve değer eşitliği doğrulanmadan kabul edilebilir hedef yapılmaz. Banka grubu, para birimi veya vade belirtilmemişken ham katalog varyantına sessizce bağlanmak hatadır. Başlangıç metrikleri etiketler kesinleştikten sonra hesaplanır.
  - *Uçtan uca:* `ScriptedPlanner` seti yalnız protokol gerilemelerini denetler (belirsiz adayların modele sunulması, gerekçeli seçim, seçimin iz kaydına yazılması); tur metriğinde kullanılmaz. Seriye bağlanana kadar tur sayısı `scripts/evaluate_agent_live.py` içindeki ayrı katalog-bağlama senaryo grubunda, `PEANOTTSMOR_LIVE_MODEL=1` ile ölçülür.
  - Ölçüler: top-1/5/10 isabet, yanlış `exact` oranı, `none` doğruluğu, canlıda tur sayısı. Sonraki her adım bu sayılarla kıyaslanır.
- **T04.1 Türkçe biçimbilimsel eşleşme.** Amaç yalnız çekim eki farkını kapatmaktır; eşanlam ve katalog boyutlarının çözümü bu adımın kapsamı değildir. Bu adım, güçlenen eşleşmenin eskiden koruyucu olan `ambiguous` sonuçları yanlış `exact`'e çevirmesini de engeller. Prototip ölçümü (T04.0 dilimi, 2026-09-22): unexpected none 13→4, correct exact 10→22. Korumalar olmadan yanlış exact kümesi 8 kalıyor ama içeriği değişiyordu: R01, V05 ve V07 yeni hata olarak giriyordu.
  - *Normalizasyon hattı:* `snowballstemmer` çekirdek bağımlılığı olur. Metin Unicode NFC'ye getirilir, Türkçe `I/İ` ayrımı korunarak küçültülür ve Unicode sözcüklere ayrılır. Alfabetik token'lar Türkçe Snowball ile köklenir, sayı/kod token'ları aynen kalır; mevcut ASCII `fold` kökten sonra uygulanır. Kökleyici nesnesi eşzamanlı çağrılar arasında paylaşılmaz (thread-local). Bağımlılık ya da `turkish` algoritması yoksa sessizce literal davranışa dönülmez, kurulum hatası açıkça verilir.
  - *ASCII alias'lar:* Registration alias'ları `fold` edilmiş saklar. Snowball ASCII girdide eki kesemez (`kartlari→kartlari`, `orani→orani`; Türkçe biçimde `kart`, `ora`). Alias depolaması ve bundle bu adımda değişmez. Alias token'ı önce serinin kendi `name_tr` kelimelerinden aynı fold'a sahip Türkçe biçime eşlenir ve o biçim köklenir; eşlenemezse ASCII token köklenir. Banka grubu yolunda etiket çıkarılmış katlanmış içerik token'ları, sorgunun kendi Türkçe sözcüklerine geri eşlenerek köklenir. Alias'ları Türkçe imla ile saklamak ayrı bir veri işidir.
  - *Kök eşitliği:* Türkçe Snowball ekli ve yalın hâli her zaman aynı köke indirmez (`kredisi→kredis` ama `kredisinin→kredi`; `mevduat→mevduat` ama `mevduatın→mevdua`). Bu yüzden iki kök, eşitse ya da biri diğerinin öneki olup ortak kısım en az 4 harf ve fark en fazla 2 harfse eşleşmiş sayılır. Snowball bazı ilgisiz kelimeleri de aynı köke indirir (`kurum→kur`, `kartı→kar` ile `kâr→kar`). Bu kelimeler yapılandırmadaki `literal_only` listesinde tutulur ve yalnız birebir eşleşir. Eşikler ve liste `config/catalog/series_matching.v1.json`'dan okunur.
  - *Skor:* Mevcut sayısal skor korunur: alias kelime başına 1.0, ad örtüşmesi kelime başına 0.5. Kök eşleşmesi literal eşleşmeyle aynı ağırlığı taşır; literal/kök farkı sıralamaya girmez, yalnız `why_matched`'te görünür. Sebep ölçüldü: "önce kanıt türü, sonra literal" anahtarı, 2 kelimelik alias (2×1.0) ile 4 kelimelik ad örtüşmesi (4×0.5) arasındaki koruyucu eşitliği bozup V05'i yanlış `exact`'e çeviriyordu. S09/S12 zaten eşleşen kelime sayısıyla çözülür. Alias için "tüm alias kelimeleri soruda bulunmalı" kuralı kök uzayında korunur. Ad eşleşmesinde en az iki farklı ortak kelime gerekir ve sayım bire bir yapılır: bir sorgu kelimesi iki ad kelimesini sayamaz. `resolve_series()` ile `rank_series()` tek skorlayıcıyı kullanır.
  - *Türetilmiş niyet koruması:* `oran/pay/değişim/büyüme/fark/reel/… bazında` gibi niteleyiciler, yüzey biçimin önekiyle (kökle değil; `oranı→ora`) tanınır ve yapılandırmadan okunur. Niteleyiciyi karşılayan seri `exact` adayı olabilir. Karşılama iki yoldan olur: alias ya da ad (parantez dışı) niteleyiciyi içerir, ya da yapılandırmadaki işaret tutar (ör. `oran` için `measure_type=ratio` veya birim `percent`; `SeriesMeta`'da tablo alanı yoktur). Karşılayan seri yoksa `resolve_series()` "doğrudan seri değil, türetme gerekiyor" gerekçesi ve olası bileşen adaylarıyla `none` döndürür; `rank_series()` filtrelemez. Örnekler: "takipteki alacaklar" → `bddk.nonperforming_loans.month_end`. "Takipteki alacak oranı" stoka `exact` bağlanmaz. Dilimde bu kalemi içeren 20 Rasyolar serisi olduğundan sonuç, hedefin aday olduğu bir `ambiguous`'tır; tek seriye bağlanma T04.2/T04.4'ün işidir. "Reel konut kredisi" ve "dolar bazında toplam krediler" tek seriye `exact` bağlanmaz.
  - *Karşılanmayan boyut koruması:* Sorguda para birimi ya da vade boyutu (`TL/TP`, `YP/yabancı para`, `kısa/orta/uzun vadeli`) geçiyorsa yalnız adı ya da alias'ı (parantez dışı) o boyutu taşıyan seriler `exact` adayı olur. Ölçülen hata: "TL bireysel kredi kartları" sektör toplamına bağlanıyordu. Karşılayan seri yoksa gerekçeli `none` döner. Boyut sözlüğü aynı yapılandırmadadır; boyutların varsayılanla çözülmesi T04.2'dedir.
  - *İz:* Literal gerekçeler ve sorgunun hash'i değişmez. Kök eşleşmesi kanıt türünü ve yalnız değişen token çiftlerini taşır; örneğin `kok esanlamli: konut kredisi (kredilerinin->kredisi)`.
  - *Test ve kabul:* Offline testler şunları kapsar: `kredisi/kredisinin/kredileri`, `alacak/alacaklar`, `I/İ`, noktalama ve sayı/kod token'ları; ASCII alias'ın ad üzerinden köklenmesi; `literal_only` (`kurum`, `kâr`); ad için bire bir iki-kelime eşiği; parantez içi dışlama; banka grubu etiketi çıkarıldıktan sonraki kökleme; `resolve_series()`/`rank_series()` sıra tutarlılığı; iki koruma. T04.0 kapısında `known_unexpected_none` küçülür, `known_false_exact`'e yeni id girmez, `derived` örnekler tek seriye `exact` bağlanmaz. Tam katalog top-k farkı ayrı raporlanır; sabit bir iyileşme yüzdesi peşinen konmaz.
- **T04.2 BDDK kalem yapısı.** Amaç, aynı kalemin banka grubu ve kolon varyantları arasındaki beraberliği izlenebilir biçimde çözmek ve modele kopya satırlar yerine farklı kalemleri göstermektir. Farklı kalemler arasında seçim bu adımın işi değildir (T04.4). Kapsam yalnız `bddk.monthly.*` serileridir; EVDS beraberlikleri ayrıca ölçülür.
  - *Yapı kaynağı:* BDDK adı parse edilmez; `item_name` kendisi de " - " içerir ("Tüketici Kredileri - Bireysel Kredi Kartları - Taksitli"). Yapı `series_id`'den okunur: `bddk.monthly.<item_hash>.<party>.<column>`. Tam katalogdaki 19.770 BDDK serisinin tamamı bu biçimdedir (503 kalem × 10 banka grubu × kolon varyantı; 2026-09-22). `item_hash`, `data/catalog/bddk_source_inventory.csv` içindeki `inventory_id` ile birebir eşleşir (19.770/19.770); `table_name` ve `item_name` bu join'den gelir. `SeriesMeta` ve registration değişmez. Join edilemeyen BDDK serisi yapısız kalır ve eski davranışla çözülür; bu durum sayılır ve raporlanır.
  - *Kolon sözlüğü:* Kolon, para birimi ve vadeden geniştir: 43 slug, her biri tek bir BDDK tablosuna ait 10 aile. Bunlar para birimi (`toplam/tp/yp`), vade × para birimi (`kisa_tp … toplam_yp`), mevduat vade dilimi, mevduat tutar dilimi, likidite ufku, kredi türü (`nakdi`, `gayri_nakdi`, `takipteki`, …), `rasyo` ve `adet`'tir. `config/catalog/bddk_columns.v1.json` şunları tutar:
    - varsayılan banka grubu (`default_party`: `sektor`; kodda sabit değildir);
    - her tablo için slug → eksen ve değer (ör. `kisa_tp` → vade=kısa, para=TP);
    - tablonun varsayılan kolonu ya da açıkça "varsayılan yok" kararı.

    Sözlükte olmayan slug yükleme hatası değildir; o kalem varsayılansız kalır ve raporlanır.
  - *Varsayılan doğrulaması:* Varsayılan kolon yalnız doğrulanmışsa tanımlanır. Doğrulama yalnız varsayılan önerilen iki aileyi kapsar: para birimi (`toplam = tp + yp`) ve vade × para birimi. Diğer aileler varsayılansız kalır: kredi türü kolonları farklı ölçülerdir ve toplanmaz; likidite ufku, KOBİ, mevduat dilimleri ve tekil kolonlu tablolar da kapsam dışıdır.
    - Doğrulamayı `scripts/` altındaki bir script aktif bundle üzerinde bir kez koşar.
    - Sonuç Markdown not olarak değil, config'te makine-okunur bir alan olarak yazılır: `"verified": {"bundle": "...", "date": "...", "max_rel_diff": ...}`.
    - Yuvarlama farkları için bağıl tolerans da config'te durur; toleransı aşan tablo varsayılansız kalır.
    - `verified` alanı olmayan bir varsayılan yüklenirken reddedilir.
    - Offline testler bundle'a değil, fixture'a dayanır.
  - *Varsayılan kuralı:* T04.0'ın "belirtilmemiş boyutta ham varyanta sessizce bağlanmak hatadır" kuralı korunur; varsayılan sessiz değildir. Varsayılan yalnız eşit skorlu kullanılabilir adayların hepsi aynı `item_hash`'e aitse uygulanır. Varsayılan, banka grubu dahil, yalnız kolon sözlüğündeki (incelenmiş) tablolarda uygulanır; `no_default_tables` ve sözlükte olmayan tablolarda grup beraberliği de `ambiguous` kalır. Ölçülen hata: incelenmemiş tablolarda grup varsayılanı, zayıf ad örtüşmesiyle gelen kalemi `exact`'e çeviriyordu ("bankaların toplam varlıkları" → Yabancı Para Pozisyonu "Döviz Varlıkları Toplamı"; "kısa vadeli toplam krediler" → Sektörel Kredi Dağılımı). Banka grubu adlandırılmamışsa grup `default_party` olur. Soruda grup geçmiyorsa kullanıcı neredeyse her zaman sektör toplamını kastettiği için bu, T04.4'teki "kullanıcıya ait ve sonucu kökten değiştiren tercih" tanımına girmez; her seferinde `ambiguous` bırakmak gereksiz bir tur ekler. Soruda bir kolon ekseni adlandırılmamışsa (T04.1 boyut koruması tetiklenmemişse) kolon tablonun doğrulanmış varsayılanı olur. Kazanan varsayılan varyanttır ve gerekçesi `why_matched`/`reason_tr`'de görünür, örneğin `varsayilan boyut: Sektör, Toplam`. Farklı kalemler arasındaki beraberlik asla varsayılanla çözülmez; tablonun varsayılanı yoksa sonuç `ambiguous` kalır. Adlandırılmış bir boyut kendi ekseninde varsayılanı kapatır.
  - *Kalan kelime koruması:* Skorlanan başka bir seri, kazananın karşıladığı sorgu kelimelerinin katı üst kümesini karşılıyorsa sonuç `exact` olmaz. Karşılaştırma gruplamadan sonra, kalem düzeyinde yapılır. Aynı kalemin varyantları aynı kelimeleri karşıladığı için birbirini tetiklemez. Ölçülen hata (V06): "takipteki konut kredileri" sorgusunda kürate alias "konut kredileri" (2.0), üç kelimenin hepsini karşılayan ham "Takipteki Konut Kredileri" kalemini (1.5) geçip "takipteki" kelimesini yutuyordu. Bu kural hiçbir seriye bağlamaz, yalnız `exact`'i `ambiguous`'a çevirir. "aylık … stoku" (M02) gibi hiçbir serinin karşılamadığı kelimeler bu kuralın konusu değildir; o eşanlam işidir (T04.3/T04.4).
  - *Sıralama ve gruplama:* Adaylar önce kaleme göre gruplanır, `top_k` kesimi gruplamadan sonra yapılır. Grup içinde varsayılan varyant önce gelir. Kalemler, karşılanmayan ad kelimesi (parantez içi dahil) en az olan önce gelecek şekilde sıralanır. Bu yalnız sıralamadır, verdict'i değiştirmez. Böylece "Konut" kalemi "Konut (Dövize Endeksli)" kaleminin önünde görünür. Ölçülen hata: çok gruplu konut sorgusunda `series_id` sırası ve `top_k=5` sade kalemi gizliyordu. Çok gruplu yol her grubun sade kalemini ve varsayılan kolonunu gösterir.
  - *Aday özeti (ekleme yoluyla şema değişikliği):* `catalog search` sonuç satırlarının mevcut biçimi (`id`, `ad`, …) aynen kalır. BDDK satırları kaleme göre tekilleşir; satırın `id`'si varsayılan varyanttır. Satıra `gruplar`, `kolonlar` ve `varsayilan` alanları eklenir. Prompt'a bu alanları anlatan kısa bir not eklenir; "yalnız exact" kuralının yeniden yazımı T04.4'te kalır, böylece prompt iki kez baştan yazılmaz. PR'da şema eklemesi olarak belirtilir. `rank_series()` seri düzeyinde kalır, çünkü T04.0 top-k seri düzeyinde ölçülür.
  - *Test ve kabul:*
    - Offline testler: `series_id` ayrıştırma ve envanter join'i (join edilemeyen seri dahil); kolon sözlüğü (`default_party`, varsayılansız tablo, bilinmeyen slug, `verified` alanı olmayan varsayılanın reddi, tolerans); fixture üzerinde doğrulama script'inin mantığı; aynı kalemde varsayılanın uygulanması ve gerekçede görünmesi; adlandırılmış grubun ve kolonun varsayılanı kapatması; farklı kalem beraberliğinin `ambiguous` kalması; kalem düzeyinde kalan kelime koruması (aynı kalemin varyantları birbirini tetiklemez); özgüllük sıralaması; kalem başına tekil satır ve eklenen alanlar.
    - T04.0 kapısındaki iki `xfail(strict=True)` protokol testi geçer ve işaretleri kaldırılır. Bağımlılıkları ayrıdır:
      - `test_ambiguous_candidates_shown_to_the_planner_are_different_items` kalem başına tekil satıra, yani aday özetine bağlıdır.
      - `test_a_multi_group_search_shows_the_plain_item_for_each_group` şemaya değil, gruplama/özgüllük sıralamasına ve doğrulanmış varsayılan kolona bağlıdır.
    - V06 `known_false_exact`'ten çıkar ve yeni yanlış exact girmez.
    - Ölçüm: Aktif bundle değiştiğinden (2026-09-22: 48.216 seri, EVDS 28.408) önce T04.1 sayıları güncel bundle'da yeniden alınır; T04.2 farkı bu tabana göre raporlanır. Canlı katalog-bağlama grubunda tur sayısı ölçülür.
- **T04.3 Anlamsal eşleşme (Qwen3-Embedding-8B).** MIA'da hazır (D03: 4096 boyut, ~2 sn). Model, adres, boyut ve sorgu talimatı T04.5a sağlayıcı tanımından okunur; `Embedder` protokolüyle değiştirilebilir. Amaç, kelime + kök yolunun hiç bulamadığı ya da yanlış sıraladığı ifadelerde doğru kalemi aday listesine sokmaktır; `exact` üretmek değildir.
  - *İndeks birimi:* BDDK'da seri değil kalem gömülür (tablo + kalem adı + alias; 19.770 seri 503 kalemden türer). Seri başına vektör, aynı kalemin 10 grup varyantıyla anlamsal sıralamayı doldurup T04.2 gruplamasını boşa çıkarırdı; grup ve kolonu T04.2 varsayılanı ve boyut koruması çözer. EVDS'de seri başına (ad + alias + veri grubu) vektör. Durumu `ready` olmayan EVDS serileri de gömülür: durum metne girmez, incelemeyle değişince vektör yeniden üretilmez ve kullanılamayan seri `blocked` gerekçesiyle yine görünür. 2026-09-23 katalogunda (56.619 seri; BDDK 19.770 aylık seri 503 kalem, EVDS 36.811 seri, bunların 8.147'si `needs_definition_check`) bu ~37 bin metin, 1024 × float16 ile ~76 MB eder.
  - *Boyut:* Varsayılan 1024 boyut + float16 (4096 × float32 bunun sekiz katı, ~600 MB olurdu ve bundle ile dağıtılamaz). Kırpma istemcide yapılır (Qwen3-Embedding Matryoshka eğitimlidir) ve vektör yeniden normalize edilir. 4096 yalnız ölçümde kıyas olarak koşulur; kayıp T04.0 tam katalog ölçümüyle raporlanır.
  - *Sorgu talimatı:* Qwen3-Embedding sorguyu `Instruct: <görev>\nQuery: <ifade>` biçiminde, belgeyi talimatsız bekler. Talimat metni ve sürümü config'tedir; talimatsız ve talimatlı sorgu ölçümde karşılaştırılır.
  - *Üretim ve geçersizleme:* İndeks `scripts/` altındaki toplu (batch) ve kaldığı yerden devam eden bir script ile çevrimdışı üretilir; eşzamanlılık config'tedir (D03 sağlayıcı limitleri belirsiz). Her vektör kendi girdi metninin hash'ine, model kimliğine, boyuta ve talimat sürümüne bağlanır; bütün katalog hash'ine bağlanmaz, çünkü katalog sık değişir. Yeniden üretim yalnız değişen/yeni metinleri gömer. Model veya boyut uyuşmazlığı indeksin tamamını geçersiz sayar. Vektörü olmayan seri yalnız kelime yolundan çözülür ve sayısı raporlanır. İndeks `data_bundle` release'iyle dağıtılır; taze klon MIA'ya indeks için çağrı atmaz.
  - *Birleştirme ve verdict:* Sorgu anında tek embedding çağrısı; T04.4 çoklu sorgusunun ifadeleri tek batch'te gider. Kalem düzeyinde kelime ve anlamsal sıralama RRF ile birleşir, sonra T04.2 gruplaması ve `top_k` uygulanır. `discover_series()` kelime yolunu sözcük dizini ön-süzmesiyle (`search_index.lexical_candidates`) daraltır; anlamsal adaylar bu ön-süzmeye takılmaz, ama kaynak, frekans, veri grubu ve durum filtrelerinden geçer.
    - Kelime yolu `exact` verdiyse sonuç aynen kalır.
    - `ambiguous` ise adaylar RRF ile yeniden sıralanır.
    - Eşleşme bulunamadığı için `none` ise, benzerlik tabanını geçen anlamsal adaylarla `ambiguous` olur.
    - Türetilmiş niyet ya da karşılanmayan boyut korumasının gerekçeli `none`'ı `none` kalır; anlamsal adaylar yalnız olası bileşen olarak eklenir.
    - Anlamsal adaylar özet satırında `anlamsal` diye etiketlenir ve T04.4 seri kaynağı sınıflandırmasında ayrı sınıftır ("yalnız anlamsal adaydan seçilmiş").
    - Benzerlik tabanı config'tedir ve T04.0'daki `none` kategorili örneklerde yanlış aday oranına göre ayarlanır.
  - *Servis yokluğu:* Embedding kapalı, erişilemez ya da zaman aşımındaysa (süre config'te) kelime + kök yoluna dönülür ve bu `reason_tr`'de söylenir; hata değil, azalmış kapsamdır.
  - *Test ve kabul:*
    - Protokol testleri sahte embedder ile deterministiktir: verdict kuralları, gerekçeli `none`'ın korunması, servis yokluğu, indeks geçersizleme ve kısmi yeniden üretim.
    - Offline kapıya gerçek vektör fixture'ı eklenir: dilimdeki kalem/serilerin ve T04.0 ifade setinin 1024 boyutlu vektörleri bir kez MIA'dan üretilir, bundle revizyonuna, model ve talimat sürümüne sabitlenir. Kapı böylece gerçek anlamsal davranışı ağsız denetler: `known_false_exact`'e yeni id girmez (anlamsal yol `exact` üretemez), `none` kategorili örneklerde yanlış aday oranı raporlanır ve bir üst sınırla kilitlenir.
    - Tam katalog ölçümü: top-1/5/10, yalnız kelime yoluna göre fark; 1024/float16 ile 4096 kıyası; talimatlı/talimatsız kıyası.
    - Embedding kapalıyken tüm offline suite geçer.
- **T04.4 Planner protokolü.** Amaç, planner'ın `ambiguous` ve `none` sonuçlarında tur tüketmeden ilerleyebilmesi ve her seri seçiminin izlenebilir biçimde cevapta görünmesidir. `resolve_series()`'in skorlama ve karar semantiği bu adımda değişmez; sözlük genişletmesi ve çoklu sorgu birleştirmesi onun üstünde, `catalog/` altında tek bir saf fonksiyondur. `catalog search` ve T04.0 değerlendirmesi (`evaluate_suite`) aynı fonksiyonu kullanır; aksi hâlde kapı sözlüğü hiç görmezdi. Fonksiyon her ifadeyi çağıranın çözücüsüyle çözer: `evaluate_suite` doğrudan `resolve_series()`'i, `catalog search` ise `discover_series()`'in sözcük dizini ön-süzmeli çözümünü verir (EVDS katalogu büyüdüğü için eklenen ön-süzme). Birleştirme `SeriesResolution` düzeyinde; kalem tekilleştirmesi, `top_k` ve güven kontrolünden önce yapılır, güven kontrolü birleşik kazanana uygulanır. Sözlük biçimleri her aramada uygulanır.
  - *Deterministik eşanlam sözlüğü:* `config/catalog/series_synonyms.v1.json` incelenmiş eşanlamları katalog terimine eşler (ör. `enflasyon` → `tüfe`, `batık krediler` → `takipteki alacaklar`, `özkaynaklar` → `toplam özkaynaklar`). Sorgu ve sözlükten türeyen biçimleri aynı birleştirme kuralıyla çözülür. Sözlük eşleşmesi `why_matched`'te `esanlam sozlugu: enflasyon->tufe` olarak görünür. Girdi isteğe bağlı bir `olcu_ipucu` taşıyabilir (ör. `enflasyon` için `yillik_degisim`): seri yine endekstir, ipucu arama özetine girer ve modelin planına hesaplama adımı olarak katılır; sayıyı yine operatör hesaplar. İpucu dönüşüm izni değildir: `native_only` bir seride operatör dönüşümü yine reddeder. Sözlük modelden bağımsızdır ve offline test edilir. Kalan T04.0 açıkları bununla ölçülür: `known_unexpected_none` Y01, Y04, V08 (V08 eşanlam değil, tek kelimelik örtüşmenin iki kelime eşiğine takılmasıdır; katalog terimi girdisiyle kapanır) ve `known_false_exact` M02 ("aylık … stoku" → ay sonu).
  - *Çoklu sorgu:* `catalog search` en çok 3 ifade alır: kullanıcının ifadesi ve modelin yazdığı alternatifler (eşanlam, katalog terimi). Skorlar sorgular arasında karşılaştırılamaz, bu yüzden birleştirme kurala bağlıdır:
    - `exact` yalnız `none` olmayan tüm sorgular aynı seride birleşiyorsa verilir; o seri ya bir sorgunun `exact` kazananı ya da diğerlerinin `ambiguous` adaylarından biridir. Aksi hâlde sonuç `ambiguous` olur.
    - Her aday, onu bulan sorguyla etiketlenir.
    - `exact` yalnız modelin yazdığı bir alternatiften geliyorsa sessiz sayılmaz; seçim gibi açıklanır. Örnek risk: "batık krediler" için alternatif olarak "krediler" yazılırsa toplam krediye `exact` bağlanır.
    - Sonuç özeti 1 KiB sınırına uyar. Ret öncesi deterministik arama (`loop.py`) model alternatifi almaz; sözlük biçimi orada da uygulanır, yoksa "enflasyon" gibi bir soru aranmadan reddedilirdi.
  - *Seri kaynağı:* `lakehouse` her kayıtlı id'yi kabul eder; bu değişmez, id bloklanmaz. Her lakehouse seri id'sinin kaynağı aynı run'ın gözlemlerinden deterministik olarak sınıflandırılır ve iz kaydına yazılır:
    - `exact` aramanın kazananı;
    - T04.2 varsayılanıyla seçilmiş;
    - yalnız alternatif sorguyla bulunmuş;
    - `ambiguous` bir aramada gösterilen adaylardan seçilmiş;
    - hiç aranmamış.

    Sınıf kümesi genişletilebilir tutulur; T04.3 "yalnız anlamsal adaydan seçilmiş" sınıfını ekler.

    Seçimde model sayı içermeyen bir `selection_reason_tr` verir; bu gerekçe iz kaydına ve UI'a gider, cevaba girmez. Alan `lakehouse` girdisinde isteğe bağlıdır. Yokluğu ya da rakam içermesi çağrıyı reddetmez, çünkü id bloklanmaz ve tur harcatılmaz; rakamlı gerekçe UI'da gösterilmez ve iz kaydı bunu yazar.
  - *Gerekçeli seçim ve sorma:* Model gösterilen adaylardan birini gerekçesiyle seçer. İstisna, adayların tanımının farklı olmasıdır: ölçü tipi, birim, frekans ya da kaynak farklıysa arama özeti deterministik bir `tanim_farki` işareti taşır ve model önce kullanıcıya sorar. Birim türüyle karşılaştırılır, ölçekle değil: `bin TL`, `milyon TL` ve `TRY_million` aynı türdür; katalogda `unknown` kalan ölçü tipi ya da boş birim fark sayılmaz. Aksi hâlde aynı tablonun kalemleri bile her aramada soru doğururdu. Örnek: EVDS "tüketici kredileri (kredi kartları dahil)" ile BDDK "(hariç)". Banka grubu artık sorulmaz: adlandırılmamışsa T04.2 varsayılanı uygulanır, birden fazla grup adlandırılmışsa bu `multi_series`'tir ve hepsi alınır.
  - *Cevapta açıklama:* Cevap metnini model yazmaz (`answer_composition.py`). Seçim cümlesi, `search_trail.py` gibi, iz kaydından deterministik üretilir. Varsayılan, yalnız alternatif sorgu, adaylardan seçim ve hiç aranmamış id durumlarında örneğin şöyle bir cümle çıkar: "Soru birden fazla seriye uyuyordu; X kullanıldı (diğer adaylar: Y, Z). Başka bir seriyi kastettiyseniz belirtin." Düzeltme devam sorusunda aynı oturum durumuyla yeniden hesaplanır.
  - *Prompt:* Şu metinler bu yollarla uyumlu yeniden yazılır: "yalnız exact / sessizce aday seçme" kuralı (`planner.py`), `lakehouse_input` tanımı ("exact candidate id"), `catalogue.py`'deki `series_ids` açıklaması ve T04.2'de eklenen "cevapta bunu söyle" notu. Model cevaba cümle ekleyemez, açıklamayı deterministik katman yapar.
  - *Test ve kabul:*
    - Offline (`ScriptedPlanner`): eşanlam sözlüğü; çoklu sorgu birleştirme kuralı (uyuşan, uyuşmayan ve yalnız alternatiften gelen `exact`); kaynak sınıflandırması; açıklama cümlesi; `tanim_farki` durumunda sorma yolu; devam sorusunda düzeltme.
    - Taban (2026-09-23, tam katalog `dd8ac567` bundle'ı, 56.619 seri; offline dilim `8c064038` bundle'ına yeniden sabitlendi, Y02 katalogla kapandı, N01/N03 etiketleri güncellendi): top-1 24/42, top-5 27/42, top-10 27/42; doğru exact 22, yanlış exact 1 (M02), beklenmeyen none 3 (Y01, Y04, V08), none doğruluğu 4/4. Dilimde prototip: sözlük Y01, Y04 ve V08'i hedefe `exact` bağlar, M02 `ambiguous` olur. Sonuç (aynı bundle, sözlük ve birleştirme ile): top-1 26/42, top-5 30/42, top-10 30/42; doğru exact 25, yanlış exact 0, beklenmeyen none 0, none doğruluğu 4/4.
    - T04.0 kapısının etiketleri ve dilimi değişmez; değerlendirme sözlük/birleştirme fonksiyonundan geçer. Sözlük eklendiğinde `known_unexpected_none` küçülür, M02 `known_false_exact`'ten çıkar ve yeni yanlış exact girmez. `olcu_ipucu` taşıyan girdinin özette göründüğü ayrıca test edilir.
    - Canlı (`scripts/evaluate_agent_live.py`, `catalog_binding` grubu, `PEANOTTSMOR_LIVE_MODEL=1`): seriye bağlanana kadar tur sayısı ve yanlış seçim oranı T04.2 tabanına göre raporlanır.
- **T04.5 Model esnekliği.** İki parçadır; T04.5a T04.3'ten önce, T04.5b sonra yapılır.
  - *T04.5a Sağlayıcı tanımı:* Bugün modeller `.env` ve `src/peanottsmor/config/settings.py` sabitlerinden okunuyor, embedding için ayar yok. `config/agent/providers.v1.json` rolleri tanımlar (`chat`, `embedding`, `ocr`): model kimliği, adresin ve anahtarın okunacağı ortam değişkeni adları ve modele özgü yetenekler (chat için `selection_mode`, format onarımı, token/timeout; embedding için boyut, dtype, sorgu talimatı ve sürümü, batch boyutu, eşzamanlılık, timeout). Gizli anahtarlar yalnız `.env`'de kalır. Mevcut `MIA_*` değişkenleri geriye uyumlu biçimde override olarak çalışmaya devam eder. Embedding rolü isteğe bağlıdır; tanımsızsa kelime + kök yolu çalışır ve bu hata değil, azalmış kapsamdır. Testler: tanımın yüklenmesi ve doğrulanması, eksik embedding rolü, env override, gizli anahtarın config'e yazılamaması.
  - *T04.5b Model değiştirme ölçümü:* Chat modeli kod değişmeden yalnız config ile değiştirilebilir; canlı katalog-bağlama ve kabul değerlendirmesi model başına ayrı raporlanır. Embedding modeli ya da boyutu değişirse T04.3 indeksi geçersiz sayılır, kelime yoluna dönülür ve bu raporlanır; yeni indeks aynı script ile üretilir.

**Kabul:** T04.0 setinde yanlış exact oranı artmadan top-5 isabet ölçülerek yükselir. Ekli hâller ve bilinen eşanlamlılar `none` dönmez. Belirsiz sonuçta modele giden adaylar farklı kalemleri gösterir. Gerekçeli seçim her zaman cevapta görünür. Embedding kapalıyken tüm offline suite geçer.

## 7. Kabul senaryoları ve sayısal oracle

20 senaryo korunur; bunlar 20 yeni altyapı projesi değildir. Bir kısmı aynı parametrik testin farklı girdileridir. “Çekirdek” P05'e kadar; “Tam kapsam” T01/T02 sonunda zorunludur. Canlı karşılıkları T03'te ayrıca sınanır.

| ID | Kabul davranışı | Öncelik |
|---|---|---|
| G01 | Salt tablo fetch→kapsam→answer; gereksiz compute yok | Çekirdek |
| G02 | SQL koşul/sayım; sonuç araçtan, null ayrı | Çekirdek |
| G03 | TÜFE append→deflate; eski değerler korunur | Çekirdek |
| G04 | Reel tablo üzerine KFE; önceki türetilmiş kolonlar korunur | Çekirdek |
| G05 | Üç dataset ve aynı dataset'ten iki seri, anahtar çoğalması yok | Çekirdek |
| G06 | Çözülemeyen seri/dönem belirsizliğinde clarification ve devam | Çekirdek |
| G07 | Eksik kaynak→alternatif kaynakla replan; talep silinmez | Çekirdek |
| G08 | Hatalı SQL/kolon→gözlem→düzeltilmiş gerçek çağrı | Çekirdek |
| G09 | Eksik zorunlu teslimle erken answer kabul edilmez | Çekirdek |
| G10 | İlgisiz/stale artifact, yanlış satır/kapsam, teslim silme başarı olmaz | Çekirdek |
| G11 | Search→fetch→excerpt; kaynaklı nitel cevap | Çekirdek |
| G12 | CSV/XLSX/HTML tablo→SQL/join→gerçek hesap | Çekirdek |
| G13 | Koordinatsız okunabilir OCR kullanılabilir; belirsiz hücre etkisi taşınır | Çekirdek |
| G14 | Landing page'deki gerçek link→PDF; yasak hedef reddedilir | Çekirdek |
| G15 | Mevcut anomaly/change/Granger ve Pearson/Spearman; nedensellik abartılmaz | Çekirdek |
| G16 | Günlük/haftalık→aylık açık policy; yanlış stock/flow dönüşümü reddi | Tam kapsam |
| G17 | Entity aggregate/rank; il/toplam çift sayımı ve panel anahtar kontrolü | Tam kapsam |
| G18 | Planner/OCR/search yokluğu, timeout, bozuk JSON; sınırlı dürüst sonuç | Çekirdek |
| G19 | Finans paketi olmadan sağlık fixture'ında aynı genel araçlar | Tam kapsam |
| G20 | Aynı veri sürümünden tablo/grafik/HTML/CSV ve kaynak gösterimi | Çekirdek |

P02 SQL sınırı için ayrıca çoklu statement, iç içe dosya table function, sistem katalog erişimi, bilinmeyen ref, CTE alias çözümleme, timeout/çıktı sınırı ve kayıtlı Arrow üzerinden başarılı sorgu test edilir. SQL desteği yalnız SELECT kelimesiyle başlayan girdiyi kabul eden regex testine indirgenmez.

G02–G04 sayısal fixture'ı:

| period | credit | rate | cpi | price_index |
|---|---:|---:|---:|---:|
| 2021-01 | 100 | 10 | 100 | 100 |
| 2021-02 | 110 | 9 | 110 | 105 |
| 2021-03 | 108 | 8 | 120 | 110 |
| 2021-04 | 108 | 8 | 120 | 115 |
| 2021-05 | 120 | 7 | 125 | 120 |
| 2021-06 | 118 | 6 | 125 | 125 |

- Rate farkları `[null,-1,-1,0,-1,-1]`; credit farkları `[null,10,-2,0,12,-2]`.
- Faiz düşen dönem **4**; faiz düşerken kredi artmayan dönem **2**, dönemler **2021-03 ve 2021-06**; bilinmeyen ilk dönem **1**.
- Ocak fiyatlarıyla reel kredi `[100,100,90,90,96,94.4]`. KFE eklenince aynı kalır.
- CPI/KFE ayrı dataset fixture'larında olsun. Beklenen değerleri üretim SQL/compute fonksiyonuyla üretme; yukarıdaki sabit sayılarla veya bağımsız Decimal hesabıyla kıyasla.

Örnek SQL yalnız test/debug içindir. Runtime soru eşlemesiyle hazır sorgu seçmez; gerçek model sütunları gözlemden öğrenir:

```sql
WITH changes AS (
  SELECT period,
         rate - LAG(rate) OVER (ORDER BY period) AS dr,
         credit - LAG(credit) OVER (ORDER BY period) AS dc
  FROM t1
)
SELECT COUNT(CASE WHEN dr < 0 THEN 1 END) AS rate_down,
       COUNT(CASE WHEN dr < 0 AND dc <= 0 THEN 1 END) AS credit_not_up,
       COUNT(CASE WHEN dr IS NULL OR dc IS NULL THEN 1 END) AS unknown
FROM changes;
```

Bu fixture aylık, eksiksiz ve tek entity'dir. Genel kullanımda entity için PARTITION BY ve kaynak takvimindeki eksik dönem kontrolü gerekir. Eksik ayı komşu ay yerine koyan LAG kabulü ayrı testte reddedilir.

Test çalışma biçimi:

```bash
# Her aşamada önce değişen sınırın mevcut/yeni testleri; dosya eklenmeden çağırma.
.venv/bin/python -m pytest tests/agent/test_agent_planner.py -q -p no:cacheprovider

# P02'de eklendikten sonra:
.venv/bin/python -m pytest tests/lakehouse/test_sql_tool.py tests/lakehouse/test_sql_policy.py -q -p no:cacheprovider

# Aşama tesliminden önce tam offline suite:
.venv/bin/python -m pytest -q -p no:cacheprovider
```

Başlangıç test sayısı dondurulmaz. Değişen ürün davranışının testi güncellenir; hata gizlenmez. Varsayılan testler deterministik/offline; canlı testler ayrı açık opt-in kullanır.

## 8. Dosya temizliği: gerekli ve isteğe bağlı işleri ayır

| Yapı | Karar ve önkoşul |
|---|---|
| Tekrarlı tool listeleri | P01 registry tüketilmeye başlayınca kaldır. Boş handler'ı menüde gösterme. |
| `config/capabilities.v1.json`, `tests/test_capability_matrix.py` | Tarihsel sabit destek sayıları/commit beklentisini gerçek senaryo ölçümü aldıktan sonra kaldır. |
| `tests/fixtures/agent_questions_v1.json` | Yararlı soru/veri beklentilerini koru; runtime routing ve eski activation gate olarak kullanma. Taşıma zorunlu değil. |
| `analytics/operators/conditional_flag.py` | Çalışan compute/test tüketicileri nedeniyle koru. Yeni genel filtre/aggregate DSL'i bunun üzerine kurulmaz. |
| `validation/dataset.py` | Temizlik yapılacaksa önce `file_sha256` ortak sınırına taşınır ve bütün import'lar güncellenir. Konut loader'ının gerçek checksum testleri kaybedilmez. P05 önkoşulu değil. |
| `contracts/mvp.py`, `selected_script` | İsim/metadata göçü isteğe bağlı. Yapılırsa bütün import/export ve eski artifact okuması birlikte korunur. Yeni ürün özelliğinin önkoşulu değil. |
| `scripts/day1_handoff/*`, özel builder'lar | T01 ortak hat aynı işlevi ve veri doğrulamasını gerçekten devraldıktan sonra tek tek kaldırılabilir. Peşinen silme. |
| `data/catalog/*` → `config/catalog/*` | Toplu katalog göçü ertelendi. Mevcut loader kullanılır; yeni davranış config/kodda tutulur. Sonradan göç gerekiyorsa dry-run, conflict kontrolü ve atomik geçiş yapılır; veri bytes'ları/manifestler rewrite edilmez. |
| `data/handoff/**`, reviewed raw/normalized/curated | Veri kanıtı/fixture olarak koru; klasör adına bakarak recipe diye silme. |
| Domain türetilmiş kolon regex'leri | Yeni çıktının metadata'sı açık kaydedilir; eski artifact desteği gerekliyse reader'da kalır. |
| Tarihsel sprint kodlu test adları | Davranış korunur; dosya ve sınıf adları güncel modül sorumluluğunu anlatır. |

Bu tabloda isteğe bağlı olanlar tam hedefi tamamlandı saymanın zorunlu koşulu değildir. Kullanılmayan bağımlılık ancak `rg` ile tüketicisi kalmadığı doğrulanınca kaldırılır. `.env`, sırlar, runtime logları ve yeni üretilen veri yanlışlıkla commit edilmez. Başka Markdown yönergeleri okunmaz veya yeni handoff raporu yazılmaz.

## 9. Tamamlanma ve sonuç durumları

| Durum | Davranış |
|---|---|
| İstenen teslimler gerçek çıktılara bağlı ve kontroller geçti; model answer seçti | `OK`; kaynak/çıkarım sınırlamaları varsa yanında gösterilir |
| Geçerli kısmi çıktı var, zorunlu kapsam/servis/bütçe eksik | `INCONCLUSIVE`; tamamlanan çıktı ve eksik kalemler açık |
| Kullanıcı kararı gerekli | `NEEDS_INPUT`; otomatik çağrı döngüsü yok |
| Artifact bütünlüğü bozuk veya yürütme geri kazanılamadı | `ERROR`; bozuk çıktı gösterilmez/aktif olmaz |
| OCR konumu kaba ama veri okunabilir ve kontroller geçti | Yalnız koordinat eksikliği nedeniyle başarısız olmaz; çıkarım etiketi korunur |
| Belirsiz hücre istenen kesin sonuca etki ediyor | Kesin sonuç yok; kısmi analiz, alternatif kaynak veya netleştirme |

Bir başarısız çağrı alternatif geçerli sonuçla giderilebilir; hata sonsuza dek çalışmayı zehirlemez. Bunun için ilgili teslim gerçekten yeni sonuca bağlanmalı; eski hatalı artifact kullanılmamalıdır.

**Çalışan ürün dilimi offline tamam:** P00–P05, çekirdek senaryolar ve tam test suite'i geçmiştir. Konuşmalı plan→araç→gözlem→replan→cevap, SQL, web/model çıkarımı ve temel sunum çalışır. Canlı performans ve geniş veri kapsamı hakkında ek iddia yoktur.

**Tam hedef tamam:** ayrıca T01/T02 kapsamı, tam senaryo seti ve T03 gerçek Qwen/veri/belge kabulü sağlanmıştır. API'ler kapalıyken bu son etiket kullanılmaz. İsteğe bağlı dosya yeniden adlandırmaları bunun önkoşulu değildir.
