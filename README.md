---
title: Project Peanottsmor
emoji: 🏠
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

<!--
The YAML block above is Hugging Face Spaces' required config (docs/deployment_decisions.md,
T13-D003) — it is read only by Spaces' build system, harmless on GitHub. Do not remove it without
updating the deployed Space; see analysis/tickets/TICKET-T13-deployment.md.
-->

# Project-Peanottsmor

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

**Uyarı — şu an çalışan arayüzde yedi hesaplı soru ve bir guardrail akışı
desteklenir.** Q01, Q02, Q05, Q13, Q14, Q15 ve Q21 için kayıtlı recipe; Q20 için önce netleştirip sonra
veri kısıtında duran kontrollü akış vardır. Q17–Q19'un kayıtlı recipe'leri vardır
ama capability matrix'te `blocked` kalır; canlı kapılar geçmeden destekleniyor
denmez. Kilitli tasarım sürümü 1.7'nin kabul hedefi 21 sorudur,
fakat sorular yalnızca kendi yürütme ve doğrulama kapılarını geçtikçe kademeli
olarak açılır. Güncel tek soru-durum kaydı
[`docs/analysis/CAPABILITY_MATRIX.json`](docs/analysis/CAPABILITY_MATRIX.json)
dosyasıdır. Q21'in deterministik fixture ve ürün akışı
geçmektedir. Q05, Q13, Q14 ve Q15'in de deterministik yürütme, kanıt ve bağımsız doğrulama kapıları
geçmektedir. Q05, Q13, Q14, Q15 ve Q21'in canlı MIA yönlendirme başarımı henüz ayrıca ölçülmemiştir.
Q01/Q02 için soruların birebir aynısını yazmak zorunda değilsiniz; 50 farklı
ifadeyle ölçümde 48 doğru yönlendirme alınmıştır.

Q17, Q18 ve Q19 için çevrimdışı fixture iş akışları (Excel stok/akım sınırlaması,
BIST altın PDF tablosu, OCR–lakehouse uzlaştırma) kodda vardır. Ürün çalışırken URL ve
arama erişimi sırasıyla `WEB_URL_ENABLED` ve `WEB_SEARCH_ENABLED` ile fail-closed
kapatılabilir. `PEANOTTSMOR_LIVE_Q17`, `PEANOTTSMOR_LIVE_Q18`,
`PEANOTTSMOR_LIVE_SEARCH` ve `PEANOTTSMOR_LIVE_OCR` yalnız canlı pytest smoke
testlerini opt-in yapar; çalışma zamanı yetkilendirmesi değildir. Bu üç soru capability
matrix'te `supported` olarak işaretlenmez ve arayüzde ⛔ olarak gösterilir.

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

İkinci soru birincinin, üçüncü soru da ikincinin ürettiği aktif tabloyu genişletir;
sıra Q01→Q02→Q21'dir. Q05 ise bağımsız çalışır. Gerekli aktif tablo yokken devam
soruları `missing_context` döner. Q05, Q13, Q14 ve Q15 bağımsız çalışır. Ölçüm
ayrıntıları: [MIA selector deneyi](docs/analysis/MIA_SELECTOR_PROBE.md) ve
[Q01→Q02 canlı smoke kaydı](docs/analysis/MVP_LIVE_SMOKE.md).

## Genel erişilebilir dağıtım (T13)

Uygulama Hugging Face Spaces'te Docker SDK ile çalışır (karar kaydı:
[`docs/deployment_decisions.md`](docs/deployment_decisions.md), tiket:
[`analysis/tickets/TICKET-T13-deployment.md`](analysis/tickets/TICKET-T13-deployment.md)).
Soğuk kurulumdan çalışan sayfaya:

```bash
# 1. huggingface.co/new-space -> SDK: Docker -> Hardware: CPU basic (free) -> Visibility: Public
# 2. Space ayarlarında (Settings -> Variables and secrets -> "New secret") şu secret'ları ekle:
#    MIA_API_KEY, EVDS_API_KEY  (gerçek değerleri asla repoya yazma)
# 3. huggingface.co/settings/tokens adresinden "write" yetkili bir access token üret.
# 4. Git push kimlik doğrulamasını bir kere kur:
pip install -U huggingface_hub
hf auth login          # token'ı burada yapıştır
# 5. Space'in git uzak adresini repo köküne ekle (kullanici-adi ve Space adını kendi seçimine göre değiştir):
git remote add hf https://huggingface.co/spaces/<kullanici-adi>/<space-adi>
# 6. Bu repoyu Space'e it:
git push hf main
# 7. Build bitince Space'in URL'i (https://<kullanici-adi>-<space-adi>.hf.space)
#    tarayıcıda açılır; ilk kurulumda outbound erişim doğrulama kaydı için
#    docs/analysis/T13_DEPLOYMENT_SMOKE.md dosyasına bakın.
```

Ücretsiz CPU Basic donanımı 48 saat ziyaretçisiz kalırsa uyur (~30-60 sn ilk açılış
gecikmesi); bu risk `docs/deployment_decisions.md` T13-D003'te bilinçli kabul edilmiştir.
Sorun çıkarsa yedek plan Render Starter (`$7/ay`, aynı `Dockerfile`).

BDDK, EVDS, TCMB, BIST ve FinTürk verileri üzerinde kaynakları izlenebilir finansal analiz
geliştirmek için proje. SHA-256 manifestli veri teslimleri, incelenmiş seri kataloğu,
seri–sütun bağları, lakehouse erişimi, sürümlü recipe/operator registry'si, bağımsız
doğrulama ve artifact zinciri, LangGraph resume akışı ile Q01/Q02/Q05/Q13/Q14/Q15/Q21 ürün
akışları bulunur. Genel 21-soru runtime'ı ve güvenli URL/dosya sınırı kademeli
aktivasyon planına göre tamamlanmaktadır. Güncel kapsam ve açık kapılar
[`docs/D_GATE_STATUS.md`](docs/D_GATE_STATUS.md) dosyasında izlenir.

## Güncel ekip devri — 17 Eylül 2026

Day 2 bilimsel hattı (D2-001–D2-003) ile `main@8082a7d` üzerindeki W3/W4/Q15
hattı birleştirilmiştir; Phase-0 bazı `1.7 (locked)` ve 1.048/1.048 testtir.
Güncel kritik yol ve soru durumları
[Day 2 current status](docs/analysis/DAY2_CURRENT_STATUS.md) belgesinden ve onun
bağladığı capability matrix'ten okunur: 7 `supported`, 1 `guardrail`, 13 `blocked`,
0 `unsupported`. Q17–Q19'un çevrimdışı kapıları geçmiştir, ancak canlı
kapılar geçmeden `supported` sayılmaz.

- [Üç günlük çalışma planı](docs/UC_GUNLUK_PLAN.md)
- [Önerilen ekip görevleri](docs/EKIP_GOREVLERI.md)
- [Gün 1 temiz veri paketi](data/handoff/day1/README.md) — Kadir ve diğer veri tüketicileri için ana dosya: `p0_monthly_dataset.csv`
- [Gün 2 tasarım kararları](docs/analysis/DAY2_DESIGN_DECISIONS.md)
- [Güncel Day 2 durumu ve kritik yol](docs/analysis/DAY2_CURRENT_STATUS.md)
- [Tek capability matrix](docs/analysis/CAPABILITY_MATRIX.json)
- [Hibrit genelleme benchmark tasarımı](docs/analysis/DAY2_HYBRID_BENCHMARK.md)
- [Yükleme kapsamı ve açık işler](docs/YUKLEME_MANIFESTOSU.md)

## Dosya yapısı

- [`data/`](data/README.md): ham, normalize ve onaylı veri; katalog, manifest, kalite ve analiz çıktıları.
- [`src/`](src/README.md): veri çekme, normalizasyon, lakehouse, analiz, agent, web ve arayüz modülleri.
- [`config/`](config/README.md): sürümlenen kaynak tanımları ve dönüşüm kuralları.
- [`runtime/`](runtime/README.md): yerel veritabanı, log ve geçici dosyalar.
- [`scripts/`](scripts/README.md): uygulanacak komut girişleri.
- [`tests/`](tests/README.md): kritik doğruluk kontrolleri ve küçük test örnekleri.

İlk veri çekiminin seri seçimleri, güvenli anahtar kullanımı ve komutları: [EVDS ve BDDK ilk ham veri çekimi](docs/ILK_VERI_CEKIMI.md).

```powershell
python -m pip install -e .
peanottsmor-ingest bddk-monthly --start 2021-01 --end 2026-06
# EVDS_API_KEY ortamda yoksa komut anahtarı gizli olarak sorar.
peanottsmor-ingest first-slice --start 2021-01 --end 2026-06
```

Ayrıntılı klasör ağacı, dosya isimleri ve veri sürümü kuralları: [Veri ve dosya yapısı](docs/VERI_DOSYA_YAPISI.md).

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

## Proje planları

- [D01–D05 güncel kapanış durumu](docs/D_GATE_STATUS.md)
- [Sözleşme indeksi](docs/SOZLESMELER.md)
- [Katkı ve inceleme kuralları](CONTRIBUTING.md)
- [Mimari karar taslağı](docs/MIMARI_KARARLAR.md)
- [Koordinasyon planı](HACKATHON_KOORDINASYON_PLANI.md)
- [21 soruluk agent test seti ve v1 kapsam kilidi](docs/ORNEK_AGENT_SORULARI.md)
- [Script registry ve JSON Schema planı](docs/SCRIPT_REGISTRY_PLANI.md)
- [Tek script seçen uçtan uca MVP planı](docs/TEK_SCRIPT_MVP_PLANI.md)
- [L3 çok adımlı orkestrasyon ve state/hafıza planı](docs/L3_COK_ADIMLI_ORKESTRASYON_PLANI.md)
- [Güvenlik ve guardrail katmanı uygulama planı](docs/GUVENLIK_GUARDRAIL_PLANI.md) — validasyon, whitelist, prompt injection, kaynak bütçeleri, oturum izolasyonu ve güvenli hata yönetimi için iş paketleri ve kabul kapıları.

Ayrıntılı 21-soru aktivasyon planı
[`docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md`](docs/analysis/DAY2_SCOPE_EXPANSION_WORKPLAN.md),
uygulanabilir yerel görevler ise [`analysis/tickets/`](analysis/tickets/) altındadır. Görev
sorumlularını ve bağımsız gözden geçirenleri ekip belirler.
