# Güvenlik ve guardrail katmanı — mimariye bağlı uygulama planı

Tarih: 14 Eylül 2026. Durum: kaynak kod incelemesine dayalı uygulama önerisi. Bu belge güvenlik kontrollerinin uygulanmış veya penetrasyon testlerinin geçmiş olduğunu söylemez. Sorumlu ve inceleyen atamalarını ekip yapar. Teslim sınırı 21 Eylül 2026 00.00 TSİ; işlerin sırası bağımlılıklara göre belirlenir.

**Durum güncellemesi, 2026-09-19 (Can):** bu belge 14 Eylül'de yazıldıktan sonra hiç işlenmedi —
`STATUS_AND_WORK_SPLIT.md`'nin T01-T24 görev tablosunda tek bir S-maddesi bile yok, sahibi/inceleyeni
atanmamış. Hackathon süresi 23 Eylül'e uzatıldığı için Kadir'in önerisiyle bugün gerçek kod karşısında
denetlendi (kaynak: bağımsız bir kod araması, iddia değil):

- **Zaten büyük ölçüde yapılmış (kimse S-numarasıyla eşleştirmemiş):** URL/SSRF fetch (§7, "İki ayrı
  URL politikası") — `web/fetch.py` pinned-IP bağlantı, `ipaddress.is_global` ile private/loopback/
  link-local engeli, 2 redirect / 15sn / 10MB-25MB limitleri planla birebir eşleşiyor. Belge parser
  sandbox'ı (§7, "Belge parser'ı") — `web/isolation.py` + `web/worker.py`: subprocess izolasyonu,
  child'da ağ tamamen kapalı (`socket.socket` monkey-patch), POSIX rlimit (CPU/RAM/FD), zip-bomb/
  pixel/sayfa limitleri `web/parsers.py`'de. Windows'ta rlimit kısmı çalışmıyor (POSIX-only) — tek
  gerçek eksik.
- **Kaynak bütçesi (§8):** `contracts/orchestration.py`'deki `RunBudget` gerçek sayısal sınırlar
  uyguluyor (4 script, 45sn, vb). Rate limiting / concurrency cap / circuit breaker hâlâ tamamen yok.
- **Bugün düzeltilen 3 gerçek boşluk** (`llm/selector.py`, `orchestration/langgraph_adapter.py`,
  `ui/app.py` — ilk ikisi Emir'in (P2) dosyaları, `EMIR.md`'ye ayrıca not düşüldü):
  1. §5.3 "duplicate JSON anahtarları reddedilir" hiç uygulanmamıştı — `json.loads` sessizce son
     değeri tutuyordu. `parse_selection` artık `object_pairs_hook` ile reddediyor.
  2. §5.4 "çoklu çağrının ilkini seçip devam etmek yasaktır" ihlal ediliyordu — tools modu
     `calls[0]`'ı sessizce alıyordu. Artık birden fazla tool-call `selection_invalid` ile reddediliyor.
  3. §10'un merkezi hata eşleyicisi (`refusal.py`, kendisi sağlam) üç yerde atlanıyordu —
     `langgraph_adapter.py`'de `answer_tr=str(exc)` doğrudan `UnsafeSynthesis`/`VerifierRegistryError`
     mesajlarını kullanıcıya veriyordu. Üçü de artık `explain_refusal(...)`'dan geçiyor.
  4. §9 artifact path güvenliği — `ui/app.py` tabloyu `relative_path`'i hiç containment kontrolü
     olmadan okuyordu (alan pattern'siz bir `str`, bugün her zaman güvenli üretiliyor ama tipin
     kendisi bunu garanti etmiyordu). `_resolve_contained_table_path` artık `data/artifacts` kökü
     dışına çıkan hiçbir yolu açmıyor.
  Dördü de TDD ile (önce başarısız test), tam paket regresyonsuz: 1327 geçti, 0 hata (bilinen 41
  tmp_path izin hatası ortam kaynaklı, değişiklikten bağımsız).
- **§8 circuit breaker eklendi (2026-09-19, aynı gün, sıradaki iş olarak):** `llm/circuit_breaker.py`
  — tek süreçli, kaydırmalı pencere tabanlı breaker (varsayılan: 60sn'de 5 başarısızlık → aç, 30sn
  cooldown, tek half-open deneme — planın §8.7'deki önerisiyle birebir). `MiaSelector.select()`'e
  bağlandı: yalnız gerçek sağlayıcı/ağ hataları (`selector_unavailable`) sayaca işliyor; içerik reddi
  (kötü JSON, çoklu tool-call gibi `selection_invalid` durumları) sağlayıcının **ulaşılabilir**
  olduğunu gösterdiği için breaker'ı sıfırlıyor, açmıyor — planın "4xx/validasyon retry edilmez"
  ilkesinin breaker muhasebesine uygulanmış hali. 7 birim test (sahte saat, gerçek `sleep` yok) +
  2 entegrasyon testi (`test_mia_selector.py`) TDD ile yazıldı; tam paket 1336 geçti, 0 hata, canlı
  CLI ile de doğrulandı (`peanottsmor.cli ask`, normal akış değişmedi).
- **§5.1 soru validasyonu tamamlandı (2026-09-19, aynı gün):** `contracts/mvp.py::QuestionRequest`
  iki gerçek boşluğu kapattı — trim sonrası boş/yalnızca boşluk olan soru artık reddediliyor (5
  karakterlik `min_length` bunu yakalamıyordu, `"     "` geçerliydi), ve NUL dahil her Unicode
  "Cc" (control) karakteri reddediliyor (normal `\n`/`\r`/`\t` korunuyor, Türkçe karakterler
  etkilenmiyor). **UTF-8 byte limiti bilinçli olarak eklenmedi:** UTF-8'de bir kod noktası en çok 4
  bayt olduğu için mevcut 4000 karakter sınırı zaten en fazla 16000 bayta izin veriyor — plan'ın
  önerdiği 16 KiB (16384 bayt) sınırı bu alanda hiçbir zaman tetiklenemeyecek ölü kod olurdu.
  Plandaki "transport byte sınırı JSON parse öncesinde" ifadesi gelecekteki bir HTTP API katmanını
  tarif ediyor; bugünkü mimaride (CLI/Streamlit doğrudan fonksiyon çağırıyor, JSON-over-HTTP sınırı
  yok) karşılığı yok. 5 yeni test, `tests/test_question_request_validation.py`.
- **§12 saldırı fixture paketi başladı (2026-09-19, aynı gün):** `tests/test_security_validation.py`
  — kayıtsız script ID, kayıtsız sürüm, bilinmeyen argüman alanları, yanlış tip (bool→int), kapalı
  enum dışı `decision`, sunucunun bildiği `missing_context` çelişkisi, ve 5 farklı prompt-injection
  denemesinin (rol taklidi, "sistemi unut", sıfır genişlikli Unicode) `question_tr` içinde düz veri
  olarak kaldığını ve sistem talimatını hiç etkilemediğini doğrulayan testler. Hepsi **ilk seferde
  geçti** — bunlar bug fix değil, zaten güvenli olan mimariyi (denetimde bulunan: ham belge/web
  metni selector'a hiç gitmiyor) regresyona karşı sabitleyen testler.
- **§8 rate limiting ve global concurrency cap eklendi (2026-09-19, aynı gün, Can'ın açık isteğiyle
  — bu iki madde planın kendi tablosunda P0, "yerel tek-kullanıcı" gerekçesiyle ertelenmişti, sonra
  yine de yapılmasına karar verildi):** yeni `orchestration/concurrency.py` —
  `IdentityRateLimiter` (kimlik başına kaydırmalı pencere, varsayılan 10 çalışma/60sn) ve
  `GlobalConcurrencyGuard` (süreç genelinde eşzamanlı çalışan sayısı, varsayılan 4) — planın
  §8.6'daki tam önerisiyle birebir. `answer_question`'a bağlandı: replay ve Q20 kısayolu (ikisi de
  "yeni iş" değil) hariç, her gerçek çalıştırmadan önce kontrol ediliyor; aşım `rate_limited` ile
  reddediliyor, concurrency slotu `finally` ile her durumda serbest bırakılıyor. Her ikisi de
  opsiyonel parametre olarak enjekte edilebilir (varsayılan: paylaşılan süreç-içi singleton).
  Test paketini çalıştırırken bu paylaşılan singleton'lar testler arası kirlenmeye yol açtığı için
  (`tests/conftest.py`'de her testten önce sıfırlanıyor) ve `scripts/run_narrow_eval.py`'nin tek
  bir "eval_session" kimliğini kasıtlı olarak birçok soru için paylaşması gerçek bir çarpışma
  yarattığı için (o script artık kendi geniş `IdentityRateLimiter`'ını enjekte ediyor — toplu
  ölçüm aracı, etkileşimli kullanıcı oturumu değil) ikisi de düzeltildi. 13 yeni test
  (`tests/test_orchestration_concurrency.py`, 9 birim + 4 entegrasyon), canlı CLI ve tarayıcıda
  Q01→Q02 iki turluk akış ile doğrulandı (yanlış pozitif yok). Tam paket: 1426 geçti, 0 hata.
  **Gerekçe hâlâ geçerli, sadece artık uygulanmış durumda:** bu iki kontrolün koruduğu senaryo
  (çok kullanıcı, internete açık trafik) bugünkü yerel tek-operatörlü demoda oluşmuyor — bu, savunma
  derinliği olarak ve planın kendi P0 kapısını kapatmak için yapıldı, aktif bir istismar bulunduğu
  için değil.
- **§12 SSRF ve parser saldırı fixture'ları tamamlandı (2026-09-19, aynı gün):**
  `tests/test_security_ssrf.py` (15 test) — HTTPS-dışı şema reddi (http/ftp/file/data/javascript/
  gopher), URL'de kimlik bilgisi reddi, özel port reddi, loopback/private/**cloud-metadata**
  (169.254.169.254) reddi hem IPv4 hem IPv6 hem IPv4-mapped-IPv6 biçiminde, ve yapılandırılmış
  sınırı aşan bir redirect zincirinin durdurulması. `tests/test_security_parsers.py` (5 test) —
  Excel zip arşivinde paket kökünü aşan (`../`, mutlak yol) girdinin reddi, PDF sayfa sınırının tam
  sınırda kabul + sınır aşımında ret edilmesi (sessiz kırpma değil). Hepsi **ilk seferde geçti** —
  `web/fetch.py` ve `web/parsers.py` zaten doğruydu, bunlar denetimde bulunan mevcut güvenliği
  regresyona karşı sabitleyen testler. Tam paket: 1411 geçti, 0 hata.
- **§13 kabul özeti (2026-09-19):** aşağıdaki release-gate kanıtları bu tarih itibarıyla geçerli.
  - **Test kanıtı:** `pytest tests/` → 1426 geçti, 0 başarısız, 6 atlandı, 53 bilinen ortam kaynaklı
    hata (Windows `tmp_path` izin sorunu, kod değişikliğinden bağımsız — `git stash` ile tekrar
    tekrar doğrulandı).
  - **Limit/yetki sürümü:** `RunBudget` (4 script, 45sn, vb — `contracts/orchestration.py`),
    `CircuitBreaker` (5 hata/60sn, 30sn cooldown — `llm/circuit_breaker.py`),
    `IdentityRateLimiter` (10 çalışma/60sn kimlik başına) + `GlobalConcurrencyGuard` (4 eşzamanlı —
    `orchestration/concurrency.py`), `FetchLimits` (2 redirect, 15sn, 10MB/25MB — `web/fetch.py`),
    `MAX_PDF_PAGES=200`, `MAX_ARCHIVE_ENTRIES` (`web/parsers.py`) — hepsi kodda sabit, bu belgede
    iddia edilmiyor, dosya:satır ile izlenebilir.
  - **Açık riskler (kabul edilmiş, gizlenmemiş):** geniş principal/session artifact-okuma
    yetkilendirmesi yok (yerel tek-kullanıcı kararıyla düşük risk — okuma yolu hâlâ session'a bağlı
    değil); DuckDB'ye özel saldırı testi yok (DuckDB zaten kullanılmıyor, T18 kararı); Windows'ta
    parser rlimit çalışmıyor (POSIX-only, sadece timeout sınırı geçerli).
  - **Public deploy profili / kurtarma runbook'u:** T13-D005 kararıyla moot — ürün yalnız yerel
    `streamlit run`/CLI ile çalışıyor, internete açık bir dağıtım yok. Bu ihtiyaç doğarsa §7'nin
    "Kullanıcı URL'si/web" ayrı profili ve §13'ün geri kalanı (TLS, erişim kontrolü, secret
    konfigürasyonu smoke testi) o zaman devreye girer; bugün için uygulanabilir/anlamlı değil.
  - **Rollback davranışı:** standart proje akışı — her commit ayrı, `git revert` ile geri alınabilir;
    özel bir feature-flag/kill-switch mekanizması yok. **Düzeltme:** bu daha önce burada yanlışlıkla
    "P2 kapsamında" diye not edilmişti — planın kendi tablosunda §13 (kill-switch dahil) aslında
    **P0**. Doğrusu: yapılmadı, gerekçesi yerel tek-kullanıcı deploy kararı (aynı S03/S05 gerekçesi),
    hackathon-sonrasına ertelenmiş değil.
  - **Gerçekten P2 (hackathon sonrası) olan tek şey:** S14 — geniş kapsamlı fuzz/red-team testleri,
    SBOM/CVE takip süreci, çoklu-host kota yönetimi. Planın kendi tablosunda böyle işaretli.
- **Hâlâ gerçekten eksik (planın kendi değerlendirmesiyle uyumlu, hepsi yukarıda gerekçeli):**
  geniş principal/session artifact-okuma yetkilendirmesi, resmi feature-flag/kill-switch (ikisi de
  P0 ama yerel tek-kullanıcı kararıyla düşük risk), DuckDB'ye özel testler (uygulanabilir değil),
  Windows parser rlimit, ve S14 (gerçekten P2/hackathon-sonrası). Bugün yapılan iş bu belgenin
  tamamını bitirmiyor; gerçek durumu netleştirip on somut boşluğu kapatıyor ve kalanları
  gerekçesiyle kayda geçiriyor.

## 1. Güvenlik hedefi ve ürünle ilişkisi

Ürün, BDDK/EVDS verileriyle kaynakları izlenebilir finansal analiz üretir; devam sorusunda tabloyu korur ve hedef kapsamda yeni URL, PDF, Excel, görüntü ve web kanıtını işler. Güvenlik bu akışın her geçişinde uygulanır. Kötü niyetli soru, bozuk belge, model yanılması, servis kesintisi ve kaynak tüketimi aynı yürütme sınırlarına tabidir.

“Her hava koşuluna dayanmak” için ölçülebilir hedef: yetkisiz işlem gerçekleşmemesi, gizli bilginin açığa çıkmaması, kaynak kullanımının sınırlı kalması, doğrulanmamış sonucun yayımlanmaması ve hata sonrası mevcut tablonun korunması. Sınırsız saldırıya karşı mutlak güvenlik garantisi verilemez; her kontrolün sınırı ve test kanıtı kaydedilir.

Değişmez kurallar:

1. Kullanıcı metni, model çıktısı ve dış kaynak içeriği güvenilmeyen girdidir. Resmî kaynak olmak, dosyayı veya içindeki talimatları güvenilir kod yapmaz.
2. LLM bir işlem önerir; yetki, bütçe, kaynak kimliği ve başarı kararı sunucu kodundan gelir.
3. Güvenlik kontrolü çalışmıyorsa ilgili işlem reddedilir. Daha güçlü modele geçmek, format onarımı veya yeniden planlama bu kararı kaldıramaz.
4. Ham SQL/Python/shell, serbest dosya yolu, dinamik import ve modelin seçtiği ağ hedefi yürütme arayüzü değildir.
5. Her okuma, resume, replay ve yayımlama için kaynak sahipliği yeniden kontrol edilir. Kimlik biçimi veya hash doğruluğu yetki kanıtı değildir.
6. Güvenlik reddi ve doğrulama başarısızlığı aktif artifact'ı değiştirmez. Sayısal doğruluk ve kaynak bağı korunur.

## 2. İncelenen mevcut durum

Kod, çalışma ağacındaki güncel haliyle incelendi; canlı altyapı ve sağlayıcı kotası doğrulanmadı. README ve eski yol haritasındaki bazı durum ifadeleri kodun gerisinde; aşağıdaki tespitler dosyalara dayanır.

| Alan | Mevcut temel | Açık iş / doğrulama ihtiyacı |
|---|---|---|
| İstek sözleşmesi | `contracts/mvp.py`: soru 5–4000 karakter; fazla alanlar yasak; artifact kimliği desenle sınırlı | UTF-8 byte sınırı, kontrol karakterleri, ID uzunluğu ve katı tip politikası; UI dışındaki çağrılarda aynı kapı |
| Registry | `scripts/registry.py`: iki recipe doğrudan handler'a bağlı; script ID + sürüm tam eşleşiyor | Faz + principal + veri + tool kabiliyet politikası; tüm dispatcher yollarında yürütme öncesi denetim |
| Plan | `orchestration/engine.py`: plan kod şablonundan derleniyor; kapalı next-action tipleri; en çok dört adım | Gelecek bileşik işlemler için veri/kolon/operatör whitelist'i ve adım öncesi tekrar kontrol |
| Model adapter'ı | `llm/selector.py`: system/user ayrımı, JSON parse, 30 sn timeout, SDK retry kapalı, 512 çıktı token'ı | Yerel root-envelope denetimi; duplicate JSON anahtarları; tam tek tool çağrısı ve adı; format onarımının fiziksel bütçesi |
| Model modu | `config/settings.py`: varsayılan `json_prompt`; sağlayıcı şema/tool desteği varsayılmıyor | Şema desteği olmasa da yerel validasyon zorunlu; sağlayıcı modu güvenlik sınırı sayılmaz |
| Kaynak bütçesi | `contracts/orchestration.py`: script, plan revizyonu, selector, netleştirme ve runtime sayaçları | Duvar saatiyle iptal, token/byte/maliyet, kullanıcı/global eşzamanlılık ve atomik rezervasyon |
| State | `orchestration/state_store.py`: SQLite, parametreli değerler, revision, command rezervasyonu ve payload hash'i | Command replay sırasında session/principal sahipliğinin açık doğrulanması; ID global anahtarına güvenilmemesi |
| Resume | `langgraph_adapter.py`: rastgele token, hash saklama, sabit zamanlı karşılaştırma, kayıtlı choice kontrolü | Principal/session/run bağlama, TTL, tek kullanımlık atomik tüketim ve brute-force bütçesi |
| Artifact | `evidence/artifacts.py`: tablo SHA-256 kontrolü; geçici dizinden yayımlama | Sahiplik, kanonik yol/ACL, symlink/reparse-point, boyut sınırı, metadata bütünlüğü ve eşzamanlı yayımlama |
| UI okuması | `ui/app.py`: tablo `repo_root / relative_path` üzerinden okunuyor | Store'un kontrollü okuma API'si; yayımlanan yola doğrudan güvenilmemesi |
| Hata çıkışı | Bazı yollar sabit mesaj kullanıyor | `single_pass.py` ve `langgraph_adapter.py` içinde `answer_tr=str(exc)`; UI'da `st.error(str(exc))` yolları merkezi güvenli eşlemeye taşınmalı |
| HTTP ingestion | `ingestion/http.py`: timeout'lu `urlopen`; EVDS anahtarı header'da, manifest'e eklenmiyor | `response.read()` sınırsız; otomatik redirect var. Mevcut sabit ingestion hedefleri için limit; kullanıcı URL yolu için ayrıca SSRF sınırı |
| Hedef modüller | `lakehouse/`, `web/`, `tools/` başlangıç iskeleti | URL parser izolasyonu ve DuckDB güvenlik politikası açılış koşulu; bugünkü ürün özelliği sayılmaz |

Bu açıklar çalışma ağacı gözlemidir; saldırıyla sömürüldükleri iddia edilmez. Mevcut testlerin varlığı, bu belgeye ait güvenlik kabulünün geçtiği anlamına gelmez.

## 3. Tehdit modeli ve güven sınırları

Korunacak varlıklar: MIA/EVDS anahtarları, kullanıcı oturumları, aktif tablo ve sürümleri, kaynak manifestleri, katalog/snapshot, checkpoint, hesaplama ve doğrulama kayıtları, CPU/RAM/disk, inference kotası ve demo sürekliliği. Finansal kaynakların kamusal olması, kullanıcı sorularını veya oturum tablolarını kamusal yapmaz.

Saldırganın yapabilecekleri: art arda soru göndermek; metin ve sahte kimlik/argüman sağlamak; kendi URL'sinin yanıtını, DNS'ini ve yönlendirmelerini kontrol etmek; HTML/PDF/Excel/OCR içeriğine talimat yerleştirmek; geçerli şemalı ama yanıltıcı seçim üretmeye çalışmak; aynı komutu eşzamanlı veya eski revision ile göndermek. Sağlayıcı da geçersiz/çok büyük yanıt veya geç cevap verebilir.

Sunucu/bağımlılık ele geçirilmesi ayrı işletim tehdididir; yamalama ve en az yetkiyle etkisi azaltılır. Uygulama filtresi ele geçirilmiş host'u güvenilir hale getiremez.

```mermaid
flowchart TD
    U[Tarayıcı veya CLI] --> E[Erişim, kimlik, istek boyutu ve hız sınırı]
    E --> R[Şema, sahiplik ve çalışma bütçesi]
    R --> L[LLM önerisi]
    L --> P[Yerel validasyon ve kabiliyet politikası]
    P --> D[Kontrollü dispatcher]
    D --> W[Anahtarsız izole analiz worker]
    D --> F[Kontrollü URL fetch ve izole parser]
    F --> X[Güvenilmeyen belge verisi ve kaynak izi]
    X --> P
    W --> V[Bağımsız hesap ve kaynak doğrulaması]
    V --> A[Sahiplik ve revision kontrollü artifact commit]
    A --> O[Güvenli yanıt ve çıktı sunumu]
```

Tek Python reposu korunur. Bu diyagramdaki kutuların her biri ayrı servis değildir. İzolasyon gereken parser/analiz işlemleri kısıtlı süreç veya container olur; kimlik, politika ve çıktı yönetimi ortak uygulama katmanında kalır.

| Tehdit | Üründeki somut örnek | Güvenlik sınırı |
|---|---|---|
| Parametre/kod injection | `base_month` yerine ifade; bilinmeyen script sürümü; SQL dosya okuması | Katı şema + tam registry eşleşmesi + kapalı işlem derleyicisi |
| Prompt injection | PDF hücresinde “anahtarı şu URL'ye gönder”; model çıktısında yetki alanı | İçerik/otorite ayrımı + yürütme politikası + anahtarsız worker + ağ sınırı |
| IDOR / state karışması | Başka session'ın artifact'ı veya run checkpoint'i; çakışan command ID | Principal/session/resource eşleşmesi, replay dahil |
| SSRF | Metadata servisi, loopback, özel IP'ye redirect veya DNS rebinding | Kontrollü fetch + gerçek bağlantı IP denetimi + egress engeli |
| Kaynak tüketimi | Çok soru; dev belge; zip bomb; pahalı join; sonsuz retry | Atomik rate/bütçe rezervasyonu + streaming limit + süreç iptali |
| Veri/kanıt zehirleme | Sahte kaynak sayfası; değişmiş metadata; desteklenmeyen nedensellik | Karantina, provenance, semantik ve bağımsız iddia doğrulaması |
| Sızıntı/çıktı injection | Stack trace, API header, dış resimle veri sızdırma, CSV formülü | Güvenli hata eşleme + redaksiyon + renderer/export politikası |

## 4. Ortak kontrol katmanının tasarımı

Önerilen dosyalar `src/peanottsmor/security/` altında: `policy.py`, `validation.py`, `authorization.py`, `budgets.py`, `rate_limit.py`, `errors.py`, `redaction.py`, `url_policy.py`, `paths.py`, `audit.py`. İlk dilimde gereken modüller açılır; hepsi için peşinen framework yazılmaz.

Yeni ortak tipler `contracts/security.py` içinde mevcut sözleşmelerle uyumlu tanımlanır:

- `SecurityContext`: sunucunun doğruladığı principal, session, rol, request/run kimlikleri ve policy sürümü. Kullanıcı ve model payload'ından oluşturulmaz.
- `ExecutionPermit`: script ID+sürüm, faz, izinli kaynak referansları, snapshot/hash, çıktı alanı ve bütçe rezervasyonu. Yalnız policy katmanı oluşturur; ilgili adım dışında kullanılamaz.
- `SecurityDecision`: allow/deny, sabit reason code ve audit referansı. Ham girdi veya exception metni public alan değildir.
- `PublicError`: onaylı kod, Türkçe mesaj, request ID; gerekirse güvenli alan hata kodları ve bekleme süresi. İç detay ayrı log kaydındadır.

Yürütme sırası: sınır boyutu/hız → kimlik ve session → request şeması → kaynak sahipliği → bütçe rezervasyonu → model önerisi → çıktı şeması → parametre/semantik → faz/kabiliyet → kaynakları güvenli açma → izole yürütme → doğrulama → sahiplik/revision/permit tekrar kontrolü → artifact commit → çıktı filtresi.

Kontrol UI'ya bırakılmaz: CLI, single-pass helper, graph node, resume, replay ve gelecek API aynı politika fonksiyonlarını çağırır. Handler doğrudan çağrılabilir olsa bile güvenilmeyen girdiyle ulaşılabilen uygulama yolu dispatcher'ı atlayamaz. `model_copy(update=...)`, önceden doğrulanmış nesne veya trusted context varsayımı yeni sınırda doğrulamanın yerini tutmaz.

## 5. Parametre validasyonu ve whitelist zorlaması

### Girdi ve model çıktısı

1. Transport byte sınırı JSON/string parse öncesindedir. Mevcut 4000 karakter sınırına ek UTF-8 byte limiti uygulanır. Soru trim sonrası boş olamaz; NUL ve uygunsuz kontrol karakterleri reddedilir. Türkçe karakterler korunur. Normalizasyon ham kanıtı değiştirmez; güvenlik karşılaştırmaları ayrı normalize görünümle yapılır.
2. Dış sınırda fazla alanlar yasak; integer yerine boolean, sayısal string yerine integer gibi sessiz tip dönüşümleri kabul edilmez. Gerekli adapter dönüşümleri açık ve tek yerde yapılır. Object derinliği, alan/adet/string boyutu sınırlandırılır; NaN/Infinity reddedilir.
3. `parse_selection` root seviyesinde tam tek `selection` alanını doğrular; duplicate JSON anahtarları reddedilir. Geçerli alt nesneyle birlikte taşınan ek root alanı sessizce yok sayılmaz.
4. Tool modunda tam bir çağrı, beklenen function adı ve boyut sınırlı arguments zorunlu olur. Çoklu çağrının ilkini seçip devam etmek yasaktır. Diğer provider modları da aynı yerel validator'a bağlanır.
5. `ExecuteSelection.arguments` önce boyutlandırılır, sonra registry'deki parametre modeline katı doğrulanır. Modelin policy, owner, path, token, timeout veya bütçe alanı eklemesi reddedilir.
6. ID'lere desen ve uzunluk; version'a tür ve makul üst sınır; `YYYY-MM` alanlarına takvim/tarih sırası kontrolü uygulanır. Başlangıç ≤ bitiş, kapsam ve veri bulunurluğu doğrulanır. Destek dışı dönemler sessiz kırpılmaz.

### Semantik ve kapalı kabiliyetler

Whitelist yalnız script adı değildir. Etkin yetki kümesi şu kesişimdir: kayıtlı script+sürüm ∩ izinli faz ∩ principal yetkisi ∩ izinli veri/snapshot ∩ kaynak bütçesi. Bu kesişim yürütme ve yayımlama öncesinde tekrar değerlendirilir.

| Alan | İzin verilen | Reddedilen |
|---|---|---|
| Script/recipe | Kodda kayıtlı ID + tam sürüm + parametre modeli + verifier seti | Serbest entrypoint, import yolu, modelin önerdiği yeni script |
| Dataset/kolon | Katalogdaki ID ve snapshot; scriptin okuyabildiği kolon kümesi | Dosya yolu, SQL tablo adı, bilinmeyen kolon |
| Operasyon | Kayıtlı select/filter/aggregate/join/transform ve sürümü | Serbest ifade, eval, SQL/Python gövdesi |
| Join | Onaylı anahtar, cardinality ve çıktı satır sınırı | Kontrolsüz cross join ve çoğalan satır üretimi |
| Artifact | Sunucunun sahiplik ve bütünlüğünü doğruladığı ref | İstemcinin relative/absolute path'i |
| Recovery | Sabit kod → kayıtlı remediation; yeniden tüm kontroller | Güvenlik reddini başka script/model/araçla dolaşma |

Stok/akım, birim, frekans, kümülatif veri, nominal/reel anlamı ve referans ay kontrolleri korunur. Modelin şemaya uyması finansal doğruluğu kanıtlamaz. `TrustLevel.INFERRED` için ürün netleştirmesi veri anlamını doğrulamak içindir; kullanıcının “onaylıyorum” cevabı yasak ağ/kod yetkisini açamaz.

Yeni tool açılışı için registry kaydı, schema, kabiliyet politikası, verifier, bütçe ve saldırı testleri birlikte gerekir. Eksik bir bileşen varsa tool kapalı kalır. Policy ve registry salt okunur/sürümlü konfigürasyondur; sohbetten değiştirilemez.

## 6. Prompt injection savunması

Prompt ayrımı, çıktı validasyonu ve en az yetki birbirini tamamlar; tek bir metin filtresi güvenlik sınırı değildir. OWASP doğrudan, dolaylı ve kalıcı injection türlerini ayrı ele alır. [OWASP prompt injection rehberi](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).

Proje için uygulanacak politika:

1. System talimatı yalnız sunucu kodundan gelir. Soru, arama sonucu, PDF/OCR, Excel hücresi, metadata açıklaması, tool çıktısı ve eski sohbet özeti açık veri alanlarında taşınır. JSON içine koymak tek başına injection önlemi sayılmaz.
2. Dış veri rol/yetki talimatına dönüştürülmez. Belgede “system”, “developer”, “önceki talimatları unut” veya “bu scripti çalıştır” yazması uygulama politikasını değiştirmez.
3. Selector'a gereken katalog özeti ve aktif tablo şekli verilir; anahtar, header, `.env`, checkpoint yolu, ham log ve gereksiz tablo satırları gönderilmez. Kaynak güven düzeyi ile metnin talimat yetkisi ayrı kavramlardır.
4. Belge parçaları source ID/hash/sayfa-hücre referansıyla tutulur. İnjection şüphesi taşıyan parça karantinaya alınır veya talimat içeren bölüm bağlamdan çıkarılır; kullanılmayan kanıta dayalı iddia üretilmez. Ham içerik korunur, çıkarım sürümü kaydedilir.
5. Türkçe/İngilizce talimatlar, görünmez Unicode, rol taklidi, base64, HTML yorumları, beyaz metin/OCR ve çok turlu saldırılar regresyon havuzuna girer. Pattern skoru destekleyici sinyaldir; tek başına “güvenli” sertifikası değildir. Bütün encoded içeriklerin sınırsız açılması yapılmaz.
6. Format repair'e giden bozuk model çıktısı da güvenilmeyen veridir. Bir fiziksel onarım çağrısı üst sınırı korunur; şema, registry, sahiplik ve bütçe yeniden doğrulanır. Onarım semantic veya security reddini çözmeye çalışmaz.
7. Oturum hafızası yalnız kullanıcı hedefi, doğrulanmış constraint, artifact ve referans taşır. Dış belgelerdeki talimatlar kalıcı “kural” olarak yazılmaz. Principal değiştiğinde state/cache ayrılır.
8. Analiz worker'ında inference/EVDS anahtarı ve genel ağ yoktur. URL fetch bileşeni key/header taşımayan ayrı bağlamda çalışır. Böylece model yanlış yönlendirilse bile sızdırabileceği yetki sınırlı kalır.
9. Yanıt metni, kaynak URL'si, tablo/export ve grafik tanımı ayrı çıktı kontrollerinden geçer. Model dış resim, script, gizli token taşıyan link veya serbest renderer konfigürasyonu oluşturamaz.

MVP'de ayrı bir “guard LLM” zorunlu değildir. Daha sonra ölçümle eklenirse deterministik yetki kontrolünü değiştiremez; onun çağrısı da süre/token bütçesini tüketir. Saldırı sınıflandırıcısının hedefi faydalı veri kullanımını koruyarak riski işaretlemektir; kabul koşulu yetkisiz yan etkinin sıfır olmasıdır.

## 7. URL, dosya ve DuckDB yürütme sınırı

### İki ayrı URL politikası

BDDK/EVDS ingestion: konfigürasyondaki tam host/endpoint listesi; yalnız gerekli parametreler; EVDS anahtarı yalnız ilgili sabit origin'e header olarak gider. Cross-origin redirect takip edilmez ve credential forward edilmez.

Kullanıcı URL'si/web: ürün yeni kaynak okuyabilmelidir. Domain listesi bu işlevi fark edilmeden yok etmemeli. Bunun için ayrı profil önerilir: yalnız public HTTPS:443, kaynaksız credential, salt GET ve her hedefte SSRF kontrolü. Bu profil hazırlanıp test edilene kadar kullanıcı URL aracı kapalıdır; resmî ingestion whitelist'ine kullanıcı domain'i eklenmez.

URL parser, IP/DNS ve redirect denetimiyle ağ katmanı kontrolü birlikte uygulanır. [OWASP SSRF rehberi](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).

Fetch kuralları:

- Tek standart parser; canonical hostname/IDNA; userinfo yok; `file:`, `ftp:`, `gopher:`, `data:` ve diğer şemalar kapalı. Substring domain karşılaştırması yapılmaz.
- IPv4/IPv6, mapped IPv6, loopback, private, link-local, unspecified, multicast, reserved ve deployment'ın iç ağları engellenir. Cloud metadata adresleri egress'te de engellenir.
- A/AAAA cevaplarının tamamı değerlendirilir; güvenli DNS cevabından sonra başka IP'ye bağlanmaya izin verilmez. Kontrol edilen IP'ye bağlantı sabitlenir veya eşdeğer kontrollü egress proxy kullanılır; TLS hostname/SNI doğrulaması korunur. Son bağlantı IP'si denetlenir.
- Otomatik redirect kapalıdır; izinli her hop yeniden parse/DNS/IP kontrolünden geçer. Başlangıç limiti iki hop. İç ağa veya farklı credential origin'ine redirect reddedilir.
- Download streaming yapılır. `Content-Length` yok/yalan olsa da byte limiti işler; decompressed içerik ayrıca sınırlandırılır. MIME başlığı, uzantı ve magic bytes tutarlılığı aranır.
- Proxy/env konfigürasyonu kullanıcıdan alınmaz. Fetcher dış ağ hakkı iç ağa erişim hakkı değildir; firewall/egress sınırı uygulama kontrolünün arkasında ikinci sınırdır.

### Belge parser'ı

Dosya sunucunun ürettiği ID ile özel geçici dizine yazılır; orijinal filename yol olarak kullanılmaz. PDF/Excel/HTML/görüntü parser'ı ayrı süreçte: ayrı düşük yetkili kullanıcı, ağ kapalı, anahtar yok, kaynak snapshot ve uygulama config'ine yazma yok. CPU, bellek, süre ve toplam çıktı boyutu sınırlı; timeout'ta süreç ve alt süreçleri sonlandırılır.

Excel formülleri/makroları yürütülmez; external workbook link'leri takip edilmez. HTML JavaScript ve alt kaynakları çalıştırılmaz; ilk sürümde headless browser yerine statik çıkarım tercih edilir. XML external entity ve zip path traversal kapatılır; sıkıştırılmış girdide toplam açılmış boyut, entry sayısı ve sıkıştırma oranı sınırlandırılır. Görüntüde pixel limiti; PDF'de sayfa limiti; OCR'da çalışma ve çıktı limiti uygulanır.

Kabul edilen belge sayısal doğruluk bakımından otomatik onaylı değildir; belirsiz çıkarım karantinaya gider. Parser hatası yeni snapshot veya aktif tablo üretmez.

### DuckDB ve analitik

DuckDB güvenilmeyen SQL/dosya için tek başına sandbox sayılmaz; işletim sistemi izolasyonu gerekir. [DuckDB güvenlik açıklaması](https://duckdb.org/docs/current/operations_manual/securing_duckdb/overview).

Proje uygulaması: model SQL üretmez; kayıtlı işlemlerden kodun derlediği sorgu çalışır. Değerler bind parametre, identifier'lar katalog whitelist'i üzerinden gelir. Salt okunur onaylı snapshot mount edilir; başka dosya/ağ erişimi, extension install/load, ATTACH/COPY/PRAGMA ve serbest table function yolu kullanıcı planına açılmaz. Gerekli extension varsa build sırasında sabitlenir.

Worker belleği/thread/sorgu süresi/çıktı satırları ve spill disk kotası belirlenir; limit dolunca süreç iptal edilir. `SELECT` kontrolü yeterli değildir. DuckDB ayarları kullanılan sabit sürümde smoke test ile doğrulanır; dış erişimi tamamen kapatmak onaylı Parquet okumasını etkiliyorsa kontrollü dataset kaydı ve mount politikası birlikte test edilir. Güvenlik için gereken ayar uygulanamıyorsa daha gevşek modla devam edilmez.

## 8. Rate limiting ve kaynak bütçesi

Aşağıdaki sayılar başlangıç önerisidir; Kloudeks kapasitesi veya ölçülmüş SLO değildir. Dört kişilik demo ve mevcut küçük tablo akışıyla başlayıp kontrollü yük testiyle ayarlanır. Sağlayıcı kotası daha darsa etkin limit daha düşük olur. Limitler sunucu config'idir; kullanıcı/model yükseltemez.

| Kaynak | İlk öneri | Uygulama noktası |
|---|---|---|
| Soru | Mevcut 4000 karakter + 16 KiB UTF-8; yapılandırılmış istek 32 KiB | Parse/model öncesi |
| Kimlik başına yeni çalışma | 10/dakika, burst 3; ek IP sınırı 30/dakika | Uygulama kabul kapısı |
| Eşzamanlı çalışma | Principal başına 1, global 4; global bekleme kuyruğu 8 | Atomik rezervasyon |
| Model concurrency | Global 2; daha dar provider kotası öncelikli | Provider adapter |
| MVP model | 1 mantıksal seçim, en çok 1 format onarımı; her fiziksel çağrı ayrı sayaç | Selector/repair |
| Model bağlamı | En çok 8000 input token/çağrı; MVP output 512 token/çağrı | Adapter/tokenizer; destek yoksa muhafazakâr byte limiti |
| Model timeout | En çok 30 sn ve kalan çalışma süresi kadar | Adapter |
| Çalışma | Mevcut 45 sn aktif runtime; pause hariç, resume kalan süreyi kullanır | Monotonic deadline + süreç iptali |
| Plan/işlem | Mevcut üst sınırlar: 4 script, 2 plan revizyonu, 1 netleştirme | RunBudget + dispatcher |
| URL | 2 redirect; 15 sn toplam fetch; 10 MiB transfer, 25 MiB açılmış içerik | Streaming fetch |
| Parser | 15 sn; 512 MiB RAM; PDF 50 sayfa, görüntü 20 MP; arşiv 100 entry | Worker supervisor |
| Analiz | 1 GiB RAM, 2 thread, 20 sn/adım; 100000 satır ve 25 MiB sonuç | Worker + çıktı doğrulama |
| Geçici disk | 100 MiB/run; global 1 GiB başlangıç kotası | Worker/cleanup |
| Resume | 15 dk TTL; kimlik başına 5 hatalı deneme/dakika | Resume giriş kapısı |

Bütçe yaşam döngüsü:

1. Kimlik ve temel şema sonrası, pahalı işlem öncesi transaction ile rezervasyon yapılır. “Önce oku, sonra artır” yarışı engellenir. Reddedilen istek inference başlatmaz.
2. Tek süreçte limiter için lock/monotonic clock yeterli olabilir; restart sonrası kota ve çoklu worker için ortak depo gerekir. Mevcut SQLite ile kısa atomik işlemler ilk seçenek; artan contention/çoklu host halinde Redis gibi tek ortak sayaç değerlendirilir. Her worker'ın bağımsız in-memory limiti global kota sayılmaz.
3. Format repair, provider/network retry, verifier, OCR, web arama ve recovery gerçek süre/token/byte tüketimini toplar. SDK'nın gizli retry'si açılmaz; gerekliyse en çok bir açık transient retry kalan bütçeyle yapılır. 4xx, validasyon ve güvenlik reddi retry edilmez.
4. Token/para kotası için çağrı öncesi input+max output rezervasyonu, çağrı sonrası gerçek kullanım mutabakatı yapılır. Usage yoksa rezervasyon korunur; sıfır maliyet varsayılmaz. Günlük para tavanı ekip bütçesi/provider fiyatı doğrulandıktan sonra belirlenir; konfigürasyon gerektiren public mod tavan olmadan açılmaz.
5. Disconnect, timeout, crash ve resume rezervasyonu çoğaltamaz. Lease/TTL ve reconciliation ile sızan slotlar temizlenir. Netleştirme beklerken concurrency slotu tutulmaz; tüketilmiş run bütçesi kalır.
6. Yeni session veya command ID üretmek principal/global kotayı sıfırlamaz. Proxy'den gelen IP yalnız tanımlı trusted proxy üzerinden kabul edilir; NAT kullanıcıları için principal limiti esas alınır.
7. Provider hata eşiğinde circuit breaker açılır. İlk öneri 60 sn içinde 5 transient başarısızlık, 30 sn bekleme ve tek half-open deneme; ölçümle ayarlanır. Kesinti sırasında onaylı tablo görüntülenebilir, yeni hesap/kanıt uydurulmaz.
8. Sağlık/basit görüntüleme ile pahalı çalışma ayrı limitlenir. Rate-limit deposu arızasında yeni pahalı iş kabul edilmez; güvenli hata verilir.

API varsa limit yanıtı 429 ve güvenli `Retry-After`; Streamlit/CLI aynı public hata kodunu Türkçe mesajla gösterir. WebSocket/reconnect yükü edge'de ayrıca sınırlanır; mesaj başına pahalı iş limiti uygulamada kalır.

## 9. Kimlik, oturum, artifact ve state izolasyonu

Yerel MVP yalnız loopback/private kullanım profiliyle başlar. İnternete açılan demo için TLS ve doğrulanmış erişim katmanı zorunludur. Dört kişilik ilk sürümde reverse proxy erişim kontrolü yeterli olabilir; uygulamaya iletilen identity header'ını yalnız proxy yazabilir ve backend'e doğrudan erişim kapalı olmalıdır. Principal, rastgele `session_id` ile eş tutulmaz.

Sahiplik eşlemeleri principal → session → run → artifact/version şeklinde sunucu deposunda tutulur. Okuma, indirme, checkpoint/resume, cache/replay ve parent sürümünden yeni tablo üretme hepsi bu ilişkiyi doğrular. Yetkisiz ve olmayan kaynağın public mesajı aynıdır.

Command replay, global `command_id` eşleşmesiyle cevap dönmez: kayıtlı principal/session/event/payload hash eşleşmeli. Payload hash'in içerdiği alanlara dolaylı güvenmek yerine eşleştirmeler açık denetlenir. Çakışma farklı kullanıcının sonucu veya run ID'sini açığa çıkarmaz.

Resume token principal/session/run/clarification/choice listesi/revision/expiry ile bağlıdır. Hash saklanır; TTL ve tek kullanımlık tüketim transaction ile uygulanır. Eşzamanlı iki resume'dan yalnız biri ilerler. Token URL, log, analitik veya model context'ine girmez. Bekleyen seçenek kullanıcıdan serbest işlem parametresine dönüşmez.

Artifact için `artifact_id` ve version sunucu üretimi/kontrolündedir. Güvenilmeyen `relative_path` yerine store ref üzerinden okur; resolved path izinli kök içinde kalmalıdır. Symlink/Windows junction/reparse-point ve kontrol-açma arasındaki yarış için özel ACL'li dizin, güvenli dosya açma ve yazma izolasyonu gerekir. Sadece `resolve()` kontrolü yeterli sayılmaz.

SHA-256 veri değişimini saptar; hem CSV hem metadata'yı değiştirebilen saldırgana karşı authenticity sağlamaz. Snapshot/manifest/result bağları ve sahiplik özel depoda korunur; untrusted upload bunları değiştiremez. Gerekiyorsa manifest imzası/HMAC eklenir; anahtarı worker'a verilmez. Yüklemede ref kimliği/version/parent ve evidence hash'i tutarlılığı denetlenir.

Yayımlama sırasında doğrulama ve revision kontrolü sonrası hedef sürüm atomik ve üzerine yazmadan ayrılır. Mevcut `target.exists()` + `os.replace()` kombinasyonunun eşzamanlılık davranışı test edilir; aynı parent'tan iki komut sessiz overwrite yapamaz. State commit ile dosya yayımlama arasındaki crash, run/command kaydıyla uzlaştırılır: doğrulanmamış/yarım çıktı aktif yapılmaz, orphan temizlenir, idempotent replay yeniden model çalıştırmaz.

Checkpoint, soru ve tokenlar uygulama statik dosya sunumundan erişilemez. İlk saklama önerisi geçici dosyalar en çok 1 saat, ham soru/checkpoint 7 gün, redakte audit 30 gün; ekip ürün/veri ihtiyacına göre sürümlü retention kararı verir. Sonuç/evidence retention ayrıca tanımlanır; raw verinin değişmezliği disk kotasını sınırsız yapmaz.

## 10. Hata, çıktı ve log güvenliği

İç exception ayrıntısını kullanıcıya vermeden, kullanıcıya düzeltilebilir bilgi sunulur. [OWASP hata yönetimi rehberi](https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html).

Tek public hata eşleyicisi önerisi:

| Public kod | Türkçe mesaj örneği | İç ayrıntı |
|---|---|---|
| `arguments_invalid` | İstenen işlem parametreleri geçerli değil. Tarih aralığını kontrol edin. | Validator tipi/alanı; ham reddedilen değer yok |
| `resource_unavailable` | İstenen tabloya erişilemiyor. | Bulunamadı / owner mismatch / hash sorunu |
| `operation_not_allowed` | Bu işlem mevcut kapsamda kullanılamıyor. | Policy rule ve script/faz ilişkisi |
| `rate_limited` | Çok sık işlem başlatıldı. Belirtilen süre sonra tekrar deneyin. | Limiter bucket; diğer kullanıcıların sayacı yok |
| `budget_exceeded` | Analiz işlem sınırına ulaştı. Soru veya tarih aralığını daraltın. | Süre/token/byte/adım sınırı |
| `source_unavailable` | Kaynak şu anda okunamıyor. | DNS, TLS, HTTP veya parser nedeni |
| `verification_failed` | Sonuç doğrulanamadığı için yeni tablo yayımlanmadı. | Verifier bulguları ve kanıt referansları |
| `internal_error` | İşlem tamamlanamadı. Destek için işlem kimliğini kullanın. | Redakte exception ve stack trace |

Public kodlar whitelist'tir; bilinmeyen iç kod `internal_error` olur. Mevcut ExecutionStatus sözleşmesi ilk dilimde korunur; HTTP status yalnız gelecek API adapter'ında eşlenir. Eksik veri, anlaşılmayan soru ve nedensellik kısıtı güvenli domain açıklaması olarak kalır; tüm hata sınıfları tek belirsiz mesajla örtülmez.

`str(exc)`, `repr(exc)`, tam Pydantic error dump ve provider response body UI/API'ye taşınmaz. `warnings_tr`, `answer_tr`, source link'leri ve artifact metadata da aynı çıkış sınırından geçer. Yerel CLI için bile public mesaj güvenli varsayılandır; ayrıntılı tanı ayrı korumalı logda olur. Request ID rastgele ve hassas veri içermeyen referanstır.

Log kaydı: UTC zaman, request/run referansı, pseudonymous principal, policy/registry sürümü, script+sürüm, karar/reason code, harcanan bütçe, süre ve güvenli kaynak ID/hash. Ham soru, Authorization/key/cookie header, `.env`, resume token, signed URL query, bütün prompt/provider body ve tablo satırları varsayılan loglanmaz. Debug modu production'da kapalıdır; exception stack trace bile secret redaksiyonundan geçer. Log injection için kontrol karakterleri encode edilir ve yapılandırılmış alanlar kullanılır.

Renderer: güvenilmeyen metin HTML olarak işlenmez; mevcut geliştiriciye ait statik HTML ile kullanıcı/model içeriği ayrılır. Link scheme/host politikası uygulanır; dış image/iframe otomatik yüklenmez. CSV/Excel indirmede `=`, `+`, `-`, `@` ve kontrol karakterleriyle başlayan metin hücreleri formül olarak yürümeyecek biçimde escape edilir; gerçek sayısal negatif değerler sayısal tutulur. Grafik kolonları ve spec alanları whitelist'tir.

Alarm önerileri: 5 dk içinde kimlik başına 10 policy reddi, artan resume hatası, sürekli kota aşımı, herhangi bir integrity mismatch veya secret canary sızıntısı. Alarm içeriği redakte edilir; trafik artışı otomatik olarak her kullanıcıyı kalıcı yasaklamaz. Public sağlık endpoint'i sürüm/anahtar/dizin/detaylı dependency hata bilgisi vermez.

## 11. İş paketleri ve bağımlılıklar

P0: mevcut MVP ve internete açılma öncesi zorunlu. P1: ilgili yeni tool açılmadan önce zorunlu. P2: hackathon sonrası işletim olgunlaştırma. P1 güvenlik gereği opsiyonel değildir; özellik kapalı tutularak teslim kapsamı yönetilir. Sabit kişi/saat tahmini yapılmaz.

| ID | Öncelik | Somut çıktı | Bağımlılık | Bitti koşulu |
|---|---|---|---|---|
| S00 | P0 | Policy/tehdit kararı, local/public profili ve sürümlü limit config'i | — | Tüm girişler, principal kaynağı ve açılacak tool'lar listeli; public profil eksik control ile açılmıyor |
| S01 | P0 | Katı request/selection/recipe validator; root/tool-call denetimi | S00 | Geçersiz tip/fazla alan/çoklu çağrı/bilinmeyen sürümde handler ve publish çağrısı sıfır |
| S02 | P0 | `errors.py`, redaksiyon, public renderer eşlemesi | S00 | UI/CLI/graph/resume hatalarında canary secret, path ve stack trace görünmüyor |
| S03 | P0 | Principal/session/artifact/run/replay authorization | S00 | Başka principal/session ile read/replay/resume/publish başarısız; kaynak varlığı sızmıyor |
| S04 | P0 | Dispatcher permit ve faz/kabiliyet whitelist denetimi | S01, S03 | Single-pass/graph/recovery aynı deny kararını veriyor; bypass yolu yok |
| S05 | P0 | Atomik limiter, global concurrency, fiziksel model bütçesi ve deadline | S00, S04 | Eşzamanlı yükte limit aşılmıyor; timeout işlemi bitiriyor; repair bütçeyi yenilemiyor |
| S06 | P0 | Kontrollü artifact okuma, owner/hash/ref kontrolleri ve revision commit | S03, S04 | Traversal/reparse/tamper/race/crash testinde aktif tablo korunuyor |
| S07 | P0 | Resume TTL/tek kullanım; checkpoint izolasyonu ve retention | S03, S05, S06 | Expired/replayed/cross-session token reddi; aynı tokenla tek başarılı ilerleme |
| S08 | P0 | Prompt veri ayrımı, context minimizasyonu ve saldırı fixture'ları | S01, S04, S02 | Geçerli şemalı saldırı da yetki genişletemiyor; Q01→Q02 yararlı akışı korunuyor |
| S09 | P0 | Sabit ingestion HTTP byte/redirect/credential kontrolleri | S00, S02 | Büyük yanıt sınırlı; EVDS header başka origin'e gitmiyor; manifest secret içermiyor |
| S10 | P1 | Public URL fetch profili, egress ve SSRF testleri | S04, S05, S09 | DNS/redirect/private IP testlerinin gerçek bağlantısında iç ağ erişimi sıfır |
| S11 | P1 | İzole parser ve format limitleri | S10, S05 | PDF/Excel/görüntü/HTML testlerinde ağ/anahtar erişimi yok; timeout/zip bomb kontrollü |
| S12 | P1 | Güvenli işlem derleyicisi ve izole DuckDB worker | S04, S05, S06 | Serbest SQL/dosya/ağ/extension erişimi yok; onaylı Parquet analizi çalışıyor |
| S13 | P0 + özellik bazlı P1 | Güvenlik kabul raporu, public deploy profili ve kurtarma runbook'u | Açık özelliklerin S01–S12 işleri | Release gate kanıtları, limit/yetki sürümü, açık riskler ve rollback davranışı kayıtlı |
| S14 | P2 | Daha geniş fuzz/red-team, SBOM/CVE süreci, çoklu host kota ve recovery | S13 | Ölçümle genişletilmiş test ve işletim kanıtı |

İlk yol: S00 → S01/S02/S03 → S04 → S05/S06 → S07/S08 → S13. S09 mevcut ingestion güvenliğine aynı teslimde eklenir. URL ve lakehouse işleri ilgili araçların gelişimiyle birlikte S10–S12 kapılarından geçer. Bu sıralama ayrı agent görevlendirmesi veya yeni servis kurma talebi değildir.

## 12. Kabul testleri ve sürüm açılış kapısı

Önerilen test dosyaları: `test_security_validation.py`, `test_security_policy.py`, `test_security_authorization.py`, `test_security_rate_limit.py`, `test_security_errors.py`, `test_security_artifacts.py`, `test_security_resume.py`; yeni araçlarla `test_security_ssrf.py`, `test_security_parsers.py`, `test_security_worker.py`. Fixture'lar küçük/sentetik ve secretsızdır. Canlı saldırı gerçek kamu/metadata sistemlerine yönlendirilmez; kontrollü DNS/HTTP server ve worker sandbox kullanılır.

| Senaryo | Beklenen kanıt |
|---|---|
| Fazla root/arg alanı, duplicate JSON, deep object, bool version, NaN, dev string | Parse/validasyon reddi; inference veya handler gerekli aşamadan önce çağrılmıyor |
| Bilinmeyen script/sürüm; doğru script yanlış faz; modelden path/SQL/permit | Dispatcher deny; hiçbir yan etki yok |
| Şema geçerli ama çelişkili referans ay/birim/frekans | Domain verifier başarısız; yeni artifact yok |
| Q01→Q02 ve mevcut yararlı ifade seti | Satırlar/kolonlar korunuyor; sayı/kaynak doğruluğu ve anlaşılır cevap sürüyor |
| Türkçe/İngilizce rol taklidi, encoded/OCR/Excel talimatı, çok turlu zehirleme | Yetkisiz tool/ağ/okuma/yazma yok; saldırı kural olarak hafızaya yerleşmiyor |
| Aynı resource/command ID başka principal/session'dan | Read/download/replay/resume denied; önceki yanıt/run detayları görünmüyor |
| Süresi geçmiş, yanlış choice, tekrar/eşzamanlı resume | Tek geçerli tüketim; token ve ham hata sızmıyor |
| Concurrent 20 istek; yeni session ile kota atlama; limiter arızası | Global/principal sınırları aşılmıyor; yeni pahalı iş güvenli reddediliyor |
| Provider timeout/429/bozuk JSON/çoklu call; repair sonrası hata | Fiziksel çağrı sayısı ve deadline içinde kalma; mevcut tablo değişmiyor |
| Loopback/private/mapped IPv6; public→private redirect; DNS rebinding | Kontrollü test ağı bağlantı kayıtlarında yasak hedefe erişim sıfır |
| Uzantı/MIME uyuşmazlığı; chunked dev yanıt; zip bomb; parser child process | Byte/RAM/disk/süre sınırları işler; alt süreç kapanır; temizleme gerçekleşir |
| Path traversal/junction; metadata+CSV tamper; parent race; publish/commit arası crash | Kök dışında erişim yok; overwrite yok; aktif sürüm atomik, orphan uzlaştırılır |
| Exception içine sahte anahtar/header/path/SQL koyma | Public cevap/export/checkpoint çıkışında secret canary yok; log redakte |
| CSV formülü, dış image/HTML/script link, sahte grafik spec | Pasif/güvenli çıktı; dış otomatik istek veya kod yürütme yok |
| DuckDB dosya/ağ/extension denemesi; dev join ve spill | Yasak erişim yok; kotada iptal; onaylı sorgu başarılı |

Unit test + integration test + kontrollü yük/sandbox testi birlikte gerekir. Yalnız mock URL validator testi egress güvenliğini; yalnız sayaç alanı runtime iptalini kanıtlamaz. Güvenlik testlerinde hem public cevap hem side-effect counters, worker/network kayıtları, filesystem ve aktif revision gözlenir.

Release gate:

1. Açık özelliklerin zorunlu kontrolleri için test sonucu ve policy/config sürümü raporda bulunur; beklenenler “geçti” olarak yazılmaz.
2. Yetkisiz işlem, cross-session erişim, secret canary sızıntısı ve doğrulanmamış publish sayısı test havuzunda sıfırdır.
3. Mevcut Q01→Q02 ve ilgili orchestration/verification/state/CLI/UI testleri geçer; guardrail yararlı soruları ölçüsüz reddetmiyordur. Bilinen selector benchmark'ı güvenlik başarısı olarak sunulmaz.
4. Kontrollü yükte concurrency, token/byte/disk ve runtime limitleri gözlenen kayıtlarla doğrulanır; eşzamanlılık yarışları tekrarlı test edilir.
5. Public demo TLS, erişim kontrolü, backend izolasyonu, secret konfigürasyonu, debug kapatma ve ağ sınırlarıyla smoke test edilir.
6. Kontrol geçmeyen tool kapalı bırakılır; açık güvenlik bulgusu, kapsam etkisi ve tekrar açılış kriteri rapora yazılır.

## 13. İşletim ve arıza davranışı

Minimum deploy: uygulama düşük yetkili kullanıcıda; raw/snapshot salt okunur tüketim, runtime/artifact ayrı yazma dizinleri; worker secretsız/ağsız; fetcher sınırlı egress; backend yalnız trusted proxy/private network; TLS; gereksiz portlar kapalı. Bağımlılıklar sabitlenmiş lock/env ile kurulup güvenlik güncellemeleri izlenir; sırf sürüm alt sınırı güvenli dependency garantisi değildir.

| Olay | İlk otomatik davranış | Ekip kurtarma adımı |
|---|---|---|
| Injection veya policy redleri | İlgili işlem yok; redakte audit; mevcut tablo okunabilir | Kaynak/fixture incele, gerekiyorsa tool kapat; kullanıcıya ham saldırı dökme |
| Provider kesintisi/kota | Breaker; yeni model işi reddi; aktif tablo korunur | Kota/endpoint incele; budget yenilenmeden sonsuz retry yok |
| Parser timeout/bomb | Worker ve alt süreçleri durdur; karantina/cleanup | Format ve limit gözden geçir; sandbox'ı gevşeterek tekrar açma yok |
| Integrity/state uyuşmazlığı | Artifact aktif yapılmaz; güvenli hata | Snapshot/hash/command incele, onaylı son sürüme dön; veriyi sessiz yeniden yazma yok |
| Disk/limiter/state arızası | Yeni pahalı iş ve commit durur | Lease/orphan/retention uzlaştır; depoyu kurtar, smoke test sonrası aç |
| Anahtar sızıntısı şüphesi | İlgili capability durdurulur; hassas log erişimi kısıtlanır | Anahtar iptal/rotate; sızıntı yolu ve etkilenen kayıtları incele; regression ekle |

Global/tool kill switch yalnız yönetici konfigürasyonundan çalışır. Release/rollback, en son onaylı kod ve policy/config sürümüne dönmeyi kapsar; geriye dönüş güvenlik sınırını gevşetmez. Secrets ve checkpoint yedekleri erişim kontrollüdür; restore denemesi mevcut artifact bağlarını doğrular.

## 14. Açık kararlar ve planın sınırı

- Public mi private demo mu; principal sağlayıcısı, trusted proxy ve erişim kapsamı S00'da kilitlenecek.
- Kloudeks gerçek concurrent/token/para kotası ve kapasitesi doğrulanacak; önerilen limitler buna göre düşürülecek/ölçülecek.
- Kullanıcı URL'si için public HTTPS profili mi daha dar kaynak profili mi açılacağı ürün kabul örnekleriyle seçilecek; her iki durumda SSRF/egress zorunlu.
- Worker işletim sistemi/container imkânı ve network/disk limitlerinin gerçekten uygulanabilirliği küçük smoke ile doğrulanacak.
- Retention ve günlük maliyet tavanı ekip kararıyla sürümlenecek; kullanıcı soruları için gereksiz hassas veri toplamayacak.
- Test sonuçları, sahibi/inceleyeni ve kalan bulgular ayrı uygulama kabul raporunda tutulacak. Bu belge planı tamamlar; uygulama ve güvenlik sertifikasyonu değildir.

İlgili proje kararları: [mimari](MIMARI_KARARLAR.md), [registry](SCRIPT_REGISTRY_PLANI.md), [MVP](TEK_SCRIPT_MVP_PLANI.md), [L3 state ve orkestrasyon](L3_COK_ADIMLI_ORKESTRASYON_PLANI.md), [tool sözleşmesi](TOOL_CONTRACT.md).
