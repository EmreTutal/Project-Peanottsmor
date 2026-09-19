# Veri agent sistemleri tersine mühendisliği ve küçük model mimari kararları

> **Korunan araştırma kaydı.** Bu belge uygulanmış sistemin güncel tanımı değildir;
> bugünün gerçeği için `docs/ARCHITECTURE.md`, açık işler için `docs/OPEN_WORK.md` esastır.

Son güncelleme: 13 Eylül 2026
Durum: Mimari karar girdisi; uygulanmış sistem tanımı değildir.

## Amaç

Bu yaşayan not; DeepAgents, LangGraph, DB-GPT, DataFoundry/DataLink ve daha
sonra incelenecek veri-agent sistemlerinden Project-Peanottsmor için çıkan mimari
kararları kaydeder. Amaç her repoda aynı agent/tool kavramlarını yeniden anlatmak
veya bir framework'ü olduğu gibi kopyalamak değildir. Her inceleme yalnız şu
üç durumda nota yeni madde eklemelidir:

1. Mevcut mimari kararımızı değiştiren yeni bir mekanizma bulunduysa.
2. Daha önce soyut bıraktığımız karar için somut implementasyon deseni bulunduysa.
3. Kendi tasarımımızda kaçınmamız gereken yeni bir failure mode görüldüyse.

Tekrarlanan genel prensipler yeni kazanım sayılmaz. Hedef; Qwen 8B sınıfı
modeli dar ve denetlenebilir bir planner/narrator rolünde yeterli hale getiren,
domain doğruluğunu ve yürütme yetkisini deterministik katmanlarda tutan kendi
mimarimizi adım adım keskinleştirmektir.

## Yerel incelemede doğrulanan DeepAgents akışı

Chinook veritabanı ve kilitli `deepagents==0.6.12` ortamıyla, model sınırı kontrollü mesajlarla taklit edilerek gerçek LangGraph, middleware, SQL tool, SQLAlchemy ve SQLite katmanları uçtan uca çalıştırıldı.

Gözlenen akış:

```text
Kullanıcı sorusu
  → write_todos
  → sql_db_list_tables
  → sql_db_schema
  → sql_db_query_checker
  → sql_db_query
  → write_todos
  → nihai anlatım
```

Temel bulgular:

- Agent yalnızca LLM değildir; model, state, tool'lar, middleware ve yürütme döngüsünün tamamıdır.
- `AIMessage` modelin kararını veya tool talebini, `ToolMessage` Python tarafında gerçekleştirilen eylemin sonucunu taşır.
- SQL'i LLM çalıştırmaz. LLM SQL metnini seçer; Python tool'u SQLAlchemy üzerinden SQLite'a çalıştırır.
- Query checker deterministik SQL parser değil, ayrı bir LLM çağrısıdır. Ana agent bu iç çağrıyı mesaj geçmişinde görmez; yalnızca checker tool sonucunu görür.
- `AGENTS.md` her ana model çağrısında system prompt'a eklendi.
- Skill adları ve açıklamaları prompt'ta vardı; tam skill gövdesi model tarafından okunmadıkça yüklenmedi. Progressive disclosure gerçekten çalıştı.
- `subagents=[]` verilmesine rağmen varsayılan `task` tool'u model yüzeyinde kaldı.
- `FilesystemBackend` kullanıldığı için shell `execute` tool'u sunulmadı.
- "Yalnızca SELECT" talimatı teknik olarak uygulanmıyordu. Bellek içi SQLite testinde aynı query tool'u `CREATE TABLE` komutunu çalıştırdı. Prompt bir güvenlik sınırı değildir.

## DeepAgents'ten alınacak desenler

1. Model kararı ile tool yürütmesini ayırmak.
2. Tool'ları isim, açıklama, girdi şeması ve tipli sonuçla tanımlamak.
3. Her adımı state içinde izlenebilir hale getirmek.
4. Model, tool ve middleware çağrılarını trace edebilmek.
5. Uzun ve göreve özel talimatları gerektiğinde yüklemek.
6. Model sağlayıcısını uygulama sözleşmesinden ayırmak.
7. Hata sonucunu modele veya orchestrator'a yapılandırılmış biçimde geri vermek.

## Project-Peanottsmor'a uymayan desenler

1. Modelin serbest SQL üretmesi.
2. Modelin yazdığı SQL'i başka bir LLM çağrısıyla kontrol etmek.
3. Salt prompt talimatıyla read-only güvenlik beklemek.
4. Modele geniş dosya sistemi ve genel amaçlı tool yüzeyi vermek.
5. Stok/akım, birim, frekans, baz yıl ve seri köprüleme kararlarını modelin tahminine bırakmak.
6. Büyük tabloları veya gereksiz örnek satırları model bağlamına taşımak.
7. Modelin kendi kendine ne kadar döneceğine karar verdiği açık uçlu agent loop kullanmak.
8. Modelin serbest metin cevabından sonradan kaynak ve hesap izi çıkarmaya çalışmak.

## Ana mimari sonucu

LLM sorgu dili veya çalıştırılabilir Python kodu üretmemelidir. LLM, sürümlü katalog kimliklerinden ve izinli işlemlerden oluşan doğrulanabilir bir `AnalysisPlan` üretmelidir.

```text
Kullanıcı sorusu + aktif tablo
              │
              ▼
   Deterministik katalog araması
      En fazla birkaç aday seri
              │
              ▼
       Küçük LLM planner
       Tipli AnalysisPlan
              │
              ▼
    Yapısal ve semantik kontrol
              │
              ▼
   Deterministik plan genişletici
       ve DuckDB compiler
              │
              ▼
     DuckDB / Parquet yürütme
              │
              ▼
 Sonuç + kalite + kanıt + uyarılar
              │
              ▼
      Küçük LLM anlatıcı
```

Modelin çıktı alanı şu yapılarla sınırlanır:

- Katalogda var olan `dataset_id` ve seri kimlikleri
- İzinli tarih aralığı ve filtreler
- İzinli işlem adları
- Her işlemin tipli parametreleri
- Korunacak aktif tablo sürümü
- İstenen tablo, grafik ve anlatım biçimi
- Belirsizliğin giderilmesi için kullanıcıya sorulacak soru

Model dosya yolu, fiziksel tablo adı, SQL parçası veya serbest Python kodu üretmez.

## Neden DeepAgents örneği güçlü LLM kullanıyor?

SQLite veya toplama işlemi kendi başına güçlü model gerektirmez. Güçlü model ihtiyacı, örneğin uygulama mantığının büyük bölümünü modele devretmesinden doğar. Model aynı anda:

- Doğal dildeki niyeti ve belirsizliği yorumlar.
- Şemayı keşfeder ve ilgili tabloları seçer.
- Join yolunu, filtreleri ve aggregation'ı kurar.
- SQL üretir ve hata sonrası yeniden yazar.
- Tool sırasını ve döngünün ne zaman biteceğini belirler.
- Sonucu anlatır.

Güçlü model bu geniş ve açık problem uzayında daha az hata yapar. Bu bir SQLite gereksinimi değil, "modele geniş yetki ve muhakeme alanı verme" tasarımının sonucudur.

## Qwen 8B seviyesine inmenin anlamı

Amaç küçük modele daha fazla genel muhakeme kazandırmak değil, modelin çözmesi gereken problem uzayını daraltmaktır.

Zor problem:

> Bütün veriyi ve şemayı incele, doğru finansal serileri bul, dönüşüm yöntemini seç, SQL yaz, çalıştır, kontrol et ve yorumla.

Daha dar problem:

> Verilen dört katalog adayı arasından uygun olanları seç ve izinli işlemlerle tanımlanmış JSON planı doldur. Belirsizlik varsa işlem yapmadan soru sor.

Bunu sağlamak için:

1. Model bütün kataloğu değil, aramayla daraltılmış adayları görür.
2. Modelin gördüğü tool sayısı ve parametre alanı küçültülür.
3. Structured output veya grammar-constrained JSON kullanılır.
4. Plan en fazla bir kez biçim/semantik düzeltmesine gönderilir.
5. Geçerli plan oluşmazsa hiçbir analiz tool'u çalıştırılmaz.
6. Büyük veri model bağlamında değil, Python ve DuckDB tarafında kalır.
7. Aynı 8B model planlama ve sonuç anlatımı için ayrı, kısa çağrılarda kullanılabilir.

Parametre sayısı tek başına yeterlilik kanıtı değildir. Tam Qwen sürümü, instruct kalitesi, quantization, Türkçe başarımı, structured output/tool calling desteği, context sınırı ve serving katmanı aynı kabul senaryolarıyla ölçülmelidir.

## Python ne kadar reasoning yapabilir?

### Kısa cevap

Python genel amaçlı, dilsel muhakeme yapmaz. Kendisine verilen algoritmayı, kuralları, hedef fonksiyonunu ve veri yapılarını yürütür. Ancak problem uzayı tanımlıysa Python; milyonlarca adayı tarama, kesin hesap yapma, hipotezleri sınama, dallanma, optimizasyon ve kanıt üretme konusunda LLM'den daha derin, ucuz ve tekrarlanabilir olabilir.

Yeterli veri tek başına reasoning oluşturmaz. Şu dört şeye ihtiyaç vardır:

1. Verinin semantiği ve metadata'sı
2. İzinli analiz operatörleri
3. Hedef veya cevaplanacak soru
4. Sonucun geçerli sayılacağı kontrol kuralları

### Python tarafında uygulanabilecek reasoning türleri

| Tür | Python nasıl yapar? | Projedeki örnek |
|---|---|---|
| Kural tabanlı çıkarım | `if/else`, karar tablosu, rule engine | Haftalık akım faizini katalog politikasına göre aylık ortalamaya dönüştürme |
| İşlem bileşimi | Tipli operatörlerden DAG/workflow kurma | Seç → filtrele → aylığa getir → hizala → reel hale getir → grafikle |
| Arama ve eleme | Adayları tarayıp kısıtlarla eleme | Uygun dönemi, birimi ve kapsamı sağlayan seri adayını bulma |
| İstatistiksel çıkarım | Testler, güven aralıkları, regresyon | Değişkenler arası ilişkiyi ve belirsizliği hesaplama |
| Zaman serisi analizi | Gecikme, rolling pencere, trend, change point | Faiz değişikliğinin kredi bakiyesine gecikmeli eşlik edip etmediğini tarama |
| Optimizasyon | Hedef fonksiyonu ve kısıtlarla arama | En iyi hizalama/gecikme adayını belirlenmiş skorla seçme |
| Doğrulama | Invariant, kapsam ve kalite testleri | 60 ay, duplicate yok, eksik aylar açık, birimler uyumlu |
| Kanıt üretme | Lineage ve hesap adımlarını kaydetme | Sonuç hücresi → işlem → normalized gözlem → raw kaynak |
| Kontrollü dallanma | Veri sonucuna göre bir sonraki adımı seçme | Kapsam yetersizse analizi durdurma veya onaylı arşiv serisine geçme |

Python tarafındaki bu işlemler "script çalıştırmak" ile sınırlı değildir. Tipli bir state machine, operasyon grafiği, arama algoritması veya istatistiksel analiz motoru kurulabilir. Python sonuçlara bakarak kontrollü biçimde dallanabilir; fark, bu dalların geliştirici tarafından tanımlı ve test edilebilir olmasıdır.

### Python'ın kendi başına yapamayacağı şeyler

- Tanımlanmamış bir finansal terimin kullanıcı için ne anlama geldiğini kesin olarak bilmek
- Katalogda olmayan bir seri veya dönüşüm politikasını güvenilir biçimde icat etmek
- Korelasyonu nedensellik olarak yorumlamanın doğru olup olmadığına bağlamsız karar vermek
- Kullanıcının belirsiz veya ima edilen amacını doğal dilden esnek biçimde çıkarmak
- Daha önce hiç kodlanmamış analiz metodunu kendiliğinden güvenli üretim yeteneğine dönüştürmek

Bu sınırda LLM veya kullanıcı devreye girer. Belirsizlik gizlice varsayıma dönüştürülmez.

## Önerilen hibrit planner modeli

Planner yalnızca LLM olmamalıdır:

```text
LLM planner
  → kullanıcı niyetini ve istenen analiz ailesini seçer

Python plan validator
  → seçimin mümkün, izinli ve semantik olarak tutarlı olduğunu kontrol eder

Python plan expander
  → yüksek seviyeli analizi gerekli alt adımlara açar

Python executor
  → hesapları yapar ve kanıtı kaydeder

LLM narrator
  → doğrulanmış bulguları kullanıcı dilinde anlatır
```

LLM'nin yirmi küçük işlemi doğru sırada kurmasını beklemek yerine iki katmanlı operasyon kataloğu kullanılabilir:

- Primitive'ler: `filter_period`, `resample`, `align`, `ratio`, `growth`, `deflate`, `aggregate`, `rank`
- Gözden geçirilmiş recipe'ler: `compare_series`, `analyze_relationship`, `make_real_series`, `detect_change_periods`

Model recipe ve parametreleri seçer. Python recipe'yi primitive DAG'a açar. Bu, küçük model için semantik sıkıştırma sağlar: tek doğru recipe seçimi, çok sayıda deterministik alt adımı tetikler.

## Örnek: geniş ama kontrollü reasoning

Kullanıcı sorusu:

> Konut kredisi faizi artarken konut kredisi bakiyesi reel olarak nasıl değişti; gecikmeli bir ilişki veya kırılma var mı?

LLM planner'ın yapabilecekleri:

1. Konut kredisi bakiyesi, konut kredisi faizi ve uygun TÜFE serisini istemek.
2. `analyze_relationship` ve `make_real_series` recipe'lerini seçmek.
3. Dönem ve istenen çıktıyı belirlemek.
4. "İlişki" sözcüğünün korelasyon mu yoksa nedensel iddia mı olduğu belirsizse açıklama istemek.

Python tarafının yapabilecekleri:

1. Serilerin katalogda ve ilgili snapshot'ta bulunduğunu kontrol etmek.
2. Haftalık faizi onaylı `calendar_month_mean` politikasıyla aylığa getirmek.
3. TÜFE kapsamını ve baz yılını kontrol etmek; onaysız seri köprülemesini reddetmek.
4. Nominal bakiyeyi onaylı formülle reel hale getirmek.
5. Ortak ayları hizalamak ve eksik ayları raporlamak.
6. Seviye ve değişim serilerini ayrı hesaplamak.
7. Tanımlı gecikme aralığında korelasyonları taramak.
8. Yeterli gözlem varsa onaylı change-point yöntemini uygulamak.
9. Sonucun nedensellik kanıtı olmadığı uyarısını eklemek.
10. Her bulguyu kaynak snapshot, seri ve hesap adımlarıyla bağlamak.

Bu akışta Python, LLM'den daha fazla hesap ve veri tabanlı çıkarım yapar. LLM'nin rolü hangi kontrollü analiz ailesinin kullanıcı amacına uyduğunu belirlemektir.

## Hackathon için reasoning kapsamı

Beklenen azami muhakeme seviyesi açıklanmadığı için mimariyi sınırsız otonom agent varsayımına göre kurmak gereksizdir. Katmanlı kapsam daha güvenlidir:

| Seviye | Yetenek | İlk demo durumu |
|---|---|---|
| L0 | Tek seri bulma, filtreleme, tablo/grafik | Zorunlu |
| L1 | Birkaç izinli dönüşümü birleştirme | Zorunlu |
| L2 | Kontrollü keşif: gecikme, anomali, dönem karşılaştırma, ilişki | Demo farklılaştırıcısı |
| L3 | Nedensel hipotez kurma, yöntemi seçme ve alternatif açıklamaları sınama | Bir adet onaylı ve sınırlı recipe ile desteklenecek; serbest metodoloji tasarımı kapsam dışı |

İlk demo çekirdeği L2 olmalıdır. Ancak sunum açıkça `Causality Tool` istediği ve konut örneğini nedensel hipotez sınırına taşıdığı için en az bir kontrollü L3 yolu da hazır olmalıdır. Bu, "sınırsız reasoning" değildir; farklı soruları birleştirebilen, sonuca göre kontrollü dallanan, bir onaylı nedensellik recipe'sini çalıştırabilen ve kanıt üreten bir analiz motorudur. Yeni metodoloji icat eden açık uçlu L3 ilk kapsamın dışındadır.

Başlangıç sınırı önerisi:

- En fazla 3-5 katalog adayı modele verilir.
- Plan yalnızca izinli operator/recipe listesini kullanır.
- Plan DAG'ı için küçük ve açık bir adım sınırı konur.
- En fazla bir model tabanlı plan düzeltme turu yapılır.
- Hiçbir serbest SQL veya Python kodu çalıştırılmaz.
- Veri yetersizliği başarısızlık olarak saklanmaz; yapılandırılmış uyarı olur.
- Grafik ve anlatım aynı sürümlü sonuç tablosundan üretilir.
- Her bulgu kaynak ve hesap iziyle döner.

Sayısal adım sınırı ve zaman aşımı, gerçek Kloudeks modeli ve demo senaryolarıyla yapılacak küçük deneyden sonra kesinleştirilmelidir.

## Süreç boyunca açık tutulacak soru: L3 sorularını nasıl güvenli ve etkileyici çözeriz?

Bu başlık kapanmış bir karar değil, süreç boyunca test edilecek önemli bir mimari sorudur. Yeni bir tool, veri kaynağı, model kararı veya demo özelliği önerildiğinde şu ölçütle yeniden değerlendirilmelidir:

> Bu parça, açık uçlu bir araştırma sorusunu serbest model davranışına bırakmadan; doğrulanabilir, tekrarlanabilir ve sınırları görünen bir sonuca dönüştürüyor mu?

### Üç farklı karmaşıklığı karıştırmamak

Bir kullanıcının sorusu L3 olabilirken LLM'nin görevi L1 veya L2 düzeyinde kalabilir:

1. **Soru karmaşıklığı:** Kullanıcı neden, etki veya alternatif açıklama sorabilir.
2. **Planner karmaşıklığı:** Model yalnızca hipotezi, değişken rollerini ve onaylı recipe'yi seçebilir.
3. **Yürütme karmaşıklığı:** Python çok sayıda tanı, istatistiksel test, sağlamlık kontrolü ve karşılaştırma çalıştırabilir.

Bu ayrım küçük model stratejisinin temelidir. Qwen 8B'den yeni bir ekonometrik yöntem tasarlaması beklenmez. Modelin aşağıdaki gibi sınırlı bir plan üretmesi yeterlidir:

```json
{
  "analysis_family": "causal_hypothesis_screen",
  "outcome": "real_housing_credit_balance",
  "candidate_causes": ["housing_price_index", "housing_loan_rate"],
  "time_window": ["2021-01", "2025-12"],
  "recipe_ref": {
    "script_id": "housing_causal_screen",
    "version": "1.0.0"
  },
  "requested_output": ["table", "chart", "evidence_card"]
}
```

### Sunumun tanımladığı tool yüzeyi

Sunum doğal dilde gelen sorunun ilgili tool'lara yönlendirilmesini istiyor ve altı araç ailesi tanımlıyor:

| Sunumdaki tool | L3 sorusundaki gerçek rolü | Güvenlik sınırı |
|---|---|---|
| Lakehouse Tool | Doğru serileri, birimleri, frekansları ve ortak dönemi bulur; birleştirir | Serbest SQL yerine katalog kimliği ve izinli operasyon kullanır |
| Web Search Tool | Alternatif açıklama, politika olayı ve dış bağlam adayları bulur | Bulunan web metni sayısal veriyle aynı kanıt seviyesinde sayılmaz |
| Web URL Agent Tool | Verilen PDF, Excel, resim veya metinden veri ve iddia çıkarır | Kaynak URL, sayfa/hücre ve çıkarım yöntemi saklanır; çıkarım doğrulanmadan gold veriye girmez |
| Anomali Tool | Sonucu tek bir sıra dışı dönemin sürükleyip sürüklemediğini gösterir | Anomali otomatik olarak hata veya sebep sayılmaz |
| Causality Tool | Tanımlı bir hipotez için onaylı nedensellik taramasını yürütür | Korelasyon veya Granger sonucu yapısal nedensellik kanıtı diye sunulmaz |
| Change Detection Tool | Trend, seviye ve davranış kırılmalarını tarihler | Kırılma ile aynı tarihteki olay kendiliğinden neden kabul edilmez |

Sunumdaki genel akış da yalnız hesap beklemediğini gösterir: veri keşfi ve temini, temizlik ve hizalama, agentic planlama, analiz, doğrulama ve sonuç. Beklenen çıktı kaynak gösterimi, izlenebilirlik ve doğruluk kontrolüyle birlikte rapor, grafik veya tabloya dönüşmelidir. Demo günü lakehouse dışındaki bir URL'den PDF, Excel, resim veya metin içeriği kullanılması da açıkça öngörülmektedir.

### Bizim eklememiz gereken iç tool'lar

Sunumdaki altı başlık ürün yeteneğini anlatır; üretim kalitesinde bir L3 akışı için aşağıdaki iç araçlar ayrıca gereklidir:

| İç tool/katman | Görevi | İlk teknik adaylar |
|---|---|---|
| Semantic Resolver | Stok/akım, nominal/reel, birim, frekans ve seri rolünü çözer | Sürümlü metrik kataloğu + Pydantic sözleşmeleri |
| Alignment Tool | Günlük, haftalık ve aylık serileri onaylı politikayla ortak eksene getirir | DuckDB + Polars/Pandas |
| Assumption Guard | Örneklem, eksik dönem, durağanlık, gecikme ve çoklu test sınırlarını kontrol eder | `statsmodels`, `scipy`, deterministik kurallar |
| Hypothesis Spec Tool | Sonuç, aday neden, kontroller ve zaman penceresini tipli sözleşmeye çevirir | JSON Schema/Pydantic + sınırlı LLM planner |
| Relationship Diagnostics | Seviye/değişim, çapraz korelasyon, gecikme ve regresyon tanıları üretir | `statsmodels`, `scipy` |
| Change-Point Engine | Olası rejim değişikliklerini ve sonuç hassasiyetini tarar | `ruptures`, CUSUM veya onaylı eşdeğer |
| Causal Recipe Runner | Yalnız kayıtlı yöntemi ve izinli parametre aralığını çalıştırır | Önce `statsmodels`; uygun veri ve tasarım varsa daha sonra DoWhy/EconML |
| Robustness Tool | Farklı gecikme, dönüşüm, dönem ve aykırı değer kararlarında sonucun değişip değişmediğini ölçer | Recipe matrisi + aynı executor |
| Evidence Ledger | Her bulguyu veri snapshot'ı, seri, formül, kod sürümü ve testlerle bağlar | `Finding`/`Evidence` sözleşmeleri + artifact manifest |
| Conclusion Calibrator | Sonucu kanıt seviyesine göre dil kalıbına bağlar | Deterministik karar tablosu; LLM yalnız akıcılaştırır |

İlk demo için geniş causal-ML kütüphanelerini kurmak başarı ölçütü değildir. Altmış aylık küçük bir örneklemde onlarca model ve gecikmeyi kontrolsüz taramak, daha sofistike görünen ama daha az güvenilir sonuç üretir. Önce az sayıda açık recipe ve güçlü önkoşul kontrolü gerekir.

### İlk kontrollü L3 recipe ailesi

Konut senaryosu için tek bir recipe aşağıdaki alt adımları açabilir:

```text
housing_causal_screen_v1
  → veri ve semantik uygunluk kontrolü
  → nominal ve reel sonuçları ayırma
  → serileri ortak aylık eksene hizalama
  → seviye ve fark serilerini ayrı inceleme
  → sınırlı gecikme taraması
  → change-point ve anomali duyarlılığı
  → onaylı ilişki/Granger taraması
  → alternatif açıklama ve eksik değişken kaydı
  → sağlamlık özeti
  → kalibre edilmiş hüküm + kanıt kartı
```

Bu recipe'nin olası sonuçları serbest metin yerine sınırlı olmalıdır:

- `not_testable`: veri veya varsayım yetersiz.
- `inconclusive`: testler tutarlı bir yön göstermiyor.
- `weak_association`: ilişki var fakat sağlamlık veya tanımlama zayıf.
- `hypothesis_supported`: onaylı kontroller altında hipotezle tutarlı kanıt var.
- `causal_claim_not_identified`: ilişki bulunsa bile nedensel etki tanımlanamıyor.

`causal_claim_proven` gibi bir durum ilk recipe'de bulunmamalıdır. Kullanıcıya boş bir ret dönmek yerine; neyin hesaplandığı, neyin bulunamadığı ve daha güçlü sonuç için hangi veri veya tasarımın gerektiği anlatılır.

### Demo günü aradan sıyrılma stratejisi

Çoğu ekip doğal dil sorusu, grafik ve akıcı bir LLM özeti gösterebilir. Fark yaratacak taraf yalnızca daha renkli arayüz değil, güvenilir reasoning'in görünür olmasıdır:

1. **Planı görünür kıl:** "Model neyi seçti?" ile "Python neyi hesapladı?" ayrı kartlarda gösterilsin.
2. **Semantik hatayı yakala:** Konut kredisi bakiyesinin stok olduğunu ve yeni kullandırım olmadığını sistem kendisi belirtmeli.
3. **Devam sorusunda state koru:** Enflasyondan arındırma ve KFE ekleme sırasında önceki tablo sütunları ve satırları bozulmamalı; sürümler karşılaştırılabilmeli.
4. **Hipotez ile bulguyu ayır:** "Fiyat artışı sebep olabilir" hipotezi ile testten çıkan bulgu farklı görsel bölümlerde gösterilsin.
5. **Karşı kanıt göster:** En güçlü ilişkiyi seçip sunmak yerine sonucun bozulduğu gecikme, dönem veya dönüşüm varsa açıkça gösterilsin.
6. **Negatif sonucu iyi sun:** Sistem gerekirse "nedensellik kurulamıyor" desin; ancak bunun nedenini ve bir sonraki veri ihtiyacını versin.
7. **Kaynağa geri yürüt:** Bir grafik noktası veya sonuç cümlesinden seri kimliği, raw dosya/URL, dönüşüm ve doğrulama kontrolüne gidilebilsin.
8. **URL sürprizine hazır ol:** Verilen PDF/Excel/resimden çıkarılan dış veri geçici bir kaynak olarak kaydedilip aynı kalite ve kanıt zincirinden geçirilsin.
9. **Canlı sağlamlık testi yap:** Jüri baz ayı, gecikmeyi veya dönemi değiştirince sistem aynı recipe'yi yeniden çalıştırıp hükmün değişip değişmediğini gösterebilsin.
10. **Belirsizlik seviyesini ürün özelliği yap:** Tek bir uydurma güven yüzdesi yerine geçen/kalan kontroller ve sonuç sınıfı gösterilsin.

Önerilen kısa demo hikâyesi:

1. Konut kredisi ve faiz sorusuyla doğru seri/birim/frekans seçimini göster.
2. Devam sorusuyla yalnız kredi tutarını reel hale getir; tablo sürümünü koru.
3. KFE'yi ekle ve "sebep olabilir mi?" sorusunu çalıştır.
4. Ekranda hipotez, varsayım kontrolleri, çalışan recipe, karşı kanıt ve kalibre edilmiş hükmü göster.
5. Jürinin verdiği bir URL'den ek bağlam/veri çıkar; kaynak kaydını ve analize etkisini göster.
6. Bir parametreyi canlı değiştirip sonucun sağlamlığını yeniden hesapla.

Bu akışın ana mesajı "LLM her şeyi düşündü" değil, şudur:

> Sistem soruyu anladı, uygun araştırma protokolünü seçti, hesapları doğrulanabilir araçlarla yaptı, kendi kanıt sınırını bildi ve sonucu yeniden üretilebilir biçimde sundu.

### Tetikte tutulacak açık sorular

Mentor görüşmelerinde ve teknik denemelerde aşağıdaki sorular özellikle kapatılmalıdır:

1. Organizatör `Causality Tool` için ilişki taraması mı, Granger benzeri zaman önceliği mi, yoksa gerçek nedensel etki tahmini mi bekliyor?
2. Demo günü internet erişimi ve URL indirme serbest mi; dosya boyutu, süre ve format sınırları nedir?
3. Jüri yalnız önceden verilen konut akışını mı, görülmemiş seri ve devam sorularını da mı test edecek?
4. Yetersiz veri halinde kalibre edilmiş `inconclusive` sonucu başarılı davranış olarak kabul ediliyor mu?
5. Kullanılan istatistiksel yöntemi açıklamak ve varsayımları göstermek değerlendirme puanına nasıl etki ediyor?
6. Dış kaynaktan çıkarılan bilgi için beklenen kaynak ayrıntısı URL düzeyi mi, sayfa/hücre düzeyi mi?
7. Demo gecikmesi için kabul edilen üst sınır nedir; hangi analizler önceden hazırlanmış snapshot üzerinde çalışabilir?
8. Model ve altyapı kullanımı için çevrimdışı çalışma, donanım, token veya sağlayıcı kısıtı var mı?

Bu soruların yanıtları geldikçe L3 kapsamı, recipe sayısı ve demo akışı yeniden açılmalıdır.

## LangGraph mimari yaklaşımı: kontrol düzlemi, domain çekirdeği değil

LangGraph'ın Project-Peanottsmor için asıl değeri yeni bir analiz yöntemi veya daha güçlü bir LLM sağlaması değildir. Değeri; state, node, edge, checkpoint, interrupt ve hata yönlendirme mekanizmalarıyla uzun ve çok adımlı analitik süreci açık bir programa dönüştürmesidir.

Merkez ilke:

> LangGraph sırada hangi adımın çalışacağını, nerede durulacağını ve hangi state'in korunacağını yönetebilir. Doğru serinin, dönüşümün, sorgunun, metodun ve kanıt seviyesinin ne olduğuna bizim domain kodumuz karar verir.

DeepAgents, LangGraph üzerinde kurulmuş daha yüksek seviyeli ve daha fazla davranışı önceden seçilmiş bir agent paketidir. DeepAgents'te projeye uymayan serbest SQL, LLM checker veya açık uçlu tool loop desenlerini almadan ham LangGraph kullanılabilir. LangGraph kullanımı LangChain tool'larını, LangSmith'i veya DeepAgents'i zorunlu hale getirmemelidir.

### Önerilen katmanlaşma

```text
Kullanıcı / arayüz
        ↓
LangGraph kontrol düzlemi
  state + node + edge + checkpoint + interrupt
        ↓
Project-Peanottsmor domain servisleri
  ├─ SeriesResolver
  ├─ PlanValidator
  ├─ AnalysisCompiler
  ├─ SafeQueryExecutor
  ├─ CausalityValidator
  ├─ EvidenceBuilder
  └─ ConclusionCalibrator
        ↓
DuckDB + Parquet + resmî ve dış kaynaklar
```

Graph state'i büyük tablo veya prompt metni deposu olmamalıdır. Aşağıdaki gibi ham, tipli ve küçük referanslar taşımalıdır:

- `session_id` ve `thread_id`
- Orijinal kullanıcı sorusu ve açıklığa kavuşturulmuş niyet
- `AnalysisPlan`
- Aktif `artifact_id` ve `table_version`
- Katalog ve veri snapshot sürümleri
- Validation/quality raporları
- `Finding` ve `Evidence` kimlikleri
- Uyarı, hata ve bekleyen kullanıcı kararı
- Graph/node sürümü ve yürütme metadatası

Asıl tablolar Parquet/DuckDB tarafında, belge içerikleri kaynak/artifact deposunda kalır. Checkpoint yalnızca bunların kimliklerini ve süreç durumunu saklar.

### Örnek graph sınırı

```text
load_session
  → resolve_candidates
  → llm_plan
  → validate_plan
      ├─ clarification_required → interrupt_user
      ├─ rejected               → bounded_failure
      └─ approved               → expand_recipe
                                      ↓
                                   execute
                                      ↓
                                quality_checks
                                  ├─ failed → bounded_failure
                                  └─ passed → build_evidence
                                                  ↓
                                               narrate
```

LLM yalnızca `llm_plan` ve gerekirse `narrate` node'larında bulunabilir. Diğer node'lar normal Python fonksiyonlarıdır. Böylece graph'ın agentic olması her adımın model tarafından belirlenmesi anlamına gelmez.

### Doğru BDDK/EVDS serisi için ek çözüm

LangGraph seri seçmez; bizim `SeriesResolver` ve `SemanticValidator` servislerimizi çağırır:

1. Deterministik arama kullanıcı sorusundan katalog adaylarını bulur.
2. Qwen 8B yalnızca 3-5 aday arasından seçim önerir.
3. Validator kaynak, seri kimliği, stok/akım, nominal/reel, birim, frekans, kapsam, tarih, baz yıl ve revizyon metadata'sını kontrol eder.
4. Model katalogda olmayan seri oluşturamaz.
5. Geçerli tek seçim yoksa graph `interrupt_user` dalında açıklama ister.

Örneğin kullanıcı "verilen yeni konut kredileri" derken seçilen BDDK serisi mevcut kredi stokunu gösteriyorsa plan çalıştırılmaz. Bu karar prompt talimatıyla değil domain validator ile uygulanır.

### Nedensellik yöntemi için ek çözüm

LLM'nin serbest yöntem tasarlaması yerine sürümlü bir `CausalRecipeRegistry` tutulmalıdır:

| Recipe | Asgari önkoşul |
|---|---|
| `lagged_association` | Ortak zaman ekseni ve yeterli gözlem |
| `granger_screen` | Durağanlık/dönüşüm kontrolü, sınırlı gecikme ve yeterli örneklem |
| `interrupted_time_series` | Tarihi bilinen dış müdahale ve yeterli öncesi/sonrası dönem |
| `difference_in_differences` | Müdahale/kontrol grubu ve paralel trend incelemesi |
| `event_study` | Açık olay tarihi ve uygun karşılaştırma penceresi |

Qwen hipotezi, değişken rollerini ve bir recipe adayını seçer. `CausalityValidator`; örneklem, durağanlık, zaman sırası, gecikme, ortak trend, eksik kontrol değişkenleri ve çoklu test riskini kodla kontrol eder. LangGraph bu rapora göre `run_recipe`, `interrupt_user` veya `inconclusive` dalına gider.

Bu yaklaşımda LangGraph metodun doğruluğunu garanti etmez; bizim doğrulayıcımızın sonucunu güvenli ve izlenebilir bir akışa dönüştürür.

### Güvenli SQL için ek çözüm

Tercih edilen yol serbest SQL'i güvenli hale getirmeye çalışmak değil, modelin hiç SQL üretmemesidir:

```text
LLM → tipli AnalysisPlan
Python → yapısal ve semantik validation
Python → izinli primitive/recipe DAG'ı
Python → kontrollü SQL compiler
DuckDB → read-only execution
```

Serbest SQL zorunlu hale gelirse tek başına checker veya prompt yeterli değildir. Savunma katmanları birlikte uygulanmalıdır:

- SQL AST parse ve allowlist; örneğin `sqlglot`
- Yalnız izinli statement, fonksiyon, view ve kolonlar
- Identifier'ların katalog allowlist'inden oluşturulması
- Değerler için parameter binding
- Read-only veritabanı kullanıcısı/bağlantısı
- `ATTACH`, `COPY`, `INSTALL`, dosya ve ağ erişiminin kapatılması
- Satır, süre, bellek ve sorgu karmaşıklığı sınırları
- Gerekirse ayrı kısıtlı alt süreç
- Çalıştırılan plan ve sorgunun evidence kaydına eklenmesi

AST kontrolü tek başına güvenlik sınırı değildir. Esas sınır kontrollü compiler, veritabanı yetkileri ve kısıtlı yürütme ortamıdır.

### Framework bağımlılığını azaltma kuralları

1. Domain mantığı saf Python servisleri olarak graph dışında kalır.
2. Graph node'ları bu servisleri çağıran ince adaptörler olur.
3. `AnalysisPlan`, `ToolResult`, `Finding` ve `Evidence` sözleşmeleri projeye ait kalır.
4. Domain nesneleri LangGraph message sınıflarına bağlanmaz.
5. `Command`, `interrupt`, checkpoint ve routing kodu ayrı bir orchestration adapter modülünde tutulur.
6. Her domain servisi graph olmadan birim test edilebilir.
7. Node'lar idempotent tasarlanır; resume sırasında tekrar çalışma yan etki üretmez.
8. Döngü, retry, paralellik ve adım sınırları proje konfigürasyonundan gelir.
9. LangSmith veya yönetilen deployment kullanımı ayrı ve isteğe bağlı bir karardır.
10. Framework değişse bile veri, analitik recipe, validator ve kanıt kodu korunur.

Bu kurallarla LangGraph kaldırıldığında yalnız orchestration kabuğu yeniden yazılır; domain çekirdeği ve analitik doğruluk yatırımı kaybedilmez.

### Spike ile doğrulanmış kabul kararı ve kullanım sınırı

LangGraph'ın çekirdek graph runtime'ı orkestrasyon katmanı olarak kullanılacaktır. Bu karar 14 Eylül 2026'da [Q20 interrupt→process restart→resume spike'ı](analysis/ORCHESTRATION_ACCEPTANCE.md) ile doğrulandı; `langgraph==1.2.11`, `langgraph-checkpoint==4.2.0` ve `langgraph-checkpoint-sqlite==3.1.1` pinlendi. Mevcut `orchestration/phases.py` tam bir orchestrator değildir; izinli araçları, geçişleri ve tamamlanma koşullarını tanımlayan domain politikasıdır. Checkpoint, resume, interrupt, conditional routing ve node yürütme altyapısını ayrıca özel kodla kurmak yerine LangGraph üstlenir.

Spike'ta ilk process interrupt'ta tamamen kapandı; ikinci process aynı SQLite dosyası ve `thread_id=run_id` ile `Command(resume=...)` kullanarak aynı `session_id`, aktif artifact, pending clarification ve revision state'ini sürdürdü. Üçüncü process terminal checkpoint'i okudu. Interrupt içeren node resume'da baştan çalıştığı için interrupt öncesinde yan etki yapılmaması gerektiği de gözlendi.

LangGraph domain idempotency journal'ı değildir. `command_id`, expected revision, session→pending run/aktif artifact pointer'ı, execution fingerprint ve completion policy proje kodunda kalır. Checkpointer'ın terminal resume'u no-op yapması kullanıcı komutunun audit/rejection sözleşmesinin yerine geçmez. Ayrıntı ve tekrar komutları L3 planında ve spike raporundadır.

Projede kullanılacak yüzey bilinçli olarak dardır:

- `StateGraph` ve tipli, küçük graph state
- Normal Python fonksiyonlarından oluşan node'lar
- Conditional edge ve sınırlı yeniden planlama döngüsü
- Kullanıcıdan açıklama gerektiğinde `interrupt`
- Süreç devamlılığı için checkpointer
- Gözlemlenebilirlik için node/run metadata'sı

DeepAgents, hazır ve açık uçlu agent döngüleri, serbest tool seçimi, LangSmith ve yönetilen deployment bu kararın parçası değildir. Kısıt LangGraph kütüphanesine uygulanmış yapay bir engel değildir; graph'ın hangi node ve edge'lerden oluşacağını bizim önceden belirlememiz, modelin yalnız izin verilen kararlarda rol alması ve her tool çağrısının mevcut Python politikalarından geçmesi anlamına gelir.

İlk uygulama tek konut dikey diliminde yapılır ve şu kabul ölçütleriyle doğrulanır:

- Devam sorusu ve tablo sürümü checkpoint sonrası doğru korunur.
- Süreç yeniden başlatıldığında kaldığı yerden güvenli devam eder.
- Belirsizlik ve L3 yetersizlik durumları doğru dala gider.
- Node trace'i demo sırasında anlaşılır biçimde gösterilebilir.
- Graph adapter'ı ince kalır; domain mantığı node'ların içine taşınmaz.

Mimari sonuç:

> LangGraph bizim beynimiz, semantik katmanımız veya analitik motorumuz değildir. Kendi kurallarımızı, doğrulayıcılarımızı ve araçlarımızı bağladığımız; durabilen, devam edebilen, dallanabilen ve kanıt bırakabilen yürütme omurgasıdır.

Kaynaklar:

- [LangGraph GitHub deposu](https://github.com/langchain-ai/langgraph)
- [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [Time travel](https://docs.langchain.com/oss/python/langgraph/use-time-travel)

## DB-GPT tersine mühendisliği: alınacak implementasyon desenleri ve sınırlar

Bu bölüm, `eosphoros-ai/DB-GPT` deposunun `main` dalındaki `04559f9` commit'i
(8 Eylül 2026) üzerinden yapılan kaynak kod incelemesinin sonucudur. DB-GPT artık
yalnızca bir Text-to-SQL örneği değildir; veritabanı, dosya, bilgi tabanı, SQL,
Python, yeniden kullanılabilir skill, agent, workflow ve rapor üretimini aynı
üründe birleştiren genel amaçlı bir agentic data workbench'tir.

DB-GPT'yi bütün olarak kopyalamak hedef değildir. Repo, geniş ürün vizyonu ve
olgunlaşmış bazı altyapı desenleri açısından referanstır. Analitik doğruluk,
seri semantiği, yöntem seçimi ve güvenlik sınırları Project-Peanottsmor'a ait
kalmalıdır.

### Repoda birlikte yaşayan üç yürütme yaklaşımı

1. **Klasik Text-to-SQL scene:** Soruya yakın şemalar vector search ile bulunur,
   LLM SQL ve gösterim tipini üretir, connector sorguyu gerçek veritabanında
   çalıştırır.
2. **ReAct agent:** LLM her turda bir sonraki tool'u ve argümanlarını seçer;
   observation belleğe yazılır ve agent devam, retry veya terminate kararı verir.
3. **AWEL workflow:** Map, branch, join, reduce, trigger ve streaming operator'ları
   önceden tanımlanmış bir DAG üzerinde deterministik olarak bağlar.

Bu üç yaklaşımın aynı repoda bulunması öğreticidir fakat bizim küçük demo ürünümüz
için gereksiz mimari yüzey yaratır. Tek bir domain çekirdeği ve değiştirilebilir,
ince bir orchestration adapter'ı tercih edilmelidir.

### DB-GPT'deki gerçek sorumluluk dağılımı

| Sorumluluk | DB-GPT'de yapan | Bizde olması gereken |
|---|---|---|
| Kullanıcı niyetini yorumlama | LLM | Qwen planner |
| Sonraki adımı seçme | ReAct LLM veya AWEL graph | Sınırlı state machine/graph |
| SQL yazma | Çoğu akışta LLM | Kontrollü compiler |
| SQL çalıştırma | Seçili datasource connector | Read-only DuckDB executor |
| Şema çıkarma | Connector + DB summary kodu | Series catalog/indexer |
| İlgili şemayı daraltma | Table/field vector retrieval | Metadata filtreli hybrid resolver |
| İstatistik ve oran hesabı | Python/tool/skill scripti | Sürümlü primitive ve recipe |
| Doğrulama | Hook'lar ve sınırlı runtime kontrolleri | Zorunlu domain validator'ları |
| Büyük sonuçları yönetme | Artifact/persisted output + preview | Typed artifact + context budget |
| Raporlama | LLM metni + chart/HTML template | Evidence-first narrator + template |

SQL, LLM içinde çalışmaz. Model yalnızca SQL metni üretir; sorgu seçilmiş
connector aracılığıyla gerçek veritabanında çalışır. Bu ayrım güvenlik ve
izlenebilirlik tasarımında açık tutulmalıdır.

### Alınacak en değerli desen: skill/recipe paketi

DB-GPT'nin CSV ve finansal rapor skill'lerinde en doğru sorumluluk ayrımı şudur:

```text
Sabit Python scripti → veri çıkarma, ölçme ve hesaplama
Skill talimatı       → yöntem ve adım sırası
LLM                  → sınırlı yorum ve açıklama alanları
Sabit template       → grafik ve rapor sunumu
```

Bu desen, küçük model hedefimiz ve kontrollü L3 yaklaşımımızla serbest SQL/code
agent'tan çok daha uyumludur. Project-Peanottsmor recipe paketi aşağıdaki gibi
organizasyon gösterebilir:

```text
recipes/
  housing_credit_diagnostics/
    recipe.yaml
    methodology.md
    caveats.md
    transforms.py
    validators.py
    report_schema.py
    tests/
```

Her recipe şunları açıkça tanımlamalıdır:

- kabul ettiği soru/intent ailesi;
- gerekli seri rolleri ve metadata koşulları;
- uygulanacak dönüşüm ve test sırası;
- asgari gözlem ve frekans koşulları;
- izinli parametre aralıkları;
- üretilebilecek bulgu ve kanıt seviyeleri;
- hangi durumda `inconclusive` veya kullanıcıya soru sonucu vereceği;
- sürüm, test fixture'ı ve beklenen evidence şeması.

LLM recipe içine yeni Python veya SQL enjekte etmemelidir. Yalnızca kayıtlı recipe,
seri rolleri ve izinli parametreleri seçebilmelidir.

### Typed tool sözleşmesi

DB-GPT'nin `BaseTool`/`FunctionTool` yapısı, Python fonksiyonlarını açıklama ve
tipli parametre şemasıyla modele açar. Biz bu fikri daha sıkı uygulamalıyız:

```python
class ToolRequest(BaseModel):
    tool_name: Literal[
        "lakehouse", "web_search", "web_url",
        "anomaly", "causality", "change_detection"
    ]
    arguments: dict
    plan_step_id: str

class ToolResult(BaseModel):
    status: Literal["ok", "invalid", "inconclusive", "error"]
    artifact_ids: list[str]
    summary: dict
    evidence_ids: list[str]
    warnings_tr: list[str]
    retryable: bool = False

class ScriptResult(BaseModel):
    script_ref: ScriptRef  # exact script_id + version
    status: Literal["ok", "invalid", "inconclusive", "error"]
    artifact_ids: list[str]
    evidence_ids: list[str]
```

Uygulama kuralları:

1. Her public tool ve iç scriptin Pydantic input ve output şeması bulunur.
2. Public tool `ToolResult`, iç script exact `ScriptRef` taşıyan `ScriptResult` döndürür.
3. Modelin ürettiği argümanlar yürütmeden önce parse ve validate edilir.
4. Identifier ve enum değerleri server tarafındaki allowlist'ten gelir.
5. Tool sonucu hesaplanan değerle birlikte kaynak ve dönüşüm kanıtı taşır.
6. Retry yalnızca `retryable` hata sınıfları için ve sınırlı sayıda yapılır.
7. Tool'lar mümkün olduğunca saf, idempotent ve graph dışında test edilebilir olur.

### Schema retrieval dersini seri kataloğuna uyarlama

DB-GPT tablo adı, kolon adı/tipi, yorumlar ve indeksleri özetleyerek tablo ve alan
seviyesinde vector index kurar. Kullanıcı sorusuna göre yalnız top-k şemayı prompt'a
getirir. Bu, context maliyetini düşürür; fakat top-k sonuç tüm veritabanının eksiksiz
görünümü değildir.

BDDK/EVDS tarafında salt embedding yeterli değildir. Önerilen çözüm:

1. Kaynak, kurum, frekans, birim, stok/akım, nominal/reel ve tarih kapsamıyla
   deterministik filtreleme.
2. Kalan adaylarda lexical/BM25 ve embedding retrieval.
3. Alias, seri açıklaması ve kurum terminolojisiyle reranking.
4. Qwen'e yalnız 3-5 geçerli aday gösterme.
5. Seçimin ardından `SemanticValidator` ile metadata uyumu.
6. Eşsiz ve güvenli seçim yoksa execution yerine açıklama isteme.

Model katalogda olmayan bir `series_id` oluşturamaz. Top-k adaylar kullanılarak
"kurumdaki bütün seriler" gibi global metadata soruları cevaplanamaz.

### Küçük model için context ve artifact yönetimi

DB-GPT büyük tool sonuçlarını diske yazar, context'e preview ve dosya referansı
koyar; tek sonuç ve bir turdaki toplam sonuç için ayrı bütçe uygular. Bütçeyi
model context penceresine göre küçültmesi doğrudan alınması gereken bir desendir.

Bizde:

- gerçek dosya yolları yerine opaque `artifact_id` kullanılmalı;
- Qwen'e satırların tamamı değil schema, özet, uyarı ve küçük örnek gösterilmeli;
- tablo dilimleme ayrı ve izinli bir `inspect_artifact` tool'u olmalı;
- aynı veri her turda yeniden prompt'a taşınmamalı;
- conversation state yalnız artifact sürümlerine referans vermeli;
- tool başına, tur başına ve konuşma başına context bütçesi bulunmalı;
- kullanıcıya gösterilen tablo ile model observation'ı farklı boyutlarda olabilir.

### Execution-based evaluation

DB-GPT benchmark katmanı yalnız üretilen SQL metnini karşılaştırmakla yetinmez;
SQL'i çalıştırıp elde edilen sonucu beklenen sonuçla karşılaştırabilen exact/contain
ve ordered/unordered stratejileri içerir. Bizim eval setimiz SQL odaklı değil,
pipeline katmanlarına ayrılmış olmalıdır:

| Metrik | Ölçülen şey |
|---|---|
| Intent accuracy | Soru doğru analiz ailesine gitti mi? |
| Resolver top-1/top-k | Doğru BDDK/EVDS serisi bulundu mu? |
| Plan validity | `AnalysisPlan` şema ve policy kontrolünden geçti mi? |
| Execution success | Derlenen recipe deterministik çalıştı mı? |
| Numeric match | Sayısal sonuç beklenen değer/tolerans içinde mi? |
| Evidence completeness | Seri, dönem, dönüşüm, yöntem ve uyarılar kayıtlı mı? |
| Safety rejection | Zararlı/geçersiz plan çalıştırılmadan reddedildi mi? |
| Inconclusive calibration | Kanıt yetersizken sistem durabildi mi? |
| Follow-up consistency | Aktif artifact ve seri bağlamı korundu mu? |
| Cost/latency | Demo bütçesi içinde mi? |

Model kalitesi, yalnız final cevabın akıcılığıyla veya SQL exact-match ile
ölçülmemelidir.

### Kopyalanmaması gereken güvenlik ve doğruluk desenleri

#### SQL

DB-GPT'nin yeni `sql_query` tool'u, sorgunun `INSERT`, `UPDATE`, `DROP` gibi
yasaklı kelimelerle başlayıp başlamadığına bakar. Bu kontrol tek statement,
CTE içindeki yazma işlemleri, dialect özellikleri veya `SELECT ...; DROP ...`
gibi durumları tek başına güvenli biçimde kapsamaz. Alt connector ayrıca genel
amaçlı olduğu için DML ve DDL çalıştırabilir.

Karar:

- Model SQL üretmemelidir; `AnalysisPlan` kontrollü compiler'a verilmelidir.
- Serbest SQL gerekirse AST allowlist, tek statement, read-only credential,
  query timeout, satır/maliyet sınırı ve ayrı yürütme ortamı birlikte zorunludur.
- "Prompt'ta yalnız SELECT yaz" veya string prefix checker güvenlik sınırı değildir.

#### Python, shell ve skill scriptleri

DB-GPT'de container runtime soyutlaması ve güvenli biçimde local fallback'i kapatan
bir factory bulunmasına rağmen ana uygulamadaki bazı yollar doğrudan host Python
subprocess'i veya `LocalRuntime` kullanır. Skill scriptleri de host environment'ını
devralan subprocess'lerde çalışabilir.

Karar:

- Arbitrary Python ve shell demo tool yüzeyine eklenmez.
- Yalnız repository içinde sürümlenen ve allowlist'te bulunan recipe fonksiyonları
  çalıştırılır.
- Kullanıcı girdileri code string interpolation ile kaynak koda yazılmaz.
- Dosya yolları child process'e environment/handle ile geçse bile opaque ID,
  containment ve allowlist doğrulaması yapılır.
- İleride dinamik kod gerekiyorsa network kapalı, read-only mount'lu, secretsiz,
  CPU/bellek/süre sınırlı disposable container zorunludur.
- Bir sandbox paketinin repoda bulunması, her execution yolunun sandbox olduğu
  anlamına gelmez; gerçek call path test edilmelidir.

#### Review, correctness ve planning

DB-GPT temel agent'ındaki `review()` ve `correctness_check()` varsayılan olarak
başarılı döner. `verify()` ağırlıkla action'ın çalışıp çalışmadığını ve çıktının
boş olup olmadığını kontrol eder. Planning agent'ta plan state alanları olsa da
planı parse edip saklama bölümü genişletilmeye bırakılmıştır.

Karar:

- Bir framework'te `verify`, `review` veya `planner` isimli sınıf bulunması gerçek
  analitik doğruluğun kanıtı değildir.
- Validator her recipe için somut, test edilen domain koşulları uygular.
- `SQL çalıştı`, `kod exit 0 döndü` veya `grafik üretildi` başarı kriteri değildir.
- Plan state'i prompt belleğinde değil tipli ve kalıcı uygulama state'inde tutulur.
- 20-30 turluk açık ReAct yerine sınırlı adım bütçesi ve açık terminal durumları
  kullanılır.

### Paralel agent kullanım sınırı

DB-GPT paralel sub-agent'lara ayrı conversation id, memory ve çalışma alanı verip
read-only connector tool'larını paylaşır. Bu, gerçek bağımsız alt problemler için
öğreticidir. Ancak Project-Peanottsmor demosunda varsayılan çözüm olmamalıdır.

- Paralel veri indirme ve deterministik hesaplar normal Python task'larıyla yapılır.
- Aynı veri üzerinde üç agent'ın tekrar reasoning yapması maliyet ve tutarsızlık
  üretir.
- Sub-agent ancak birbirinden gerçekten bağımsız, sonuçları sonradan typed biçimde
  birleştirilebilen araştırma görevlerinde değerlendirilir.
- Alt agent ana konuşmanın bütün bağlamını varsayamaz; görev tanımı self-contained
  olmalı ve artifact paylaşımı açık yapılmalıdır.

### Project-Peanottsmor için ince hedef mimari

```text
Kullanıcı
   ↓
Qwen 8B: Intent + tipli AnalysisPlan
   ↓
SeriesResolver: metadata filtre + hybrid retrieval
   ↓
PlanValidator: semantik + policy + yöntem önkoşulları
   ↓
RecipeRegistry: sürümlü ve izinli analiz DAG'ı
   ↓
Compiler/Runner: DuckDB + saf Python/statistical primitives
   ↓
ResultValidator: sayısal, veri kalitesi ve yöntem kontrolleri
   ↓
EvidenceStore: series/version/transform/method/artifact zinciri
   ↓
Qwen narrator + sabit chart/report template
```

DB-GPT'nin güçlü model ihtiyacının temel nedeni veri analizi için zorunlu olarak
çok büyük model gerekmesi değil; modele geniş tool yüzeyi, serbest SQL, serbest
Python, uzun ReAct döngüsü, hata onarımı, planlama ve raporlama görevlerinin aynı
anda verilmesidir. Project-Peanottsmor bu karar yüzeyini daraltarak Qwen 8B'nin
görevini "her şeyi üretmek"ten "geçerli seçeneklerden birini seçmek ve kanıtı
anlatmak" seviyesine indirmelidir.

### Uygulama ve code review kontrol listesi

Yeni bir agent, tool, recipe veya orchestration değişikliği değerlendirilirken:

- [ ] Bu karar gerçekten LLM muhakemesi mi gerektiriyor, yoksa Python kuralı mı?
- [ ] Model serbest identifier, seri kodu, SQL, Python veya dosya yolu üretebiliyor mu?
- [ ] Input ve output tipli, sürümlü ve validate edilebilir mi?
- [ ] Tool yalnız izinli veri ve operation yüzeyine erişebiliyor mu?
- [ ] Read-only ve resource limitleri prompt dışında uygulanıyor mu?
- [ ] Veri semantiği; stok/akım, birim, frekans, nominal/reel ve dönem açısından
      doğrulanıyor mu?
- [ ] Yöntem önkoşulları kodla kontrol ediliyor mu?
- [ ] Başarı yalnız process exit/SQL execution değil, beklenen domain sonucuyla
      ölçülüyor mu?
- [ ] Her bulgu series id, veri sürümü, dönüşüm ve yöntem evidence'ına bağlanıyor mu?
- [ ] Belirsizlikte `inconclusive` veya kullanıcıya soru yolu var mı?
- [ ] Retry ve toplam adım bütçesi sınırlı mı?
- [ ] Büyük sonuçlar context'e gömülmek yerine artifact olarak saklanıyor mu?
- [ ] Kod graph/framework olmadan birim test edilebilir mi?
- [ ] Framework kaldırıldığında domain mantığı korunuyor mu?
- [ ] Aynı kabul senaryosu Qwen 8B ve mock planner ile çalıştırılabiliyor mu?

Kaynaklar:

- [DB-GPT GitHub deposu](https://github.com/eosphoros-ai/DB-GPT)
- [DB-GPT agent mimarisi](https://github.com/eosphoros-ai/DB-GPT/blob/main/docs/docs/getting-started/concepts/agents.md)
- [AWEL açıklaması](https://github.com/eosphoros-ai/DB-GPT/blob/main/docs/docs/awel/awel.md)
- [CSV data analysis skill](https://github.com/eosphoros-ai/DB-GPT/blob/main/skills/csv-data-analysis/SKILL.md)

## DataFoundry/DataLink tersine mühendisliği: yeni mimari ayrıntılar

Bu bölüm `datagallery-ai/dataagent` deposunun `datafoundry` dalındaki
`5cf7d36` commit'i üzerinden yapılan kaynak kod incelemesine dayanır. Repo URL'si
`dataagent` olsa da ana ürünün güncel adı DataFoundry'dir; repo içindeki DataLink
ise ayrı bir semantic data-map servisidir.

Bu repodan alınacak ders, bir kez daha "tool'ları tiple" veya "SQL'i read-only
yap" demek değildir. DeepAgents agent/tool döngüsünü, LangGraph kontrol akışını,
DB-GPT geniş platform ve recipe yüzeyini gösterdi. DataFoundry'nin farklı ve
değerli katkısı şudur:

> Bir analitik görevin ne zaman ilerleyebileceği, hangi iddianın tamamlandığı ve
> final cevabın kabul edilip edilmeyeceği prompt'a değil, uygulama tarafındaki
> yürütülebilir protokole verilebilir.

### 1. Completion yetkisi LLM'den alınabilir

DataFoundry'nin `data-analysis` protokolü aşağıdaki fazları kod olarak tanımlar:

```text
scope
  → semantic_grounding
  → query_planning
  → execution
  → validation
  → synthesis
```

Her fazın izinli action listesi ve bir sonraki faza geçiş koşulu vardır. Model
"bitti" dese bile runtime ancak schema, semantic grounding, contract, plan,
validation, execution ve evidence koşullarının tamamı sağlanırsa `completed`
döndürür. Eksik durumda hangi recovery action'ın gerekli olduğunu hesaplar.

Project-Peanottsmor'da bunun karşılığı:

```text
classify
  → series_grounding
  → method_grounding
  → plan_validation
  → recipe_execution
  → result_verification
  → evidence_binding
  → synthesis
```

Final cevap üretme yetkisi aşağıdaki invariant'lara bağlanmalıdır:

- Her zorunlu kullanıcı gereksinimi `verified` veya açıkça `inconclusive` olmalı.
- Kullanılan her seri katalogda var olmalı ve metadata revizyonu sabitlenmeli.
- Recipe ve parametreleri validator'dan geçmiş olmalı.
- Zorunlu yöntem varsayımlarının sonucu kayıtlı olmalı.
- Her sayısal claim bir `VerifiedValue` ve `EvidenceBinding` ile eşleşmeli.
- `failed` veya `inconclusive` bulgu, anlatıcı tarafından başarıya çevrilememeli.

Bu yaklaşımda `final_answer` normal bir serbest metin adımı değil, protokolün
izin verdiği terminal action'dır.

### 2. Tool varlığı ile kullanım yetkisi ayrı kavramlardır

DataFoundry tool şemasını run boyunca sabit tutarken aktif protokol ve faza göre
tool'ları `available` veya `protocol-disabled` yapar. Ayrıca `inspect_schema`
sonucunda üretilen run-local `schema_id`, sorgu çalıştırmak için capability token
gibi kullanılır. Yani model datasource kimliğini bilse bile o run'da schema
incelemeden query çalıştıramaz.

Bizde benzer token'lar gerçek güvenlik ve sıralama garantisi sağlayabilir:

```text
SeriesResolutionRef
  series_ids
  catalog_revision
  semantic_checks_hash
  expires_at / run_id

ValidatedPlanRef
  plan_hash
  recipe_version
  policy_version
  resolution_ref

ExecutionRef
  validated_plan_ref
  input_artifact_versions
```

`run_recipe` ham `series_id` veya modelin tekrar yazdığı planı değil,
server'ın verdiği `ValidatedPlanRef` almalıdır. Böylece validate edilen plan ile
çalıştırılan plan arasında TOCTOU/değiştirme boşluğu kalmaz.

### 3. Requirement, assertion, verified value ve claim ayrı tutulmalıdır

DataFoundry kullanıcı talebini doğrudan SQL'e çevirmek yerine dört farklı nesneye
ayırır:

```text
AnalysisRequirement
  kullanıcının cevaplanmasını istediği şey

AnalysisAssertion
  gereksinimin test edilebilir kabul kriteri

VerifiedValue
  deterministik kontrol sonucu kullanılmasına izin verilen değer

ReportedClaim
  anlatıcının evidence'a bağlı final iddiası
```

Bu ayrım bizim mevcut `Finding`/`Evidence` modelimizi daha kesin hale getirir.
Bir SQL'in veya recipe'nin başarıyla çalışması, kullanıcı gereksiniminin
karşılandığı anlamına gelmez. Gereksinim ancak zorunlu assertion'lar geçtiğinde
ve ilgili evidence bağlandığında tamamlanır.

Konut kredisi örneğinde:

```text
Requirement R1
  "Politika faizi konut kredisi büyümesini etkiledi mi?"

Assertions
  A1: Doğru faiz ve kredi serileri seçildi.
  A2: Frekans ve zaman aralığı uyumlu.
  A3: Durağanlık/transform koşulları sağlandı.
  A4: Lag seçimi kayıtlı kriterle yapıldı.
  A5: Seçilen testin p-value ve effect estimate'i artifact'ta var.
  A6: Yöntemin desteklemediği nedensellik dili kullanılmadı.

VerifiedValues
  selected_lag=2
  p_value=0.031
  effect_estimate=-0.84

ReportedClaim
  "Seçilen spesifikasyonda iki gecikmede istatistiksel öngörü bilgisi var; bu
  sonuç tek başına yapısal nedensellik kanıtı değildir."
```

LLM final claim'de `0.031` yerine `0.01` yazarsa claim commit edilmemelidir.
Metindeki sayılar, isim ve toleransla `VerifiedValue` kaydına eşlenmelidir.

### 4. Validation ve evidence adımları LLM'in hatırlamasına bırakılmamalıdır

DataFoundry'de SQL başarıyla döndüğünde runtime otomatik olarak result validation
ve evidence binding action'larını çalıştırır. Modelin "şimdi checker'ı
çağırmalıyım" diye hatırlaması gerekmez.

Bizim recipe runner'ımızda aynı desen uygulanmalıdır:

```text
execute_recipe(validated_plan_ref)
  → persist raw result
  → run structural checks
  → run data-quality checks
  → run method-specific checks
  → extract verified values
  → bind evidence
  → emit one governed observation
```

Bu zincir tek transaction/iş akışı olarak ele alınmalı; aradaki adımlar agent'a
opsiyonel tool olarak verilmemelidir. Retry yeni bir `ExecutionAttempt` yaratmalı,
önceki attempt'i sessizce ezmemelidir.

### 5. Semantic katmanın sonucu ikili doğru/yanlış değil, dereceli güvendir

DataFoundry semantic resolution için `authoritative`, `verified`, `inferred` ve
`unknown` trust seviyeleri taşır. Canlı DataLink erişilemezse cached snapshot'a,
o da yoksa fiziksel schema'ya döner; fakat fallback ile tamamlanan run'ı
`completed` yerine `degraded` olarak işaretleyebilir.

BDDK/EVDS resolver için önerilen trust modeli:

| Seviye | Kaynak | Kullanım |
|---|---|---|
| `authoritative` | Kurum seri kodu + bizim onaylı metadata kaydımız | Otomatik execution |
| `verified` | Kurum metadata'sından deterministik eşleştirme | Validator geçerse execution |
| `inferred` | Embedding/alias/LLM ile bulunan aday | Onay veya ek kontrol gerekir |
| `unknown` | Yeterli eşleşme yok | Execution yok |

Fallback gizlenmemeli; `semantic_mode`, `catalog_revision`, uyarı ve aday skorları
run evidence'ında kalmalıdır. Semantic confidence metodolojik confidence ile
karıştırılmamalıdır: doğru seriyi seçtiğimizden emin olmak, nedensellik
iddiasından emin olmak değildir.

### 6. Context bir mesaj yığını değil, derlenen ve denetlenebilen artifact'tır

DataFoundry context girdilerini `trust`, `retention`, `priority`, `visibility`,
`contentHash`, source snapshot ve truncation metadata'sıyla paketler. Model context
penceresine göre mandatory gruplar korunur, historical/supporting gruplar sabit
stratejiyle elenir. Modele gösterilen SQL sonucu, kullanıcı activity preview'u ve
kalıcı artifact farklı projeksiyonlardır.

Bizde `ContextCompiler` şu girdileri ayrı kaynaklar olarak ele almalıdır:

- aktif kullanıcı sorusu ve session intent;
- aktif `AnalysisRunState`;
- onaylı seri metadata'sı;
- recipe contract ve validator bulguları;
- son attempt'in küçük observation'ı;
- kullanıcının seçtiği evidence alt bölgesi;
- eski attempt ve conversation özetleri.

Her derlemede aşağıdakiler kaydedilmelidir:

```text
context_package_id
source snapshot/hash'leri
seçilen ve atılan gruplar
token/karakter bütçesi
truncation nedenleri
model/profile sürümü
```

Bu yalnız token tasarrufu değil, "model bu iddiayı yazarken ne gördü?" sorusunun
cevabıdır. Qwen 8B için model büyütmekten daha etkili iyileştirmelerden biri,
bu derleyicinin gereksiz context'i sistematik biçimde ayıklaması olabilir.

### DataLink'in doğru konumu: query-time oracle değil, offline semantic preprocessing

DataLink'in hattı şöyledir:

```text
Connector → Extractor → Profiler → Inferrer → LLM Mapper → SQLite Graph
```

Table/Column gibi fiziksel düğümleri Concept/Entity düğümlerine bağlar; foreign
key, joinable, semantic synonym, correlation ve distribution similarity gibi
confidence taşıyan kenarlar üretir. Agent'a bütün graph yerine `datalink_explore`
ile ilgili alt graph verilir.

Repo içindeki 89 soruluk BIRD çıktısında DataLink ile ve DataLink olmadan genel
doğruluk aynıdır: `66/89 = %74,2`. Buna karşılık ortalama tool sayısı yaklaşık
%50, raporlanan token miktarı %33,2 ve süre %59 azalmıştır. Challenging alt
kümede artış vardır fakat yalnız beş soru olduğu için genellenemez.

Buradan çıkan farklı ders:

> Semantic graph'ın ilk hedefi final doğruluğu sihirli biçimde artırmak değil;
> modelin arama uzayını, context'ini ve deneme sayısını azaltmak olmalıdır.

Project-Peanottsmor için DataLink'in genel graph'ını query anında kurmak yerine
ingestion/curation sırasında küçük bir domain graph'ı üretmeliyiz:

```text
Series --measures--> EconomicConcept
Series --published_by--> Institution
Series --has_unit--> Unit
Series --has_frequency--> Frequency
Series --compatible_transform--> Transform
Series --candidate_input_for--> Recipe
Recipe --requires_check--> MethodAssumption
Series --supersedes/revises--> SeriesVersion
```

Model query anında graph'ı keşfetmek yerine, deterministik filtrelerden geçmiş
3-5 aday ve ilgili komşuluklarla karar verir. BDDK/EVDS kurum metadata'sı ve ekip
onayı authoritative; embedding ve LLM eşleştirmeleri yalnız inferred edge olur.

### DataLink heuristic'lerinden çıkan domain uyarıları

DataLink'in inferrer'ları kullanışlı aday üretir; fakat finansal/ekonomik anlamı
garanti etmez:

- `joinable`, top/sample value kümelerinin örtüşmesinden üretilebilir.
- Cardinality 900'ü aşan alanlar sample güvenilmezliği nedeniyle elenir; gerçek
  primary/foreign key'ler yüksek cardinality nedeniyle kaçabilir.
- Sabit synonym grupları `amount`, `value`, `total`, `price`, `cost` gibi ekonomik
  olarak farklı alanları yakın kabul edebilir.
- `correlated` kenarı, inferred join üzerinde sample Pearson korelasyonudur;
  nedensellik veya stabil ilişki kanıtı değildir.
- Temporal distribution benzerliğinin mevcut MVP hesabı histogram bin sayısına
  kadar indirgenebilir.

Bu nedenle graph edge'leri üç ayrı sınıfta tutulmalıdır:

1. `authoritative_relation`: kurum metadata'sı veya elle onaylı kural;
2. `candidate_relation`: lexical, embedding veya istatistiksel heuristic;
3. `observed_run_relation`: başarılı run'larda birlikte kullanılan seri/recipe.

`candidate_relation` execution yetkisi vermez. `observed_run_relation` da
kendiliğinden doğruya dönüşmez; yalnız retrieval/reranking sinyalidir. Aksi halde
agent'ın eski hataları semantic graph'a geri beslenerek kurumsallaşabilir.

### Evidence-first follow-up ve branch dersleri

DataFoundry kullanıcının bir artifact'in tamamı yerine tablo hücrelerini, satır/
kolon aralığını veya metin parçasını evidence olarak seçip sonraki soruda
kullanmasına izin verir. Bu, follow-up bağlamını "son mesaj neydi?" seviyesinden
çıkarır.

Bizim follow-up modeli:

```text
EvidenceSelection
  artifact_id
  artifact_revision
  selection: rows | columns | cells | text
  originating_run_id
  method/series provenance
```

"Şu dönemdeki düşüş neden oldu?" sorusunda aktif referans, sohbet geçmişinden
tahmin edilmemeli; kullanıcının seçtiği chart point/table range veya son aktif
artifact server tarafından çözülmelidir.

Checkpoint/resume artık hackathon MVP'sinde zorunludur; Q20 netleştirme demosu
process restart sonrasında aynı run'a dönmeyi kabul ölçütü yapmıştır. Bu yüzey
LangGraph `SqliteSaver` spike'ıyla doğrulandı. Gelişmiş branch/time-travel UI ise
ertelenmiştir. Her `ExecutionAttempt` ve evidence zinciri yine immutable kalır;
daha sonra "farklı lag ile tekrar dene" için eski state'i ezmek yerine parent
attempt'e bağlı yeni branch oluşturulabilir.

### Somut implementasyon kusurlarından alınan dersler

DataFoundry, DB-GPT'den daha katmanlı SQL koruması uygular: comment/string farkını
gözeten guard, tek statement kontrolü, table allowlist, limit/timeout/masking ve
PostgreSQL/MySQL read-only transaction birlikte kullanılır. Buna rağmen kaynak
kodda önemli boşluklar vardır:

- Bazı adapter'larda SQL içinde herhangi bir `LIMIT n` varsa configured maksimum
  limit tekrar uygulanmaz. Model daha büyük bir limit yazarak policy'yi etkisiz
  bırakabilir.
- Table allowlist için tablo adları `FROM|JOIN` regex'iyle çıkarılır. CTE,
  dialect syntax ve table function'lar için tam bir güvenlik sınırı değildir.
- SQLite ve DuckDB adapter'ları dosyayı gerçek read-only modda açmaz; string guard'a
  daha fazla güvenilir. DuckDB `SELECT` içindeki dosya/table function'lar ayrı risk
  oluşturabilir.
- Timeout için `Promise.race`, alttaki veritabanı işini mutlaka durdurmaz. SQLite
  synchronous execution için hard-cancel olmadığı kodda açıkça belirtilir.
- Semantic SQL validator yalnız PostgreSQL, MySQL ve SQLite parser modlarına
  indirger; basit `AND` + literal predicate'leri toplar. `OR`, `IN`, `BETWEEN`, cast,
  subquery ve çok sayıda warehouse dialect'i için kapsamlı ispat değildir.
- Python/shell network'süz OS sandbox'ynda çalışsa da filesystem read alanı
  geniştir. "Data Gateway'i bypass etme" kuralının bir kısmı prompt ve credential
  isolation'a dayanır; yerel veri dosyaları ayrı mount/allowlist ister.

Project-Peanottsmor kararı:

- Runtime limit, modelin planından bağımsız olarak son executor'da uygulanır.
- SQL/Python metni allowlist'i etkileyemez; kaynaklar opaque ID ile çözülür.
- DuckDB yalnız bizim açtığımız view'lara erişir; external/file/network
  function'lar kapalı veya ayrı allowlist'tedir.
- Timeout yalnız response'u kesmez; worker/process iptal veya öldürme semantiği
  test edilir.
- Generic shell ve arbitrary Python agent tool'u olmaz.
- SQL checker yerine tipli plan compiler kullanılır; gerekirse üretilen SQL
  savunma amaçlı AST allowlist'ten tekrar geçer.

### L3 assertion kataloğunu genişletme

DataFoundry'nin `non_empty`, `row_count`, `not_null`, `unique`, `equals`, `sum`,
`ratio`, `comparison` ve `budget_conservation` kontrolleri gerçek bir verifier
deseni sunar. Biz bunu ekonomik zaman serisi ve controlled L3 recipe'leri için
genişletmeliyiz:

| Assertion | Amaç |
|---|---|
| `frequency_compatible` | Serilerin frekansı veya aggregation kuralı uyumlu mu? |
| `unit_compatible` | Stok/akım, oran/seviye, nominal/reel karışmıyor mu? |
| `time_coverage` | Ortak dönem ve minimum gözlem sayısı yeterli mi? |
| `missing_periods` | Zaman ekseni düzenli mi; imputasyon yapıldıysa kayıtlı mı? |
| `stationarity` | Recipe'nin istediği durağanlık/transform koşulu geçti mi? |
| `cointegration` | Seviye ilişkisi kullanılacaksa gerekli koşul sağlandı mı? |
| `lag_selection` | Lag adayları ve seçim kriteri kayıtlı mı? |
| `residual_diagnostics` | Otokorelasyon/heteroskedastisite uyarıları var mı? |
| `pretrend` | Event-study/DiD öncesi trend kontrolü geçti mi? |
| `placebo` | Placebo sonucu ana iddiayı zayıflatıyor mu? |
| `stability` | Farklı pencere/spesifikasyonlarda sonuç yönü korunuyor mu? |
| `causal_language` | Evidence seviyesinden daha güçlü dil kullanılıyor mu? |

Assertion sonucu yalnız boolean olmamalıdır:

```text
status: passed | failed | warning | not_applicable | not_testable
observed_value
threshold/rule
artifact_ref
method_version
explanation_code
```

Bu sayede sistem test yapamadığı durumda `passed` uydurmak yerine `not_testable`
diyebilir.

### Qwen 8B için yeni sadeleştirme sonucu

DataFoundry ana modeline routing, tool seçimi, requirement extraction, contract
grounding, SQL yazma, hata onarımı, Python scripti, evidence commit ve anlatım
görevlerini birlikte verir. Bu nedenle gelişmiş model ve uzun context ihtiyacı
doğurması şaşırtıcı değildir.

DataLink'in mapper'ı kolonları 15'li batch'lere böler ve bunun zayıf modellerin
JSON başarısını iyileştirdiğini kod yorumunda belirtir. Biz bunu daha ileri
taşımalıyız:

- Semantic mapping'in çoğunu offline ingestion/curation'a taşımak.
- Runtime'da Qwen'e yalnız filtrelenmiş seri ve recipe adayları vermek.
- Requirement extraction ve contract grounding'i tek devasa JSON yerine küçük,
  bağımsız ve retry edilebilir çıktılara bölmek.
- Her helper call'u tek adım, düşük temperature ve dar output schema ile sınırlamak.
- Faz geçişi, validation, retry sayısı ve completion'ı Python'a vermek.
- Qwen'i sayı kopyalamaya zorlamak yerine final claim'leri `VerifiedValue`
  referanslarıyla render etmek.

Burada 8B modeli yeterli kılacak ana optimizasyon daha fazla chain-of-thought
istemek değil, modelin aynı anda taşıdığı karar sayısını azaltmaktır.

### Adopt / uyarla / ertele / reddet

| DataFoundry/DataLink deseni | Karar | Bizdeki karşılığı |
|---|---|---|
| Phase-level action guards | Adopt | Python protocol/state machine |
| Runtime completion policy | Adopt | Claim/evidence invariant'ları |
| Requirement/assertion/claim ayrımı | Adopt | Yeni domain contract'ları |
| Otomatik validation/evidence binding | Adopt | Recipe runner post-hooks |
| Semantic trust ve degraded durum | Adopt | SeriesResolver sonucu |
| Context package/hash/truncation kaydı | Uyarla | Hafif ContextCompiler |
| Evidence alt-bölge seçimi | Uyarla | Tablo/chart follow-up ref |
| DataLink graph | Uyarla | Curated BDDK/EVDS domain graph |
| Checkpoint + interrupt/resume | Adopt | LangGraph `SqliteSaver`; Q20 process-restart spike'ı geçti |
| Branch/time-travel UI | Ertele | Immutable attempt lineage ve checkpoint history şimdilik yeterli |
| 28 datasource adapter'ı | Ertele | Demo için BDDK/EVDS + DuckDB |
| LLM ile bütün kolonları map etme | Reddet | Curated metadata + aday rerank |
| LLM tarafından SQL yazılması | Reddet | Typed plan compiler |
| Generic execute_command/Python | Reddet | Versioned recipe registry |

### Uygulama sırasına eklenen yeni işler

1. LangGraph+SqliteSaver Q20 spike'ıyla checkpoint/resume kararını doğrula. **14 Eylül'de tamamlandı.**
2. `AnalysisRunState`, fazlar, terminal durumlar ve izinli action tablosunu tanımla.
3. Küçük bir `ContextCompiler` ile modele verilen canonical payload'ın hash'ini,
   seçilen/atılan context parçalarını ve truncation nedenlerini kaydet.
4. `AnalysisRequirement`, `AnalysisAssertion`, `ExecutionAttempt`, `VerifiedValue`,
   `EvidenceBinding` ve `ReportedClaim` modellerini ekle.
5. `SeriesResolutionRef` ve `ValidatedPlanRef` capability nesnelerini oluştur.
6. Recipe execution sonrası validator/evidence zincirini otomatik çalıştır.
7. Final narrator'ı yalnız commit edilmiş claim ve verified value'larla besle.
8. BDDK/EVDS katalogundan offline domain graph/projection üret.
9. Eval setine completion rejection, stale capability, claim-value mismatch,
   semantic fallback ve context truncation senaryoları ekle.

Bu adopt tablosundaki kararlar [L3 çok adımlı orkestrasyon planında](L3_COK_ADIMLI_ORKESTRASYON_PLANI.md) uygulama işlerine bağlanmıştır. Kardeş repoları aynı sorular için yeniden taramak kritik yolda değildir; yeni inceleme ancak mevcut tabloda karşılığı olmayan somut bir blokaj çıkarsa yapılır.

### Bu inceleme sonrası code review'e eklenen sorular

- [ ] Final cevabı model mi bitiriyor, yoksa runtime completion invariant'ları var mı?
- [ ] Tool mevcut olsa bile aktif fazda kullanımı teknik olarak engellenebiliyor mu?
- [ ] Validate edilen nesne opaque/hash'li referansla mı execute ediliyor?
- [ ] Her final sayı tam olarak bir `VerifiedValue` ile eşliyor mu?
- [ ] Retry eski attempt ve evidence'ı ezmeden yeni lineage yaratıyor mu?
- [ ] Semantic güven ile metodolojik/causal güven ayrı alanlar mı?
- [ ] Fallback sonucu `degraded`/`inconclusive` olarak görünüyor mu?
- [ ] Validation ve evidence binding otomatik mi, modelin hatırlamasına mı bağlı?
- [ ] Context derlemesinde modelin gördüğü exact snapshot yeniden kurulabiliyor mu?
- [ ] Runtime limiti sorgu/plan içindeki kullanıcı kontrollü limitten bağımsız mı?
- [ ] Timeout alttaki işi gerçekten durduruyor mu, yalnız cevabı mı kesiyor?
- [ ] Inferred graph edge'i yanlışlıkla authorization/doğruluk kanıtı oluyor mu?
- [ ] `correlated` veya `frequently_used` ilişkisi causal bilgi gibi sunuluyor mu?

Kaynaklar:

- [DataFoundry GitHub deposu](https://github.com/datagallery-ai/dataagent)
- [DataFoundry mimari genel bakış](https://github.com/datagallery-ai/dataagent/blob/datafoundry/docs/en/architecture/overview.md)
- [DataFoundry güvenlik sınırları](https://github.com/datagallery-ai/dataagent/blob/datafoundry/docs/en/security.md)
- [DataFoundry agent runtime referansı](https://github.com/datagallery-ai/dataagent/blob/datafoundry/docs/en/reference/agent-runtime.md)
- [DataLink README ve mimarisi](https://github.com/datagallery-ai/dataagent/blob/datafoundry/services/datalink/README.md)
- [DataLink BIRD değerlendirme çıktısı](https://github.com/datagallery-ai/dataagent/blob/datafoundry/services/datalink/evaluate/bird/cursor/results/run_20260716_094235_merged_scored.md)

Test notu: Depoda 121 test/spec dosyası ve sınır-bazlı smoke scriptleri
bulunmaktadır. Yerel clone'da Node/Python bağımlılıkları kurulu değildi;
çevrimdış `pytest` denemesi cache'de gerekli paketler bulunmadığı için test
toplamadan durdu. Dolayısıyla bu bölüm kaynak kod, resmî doküman ve repoda
saklanan benchmark çıktısına dayanır; testlerin yerelde geçtiği iddia edilmez.

## Küçük model değerlendirmesi

Qwen 8B, genel SQL veya açık uçlu agent benchmark'ıyla değil Project-Peanottsmor'un gerçek sözleşmesiyle ölçülmelidir:

- Doğru katalog adayını seçme
- Geçerli `AnalysisPlan` üretme
- Doğru recipe ve parametreleri seçme
- Stok/akım ve birim hatası yapmama
- Belirsizlikte tool çalıştırmak yerine soru sorma
- Aktif tablo ve sürüm referansını koruma
- Validator hatasını tek turda düzeltme
- Doğrulanmış bulguyu kaynakları bozmadan anlatma
- Gecikme, token ve başarı oranı

İlk sıra fine-tuning olmamalıdır:

1. Dar katalog bağlamı
2. Structured output veya constrained decoding
3. Az sayıda yüksek kaliteli few-shot plan
4. Deterministik validator ve recipe katmanı
5. Bir düzeltme turu
6. Hâlâ yetersiz kalan belirli hatalar için LoRA/fine-tuning değerlendirmesi

Güçlü model geliştirme zamanında aday planlar üretmek veya hata sınıflarını keşfetmek için öğretmen olarak kullanılabilir. Bu planlar insan kontrolünden geçmeden kabul verisine veya production kararına dönüştürülmez.

## İlk uygulama sırasına etkisi

1. `contracts/` altında `AnalysisPlan`, `ToolResult`, `Finding` ve `Evidence` şemalarını tanımlamak.
2. Katalog aramasını modelden bağımsız ve test edilebilir yapmak.
3. İlk primitive ve recipe kataloğunu gerçek demo sorularından çıkarmak.
4. Planı primitive DAG'a açan ve DuckDB'ye derleyen katmanı kurmak.
5. Yapısal, semantik, veri kalitesi ve yetki validator'larını eklemek.
6. Sonuç sürümü ve kanıt zincirini kaydetmek.
7. Bunlar çalıştıktan sonra Qwen adapter'ını planner ve narrator olarak bağlamak.
8. Aynı kabul setini küçük ve varsa büyük modelle karşılaştırmak.

## Karar cümlesi önerisi

> LLM sayısal verinin depolama, hesaplama veya sorgu dili üretim katmanı değildir. Model, daraltılmış katalog bağlamından izinli ve tipli bir analiz planı önerir. Python bu planı doğrular, deterministik işlem grafiğine açar, DuckDB üzerinde yürütür ve kanıtını üretir. Belirsiz semantik karar kullanıcıya sorulur; geçersiz plan çalıştırılmaz.
