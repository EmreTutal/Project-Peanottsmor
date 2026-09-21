# peanøttsmør

Kullanıcının doğal dildeki sorusunu önce açık bir analiz planına dönüştüren,
gerekli veri ve araçları gerçekten çalıştıran, sonuçları doğrulayan ve kanıtlarıyla
sunan agentic analitik uygulaması.

Ürün yüzeyi Streamlit içindeki tek **Agentic Data Analytics** akışıdır. Model
hazır bir soru veya recipe seçmez; lakehouse, web arama, URL okuma, hesaplama,
anomali, değişim tespiti ve gecikmeli ilişki araçlarından gerekenleri planlar.
Python sınırları her çağrının argümanlarını doğrular, bütçeyi uygular ve yalnız
doğrulanmış çıktıları yayımlar.

Motor genel amaçlıdır: hiçbir soruya özel tarif içermez. Neyin analiz
edilebileceğini kod değil, `data/catalog/` altındaki gözden geçirilmiş katalog
ve `config/domains/*` altındaki kolon kayıtları belirler; başka bir alanın
verisi aynı çekirdekle çalışır.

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

### Veri paketini alma

Backfill'lerin ürettiği Silver, katalog ve manifest dosyaları Git'e girmez; yeni
bir klon yalnız küçük örnek veriyi görür. Tam veriyi almak için GitHub CLI
kurulup giriş yapıldıktan sonra en yeni veri paketi indirilir:

```bash
winget install --id GitHub.cli        # macOS: brew install gh
gh auth login                         # kurulumdan sonra yeni bir terminalde
python scripts/data_bundle.py fetch
```

`fetch`, repo'nun `data-*` release'lerinden en yenisini indirir, her dosyanın
SHA-256'sını doğrular ve `data/` altına açar. Paket hazırlama ve yayımlama
adımları `scripts/README.md` içindedir.

## Çalışma akışı

1. Qwen sorudan teslim edilecek tablo, analiz ve kanıtları içeren bir plan kurar.
2. Plan ve her adım tipli sözleşmelerle doğrulanır.
3. Ajan yalnız kayıtlı public tool adlarını çağırır.
4. Tool çıktıları bağımsız doğrulamalardan geçer ve immutable artifact olarak yazılır.
5. Eksik veya başarısız bir adımda ajan planı düzeltebilir; tamamlanmamış çalışma
   başarılı cevap olarak gösterilmez.
6. Arayüz son doğrulanmış tabloyu oturum bağlamında tutar; takip sorusu bu tabloyu
   genişletebilir. “Yeni analiz” bağlamı temizler.

## Araçlar

Modelin çağırabileceği tool adları `src/peanottsmor/agent/catalogue.py` içinde
tanımlıdır ve yalnız şunlardır:

| Tool | Ne yapar |
|---|---|
| `lakehouse` | Kayıtlı seri id'lerini ve ay aralığını tek tabloya getirir |
| `web_search` | Lakehouse'ta olmayan bilgi için aday kaynak listesi döner |
| `web_url` | Bir adresi getirip okur; HTML, PDF, Excel ve görselden metin/tablo çıkarır |
| `compute` | Aktif tablodan sütun türetir: oran, yüzde değişim, fark, baz endeks, reel dönüşüm, koşullu işaret |
| `anomaly` | Bir sütunda aykırı ayları işaretler |
| `change_detection` | Bir sütunda trend/seviye kırılmalarını bulur |
| `causality` | İki sütun arasında gecikmeli ilişkiyi test eder |

Yeni bir tool eklemek bu katalog ile `agent/executor.py` içindeki dağıtımı
genişletmek demektir; çekirdeğin geri kalanı değişmez.

## Temel dizinler

- `src/peanottsmor/agent/`: planlama, plan doğrulama, tool yürütme, bütçe ve tamamlama kapısı.
- `src/peanottsmor/tools/`: lakehouse, web, compute, anomaly, change detection ve causality sınırları.
- `src/peanottsmor/analytics/`: public tool'ların kullandığı operatörler ve analitik yöntemler.
- `src/peanottsmor/lakehouse/`: katalogdaki serileri güvenli tablolara materialize eder.
- `src/peanottsmor/verification/`: her yayımlanan sonucu üreticisinden bağımsız yeniden hesaplar.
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
- Public tool sözleşmeleri: `src/peanottsmor/agent/catalogue.py`
- Tool yürütme ve doğrulama: `src/peanottsmor/agent/executor.py` ve `src/peanottsmor/verification/`
- Kanonik soru fixture'ı: `tests/fixtures/agent_questions_v1.json`
