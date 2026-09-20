# peanøttsmør

Kullanıcının doğal dildeki sorusunu önce açık bir analiz planına dönüştüren,
gerekli veri ve araçları gerçekten çalıştıran, sonuçları doğrulayan ve kanıtlarıyla
sunan agentic analitik uygulaması.

Ürün yüzeyi Streamlit içindeki tek **Agentic Data Analytics** akışıdır. Model
hazır bir soru veya recipe seçmez; lakehouse, web arama, URL okuma, hesaplama,
anomali, değişim tespiti ve gecikmeli ilişki araçlarından gerekenleri planlar.
Python sınırları her çağrının argümanlarını doğrular, bütçeyi uygular ve yalnız
doğrulanmış çıktıları yayımlar.

## Kurulum ve çalıştırma

Python 3.11 veya üzeri gerekir.

```bash
python -m pip install -e ".[dev,web,ui]"
cp .env.example .env
streamlit run src/peanottsmor/ui/app.py
```

`.env` içinde en az `MIA_API_KEY` bulunmalıdır. `EVDS_API_KEY` yalnız canlı EVDS
verisi çekilirken gerekir. Web araması varsayılan olarak kapalıdır; yerel SearXNG
kullanılacaksa `WEB_SEARCH_BACKEND=searxng` ve `SEARXNG_BASE_URL` ayarlanır.

## Çalışma akışı

1. Qwen sorudan teslim edilecek tablo, analiz ve kanıtları içeren bir plan kurar.
2. Plan ve her adım tipli sözleşmelerle doğrulanır.
3. Ajan yalnız kayıtlı public tool adlarını çağırır.
4. Tool çıktıları bağımsız doğrulamalardan geçer ve immutable artifact olarak yazılır.
5. Eksik veya başarısız bir adımda ajan planı düzeltebilir; tamamlanmamış çalışma
   başarılı cevap olarak gösterilmez.
6. Arayüz son doğrulanmış tabloyu oturum bağlamında tutar; takip sorusu bu tabloyu
   genişletebilir. “Yeni analiz” bağlamı temizler.

## Temel dizinler

- `src/peanottsmor/agent/`: planlama, plan doğrulama, tool yürütme, bütçe ve tamamlama kapısı.
- `src/peanottsmor/tools/`: lakehouse, web, compute, anomaly, change detection ve causality sınırları.
- `src/peanottsmor/lakehouse/`: katalogdaki serileri güvenli tablolara materialize eder.
- `src/peanottsmor/web/`: güvenli fetch, kaynak politikası, parser izolasyonu ve OCR.
- `src/peanottsmor/evidence/`: doğrulanmış tablo ve kanıt artifact'ları.
- `src/peanottsmor/ui/app.py`: tek ürün yüzeyi.
- `data/catalog/` ve `data/handoff/agent_questions_full_v1/`: lakehouse'un kullandığı
  gözden geçirilmiş katalog ve veri dosyaları. Dizin adı tarihsel olsa da içerik
  kanonik soru listesi değildir; seri deposudur.

## Test

```bash
python -m pytest -q -p no:cacheprovider
```

Canlı ağ testleri varsayılan koşuya girmez. Yerel runtime state, artifact'lar,
anahtarlar ve indirilen ham dosyalar Git dışında tutulur.

Ürün hedefi [Goal.md](docs/Vision/Goal.md), yarışma beklentileri ise
[Acilis_Konusmasi.md](docs/Vision/Acilis_Konusmasi.md) içindedir.

## Kaynak gerçekler

Çalışan davranışın kaynağı kod, testler ve `config/` altındaki makine-okunur
kayıtlardır; Markdown dosyaları runtime girdisi değildir.

- Soru bazında destek durumu: `config/capabilities.v1.json`
- D-gate durumları: `config/acceptance/d_gates.v1.json`
- Script registry: `config/scripts/registry.v1.json`
- Kanonik soru fixture'ı: `tests/fixtures/agent_questions_v1.json`

## Arşiv belgeler

Aşağıdaki planlar, agentic yeniden yapılandırmadan önceki recipe/selector ve
LangGraph mimarisi döneminde yazıldı. Tarihsel gerekçe kaydı olarak tutuluyorlar;
mevcut kodu tarif etmezler.

- [Açık işler](docs/OPEN_WORK.md)
- [Genel çekirdek/finans planı](docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md)
- [Güvenlik planı](docs/GUVENLIK_GUARDRAIL_PLANI.md)
- [Lakehouse planı](docs/LAKEHOUSE_CLOSURE_PLANI.md)
- [Script registry planı](docs/SCRIPT_REGISTRY_PLANI.md)
- [Araştırma dersleri](docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md)
