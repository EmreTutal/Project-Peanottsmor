# Uygulama kodu

`peanottsmor/` tek bir modüler Python uygulamasıdır. Ürün akışının sahibi
`agent/` paketidir; diğer paketler ajan tarafından çağrılan veri, araç ve güven
katmanlarıdır.

| Modül | Sorumluluk |
|---|---|
| `agent/` | Plan kurma, planı doğrulama, adımları yürütme, yeniden planlama, bütçe ve tamamlama kapısı |
| `tools/` | Modelin çağırabildiği tipli public tool sınırları |
| `catalog/`, `lakehouse/` | Seri keşfi, katalog bağları ve tablo materializasyonu |
| `analytics/` | Tool'ların kullandığı genel operatörler ve analitik yöntemler |
| `web/` | Güvenli arama/fetch, kaynak politikası, parser izolasyonu ve OCR |
| `evidence/`, `verification/` | Artifact yayımı, claim üretimi ve bağımsız doğrulama |
| `contracts/` | Modüller arası Pydantic sözleşmeleri |
| `config/` | Ortam değişkenlerinden runtime ayarları |
| `ingestion/`, `normalization/`, `curation/` | Bronze, Silver ve Gold veri hazırlama |
| `scripts/` | Tool'ların kullandığı sürümlü analitik tanımların registry'si |
| `orchestration/` | Agent tool'ları için yürütme, faz koruması ve ret açıklamaları |
| `ui/` | Yalnız Agentic Data Analytics Streamlit yüzeyi |

Temel kurallar:

1. Model SQL, Python, dosya yolu veya fiziksel tablo adı üretemez.
2. Büyük tablolar model bağlamına girmez; model yalnız şema ve özet görür.
3. Her tool çağrısı tipli parametrelerle ve izin verilen fazda çalışır.
4. Doğrulama geçmeden sonuç artifact olarak yayımlanmaz.
5. Tamamlama kararını model değil `CompletionGate` verir.
