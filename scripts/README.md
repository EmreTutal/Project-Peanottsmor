# Çalıştırma girişleri

Bu dizin agent'ın veri katmanını kurmak ve doğrulamak için kullanılan tekrar
edilebilir komutları içerir. Ürün iş mantığı `src/peanottsmor/` altındadır.

- `build_agent_question_full_data.py`: lakehouse kataloğunun kullandığı geniş veri paketini üretir.
- `build_catalog_bindings.py`: veri dosyaları ile seri kimlikleri arasındaki bağları üretir.
- `build_medallion_evds_rate.py`: EVDS konut kredisi faiz serisinin Bronze → Silver → Gold dilimini kurar.
- `validate_day1_handoff.py`: ilk veri paketinin checksum ve manifest bütünlüğünü doğrular.
- `generate_q19_fixture.py`: güvenli web/OCR geliştirmesi için yerel fixture üretir.
- `evaluate_agent.py`: G01'i gerçek offline plan→araç→gözlem→cevap hattından geçirip makine-okunur kabul kaydı üretir; canlı model sonucu değildir.
- `day1_handoff/`: ilk temiz veri paketini yeniden üretmeye yarayan tarihsel veri scriptleri.

Anahtarlar yalnız ortamdan okunur; script çıktıları `runtime/` veya Git dışında
tutulan veri dizinlerine yazılır.
