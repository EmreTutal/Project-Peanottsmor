# Çalıştırma girişleri

Bu dizin agent'ın veri katmanını kurmak ve doğrulamak için kullanılan tekrar
edilebilir komutları içerir. Ürün iş mantığı `src/peanottsmor/` altındadır.

- `build_agent_question_full_data.py`: lakehouse kataloğunun kullandığı geniş veri paketini üretir.
- `build_catalog_bindings.py`: veri dosyaları ile seri kimlikleri arasındaki bağları üretir.
- `build_catalog_phrase_slice.py`: T04.0 seri eşleştirme gerileme testinin çalıştığı katalog dilimini tam `acquired` bundle'dan keser ve bundle revizyonuna sabitler; dilim herhangi bir ifadenin kararını değiştirirse yazmaz.
- `build_medallion_evds_rate.py`: EVDS konut kredisi faiz serisinin Bronze → Silver → Gold dilimini kurar.
- `data_bundle.py`: Git dışında kalan üretilmiş `data/` dosyalarını paketler, private repo'nun GitHub release'ine yükler ve başka bir makinede checksum doğrulayarak açar (aşağıya bakın).
- `validate_day1_handoff.py`: ilk veri paketinin checksum ve manifest bütünlüğünü doğrular.
- `generate_q19_fixture.py`: güvenli web/OCR geliştirmesi için yerel fixture üretir.
- `evaluate_catalog_phrases.py`: T04.0 ifade setini tam `acquired` katalogda çözer; top-1/5/10, yanlış/yürütülemez `exact`, beklenmeyen `none` ve ifade başına sonuçları `runtime/evaluations/catalog_phrases/` altına bundle revizyonuyla yazar. Ölçüm sırasında bundle yeniden yayımlanırsa sonuç yazmaz.
- `verify_bddk_column_defaults.py`: `config/catalog/bddk_columns.v1.json` içindeki tabloların varsayılan kolonunun (`toplam`) parçaların toplamına eşit olduğunu aktif bundle'da yayın yuvarlaması payıyla doğrular; `--write` sonucu `verified`/`verification_failed` olarak config'e bundle revizyonuyla yazar. T04.2 varsayılan kolonu yalnız doğrulanmış tabloda kullanılır.
- `clean_session_data.py`: süresi dolmuş oturum alanlarını (`runtime/sessions/<id>/`; dış kaynak verisi, oturum kataloğu ve artifact'lar) siler; `--legacy-artifacts` oturumlar öncesinden `data/artifacts/` altında kalan çalıştırma tablolarını listeler, `--apply` ile siler.
- `check_web_search.py`: `.env`'deki arama yapılandırmasıyla yerel SearXNG'ye tek sorgu gönderir; sonuç sayısını, sürümü ve sorun varsa düzeltme adımını yazar (`deploy/searxng/compose.yaml`).
- `build_embedding_index.py`: T04.3 anlamsal seri indeksini etkin çekirdek kataloğa göre üretir (`data/catalog/embeddings/`); MIA embedding çağrısı yapar, `--dry-run` yalnız seri sayısını ve katalog özetini yazar. Katalog değişince eski indeks yüklenmez, betik yeniden çalıştırılır.
- `evaluate_agent.py`: G01'i gerçek offline plan→araç→gözlem→cevap hattından geçirip makine-okunur kabul kaydı üretir; canlı model sonucu değildir.

Anahtarlar yalnız ortamdan okunur; script çıktıları `runtime/` veya Git dışında
tutulan veri dizinlerine yazılır.

## Veri paketi

Backfill'lerin ürettiği Silver, katalog ve manifest dosyaları Git'e girmez;
yeni bir klon yalnız küçük örnek veriyi görür. Aynı veriyi başka bir makineye
taşımak için GitHub CLI gerekir (`winget install --id GitHub.cli`, ardından
yeni bir terminalde `gh auth login`):

```bash
# Veriyi üreten makinede
python scripts/data_bundle.py pack --tag data-YYYYMMDD      # ham veri için --raw
python scripts/data_bundle.py publish --tag data-YYYYMMDD

# Diğer makinede (etiket verilmezse en yeni data-* release)
python scripts/data_bundle.py fetch
```

`fetch` arşivin ve her dosyanın SHA-256'sını doğrular; `data/` dışına yazmaz
ve içeriği farklı bir yerel dosyanın üzerine `--force` olmadan yazmaz. Ham
Bronze yanıtları ajanın çalışması için gerekmez, yalnız Silver'ı yeniden
üretmek için `--raw` ile ayrı arşiv olarak eklenir.
