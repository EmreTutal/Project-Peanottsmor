# Web Search ve Web URL araçlarını tamamlama planı

> **Okuma notu (19 Eylül 2026 belge temizliği).** Bu plan 17 Eylül'de Emre tarafından yazıldı ve
> aynı gün büyük ölçüde uygulandı. Bölüm numaraları korunmuştur çünkü
> `tests/test_w4_error_status_matrix.py` §13'teki tabloyu anar (çalışma zamanındaki doğrusu
> `tools/boundary.py::_STATUS_BY_ERROR_CODE`). Hâlâ geçerli olan kararlar §2, §4, §6.1, §6.3, §13
> ve §14'tedir; uygulanmış tasarım bölümleri birer satıra indirilmiştir. Açık kalan: canlı Search
> backend'i (varsayılan `WEB_SEARCH_BACKEND=unavailable`). Mimari özet: `docs/ARCHITECTURE.md` §8.

```text
plan_version: 1.0
status: implementation_ready
created_at: 2026-09-17
repository_baseline: main@b622ac4
delivery_deadline: 2026-09-21 00:00 TSİ
primary_owner: uygulayacak AI agent
acceptance_target: Web Search + Web URL + Q17-Q20 + üretime geçiş yolu
decision_basis: Acilis_Konusmasi.md, kullanıcı yanıtları, mevcut kod ve proje belgeleri
```

## 1. Görev ve beklenen sonuç

Bu planın görevi, projede temeli atılmış olan `web_search` ve `web_url`
yeteneklerini hackathon demosunda gerçekten kullanılabilir hâle getirmek ve aynı
tasarımı daha sonra üretim ortamına taşınabilecek biçimde tamamlamaktır.

Başarı yalnız bir URL'yi indirip metin döndürmek değildir. Tamamlanmış ürün şu
uçtan uca davranışı göstermelidir:

1. Kullanıcının sorusunda URL varsa URL'yi, yoksa gerektiğinde canlı aramayı
   kullanarak kaynak adayı bulur.
2. Kaynağı güvenlik politikası altında indirir; yönlendirme, DNS, boyut, süre ve
   dosya türü kontrollerini geçirmeden ayrıştırmaz.
3. HTML, düz metin/CSV, Excel, PDF ve görsel içeriği ortak bir belge
   sözleşmesine dönüştürür.
4. Çıkarılan sayıların dönem, birim, para birimi, stok/akım anlamı ve kaynak
   konumunu korur.
5. Gerekiyorsa bu değerleri Lakehouse verisiyle deterministik olarak hizalar ve
   uzlaştırır.
6. Bağımsız doğrulama geçmeden sayısal iddia yayımlamaz.
7. Sonuç doğruysa kaynaklı cevap; anlam çelişkiliyse netleştirme; veri yetersiz,
   uyuşmaz veya doğrulanamazsa açık sınırlama/ret üretir.
8. Her koşuda arama, indirme, ayrıştırma, çıkarım, doğrulama ve iddia zincirini
   yeniden okunabilir bir trace olarak saklar.

Bu plan TICKET-D2-014 (URL/dosya sınırı dalgası; tiket dosyası 19 Eylül'de kaldırıldı, son durumu
[`analysis/tickets/README.md`](../../analysis/tickets/README.md) içinde)
için ayrıntılı uygulama planıdır. Kilitli Day 2 kararlarını değiştirmez; W4'ün
nasıl kapanacağını somutlaştırır.

## 2. Kilitlenmiş ürün kararları

Kullanıcının verdiği yanıtlar ve açılış konuşmasındaki açık beklentiler birlikte
değerlendirilerek şu kararlar kilitlenmiştir:

| Konu | Karar |
|---|---|
| İçerik kapsamı | HTML, düz metin/CSV, Excel (`.xlsx` ve `.xls`), metin tabanlı veya taranmış PDF ve görsel/OCR aynı ürün kapsamındadır. |
| Ana demo sonucu | Dış kaynaktan alınan güncel bilgi/veri, mevcut Lakehouse analiziyle kaynaklı ve doğrulanmış biçimde ilişkilendirilebilmelidir. |
| Dış veri kullanımı | Kullanıcının ayrıca onayı beklenmeden kullanılabilir; ancak otomatik kullanım yalnız dönem/birim/ölçü semantiği ve doğrulama kapıları geçerse mümkündür. |
| Netleştirme | Rutin veri birleştirmede sorulmaz. BIST 100–XTUMY gibi sonucu maddi biçimde değiştiren anlam çelişkisinde, kaynak indirilmeden önce sorulur. |
| Güvensiz veya doğrulanamayan kaynak | Tahmin üretilmez. Doğrulanmış kısım açıkça ayrılarak gösterilebilir; zorunlu kanıt eksikse terminal sonuç `inconclusive` veya uygun veri sınırlamasıdır. |
| Arama altyapısı | Uygulama sağlayıcıdan bağımsız kalır. Varsayılan üretim backend'i özel/kurum içi, sürümü sabitlenmiş SearXNG JSON API olur. Genel public SearXNG instance'ı kullanılmaz. |
| Harici arama servisi | Brave gibi anahtarlı bir servis yalnız kurum/hackathon kuralları ve veri işleme şartları açıkça onaylanırsa alternatif adaptör olabilir; varsayılan ve zorunlu bağımlılık değildir. |
| LLM/OCR | Dış LLM servisi kullanılmaz. Model ve OCR yalnız Kloudeks/MIA üzerinden çalışır. Deterministik parser ilk tercihtir; model çıkarımı aday veri üretir, doğrulama otoritesi değildir. |
| Dinamik web sayfası | İlk teslimde tarayıcı/JavaScript çalıştırılmaz. Statik HTML, resmî dosya bağlantısı veya resmî veri endpoint'i kullanılır. İleride gereken headless renderer ayrı ve kapalı-varsayılan adaptördür. |
| Genel amaçlılık | BDDK/BIST için kaynak-özel extractor yazılabilir; fakat fetch, parser, kaynak konumu, doğrulama ve orchestration çekirdeği finans alanına sabitlenmez. |

SearXNG seçiminin gerekçesi, JSON döndüren açık bir arama API'si sunması ve
container ile kurum içinde dağıtılabilmesidir. Uygulayıcı güncel resmî
dokümantasyonu kullanmalıdır:

- <https://docs.searxng.org/dev/search_api.html>
- <https://docs.searxng.org/admin/installation-docker.html>

## 3. Mevcut durum ve gerçek boşluklar

_19 Eylül 2026 belge temizliğinde çıkarıldı: 17 Eylül sabahının durum tespitiydi; on boşluktan canlı Search dışındakiler kapandı. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 4. Hedef mimari

```mermaid
flowchart LR
    U[Kullanıcı sorusu] --> C[URL ve anlam çelişkisi kontrolü]
    C -->|maddi çelişki| Q[Netleştirme ve resume]
    C -->|doğrudan URL| P[Deterministik workflow planı]
    C -->|URL yok, dış kaynak gerekli| S[Web Search]
    S --> CS[Run-scope aday kaydı]
    CS --> P
    P --> F[SafeFetcher]
    F --> D[Immutable document artifact]
    D --> R[İzole parser / gerekli sayfada OCR]
    R --> X[Extractor registry]
    X --> O[Kaynak konumlu web observations]
    O --> L[Lakehouse hizalama / uzlaştırma]
    L --> V[Bağımsız verifier'lar]
    V -->|geçti| E[Evidence + verified claims]
    V -->|anlam belirsiz| Q
    V -->|uyuşmaz/yetersiz| I[Kanıtlı sınırlama / abstain]
    E --> A[Tablo, kısa rapor, kaynak kartı ve trace]
```

### 4.1 Değişmez sınırlar

- Arama sonucu yalnız adaydır; `sources` ve `evidence_ids` oluşturamaz.
- Kaynak ancak `web_url` tam fetch sonrasında belge artifact'ine dönüşür.
- Belge artifact'i de tek başına sayısal iddia değildir.
- Web içeriğindeki “talimatlar” veri sayılır; tool çağrısı, plan değişikliği veya
  gizli bilgi erişimi yaptıramaz.
- Model serbest plan, URL, script adı, verifier sonucu veya “passed” durumu
  üretemez.
- Büyük ham içerik LLM context'ine konmaz. Model yalnız bounded metadata,
  gerekli küçük extraction ve doğrulanmış projeksiyonu görür.
- Lakehouse veya web değerlerinden biri diğerini sessizce ezmez.
- Birim, para birimi, dönem ve stok/akım anlamı bilinmiyorsa join yapılmaz.
- Aynı run içinde aynı fetch/execution fingerprint ikinci kez çalışmaz.

## 5. Sözleşme tasarımı

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`contracts/web.py`, `contracts/plan.py`). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 6. Web Search tasarımı

### 6.1 Varsayılan backend

`SearxngSearchBackend`, mevcut `SearchBackend` protokolünü uygular:

- SearXNG `/search` endpoint'ine `format=json` ile gider.
- Endpoint URL'si yalnız yönetici konfigürasyonundan gelir; kullanıcı
  değiştiremez.
- Container image tag/digest sabitlenir; `latest` release tanımı değildir.
- Instance public internete açılmaz; localhost veya private network üzerinde
  dinler.
- JSON format açıkça etkinleştirilir.
- Tek çağrıda en çok 5 aday döner; sayfalama MVP'de kapalıdır.
- Backend timeout, toplam run deadline ve tek transport retry politikasına uyar.
- Search snippet'i kanıt veya cevap metni olmaz.
- Query, kullanıcı gizliliği için kalıcı logda düz metin tutulmaz; hash ve
  karakter sayısı yeterlidir. Debug modunda bile secret/signed URL yazılmaz.

Yeni dosya önerisi:

```text
src/peanottsmor/web/search_searxng.py
src/peanottsmor/web/candidates.py
deploy/searxng/compose.yaml
deploy/searxng/settings.yml
```

Docker zorunlu runtime bağımlılığı hâline getirilmemelidir. Uygulama uzaktaki
kurum içi SearXNG endpoint'ine de bağlanabilir. `UnavailableSearchBackend`,
backend kapalı veya yapılandırılmamışken fail-closed davranış olarak korunur.

### 6.2 Aday kaydı ve restart

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`web/candidates.py`). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

### 6.3 Kaynak politikası

`config/web/source_policy.v1.json` eklenmelidir. İlk sürümde en az BDDK, TCMB/
EVDS, Borsa İstanbul ve TÜİK resmî domain/path kayıtları bulunur.

- `official_only`: yalnız reviewed official kayıtlar kalır; kayıt yoksa açıkça
  `source_policy_unresolved` döner.
- `official_first`: reviewed official sonuçlar kodla öne alınır, diğerleri
  kaynak sınıfı görünür tutularak arkada kalır.
- `open_web`: kaynak sınıfı korunarak sonuç döner; yine de tam fetch ve
  verification zorunludur.
- “Resmî” kararı title veya LLM yorumundan değil sürümlü domain/path kaydından
  gelir.

### 6.4 Search kabulü

_19 Eylül 2026 belge temizliğinde çıkarıldı: canlı Search smoke'u hiç kaydedilmedi; bkz. `docs/OPEN_WORK.md`. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 7. Web URL ve içerik işleme tasarımı

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`web/fetch.py`, `web/tls.py`, `web/parsers.py`, `web/isolation.py`, `web/worker.py`, `web/extractors/`). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 8. Orchestration ve tool yürütme

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`orchestration/engine.py`, `contracts/orchestration.py::RunBudget`). Graph tool adımları yalnız kayıt tutar; canlı I/O recipe içindeki `SafeFetcher` ile yapılır. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 9. Q17–Q20 kayıtlı workflow'ları

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı ve kabul kayıtları yazıldı: `W4_Q17_ACTIVATION.md`, `W4_Q18_ACTIVATION.md`, `W4_Q19_ACTIVATION.md`, `LANGGRAPH_Q20_SPIKE.md`. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 10. Evidence, claim ve kullanıcı çıktısı

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`verification/web_*.py`, `evidence/claims.py`, `ui/app.py`). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 11. Uygulama iş paketleri ve sıra

_19 Eylül 2026 belge temizliğinde çıkarıldı: W4-0..W4-8 iş paketleri yapıldı; kutular hiç işaretlenmemişti. Kronoloji: `docs/HISTORY.md` (17 Eylül). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 12. Test stratejisi

_19 Eylül 2026 belge temizliğinde çıkarıldı: uygulandı; güncel gerçek kodun kendisidir (`tests/test_web_*.py`, `tests/test_q17_web_excel.py`, `tests/test_q18_web_pdf.py`, `tests/test_q19_web_ocr.py`, `tests/test_security_*.py`). Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 13. Hata ve ret politikası

| Durum | Status | Kod/sonuç |
|---|---|---|
| Kullanıcı URL'si policy dışı | `invalid` | `url_policy_denied` |
| Güvensiz redirect/private DNS | `invalid` | `unsafe_redirect` / `url_policy_denied` |
| Kaynak timeout/geçici kesinti | `inconclusive` | `fetch_timeout` / `resource_unavailable` |
| Search yok/kapalı | `inconclusive` | `search_no_results` / `search_backend_unavailable` |
| MIME veya dosya türü yanlış | `invalid` | `mime_mismatch` / `unsupported_media_type` |
| Belge bozuk veya parser limitte | `inconclusive` | `malformed_document` / `parser_timeout` |
| OCR gerekli ama yok | `inconclusive` | `ocr_required` / `ocr_unavailable` |
| Extractor beklenen şemayı bulamadı | `inconclusive` | `extraction_schema_mismatch` |
| Dönem/birim/para birimi uyuşmuyor | `inconclusive` | `period_unit_mismatch` |
| Stoktan akım isteniyor | `inconclusive` | verified `data_limitation_stock_flow` |
| OCR–Lakehouse uyuşmuyor | `inconclusive` | `source_reconciliation_failed` |
| Soru–URL entity çelişkisi | bekleme | `clarification_required` |
| Store/phase/internal protocol hatası | `error` | `execution_failed` veya typed internal code |

Kullanıcı mesajı güvenli ve anlaşılır Türkçe olmalıdır. Exception, stack trace,
sertifika içeriği, provider body veya ham saldırı metni kullanıcıya verilmez.

## 14. Güvenlik ve operasyon kontrol listesi

- [ ] Yalnız public HTTPS GET; cookie, kullanıcı credential'ı ve browser session
  yok.
- [ ] Her redirect yeniden DNS ve policy kontrolünden geçer.
- [ ] Çözülen IP TLS bağlantısına pinlenir; Host/SNI gerçek hostname'dir.
- [ ] `localhost`, RFC1918, link-local, loopback, metadata service ve özel portlar
  production'da reddedilir.
- [ ] Search endpoint'i kullanıcı URL'si değil admin config'idir.
- [ ] Fetch, parse, OCR ve run düzeyinde ayrı timeout/bütçe vardır.
- [ ] Parser/OCR worker'a MIA dışındaki secret verilmez; parser worker ağsızdır.
- [ ] Raw içerik template/prompt rolüne yerleştirilmez; data delimiters ile
  bounded tutulur.
- [ ] Artifact dizinleri immutable; yeni extraction yeni version/artifact'tir.
- [ ] `.env`, API key, signed URL ve resume token Git'e/loga girmez.
- [ ] SearXNG image ve Python web dependency'leri exact release/lock ile
  sabitlenir ve düzenli vulnerability taramasına girer.
- [ ] Rate limit, circuit breaker ve global/per-tool kill switch bulunur.
- [ ] Raw belge, extraction ve log retention süreleri production öncesi
  belirlenir.
- [ ] Kaynak kullanım şartları ve yeniden dağıtım hakkı incelenmeden canlı
  belgeler test fixture'ı diye commit edilmez.

## 15. Gözlemlenebilirlik ve SLO hedefleri

_19 Eylül 2026 belge temizliğinde çıkarıldı: benimsenmemiş hedeflerdi (search p95 5 sn, fetch+parse 15 sn, Q18 30 sn, OCR 45 sn); ölçülmedi. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 16. Dağıtım ve konfigürasyon

_19 Eylül 2026 belge temizliğinde çıkarıldı: ortam değişkenlerinin güncel listesi `.env.example` ve `config/settings.py` içindedir. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 17. Hackathon kritik takvimi

_19 Eylül 2026 belge temizliğinde çıkarıldı: takvim geçti; teslim 23 Eylül'e uzadı. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 18. Üretime geçiş yol haritası

_19 Eylül 2026 belge temizliğinde çıkarıldı: hackathon sonrası P1-P5 yol haritasıydı; kapsam dışı. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 19. Uygulayacak AI agent için çalışma protokolü

_19 Eylül 2026 belge temizliğinde çıkarıldı: plan uygulandı. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._

## 20. Nihai bitti koşulu

_19 Eylül 2026 belge temizliğinde çıkarıldı: Q17 guardrail, Q18 ve Q19 supported, Q20 guardrail olarak kapandı (`CAPABILITY_MATRIX.json`). Aynı gün daha sonra özel yerel SearXNG etkinleştirildi; iki canlı resmi-kaynak araması ile BDDK Excel, Borsa İstanbul PDF ve OCR kontrolleri birlikte 6/6 geçti (`Reports/2026-09-19_live-web-smokes.md`). Böylece canlı Search kanıtı da kapandı; public hosting yapılmadı. Özgün metin: `git show 4f8ed95:docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`._
