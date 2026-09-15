# MIA yetenek ve sınır kaydı — D03

Durum tarihi: **15 Eylül 2026**
Kapı durumu: **PROVIDER_LIMITS_PENDING**

Bu belge D03'ün tek giriş noktasıdır. Yapılandırılmış selector ölçümünün ayrıntısı
[`analysis/MIA_SELECTOR_PROBE.md`](analysis/MIA_SELECTOR_PROBE.md), görsel/OCR/embedding
ölçümünün makine okunabilir kaydı
[`analysis/D03_MIA_CAPABILITIES.json`](analysis/D03_MIA_CAPABILITIES.json) içindedir.
Ham model cevapları, kullanıcı soruları ve API anahtarı bu kayıtlara yazılmaz.

## Ölçülen kabiliyetler

| Kabiliyet | Model/yöntem | Sonuç |
|---|---|---|
| JSON parse | `Qwen3.8-27B`, 50 farklı soru ifadesi | 50/50 |
| Doğru recipe + argüman | aynı ölçüm | 48/50 |
| `response_format=json_schema` | canlı endpoint | Kullanılamaz; boş `choices` |
| Tool calling | canlı endpoint | Kullanılamaz; `tool_calls` boş |
| vLLM `guided_json` | canlı endpoint | JSON döndürüyor ama şemayı zorlamıyor |
| Yalnız-JSON prompt | canlı endpoint | Çalışıyor; ürün varsayılanı |
| Selector gecikmesi | 50 çağrı | ortalama 0,97 s; p50 0,624 s; p95 2,468 s |
| Görsel giriş | `Qwen3.8-27B`, yerel PNG/base64 | Başarılı; dolu çıktı |
| OCR | `Unlimited-OCR`, yerel PNG/base64 | Başarılı; dolu çıktı ve `<|ref|>`/`<|det|>` layout tokenı |
| Embedding | `Qwen3-Embedding-8B` | Başarılı; **4096** boyut |
| Eşzamanlılık alt sınırı | iki paralel kısa Qwen çağrısı | 2/2 başarılı; sağlayıcı tavanı olduğu anlamına gelmez |

Qwen görsel ve OCR ölçümünde aynı sürümlü fixture kullanıldı:
`tests/fixtures/web/q19_total_credit.png`, SHA-256
`94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6`.

## Kesinleşmeyen sağlayıcı sınırları

MIA rehberi 429 durumunda kota kontrolü yapılmasını söylüyor ancak aşağıdaki kesin sayıları
vermiyor:

- dakika/gün token veya istek kotası,
- kesin eşzamanlı çağrı tavanı,
- model bazında context sınırı.

Bu değerleri rate-limit'e kadar yük bindirerek tahmin etmeyeceğiz. Organizatör/Kloudeks'ten
yazılı bilgi gelene kadar iki başarılı paralel çağrı yalnız ölçülmüş alt sınırdır. Uygulama
limitleri sağlayıcı tavanı diye sunulamaz.

## Ürün kararları

- Selector `json_prompt` kullanır ve Qwen düşünme modu kapatılır.
- Geçersiz semantik seçim format onarımıyla gizlenmez.
- Görseller base64 `image_url` bloğuyla gönderilir; OCR için rehberdeki
  `skip_special_tokens=False` ve `vllm_xargs` korunur.
- D03 ancak kesin kota, concurrency ve context bilgisi bu belgeye kaynak ve tarihle
  işlendiğinde `PASS` olur. Bu bilgi gelmeden model bake-off/release kapasite iddiası yapılamaz.

## Tekrar üretim

```powershell
python scripts/probe_mia_structured_output.py
python scripts/probe_mia_capabilities.py
```

İki script de anahtarı yalnız `MIA_API_KEY` ortam değişkeninden alır.
