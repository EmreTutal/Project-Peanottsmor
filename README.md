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
verisi çekilirken gerekir.

### Web araması (yerel SearXNG)

`web_search` aracı yalnız yönetici tarafından kurulan yerel bir SearXNG ile
çalışır; ücretli veya kapalı bir arama API'si kullanılmaz. Repo, yalnız
`127.0.0.1`'e bağlanan hazır bir kurulum içerir:

```bash
export SEARXNG_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
docker compose -f deploy/searxng/compose.yaml up -d
# .env: WEB_SEARCH_BACKEND=searxng
#       SEARXNG_BASE_URL=http://127.0.0.1:8888
python scripts/check_web_search.py   # tek sorgu gönderir, sonucu ve sürümü yazar
```

Arama yapılandırılmamışsa uygulama yine çalışır; ajan aramaya ihtiyaç
duyduğunda `search_backend_unavailable` ile bunu açıkça söyler.

### Anlamsal seri eşleşmesi (isteğe bağlı)

Katalog aramasına embedding tabanlı aday ekleme, yalnız mevcut kataloğa göre
üretilmiş bir indeks varsa devreye girer. İndeks bir kez üretilir ve veri
paketiyle dağıtılır:

```bash
python scripts/build_embedding_index.py --dry-run   # seri sayısı ve özet
python scripts/build_embedding_index.py             # MIA embedding çağrıları yapar
```

İndeks yoksa arama kelime ve kök eşleşmesiyle çalışmaya devam eder.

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
SHA-256'sını doğrular ve `data/` altına açar.

## Çalışma akışı

1. Qwen sorudan teslim edilecek tablo, analiz ve kanıtları içeren bir plan kurar.
2. Plan ve her adım tipli sözleşmelerle doğrulanır.
3. Ajan yalnız kayıtlı public tool adlarını çağırır.
4. Tool çıktıları bağımsız doğrulamalardan geçer ve immutable artifact olarak yazılır.
5. Eksik veya başarısız bir adımda ajan planı düzeltebilir; tamamlanmamış çalışma
  başarılı cevap olarak gösterilmez.
6. Arayüz her oturumun konuşmasını tutar: takip sorusu önceki turların
  doğrulanmış ifadelerini, tablolarını ve belgelerini görür ve kullanabilir.
7. Web'den, URL'den veya belgeden gelen veri çekirdek lakehouse'a yazılmaz;
  `runtime/sessions/<oturum>/` altındaki geçici alanda tutulur. “Yeni analiz”
  konuşmayı ve bu alanı siler; terk edilmiş oturumlar süre dolunca temizlenir.



## Araçlar

Modelin çağırabileceği araçlar, parametre sözleşmeleri ve çalıştırıcıları tek
kaynak olarak `src/peanottsmor/tools/registry.py` içinde tanımlıdır. Bu yüzey;
katalog/lakehouse, güvenli web-belge çıkarımı, SQL ve hesaplama, anomali/
kırılma/gecikmeli ilişki/korelasyon analizi ile tablo-grafik-HTML rapor
sunumunu kapsar. Ajan menüsü bu kayıttan üretilir.

## Temel dizinler

- `src/peanottsmor/agent/`: planlama, plan doğrulama, tool yürütme, bütçe ve tamamlama kapısı.
- `src/peanottsmor/tools/`: katalog/lakehouse, güvenli web-belge, SQL, hesaplama, analitik ve görselleştirme sınırları.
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

Ürün hedefi [Goal.md](Goal.md), yarışma beklentileri ise
[Acilis_Konusmasi.md](docs/Vision/Acilis_Konusmasi.md) içindedir.

## Kaynak gerçekler

Çalışan davranışın kaynağı kod, testler ve `config/` altındaki makine-okunur
kayıtlardır; Markdown dosyaları runtime girdisi değildir.

- Public tool sözleşmeleri ve çalıştırıcıları: `src/peanottsmor/tools/registry.py`
- Tool yürütme ve doğrulama: `src/peanottsmor/agent/executor.py` ve `src/peanottsmor/verification/`
- Regresyon soru fixture'ı: `tests/fixtures/agent_questions_v1.json`

