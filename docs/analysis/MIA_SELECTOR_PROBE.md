# MIA selector deneyi — M00

Durum: **canlı ölçüm tamamlandı** — 13 Eylül 2026.

Ölçüm `scripts/probe_mia_structured_output.py` ile gerçek MIA endpoint'ine karşı yapıldı.
Ham rapor: `runtime/logs/mia_selector_probe.json`. Model: `kkbhackathon2026/Qwen3.8-27B`.
API anahtarı, authorization başlığı, ham model cevabı ve kullanıcı metni rapora girmedi;
sorular yalnız SHA-256 özetiyle kaydedildi.

## Bulgu 1 — düşünme modu selector'ı bloke ediyordu

MIA, Qwen3'ü **reasoning açık** sunuyor ve düşünme tokenları `max_tokens` bütçesinden
düşülüyor. Selector'ın 512 tokenlık bütçesinin tamamı düşünmeye gidiyor, cevap hiç
üretilmiyordu: `finish_reason=length`, `reasoning_tokens=512`, `content=""`. Bütçe 4096'ya
çıkarıldığında da sonuç aynıydı (4096 reasoning token, sıfır içerik). İlk probe koşusunun
"hiçbir mod geçerli sonuç üretmedi" demesinin sebebi buydu; bağlantı, anahtar veya şema
sorunu yoktu.

Çözüm selector'a kalıcı olarak eklendi:

```python
extra_body={"chat_template_kwargs": {"enable_thinking": False}}
```

Bununla `reasoning_tokens=0`, `finish_reason=stop` ve gerçek içerik dönüyor.
Regresyon testi: `tests/test_mia_selector.py::test_selection_request_disables_qwen_thinking`.

## Bulgu 2 — yapılandırılmış çıktı yöntemleri

| Yöntem | Sonuç | Not |
|---|---|---|
| `response_format=json_schema` | **Kullanılamaz** | HTTP 200 döner ama `choices: []` ve `completion_tokens: 0`; hata bile vermez |
| Tool calling | **Kullanılamaz** | İstek kabul edilir, `tool_calls` boş döner |
| vLLM `guided_json` | Çalışır, **şemayı zorlamaz** | Şemaya uymayan JSON üretebildiği gözlendi; gramer-kısıtlı decoding aktif değil |
| Yalnız-JSON prompt | **Çalışır** | Fiilen tek gerçek seçenek |

`guided_json` ile `json_prompt` fonksiyonel olarak aynıdır; parse başarısı gramerden değil
prompt'tan gelir. Bu yüzden varsayılan mod `json_prompt` olarak sabitlendi
(`DEFAULT_SELECTION_MODE`). Önceki varsayılan `json_schema` kanıtlanmış biçimde bozuktu.

## Bulgu 3 — 50 varyantlı routing ölçümü

50 farklı Türkçe ifade (25 Q01, 25 aktif-artifact'lı Q02), sabit seed ile karıştırıldı,
çağrılar arası 750 ms pacing.

| Ölçüm | Değer |
|---|---|
| İlk-atış parse başarısı | 50/50 |
| Doğru routing + argüman | 48/50 |
| Gecikme ortalama | 0.97 s |
| Gecikme p50 | 0.62 s |
| Gecikme p95 | 2.47 s |
| Rapordaki koşu modu | `guided_json` (probe sıradaki ilk geçerli modu seçti) |

### İki hatanın analizi

- **Q01V21** ("2021.01–2025.12 aylık seri istiyorum"): aynı soru tekrar çalıştırıldığında
  doğru seçim yapıldı. `temperature=0` olmasına rağmen sunucu tarafında non-determinizm var.
  Kalıcı hata değil, flake olarak sınıflandırıldı.
- **Q02V16** ("2024 Haziran fiyatlarıyla reel konut kredisi sütunu oluştur"): recipe doğru
  seçildi, ancak açıkça söylenen baz ay çıkarılamadı ve `base_month: null` döndü. Prompt'ta
  bu kural zaten yazılıydı; model yok saydı.

## Karar kapısı sonucu

Plandaki kapı: *"Yanlış recipe, yanlış sürüm veya yanlış anlamlı argüman: format onarımı
uygulanmaz."*

- **Format onarımı kapalı kalır** (`MIA_ENABLE_FORMAT_REPAIR=0`). Parse başarısı zaten 50/50;
  onarılacak format hatası yok.
- **Tek çağrı kuralı korunur.**
- Q02V16 bir format değil **anlam** hatasıdır ve onarımla gizlenemez.

### Q02V16 için uygulanan azaltım

Baz ay `null` geldiğinde recipe aktif tablonun son ayını kullanıyordu ve bunu sessizce
yapıyordu; yani kullanıcı 2024 Haziran isterken sistem 2025 Aralık fiyatlarıyla hesaplayıp
hata vermeyebilirdi. Artık varsayılana düşüldüğünde:

- `summary.base_month_defaulted = true`,
- `warnings_tr` içine kullanılan ayı adıyla söyleyen bir uyarı,
- `answer_tr` sonuna "Referans ay soruda saptanamadı; <ay> varsayıldı." cümlesi,
- evidence içine `deflation_reference_month_defaulted` alanı

yazılıyor. Regresyon testi:
`tests/test_mvp_recipes.py::test_defaulted_base_month_is_surfaced_in_answer_and_warnings`.

Bu, hatayı ortadan kaldırmaz; **görünür** kılar. Prompt/descriptor iyileştirmesi ve yeniden
ölçüm, API kotasını korumak için bilinçli olarak ertelendi.

## Ertelenen iş

- Baz ay çıkarımı için prompt/descriptor iyileştirmesi ve 50 çağrılık ölçümün tekrarı.
  Kota nedeniyle yapılmadı; yapılana kadar Q02'nin baz ay çıkarımı **ölçülmüş değil**
  sayılmalıdır (bilinen oran: 24/25).
