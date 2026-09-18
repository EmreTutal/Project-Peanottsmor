# Uygulama kodu

`peanottsmor/` tek Python uygulamasının paket iskeletidir. Modül sınırları
[çıkarılan derslerin](../docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md) talep ettiği
sorumluluk ayrımlarını birebir yansıtır: **kararı model verir, yürütmeyi ve
doğrulamayı Python yapar.**

| Modül | Sorumluluk | Durum |
|---|---|---|
| `contracts/` | Modül sınırını geçen her nesnenin şeması. Ekibin ortak dili. | **Yazıldı** |
| `config/` | Ayar ve yol çözümü; mutlak yol başka hiçbir yerde bulunmaz | **MVP ayarları yazıldı** |
| `ingestion/` | BDDK/EVDS erişimi, ham dosya saklama, çekim manifestleri | **Çalışıyor** |
| `normalization/` | Ham bayt → `Observation`; tip, tarih, birim ve kalite | **Kaynak parser'ları yazıldı** |
| `catalog/` | İki kayıt defterini okuma, ifadeyi seriye deterministik bağlama | 52 seri; `exact/ambiguous/blocked/none` |
| `lakehouse/` | `series_id` → dosya/sütun/snapshot bağlama, seri ve panel tablosu üretme | 13 veri kümesi; DuckDB kapsam dışı (17 Eylül kararı) |
| `analytics/primitives/` | `filter_period`, `resample`, `align`, `deflate`, `growth` | Boş |
| `analytics/recipes/` | Sürümlü recipe paketleri; model seçer, yazmaz | **Q01/Q02/Q21 yazıldı** |
| `validation/` | Semantik, plan, yöntem ve sonuç doğrulayıcıları | **Dar MVP veri kapısı yazıldı** |
| `evidence/` | Kanıt defteri; her bulguyu veri/dönüşüm/yönteme bağlar | **MVP artifact store yazıldı** |
| `orchestration/` | Faz durum makinesi, izinli aksiyonlar, completion politikası | **Faz muhafızı + single-pass runner yazıldı** |
| `llm/` | Sağlayıcı adapter'ı (MIA), planner, narrator, context compiler | **MIA selector yazıldı; canlı probe anahtar bekliyor** |
| `tools/` | Tipli tool registry; modelin görebildiği tek yüzey | **Lakehouse + Web Search/Web URL handler'ları yazıldı** |
| `web/` | URL indirme, format çıkarımı, OCR/vision, web araması | **Güvenli fetch, dört parser ailesi, fixture search ve MIA OCR adapter'ı yazıldı; canlı search backend'i bekliyor** |
| `ui/` | Soru, tablo, grafik, kanıt paneli | **Mini Streamlit ekranı yazıldı** |

Eski `agent/` paketi kaldırıldı; sorumlulukları bilinçli olarak üçe bölündü:
akış kontrolü `orchestration/`, model erişimi `llm/`, araç yüzeyi `tools/`.
Bunların tek pakette toplanması, derslerde tekrar tekrar görülen "modele geniş
yetki verme" hatasının kod düzeyindeki kaynağıydı.

## Değişmez kurallar

1. LLM; SQL, Python, dosya yolu veya fiziksel tablo adı üretmez. Yalnız
   `AnalysisPlan` doldurur ve doğrulanmış bulguyu anlatır.
2. Bir tool'un var olması, o anda kullanılabileceği anlamına gelmez. İzin
   `orchestration/phases.py` içinde, prompt'ta değil, Python'da uygulanır.
3. Bir çalıştırmanın bittiğine model karar veremez; `completion_blockers()`
   boş liste dönmeden hiçbir sonuç "tamamlandı" sayılmaz.
4. Büyük tablolar model bağlamına girmez; model şema, kısa özet ve opak
   `artifact_id` görür.
5. Her modül graph/framework olmadan birim test edilebilir kalır.

Web sınırında `web_search` yalnız en fazla beş kaynak adayı üretir; snippet ve aday
listesi kanıt değildir. Seçilen URL, doğrulanmış plan sonrasında `web_url` ile yeniden
okunur. Üretim fetch yolu yalnız public HTTPS'e gider; local HTTP fixture yalnız exact
URL ve enjekte test transport'u ile çalışabilir. HTML JavaScript çalıştırmaz, Excel
formül/makro/external link çalıştırmaz. Parser alt süreci anahtar taşımaz ve soket
açamaz. PDF ve eski `.xls` okuyucuları `pip install -e '.[web]'` grubundadır; bunlar
kurulu değilse araç sessizce eksik sonuç vermek yerine `parser_unavailable` döndürür.

Bu kodun varlığı W4 desteği anlamına gelmez. Q18 ve Q19 `supported` ancak kendi tarihli
canlı kapılarından sonra; Q17 `guardrail` (stok/akım). Canlı Search bir sürüm backend'i
değildir.

Bunlar ayrı servis değildir; tek modüler Python uygulamasının mantıksal
sınırlarıdır. UI hesap yapmaz, `tools/` doğrudan dosya yolu almaz.
