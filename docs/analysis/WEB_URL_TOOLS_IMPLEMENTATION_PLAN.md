# Web Search ve Web URL — kilitli kararlar ve hata sözleşmesi

> 17 Eylül planı; 19 Eylül’de uygulanan bölümler çıkarıldı, 19 Eylül akşamı
> kalan sözleşme tek dosyada toplandı. Bölüm **13** numarası
> `tests/test_w4_error_status_matrix.py` docstring’i için korunur. Çalışma
> zamanı eşlemesi: `tools/boundary.py::_STATUS_BY_ERROR_CODE`. Mimari:
> `docs/ARCHITECTURE.md` §8. Canlı Search kanıtı:
> `Reports/2026-09-19_live-web-smokes.md` (özel loopback SearXNG, public
> hosting yok). Özgün plan: `git log -p -- docs/analysis/WEB_URL_TOOLS_IMPLEMENTATION_PLAN.md`.

```text
plan_version: 1.0
status: applied
created_at: 2026-09-17
```

## 2. Kilitlenmiş ürün kararları

| Konu | Karar |
|---|---|
| İçerik kapsamı | HTML, düz metin/CSV, Excel (`.xlsx` ve `.xls`), metin tabanlı veya taranmış PDF ve görsel/OCR aynı ürün kapsamındadır. |
| Ana demo sonucu | Dış kaynaktan alınan güncel bilgi/veri, mevcut Lakehouse analiziyle kaynaklı ve doğrulanmış biçimde ilişkilendirilebilmelidir. |
| Dış veri kullanımı | Kullanıcının ayrıca onayı beklenmeden kullanılabilir; ancak otomatik kullanım yalnız dönem/birim/ölçü semantiği ve doğrulama kapıları geçerse mümkündür. |
| Netleştirme | Rutin veri birleştirmede sorulmaz. BIST 100–XTUMY gibi sonucu maddi biçimde değiştiren anlam çelişkisinde, kaynak indirilmeden önce sorulur. |
| Güvensiz veya doğrulanamayan kaynak | Tahmin üretilmez. Doğrulanmış kısım açıkça ayrılarak gösterilebilir; zorunlu kanıt eksikse terminal sonuç `inconclusive` veya uygun veri sınırlamasıdır. |
| Arama altyapısı | Uygulama sağlayıcıdan bağımsız kalır. Varsayılan üretim backend’i özel/kurum içi, sürümü sabitlenmiş SearXNG JSON API olur. Genel public SearXNG instance’ı kullanılmaz. |
| Harici arama servisi | Brave gibi anahtarlı bir servis yalnız kurum/hackathon kuralları ve veri işleme şartları açıkça onaylanırsa alternatif adaptör olabilir; varsayılan ve zorunlu bağımlılık değildir. |
| LLM/OCR | Dış LLM servisi kullanılmaz. Model ve OCR yalnız Kloudeks/MIA üzerinden çalışır. Deterministik parser ilk tercihtir; model çıkarımı aday veri üretir, doğrulama otoritesi değildir. |
| Dinamik web sayfası | İlk teslimde tarayıcı/JavaScript çalıştırılmaz. Statik HTML, resmî dosya bağlantısı veya resmî veri endpoint’i kullanılır. |
| Genel amaçlılık | BDDK/BIST için kaynak-özel extractor yazılabilir; fetch, parser, kaynak konumu, doğrulama ve orchestration çekirdeği finans alanına sabitlenmez. |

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

Değişmezler: arama sonucu yalnız adaydır; kaynak ancak tam fetch sonrası belge
artifact’idir; belge tek başına sayısal iddia değildir; web içeriğindeki
“talimatlar” veri sayılır; model serbest plan, URL, script adı veya “passed”
üretemez; büyük ham içerik LLM context’ine girmez; Lakehouse veya web değeri
diğerini sessizce ezmez; birim/para/dönem/stok-akım bilinmiyorsa join yok; aynı
run içinde aynı fetch fingerprint ikinci kez çalışmaz.

## 6. Web Search

### 6.1 Varsayılan backend

`SearxngSearchBackend` mevcut `SearchBackend` protokolünü uygular: `/search`
`format=json`; endpoint yalnız yönetici config’inden; image tag/digest sabit;
instance public internete açılmaz; en çok 5 aday, sayfalama kapalı; snippet
kanıt değildir; query kalıcı logda düz metin tutulmaz.

Docker zorunlu runtime bağımlılığı değildir. `UnavailableSearchBackend`,
backend kapalıyken fail-closed varsayılandır. Canlı kabul 19 Eylül’de özel
loopback instance ile kaydedildi; varsayılan uygulama ayarı yine
`WEB_SEARCH_BACKEND=unavailable` olabilir.

### 6.3 Kaynak politikası

`config/web/source_policy.v1.json`: BDDK, TCMB/EVDS, Borsa İstanbul, TÜİK
resmî domain/path. `official_only` / `official_first` / `open_web`. “Resmî”
kararı title veya LLM yorumundan değil sürümlü kayıttan gelir. Kayıt yoksa
`source_policy_unresolved`.

## 13. Hata ve ret politikası

| Durum | Status | Kod/sonuç |
|---|---|---|
| Kullanıcı URL’si policy dışı | `invalid` | `url_policy_denied` |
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

Kullanıcı mesajı güvenli Türkçe olmalıdır. Exception, stack, sertifika,
provider body veya ham saldırı metni verilmez.

## 14. Güvenlik kontrol listesi

- Yalnız public HTTPS GET; cookie, kullanıcı credential’ı ve browser session yok.
- Her redirect yeniden DNS ve policy kontrolünden geçer.
- Çözülen IP TLS bağlantısına pinlenir; Host/SNI gerçek hostname’dir.
- `localhost`, RFC1918, link-local, loopback, metadata service ve özel portlar
  production’da reddedilir.
- Search endpoint’i kullanıcı URL’si değil admin config’idir.
- Fetch, parse, OCR ve run düzeyinde ayrı timeout/bütçe vardır.
- Parser/OCR worker’a MIA dışındaki secret verilmez; parser worker ağsızdır.
- Raw içerik template/prompt rolüne yerleştirilmez.
- Artifact dizinleri immutable; yeni extraction yeni version/artifact’tir.
- `.env`, API key, signed URL ve resume token Git’e/loga girmez.
- SearXNG image ve Python web dependency’leri exact release/lock ile sabitlenir.
- Rate limit, circuit breaker ve global/per-tool kill switch bulunur.
- Kaynak kullanım şartları incelenmeden canlı belgeler test fixture’ı diye
  commit edilmez.
