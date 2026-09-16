# Proje Durumu ve Sonraki Adım Planı

```text
degerlendirme_tarihi: 2026-09-16
degerlendirilen_commit: af5aa5a
degerlendirilen_branch: main
ana_kaynak: Acilis_Konusmasi.md
karar_kaydi: docs/analysis/DAY2_DESIGN_DECISIONS.md (v1.7, locked)
teslim_siniri: 2026-09-21 00:00 TSİ
plan_turu: proje ve teslim planı; bilimsel pre-analysis planı değildir
```

## Yönetici özeti

Proje **geç MVP / entegrasyon ve kabul kapıları aşamasındadır**. Veri temeli,
izlenebilirlik, kontrollü çalıştırma, bağımsız doğrulama ve dar bir canlı demo
borusu gerçekten çalışmaktadır. Bu nedenle proje bir fikir veya yalnız prototip
değildir. Ancak açılış konuşmasında beklenen genel amaçlı ve uçtan uca kapsam henüz
tamamlanmamıştır: 21 kabul sorusunun yedisi hesaplanabilir cevapla
(`Q01`, `Q02`, `Q05`, `Q13`, `Q14`, `Q15`, `Q21`), biri kontrollü
netleştirme/sınırlama akışıyla (`Q20`) etkin durumdadır. Kalan 13 soru henüz
destekleniyor diye sunulmamalıdır.

Q15 sektörel kredi yoğunlaşması tasarımı kullanıcı kararıyla kilitlenmiş;
yürütme, kanıt, bağımsız doğrulama, hata enjeksiyonu, regresyon, fixture ve
ayrıca raporlanan canlı MIA kapıları geçmiştir. Q15 etkinleştirilmiş ve W2
kapatılmıştır. W3 için change-point, anomali ve gecikmeli ilişki araçları ile
bağımsız doğrulayıcıları `main`e gelmiştir; sıradaki ürün hareketi bu temeli
Q03/Q04/Q06–Q12/Q16 soru kapılarına bağlamak, canlı yönlendirmeyi ölçmek ve W4
URL/dosya aktivasyonunu paralel ilerletmektir.
Aynı anda kilitli bilimsel tasarımın `D2-002` plan/DAG/özellik martı çıktıları
somutlaştırılmalıdır; aksi halde Q03 ve bilimsel iddia zinciri belgede kilitli
olsa da çalıştırılabilir değildir.

## Açılış beklentisine göre mevcut seviye

| Beklenti | Bugünkü durum | Değerlendirme |
|---|---|---|
| Kaynakları keşfetme, temizleme ve frekans/birim hizalama | BDDK, EVDS, TCMB, BIST ve FinTürk handoff paketleri; manifest, checksum, katalog ve seri bağları var | Güçlü temel |
| Lakehouse üzerinden kontrollü veri erişimi | Sürümlü snapshot, typed binding, lakehouse aracı ve immutable artifact zinciri var | Çalışıyor; tüm soru ailelerine yayılmadı |
| Soruyu anlayan, planlayan ve çok adımlı ilerleyen agent | MIA selector, LangGraph state/checkpoint, devam sorusu ve clarification/resume mevcut | Dar kapsamda çalışıyor |
| Sayıları bağımsız doğrulama ve kanıta bağlama | Etkin tariflerde reference recomputation, fault injection, evidence ve trace var | Projenin en güçlü taraflarından biri |
| Anomali, değişim, ilişki ve nedensellik sınırı | Change-point, anomali ve gecikmeli ilişki araçları doğrulanmış durumda; W3 soru ailelerinin ürün aktivasyonu ve canlı routing ölçümü açık | Güçlü temel; aktivasyon eksik |
| Web Search ve URL'den HTML/Excel/PDF/görsel okuma | Güvenli fetch/parser/OCR temeli son committe geldi; Q17-Q19 kayıtlı ürün akışı değil | Temel hazır, aktivasyon eksik |
| Genel amaçlılık ve yeni veriye uyum | Typed operatör ve katalog mimarisi doğru yönde; etkin recipe'ler hâlâ soru bazlı | Kanıt kısmi |
| Kloudeks ile canlı çalışma | Q01→Q02 canlı smoke ve selector varyasyonlarında 48/50; Q15'in ayrı canlı smoke'u 1/1 geçti | Canlı kapsama diğer etkin akışlara genişletilmeli |
| Demo ve teslim hazırlığı | Mini Streamlit UI ve CLI var; temiz kurulum, tam kapsam prova ve release kapısı kapanmadı | Henüz release-ready değil |

## Kanıtlanmış mevcut durum

- Day 1 kanonik veri doğrulaması geçti: 66 benzersiz aylık gözlem,
  `2021-01` – `2026-06`, SHA-256
  `27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5`.
- Tasarım karar kaydı v1.7 kilitli; bilimsel üst sınır **nedensellik değil,
  ayarlanmış ilişki** olarak korunuyor.
- W0 katalog/lakehouse ve W1 temel akış kapıları geçti.
- W2'de Q05, Q13, Q14 ve Q15 bütün zorunlu kapıları geçti; W2 kapandı.
- Mevcut tam test koşusunda 1.025 test ve 360 alt test geçti. Sandbox'ın yerel
  soket açma yasağına takılan tek fixture testi izinli yalıtılmış koşuda geçti;
  dolayısıyla kod açısından toplam sonuç 1.026/1.026'dır.
- Fixture tabanlı dar değerlendirme sekiz etkin vakada 8/8 geçti. Bu koşu model
  routing başarısını ölçmez; Q15 canlı routing smoke'u ayrıca 1/1 geçti.
- Değerlendirilen `main` bazı `af5aa5a`; güvenli web sınırına ek olarak
  change-point, anomali, gecikmeli ilişki ve refusal/routing ölçüm altyapısını içeriyor.

## Açık riskler ve durum sapmaları

1. **Kapsam riski:** 8/21 etkin davranış, açılış beklentisindeki genel
   analitik motoru henüz kanıtlamaz.
2. **Canlı model riski:** Q05, Q13, Q14 ve Q21 için deterministik akış geçse de
   canlı MIA yönlendirme doğruluğu ayrıca ölçülmedi.
3. **Bilimsel çıktı riski:** Kilitli kararlar ve biletler var; fakat
   `analysis/plans/day2_analysis_plan.md`, causal edge listesi, feature mart ve
   Gate 3–7 çıktıları henüz yok.
4. **Web aktivasyon riski:** Q17'nin resmî BDDK endpoint'i Python trust store ile
   TLS zinciri doğrulamasından geçmedi. Sertifika doğrulaması kapatılmamalı;
   onaylı trust yapılandırması veya doğrulanabilir kaynak beklenmeli.
5. **Q18 ayrıştırma riski:** PDF erişiliyor ve metin çıkıyor, fakat mevcut
   düzen yapısal tablo vermiyor; kayıtlı metin ayrıştırıcı ve bağımsız
   doğrulayıcı gerekiyor.
6. **Arama riski:** Fixture Search var, canlı Search backend seçilmiş ve smoke-test
   edilmiş değil.
7. **Belge sapması:** Q15 değişikliğinde README, güncel durum, workplan, bilet
   indeksi ve capability matrix sürüm 1.7 ve 1.026/1.026 sonucuna eşlendi. Bundan
   sonraki her kapı geçişinde bu kaynakların birlikte güncellenmesi gerekir.
8. **Teslim riski:** 21 Eylül 00.00 TSİ sınırına kadar W3, W4, canlı MIA ve
   sealed release kapılarının tamamı sıkı bir kritik yol oluşturuyor.

## Tamamlanan adım: Q15 ile W2 kapanışı

> **16 Eylül uygulama sonucu:** Aşağıdaki 1–4 numaralı işlerin tamamı geçti.
> Q15 varsayılan ürün registry'sinde etkinleştirildi ve W2 kapatıldı.

### 1. Sonuca bakmadan Q15 kararlarını kilitle

Q15 için veri hazır: 22 çeyrek, her çeyrekte 81 il + `YURT DIŞI`, toplam
1.804 satır ve tutarlar bin TL. Fakat aşağıdaki seçimler sonuca bakılarak veya
uygulayıcı tarafından sessizce yapılmamalıdır. Karar kaydında yeni, kullanıcı
onaylı kimliklerle kaydedilmelidir:

- "Tarım" ifadesinin kaynakta birleşik olan `ziraat_ve_balikcilik` alanıyla
  eşlenmesi ve sonuçta tam kaynak adıyla etiketlenmesi.
- Birincil bakiyenin ana `turizm` ve `ziraat_ve_balikcilik` nakdi alanları olması;
  takipteki ve gayrinakdi alanların aynı paydaya sessizce eklenmemesi.
- Birincil evrenin 81 yurt içi il olması; `YURT DIŞI` payının ayrı kanıt
  olarak tutulması.
- HHI'nin il paylarının kareleri toplamıyla ve tercihen `0–10.000` ölçeğinde
  raporlanması.
- "En fazla artan dönem"in çeyrekten çeyreğe HHI değişimi olarak tanımlanması;
  il katkısının aynı payda ve tam hassasiyetle
  `10.000 * (pay_t^2 - pay_t-1^2)` olarak ayrıştırılması.
- Eksik il, sıfır toplam, tekrar anahtar, sınır eşitliği ve daha az satır
  durumlarındaki fail-closed davranış.
- İddia tavanının betimleyici olması; yoğunlaşma değişiminin ekonomik nedeni
  otomatik olarak ileri sürülmemesi.

Bu maddeler başlangıçta öneriydi. `grill-me` akışında D2-D050–D2-D057 olarak
kararlaştırıldı ve kullanıcının `tamam` yanıtıyla D2-D058 altında sürüm 1.7 olarak
kilitlendi.

### 2. Q15'i mevcut operatör tabanında uygula

Asgari çıktılar:

- katalog/seri binding ve çeyreklik il paneli precondition'ları;
- sürümlü Q15 recipe/operator pipeline'ı;
- sektör ve çeyrek bazında HHI, değişim ve il katkı tablosu;
- birim, evren, dönem, `YURT DIŞI` davranışı ve formül lineage'ı;
- yalnız doğrulanmış değerlerden metin üreten renderer ve evidence bağlantısı;
- capability fixture, registry dispatch ve UI/CLI sunumu.

### 3. Q15'i aynı hesap kodunu kullanmadan doğrula

Bağımsız reference fonksiyonları aşağıdakileri yeniden hesaplamalıdır:

- 22 dönem ve her dönemde beklenen entity evreni;
- sektör toplamı, il payları, paylar toplamı ve HHI;
- tam hassasiyetli dönem sırası ve en büyük artış;
- il katkıları toplamının HHI değişimiyle uzlaşması;
- bin TL lineage'ı ve herhangi bir görsel milyon TL dönüşümünün tersinirliği;
- `YURT DIŞI`, tekrar satır, eksik il, yanlış sektör, yanlış payda,
  yuvarlama ile sıra değiştirme ve nedensel dil hata enjeksiyonları.

### 4. W2 kapanış kapısı

Q15 ancak aşağıdakilerin tamamı geçince `supported` olabilir:

- Q15 karar seti açık kullanıcı onayıyla kilitli;
- execution, evidence, independent verification ve fault-injection testleri geçiyor;
- tam regresyon paketi, Day 1 hash kontrolü ve Q01/Q02 parity geçiyor;
- dar fixture eval Q15'i beklenen disposition ile geçiyor;
- en az bir canlı MIA yönlendirme smoke'u yapılıyor ve fixture başarısından ayrı
  raporlanıyor;
- capability matrix, bilet ve güncel durum aynı statüyü gösteriyor.

Kapanış kanıtı `docs/analysis/Q15_ACCEPTANCE.md` dosyasındadır. Kullanıcının açık
dış-aktarım izniyle yapılan canlı MIA smoke'u beklenen recipe'yi seçip `answer`
sonucuna ulaştı (`routing=ok`, 1/1). Capability matrix, bilet ve güncel durum
Q15'i tutarlı biçimde `supported`, W2'yi `pass` gösterir.

## Eşzamanlı zorunlu hat: D2-002'yi somutlaştır

Q15 uygulanırken veri-analiz sahibi, mevcut v1.0 bilimsel kilidi değiştirmeden
şu çıktıları üretmelidir:

- `analysis/plans/day2_analysis_plan.md`;
- `analysis/plans/day2_causal_edges.csv`;
- `data/features/day2_feature_matrix.csv`;
- `data/quality/day2_feature_quality.json`;
- koşuya özel input manifest ve transformation ledger.

Bu iş model sonucu üretmemeli; yalnız kilitli estimandı, zaman sırasını,
kontrol rollerini, lag/lead kurallarını ve sızıntısız özellikleri
makinece yürütülebilir hale getirmelidir. D2-002 geçmeden Q03 için ilişki veya
nedensellik dili taşıyan bir ürün akışı açılmamalıdır.

## Teslime kadar kapı bazlı uygulama sırası

### Faz 0 — Tek doğruluk kaynağını eşle (16 Eylül, kısa kapı)

- Branch, commit, tasarım sürümü, test sayısı ve soru durumlarını
  `DAY2_CURRENT_STATUS.md`, README, workplan ve bilet indeksinde eşle.
- Eski W5 kabul belgesini "dar MVP kabulü", yeni W5'i "sealed 21-soru release"
  olarak adlandır; aynı etiketle iki farklı kapanış bırakma.
- Bitti koşulu: tek capability matrix ve tek güncel kritik yol okunuyor.

### Faz 1 — W2 kapanışı + D2-002 (16–17 Eylül)

- Q15 kararlarını kilitle, uygula ve bağımsız doğrula.
- Bilimsel plan/DAG/feature martı üret ve Gate 3 kalite raporunu geçir.
- Bitti koşulu: W2 `pass`; D2-002 `pass`; Q01/Q02 parity değişmedi.

### Faz 2 — W3 ve W4'ü paralel kapat (17–19 Eylül)

**W3 analitik hat**

- Ortak dönüşüm operatörleri ile change-point, anomali ve gecikmeli ilişki
  tarifleri artık kodda ve bağımsız doğrulayıcılarıyla bulunuyor.
- Bu araçları önceden belirlenmiş pencere, eşik, minimum gözlem ve eksik veri
  politikalarını koruyarak ilgili Q03/Q04/Q06–Q12/Q16 ürün sorularına bağla.
- Q03/Q06/Q07/Q10 ilişki akışlarında zaman sırası, küçük örneklem,
  belirsizlik, placebo/lead ve iddia tavanı kapılarını zorunlu tut.
- Sonuca göre yöntem, lag veya eşik seçme; kırılgan sonuçları kırılgan diye
  raporla.

**W4 URL/dosya hattı**

- Q17'de Excel'i ayrıştır fakat stoktan "yeni kullandırım" uydurma; TLS
  doğrulamasını kapatma.
- Q18 için Borsa PDF metin extractor'ı, birim/dönem doğrulayıcısı ve EVDS yön
  karşılaştırması ekle.
- Q19 OCR değerlerini lakehouse satırlarıyla bağımsız uzlaştır; uyuşmazlıkta
  sayı yayınlama.
- Canlı Search backend'i seç, yapılandır ve smoke-test et; fixture Search'i
  release kanıtı olarak kullanma.
- Release ortamında PDF/XLS/OCR optional dependency'lerini temiz kurulumla sına.

Bitti koşulu: her soru için execution + evidence + independent verifier + claim gate
geçer; geçmeyen soru fail-closed olarak capability matrix'te kapalı kalır.

### Faz 3 — Canlı MIA ve sealed release (19–20 Eylül)

- Bağımsız benchmark sorumlusunu ata; gold cevapları, toleransları ve split'i
  model ayarından önce dondur.
- Kloudeks model kimliği, endpoint, auth akışı, kota, concurrency, context ve
  gecikme sınırlarını kaydet; secret'ları repoya koyma.
- Tüm etkin sorularda canlı routing ve argüman bağlama ölçümü yap. Fixture ve
  live sonuçları ayrı göster.
- Sabit prompt/tool schema/bütçeyle model bake-off yap; sealed koşudan sonra ilk
  skoru değiştirme.
- 21 sorunun her biri için `supported`, `guardrail`, `blocked` veya `unsupported`
  statüsü ve kanıt referansı yayınla.
- Tam 21-soru desteği yalnız tüm zorunlu kapılar geçerse ilan edilsin.

### Faz 4 — Freeze öncesi demo provası (20 Eylül)

- Temiz clone ve temiz sanal ortamdan kurulum yap.
- CLI ve Streamlit'te ana akış, devam sorusu, URL/PDF/OCR, clarification,
  unsupported ve veri sınırı senaryolarını prova et.
- Kapatılmış ağ, yavaş model, bozuk dosya, quota ve process restart senaryolarını
  dene; sistemin uydurmak yerine kısmi sonuç/abstain verdiğini göster.
- README, kurulum komutları, `.env.example`, mimari çizim, demo senaryosu ve
  capability matrix'i son commit ile eşle.
- Secret taraması, `git status`, tam test paketi, checksum ve artifact/trace readback
  kapılarını geçir.
- 21 Eylül 00.00 TSİ'dan önce release adayını etiketle ve bundan sonra yalnız
  kritik, tekrar doğrulanmış düzeltmelere izin ver.

## Teslimde başarı ölçütleri

1. Desteklenen her soru doğru disposition'a gider: cevap, netleştirme, veri
   sınırlaması veya güvenli ret.
2. Tarih, birim, frekans, entity evreni, stok/akım, nominal/reel ve lineage kapıları
   ayrı ayrı geçer.
3. Sayısal sonuçlar executor'dan bağımsız referans hesaplarıyla doğrulanır.
4. Her kullanıcı iddiası güncel artifact, evidence, diagnostic ve verifier kaydına
   çözülür.
5. Gözlemsel ilişki nedensellik diye sunulmaz; eksik identification açıkça
   belirtilir.
6. Canlı MIA başarısı fixture başarısından ayrı ölçülür.
7. Temiz ortamda kurulum, UI, CLI, URL/dosya ve restart akışları tekrar üretilebilir.
8. Geçmeyen bir soru sessizce veya pazarlama diliyle destekleniyor sayılmaz.

## Karar

Q15 ve W2 kapanmıştır. Bugünkü sonraki işler, ayrı sahip ve gözden geçirenlerle
**D2-002 bilimsel plan/DAG/feature mart** hattını somutlaştırmak, gelmiş W3 analitik
araçlarını soru düzeyinde aktive etmek ve W4 URL/dosya aktivasyonunu paralel
ilerletmektir. Geçmemiş bir
kapıyı destekleniyor saymadan aynı doğrulama disiplininin korunması gerekir.
