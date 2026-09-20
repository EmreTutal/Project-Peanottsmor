# Project-Peanottsmor

BDDK ve EVDS verilerini izlenebilir biçimde alan, dönüştüren, analiz eden ve kanıtlarıyla
birlikte sunan finansal veri uygulamasıdır. Çalışan davranışın kaynağı kod, testler ve
`config/` altındaki makine-okunur kayıtlardır; Markdown dosyaları runtime girdisi değildir.

## Kurulum

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,web,orchestration,ui]"
```

Gerçek anahtarları repoya yazmadan ortam değişkeni olarak verin:

```powershell
$env:MIA_API_KEY = "..."
$env:EVDS_API_KEY = "..."
```

## Çalıştırma

```powershell
streamlit run src/peanottsmor/ui/app.py
```

Komut satırı:

```powershell
peanottsmor ask "2021 Ocak-2025 Aralık arasında konut kredisi ve faiz oranını göster"
```

Canlı web araması varsayılan olarak kapalıdır. Kullanılacaksa yönetilen özel bir SearXNG
adresi `SEARXNG_BASE_URL` ile verilir; proje Docker veya yerel arama servisi kurmaz.

## Kaynak gerçekler

- Desteklenen/engellenen soru durumları: `config/capabilities.v1.json`
- D-gate durumları: `config/acceptance/d_gates.v1.json`
- Kilitli Day 2 runtime planı: `config/analysis/day2_plan.v1.json`
- Script registry: `config/scripts/registry.v1.json`
- Kanonik soru fixture'ı: `tests/fixtures/agent_questions_v1.json`

## Ana belgeler

- [Açık işler ve hedefler](docs/OPEN_WORK.md)
- [Genel çekirdek/finans planı](docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md)
- [Güvenlik planı](docs/GUVENLIK_GUARDRAIL_PLANI.md)
- [Lakehouse planı](docs/LAKEHOUSE_CLOSURE_PLANI.md)
- [Araştırma dersleri](docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md)

## Test

```powershell
pytest
```

Testler Markdown dosyalarının varlığını veya içeriğini pinlemez; uygulama davranışını,
config sözleşmelerini ve üretilen kanıtları doğrular.
