# Project-Peanottsmor

KKB Hackathon 2026 için BDDK, EVDS/TCMB, BIST ve FinTürk verileri üzerinde Türkçe soru-cevap
agent'ı. Model (MIA) yalnız kayıtlı bir tarifi ve tipli argümanlarını seçer; hesabı Python yapar,
bağımsız doğrulayıcılar yeniden hesaplar, cevap yalnız doğrulanmış değerlerden üretilir.

**Documentation map (start here):** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) (architecture,
rules, decisions, what was cut) · [`docs/OPEN_WORK.md`](docs/OPEN_WORK.md) (what is still open) ·
[`docs/HISTORY.md`](docs/HISTORY.md) (what was done, in order) ·
[`docs/TOOL_CONTRACT.md`](docs/TOOL_CONTRACT.md) · [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).
Bu README'nin soru-durum paragrafları 17 Eylül bazını anlatır ve bir test tarafından sabitlenmiştir;
17-19 Eylül'de eklenenler (Q03/Q04/Q09 tarifleri, genel devam tarifleri, dört adımlı workflow,
medallion dilimi) için `docs/HISTORY.md` "State at the end" bölümüne bakın.

```powershell
python -m pip install -e ".[dev,web,orchestration,ui]"   # kurulum (test dahil)
streamlit run src/peanottsmor/ui/app.py                  # arayüz; MIA_API_KEY ortamda veya .env içinde
python -m peanottsmor.cli ask --question "..."            # CLI
python -m pytest -q -p no:cacheprovider                  # çevrimdışı test süiti
```

## Arayüzü çalıştırma ve şu an yanıtlanabilen sorular

Mini arayüz `peanøttsmør` adıyla yerel makinede çalışır:

```powershell
python -m pip install -e ".[web,orchestration,ui]"   # uv: uv pip install -e ".[web,orchestration,ui]"
$env:MIA_API_KEY = "..."           # veya repo kökündeki .env dosyasına yazın
streamlit run src/peanottsmor/ui/app.py
```

Bu `.[web,orchestration,ui]` kurulumu arayüz, CLI ve web araçları için zorunlu kabul komutudur. Testler için `dev` extra'sını ekleyin: `.[dev,web,orchestration,ui]`.

Tarayıcıda `http://localhost:8501` açılır. Arama çubuğuna soru Türkçe yazılır; soruyu
hangi scriptin karşılayacağına MIA modeli karar verir, hesabı Python recipe'si yapar.

### Canlı kaynak aramasını açma

Canlı arama, herkese açık ortak bir arama servisine değil, bu bilgisayarda çalışan özel
SearXNG örneğine bağlanır. SearXNG açık kaynaklı bir üçüncü taraf bileşendir; ücretli bir servis
veya projeye veri sağlayan bir otorite değildir. Arama yalnız aday kaynakları bulur; bir sonuç,
belgesi ayrıca indirilip doğrulanmadıkça kanıt sayılmaz.

macOS'ta Docker/Colima kuruluysa yeniden başlatma sonrasında şu iki komut yeterlidir:

```bash
colima start
docker-compose -f deploy/searxng/compose.yaml up -d
```

Temiz bir kurulumda `.env` içinde `WEB_SEARCH_BACKEND=searxng`,
`SEARXNG_BASE_URL=http://127.0.0.1:8080`, `WEB_SEARCH_ENABLED=1` ve
`WEB_URL_ENABLED=1` ayarlanır. BDDK bağlantısı için ayrıca
`WEB_CA_BUNDLE=config/web/globalsign-rsa-ov-ssl-ca-2018.pem` kullanılır. Servis yalnız bu
bilgisayardan erişilebilen adrese açılır; arama metinlerine sır veya kişisel veri yazılmamalıdır.
19 Eylül canlı kabulünde arama, BDDK Excel, Borsa İstanbul PDF ve OCR kontrollerinin tamamı
6/6 geçti. Ayrıntılı kayıt: [`Reports/2026-09-19_live-web-smokes.md`](Reports/2026-09-19_live-web-smokes.md).

**Uyarı — şu an çalışan arayüzde dokuz hesaplı soru ve iki guardrail akışı
desteklenir.** Q01, Q02, Q05, Q13, Q14, Q15, Q18, Q19 ve Q21 için kayıtlı recipe;
Q17 ve Q20 için hesap değil, doğrulanmış veri sınırı veya netleştirme döner.
Q19 public HTTPS görsel hostu tarihli olduğu için capability matrix'te `supported`
olur; canlı kapılar geçmeden destekleniyor denmez. Kilitli tasarım sürümü 1.7'nin kabul hedefi 21 sorudur,
fakat sorular yalnızca kendi yürütme ve doğrulama kapılarını geçtikçe kademeli
olarak açılır. Güncel tek soru-durum kaydı
[`docs/analysis/CAPABILITY_MATRIX.json`](docs/analysis/CAPABILITY_MATRIX.json)
dosyasıdır. Q21'in deterministik fixture ve ürün akışı
geçmektedir. Q05, Q13, Q14 ve Q15'in de deterministik yürütme, kanıt ve bağımsız doğrulama kapıları
geçmektedir. Q05, Q13, Q14, Q15 ve Q21'in canlı MIA yönlendirme başarımı henüz ayrıca ölçülmemiştir.
Q01/Q02 için soruların birebir aynısını yazmak zorunda değilsiniz; 50 farklı
ifadeyle ölçümde 48 doğru yönlendirme alınmıştır.

Q17 canlı BDDK Excel stok tablosunu okur ve yeni kullandırım uydurmaz (`guardrail`).
Q18 canlı Borsa İstanbul Altın İşlemleri PDF'ini EVDS ile hizalar (`supported`).
Q19 golden soru public HTTPS PNG'dir
(`https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png`,
sha `94e7fdb3…`); OCR eşleşmesi ve tarihli public fetch birlikte `supported` yapar.
Ürün çalışırken URL ve arama erişimi sırasıyla `WEB_URL_ENABLED` ve
`WEB_SEARCH_ENABLED` ile fail-closed kapatılabilir. `PEANOTTSMOR_LIVE_Q17`,
`PEANOTTSMOR_LIVE_Q18`, `PEANOTTSMOR_LIVE_SEARCH`, `PEANOTTSMOR_LIVE_OCR`,
`PEANOTTSMOR_LIVE_Q19_PUBLIC` ve `PEANOTTSMOR_LIVE_Q19_PUBLIC_URL` yalnız canlı pytest smoke testlerini opt-in
açar; ürünün kapanma anahtarları değildir.

1. `2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut kredisi
   bakiyesini ve konut kredisi faiz oranını aylık göster.`
2. `Bu tabloyu 2024 Haziran fiyatlarıyla reel hale getir.`
3. `Aynı tabloya toplam konut satışları içindeki ipotekli satışların payını
   aylık yüzde olarak ekle; faizin düştüğü aylardaki yönünü göster.`
4. `2021-2025 yıl sonlarında konut, taşıt ve ihtiyaç kredilerinin tüketici
   kredileri içindeki payını, nominal ve reel yıllık değişimini karşılaştır.`
5. `2026 ikinci çeyrekte illeri kredi/mevduat oranına göre sırala; en yüksek ve en
   düşük illeri göster.`
6. `2021 ilk çeyrek ile 2026 ikinci çeyrek arasında illerin kişi başına reel kredi
   ve mevduat değişimini karşılaştır.`
7. `2021 ilk çeyrek ile 2026 ikinci çeyrek arasında turizm ve tarım kredilerinin
   il paylarını ve yoğunlaşmasını karşılaştır.`
8. `https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri altındaki Altın İşlemleri PDF'ini oku ve EVDS gram altın serisiyle karşılaştır.`

İkinci soru birincinin, üçüncü soru da ikincinin ürettiği aktif tabloyu genişletir;
sıra Q01→Q02→Q21'dir. Q05 ise bağımsız çalışır. Gerekli aktif tablo yokken devam
soruları `missing_context` döner. Q05, Q13, Q14 ve Q15 bağımsız çalışır. Ölçüm
ayrıntıları: [MIA selector deneyi](docs/analysis/MIA_SELECTOR_PROBE.md) ve
[Q01→Q02 canlı smoke kaydı](docs/analysis/MVP_LIVE_SMOKE.md).

## Genel erişilebilir dağıtım (T13) — opsiyonel, submission için gerekmiyor

**2026-09-18'de ekip kararı: canlı bir public URL demo için zorunlu değil** (karar kaydı:
[`docs/deployment_decisions.md`](docs/deployment_decisions.md) T13-D005). Yerel `streamlit run`
veya `python -m peanottsmor.cli ask` demo provası için geçerli ve yeterli — bkz.
[`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). Aşağıdaki talimatlar, biri yine de bir public URL
istisna olarak kurmak isterse repoda tutuluyor; hiçbir teslim kriteri buna bağlı değil.

Uygulama Streamlit Community Cloud'da çalışacak şekilde hazırlandı ama **hiç deploy edilmedi**
(karar kaydı: [`docs/deployment_decisions.md`](docs/deployment_decisions.md) T13-D004 —
GitHub Admin erişimi bekleniyordu, artık aranmıyor). Hugging Face Spaces (T13-D003) denenmişti
ama Temmuz 2026'da ücretsiz Docker/Gradio Space'leri kaldırdıkları için vazgeçildi;
`Dockerfile`/`.dockerignore` yine de Render Starter (`$7/ay`) yedek planı için repoda tutuluyor.
Soğuk kurulumdan çalışan sayfaya:

```bash
# 1. share.streamlit.io -> GitHub hesabını bağla -> "New app"
# 2. Repository: bu repo, Branch: main, Main file path: src/peanottsmor/ui/app.py
# 3. "Advanced settings" -> Secrets kutusuna TOML formatında yapıştır:
#    MIA_API_KEY = "..."
#    EVDS_API_KEY = "..."
#    WEB_CA_BUNDLE = "config/web/globalsign-rsa-ov-ssl-ca-2018.pem"
#    (gerçek değerleri asla repoya yazma)
# 4. Deploy'a bas; build birkaç dakika sürer, canlı log akışı gösterilir.
# 5. Bitince URL (https://<uygulama-adi>.streamlit.app) tarayıcıda açılır. Bu proje için
#    hiç yapılmadığından outbound erişim kaydı da yok; yaparsanız
#    `W3_Q09_ACTIVATION.md` formatında kendi kaydınızı oluşturun.
```

Ücretsiz katman 12 saat ziyaretçisiz kalırsa uyar; bu risk `docs/deployment_decisions.md`
T13-D004'te bilinçli kabul edilmiştir (deploy gerçekleşseydi geçerli olacaktı). Sorun çıkarsa
yedek plan Render Starter (`$7/ay`, aynı `Dockerfile`) — bkz. `docs/deployment_decisions.md`.

BDDK, EVDS, TCMB, BIST ve FinTürk verileri üzerinde kaynakları izlenebilir finansal analiz
geliştirmek için proje. SHA-256 manifestli veri teslimleri, incelenmiş seri kataloğu,
seri–sütun bağları, lakehouse erişimi, sürümlü recipe/operator registry'si, bağımsız
doğrulama ve artifact zinciri, LangGraph resume akışı ile Q01/Q02/Q05/Q13/Q14/Q15/Q18/Q21 ürün
akışları bulunur. Q17 doğrulanmış stok/akım sınırıdır. Genel 21-soru runtime'ı ve güvenli URL/dosya sınırı kademeli
aktivasyon planına göre tamamlanmaktadır. Güncel kapsam ve açık kapılar
[`docs/analysis/D_GATE_STATUS.json`](docs/analysis/D_GATE_STATUS.json) ve
[`docs/OPEN_WORK.md`](docs/OPEN_WORK.md) dosyalarında izlenir.

## Güncel ekip devri — 17 Eylül 2026

Day 2 bilimsel hattı (D2-001–D2-003) ile `main@8082a7d` üzerindeki W3/W4/Q15
hattı birleştirilmiştir; Phase-0 bazı `1.7 (locked)` ve 1.048/1.048 testtir.
Güncel kritik yol ve soru durumları
[Day 2 current status](docs/analysis/DAY2_CURRENT_STATUS.md) belgesinden ve onun
bağladığı capability matrix'ten okunur: 9 `supported`, 2 `guardrail`, 10 `blocked`,
0 `unsupported`. Q17 canlı stok/akım sınırı (`guardrail`), Q18 canlı BIST PDF
(`supported`); Q19 OCR ve tarihli public HTTPS görsel hostu birlikte `supported`.

- [Gün 1 temiz veri paketi](data/handoff/day1/README.md) — Kadir ve diğer veri tüketicileri için ana dosya: `p0_monthly_dataset.csv`
- [Gün 2 tasarım kararları](docs/analysis/DAY2_DESIGN_DECISIONS.md)
- [Güncel Day 2 durumu ve kritik yol](docs/analysis/DAY2_CURRENT_STATUS.md)
- [Tek capability matrix](docs/analysis/CAPABILITY_MATRIX.json)

## Dosya yapısı

- [`data/`](data/README.md): ham, normalize ve onaylı veri; katalog, manifest, kalite ve analiz çıktıları.
- [`src/`](src/README.md): veri çekme, normalizasyon, lakehouse, analiz, agent, web ve arayüz modülleri.
- [`config/`](config/README.md): sürümlenen kaynak tanımları ve dönüşüm kuralları.
- [`runtime/`](runtime/README.md): yerel veritabanı, log ve geçici dosyalar.
- [`scripts/`](scripts/README.md): uygulanacak komut girişleri.
- [`tests/`](tests/README.md): kritik doğruluk kontrolleri ve küçük test örnekleri.

İlk veri çekiminin seri seçimleri, güvenli anahtar kullanımı ve komutları: [`data/README.md`](data/README.md).

```powershell
python -m pip install -e .
peanottsmor-ingest bddk-monthly --start 2021-01 --end 2026-06
# EVDS_API_KEY ortamda yoksa komut anahtarı gizli olarak sorar.
peanottsmor-ingest first-slice --start 2021-01 --end 2026-06
```

Klasör düzeni, hangi katmanın gerçekten kullanıldığı ve veri sürümü kuralları: [`data/README.md`](data/README.md).

## Q01→Q02→Q21 zinciri ve bağımsız Q05/Q13/Q14/Q15 akışları

Üç tarifli kontrollü zincirin kodu bulunur: Q01 konut kredisi/faiz tablosunu üretir;
Q02 aktif tabloya deterministik referans ayıyla reel kredi kolonunu, Q21 ise ipotekli
satışların toplam satışlardaki yüzde payını ekler. Q21'in oranı ve faiz düşüş
aylarındaki yön sayıları recipe'den bağımsız olarak yeniden hesaplanır. Offline testler
gerçek handoff CSV'sini kullanır. Bağımsız Q05 tarifi, BDDK'nın konut/taşıt/ihtiyaç
stoklarını doğrudan tüketici kredisi toplamıyla uzlaştırır; yıl sonu paylarını, nominal
ve TÜFE ile reel yıllık değişimleri ve sıralama değişimlerini üretir. Bağımsız Q13
tarifi FinTürk il panelinde kredi/mevduat oranlarını hesaplayıp sıralar; Q14 tarifi
kişi başı kredi ve mevduatı tam çeyrek-sonu TÜFE'siyle reel hale getirip ayrı büyüme
sıralamalarını ve kesişimini üretir. Q15 tarifi turizm ve tarım kredi stoklarının 81 il
içindeki paylarını, uç-dönem liderlerini ve çeyreklik CR10/HHI yoğunlaşmasını doğrular. Canlı
seçim için MIA anahtarı yalnız ortamda tutulur.

```powershell
python -m pip install -e ".[orchestration]"
$env:MIA_API_KEY = "..."
python scripts/probe_mia_structured_output.py
peanottsmor ask --question "2021 Ocak ile 2025 Aralık arasında konut kredisi ve faizi göster"
```

Mini arayüz için:

```powershell
python -m pip install -e ".[web,orchestration,ui]"
streamlit run src/peanottsmor/ui/app.py
```

Probe, 25 farklı Q01 ve 25 farklı Q02 ifadesini dener. Ürün runner'ında anlamsal retry yoktur; format onarımı yalnız ölçüm kararıyla ortam ayarından açılır.

İndirilen büyük/ham veri ve çalışma dosyaları `.gitignore` ile repo dışında tutulur. Ekip devri için gözden geçirilmiş küçük CSV/JSON paketi `data/handoff/` altında sürümlenir; EVDS anahtarı, ham indirmeler ve geçici dosyalar hiçbir zaman Git'e girmez.

## Belgeler

- [Mimari, kurallar, kararlar ve bilinçli olarak yapılmayanlar](docs/ARCHITECTURE.md)
- [Açık işler](docs/OPEN_WORK.md) · [Kronoloji](docs/HISTORY.md)
- [Tool sözleşmesi](docs/TOOL_CONTRACT.md) · [Sözleşme indeksi](docs/SOZLESMELER.md) ·
  [Script registry (kurulu hâli)](docs/SCRIPT_REGISTRY_PLANI.md)
- [MIA API bilgileri ve ölçülen sınırlar](docs/MIA_YETENEK.md) ·
  [organizatörün MIA rehberi](MIA_Hackathon_Rehberi.md)
- [Güvenlik ve guardrail planı, 19 Eylül denetim notuyla](docs/GUVENLIK_GUARDRAIL_PLANI.md)
- [Genel çekirdek + finans paketi faz planı](docs/GENEL_CEKIRDEK_FINANS_FAZ_PLANI.md) (Faz 0-4 tamamlandı, Faz 5 açık)
- Korunan ayrıntılı referanslar: [Lakehouse closure planı](docs/LAKEHOUSE_CLOSURE_PLANI.md),
  [veri-agent araştırma notu](docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md),
  [21 agent sorusu](docs/ORNEK_AGENT_SORULARI.md),
  [soru–veri matrisi](docs/data/AGENT_QUESTION_DATA_MATRIX.md) ve
  [yeni kaynak esnekliği kararı](analysis/tickets/TICKET-T23-new-source-flexibility.md)
- [Demo script'i](docs/DEMO_SCRIPT.md) · [Demo günü test soruları](docs/TEST_SORULARI.md)
- [UI ve dağıtım kararları](docs/deployment_decisions.md) · [Katkı ve inceleme kuralları](CONTRIBUTING.md)
- Ölçüm, kabul ve karar kayıtları: [`docs/analysis/`](docs/analysis/); kişi bazlı raporlar: [`Reports/`](Reports/)

17 Eylül bazının 21-soru aktivasyon dalgaları
[`docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md`](docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md)
içinde, kapanmış tiketlerin son durumu [`analysis/tickets/`](analysis/tickets/) indeksindedir.
