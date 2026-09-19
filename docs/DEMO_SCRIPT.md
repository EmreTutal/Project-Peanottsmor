# Demo Script (T15)

> **Not (19 Eylül 2026 belge temizliği):** bu belgede anılan `CAN.md`, `KADIR.md`, `EMIR.md`,
> `STATUS_AND_WORK_SPLIT.md` (eski `Temporary Work Split Folder/`) dosyaları kaldırıldı. Özetleri
> [`HISTORY.md`](HISTORY.md), açık kalan işler [`OPEN_WORK.md`](OPEN_WORK.md) içindedir; özgün
> metin `git show 4f8ed95:"Temporary Work Split Folder/<dosya>"` ile okunur. Senaryonun kendisi
> değiştirilmedi.

**Owner:** Can Yüzbey · **Status:** tüm 7 tur **üç kez** canlı doğrulandı — ilk iki geçiş
2026-09-18, üçüncüsü **2026-09-19'da bugünün dondurulmuş commit'i (`2ccbbaa`) üzerinde**, T15'in
takvimdeki asıl "19 Eylül'de dondurulmuş commit üzerinde ikinci prova" gereksinimini karşılamak
için. Dün ile bugün arasında Kadir'in T23-C+ ve paylaşılan derived-column-semantics çalışması ile
Can'ın T12-D006 grafik düzeltmesi main'e girdi; bu üçüncü geçiş o değişikliklerden sonraki gerçek
davranışı doğruladı. **6/7 tur birebir aynı çıktı; Tur 4b'nin sayıları ve hükmü değişti** — kök
neden ve yeni gerçek sonuç Tur 4b'nin altında. Kalan iş yok.
**Depends on:** ~~T13 (deployed URL)~~ **artık gerekmiyor** — ekip 2026-09-18'de demoyu canlıya
almama kararı aldı, bu yüzden yerel `streamlit run` provası artık geçerli prova sayılıyor (bkz.
"Açık bağımlılıklar"); KADIR'in Q03/Q09 recipe'lerinin teslimi (tamamlandı, bkz. "Kanıt" kolonu);
EMRE'nin mekan-internet cevabı (T17, hâlâ açık — sahne planı B seçeneği (yerel + hotspot) bu yüzden
hâlâ tutuluyor).

Bu belge **yalnızca kaydedilmiş/test edilmiş kanıttan** derlendi (ilke: halisünasyon yok). Her turun
kanıt satırı, üretildiği dosyayı gösterir. "Prova ile doğrulanacak" işaretli alanlar **uydurulmadı** —
gerçek sayılar T13 canlı URL'sinde ilk provada okunup buraya yazılacak.

## Seçim gerekçesi

CAN.md 7 tur / 4 araç ailesi istiyor. Canlı registry'de (`build_registry()`, 18 script, hepsi
`stable`, 2026-09-18 itibarıyla doğrulandı) artık şu 4 aile de kayıtlı:
`lakehouse`, `causality` (`lagged_association`), `change_detection` (`change_point`,
`analyze_nonperforming_loan_ratio` içindeki kırılma taraması), `web_url_agent`
(`analyze_bist_gold_web`, `reconcile_ocr_credit_web`). Bu, `docs/analysis/CAPABILITY_MATRIX.json`'un
(2026-09-17 18:00 tarihli, Q03/Q09'u hâlâ `blocked` gösteren) ve `agent_questions_v1.json`
fixture'ının (`Q09`/`Q18`/`Q19` hâlâ `out_of_scope_v1`) **donmuş/eski** olduğu anlamına gelir — bu
zaten bilinen bir durum (Emir'in T19'u), burada ayrıca düzeltilmiyor, sadece registry ground-truth
olarak kullanıldı.

Aşağıdaki 7 tur, `housing_demo` konuşma zincirini (Q01→Q02→Q21, Q01→Q02→Q03) ve 3 bağımsız turu
(Q09, Q18, Q19) birleştirir; Q20 (guardrail) provanın başında bir şey aksarsa kullanılacak **yedek tur**
olarak tutuluyor (kendisi zaten 14 Eylül'de canlı doğrulanmış, bkz. Tur 8).

## Turlar

### Tur 1 — Q01: Konut kredisi bakiyesi ve faiz oranı

- **Soru metni (fixture'dan birebir):** "2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki
  toplam konut kredisi bakiyesini ve konut kredisi faiz oranını aylık tek tabloda göster. Faizin
  düştüğü aylarda kredi bakiyesinin nasıl değiştiğini ve faiz düşmesine rağmen bakiyenin artmadığı
  ayları işaretle."
- **Beklenen cevap cümlesi (gerçek, canlı koşudan):** *"60 ay incelendi; faiz 32 ayda düştü, bu
  ayların 4'ünde konut kredisi stoku artmadı."* (`docs/analysis/MVP_NARROW_ACCEPTANCE.md` §2, run
  `run_7ef4b88192694c629c0fb0d0bd76e21b`)
- **Artifact / sürüm:** `analyze_housing_credit_rate@1.0.0`, `artifact_154998224db64f559ed6d50f7a837602 v1`
- **Kanıt:** `docs/analysis/MVP_LIVE_SMOKE.md` (60 satır, 32 faiz-düşüş ayı, istisna ayları
  `2021-02, 2021-05, 2023-12, 2024-01`, ilk/son bakiye `276870.67` / `673903.45` TL) +
  `docs/analysis/MVP_NARROW_ACCEPTANCE.md` §2 (5/5 doğrulama, canlı MIA)
- **Ekranda işaret edilecek:** iki panelli çizgi grafiği (bakiye + faiz), tablo üstündeki nominal-TL
  uyarı metni, sağ paneldeki doğrulama rozeti (5/5)
- **Yedek:** grafik render olmazsa, ham tabloyu ve kanıt kartındaki hash'i göster — sayısal doğruluk
  görselden bağımsız kanıtlanmış durumda.

### Tur 2 — Q02: Reel hale getirme (aynı tabloya devam)

- **Soru metni:** "Bu tabloyu bozmadan yalnızca konut kredisi tutarını TÜFE ile 2025 Aralık
  fiyatlarına göre reel hale getir. Nominal kredi sütununu da koru."
- **Beklenen davranış:** v1 tablo korunur, `deflate_housing_credit@1.0.0` ile v2 lineage üretilir;
  nominal sütun kaybolmaz. Belirsiz ay ifadesiyle ("geçen yılın haziranı") sorulursa hesap durur,
  net ay istenir — bu da 14 Eylül'de canlı doğrulandı (`MVP_NARROW_ACCEPTANCE.md` §2).
- **Kanıt:** `docs/analysis/MVP_LIVE_SMOKE.md` (Q02 devam senaryosu, golden reel değerler) +
  `MVP_NARROW_ACCEPTANCE.md` §2 ("Q02, açık ay" ve "Q02, belirsiz ay" satırları PASS)
- **Ekranda işaret edilecek:** nominal ve reel serilerin aynı grafikte iki renkte üst üste binmesi,
  lineage rozetindeki "v2" etiketi
- **Yedek:** belirsiz-ay sorusunu göstermek yerine doğrudan net ayla (2024 Haziran) devam et —
  zaman kısıtlıysa netleştirme adımını atla.

### Tur 3 — Q21: İpotekli satış payı (aynı tabloya yeni sütun)

- **Soru metni:** "Aynı tabloya toplam konut satışları içindeki ipotekli satışların payını aylık
  yüzde olarak yeni bir sütun ekle. Faizin düştüğü aylarda bu payın nasıl değiştiğini göster."
- **Durum:** `append_mortgaged_sales_share@1.0.0` registry'de `stable` (2026-09-18 doğrulandı).
  Fixture'ın `not_implemented` notu (`MVP_NARROW_ACCEPTANCE.md` §5, 14 Eylül tarihli) artık **geçersiz**
  — recipe o tarihten sonra eklendi.
- **Yerel prova (2026-09-18, Claude ile, T13 URL'si olmadan):** Q01→Q02→Q21 zinciri canlı koşuldu.
  `append_mortgaged_sales_share@1.0.0`, run `run_b290d9a4da2241c1be5f67c6822549e0`, tablo
  `artifact_3a8379ff981445988e85e195b04e80cf v5` (v2'den türetildi). 6/6 doğrulama geçti,
  `columns_preserved` ve `rate_down_relation` dahil — Q02'nin nominal/reel/faiz sütunları bozulmadı.
- **Beklenen cevap cümlesi (gerçek, canlı koşudan):** *"İpotekli satış payı 60 aylık tabloya
  eklendi. Faizin düştüğü 32 ayın 20 tanesinde pay arttı, 12 tanesinde azaldı, 0 tanesinde
  değişmedi."*
- **Ekranda işaret edilecek:** yeni sütunun yüzde formatı, Q02'den gelen mevcut sütunların
  bozulmadığı
- **Yedek:** eğer canlı koşu beklenmedik davranırsa, Tur 3'ü atla ve Tur 4'e (Q03) geç — Q21, Q03'ten
  bağımsız çalışır (`acceptance_focus`: "Q03 çalışmadan da yürür").

### Tur 4 — Q03: KFE ekleme ve kontrollü nedensellik taraması (bayrak turu)

- **Soru metni (aslen tek soru olarak planlandı — bkz. "Yerel prova" notu, artık İKİ soruya
  bölünmüş sunulmalı):** "Aynı tabloya aylık Konut Fiyat Endeksini yeni bir sütun olarak ekle. Faiz
  düştüğü halde kredinin artmamasında konut fiyat artışının rolü olabilir mi? Hipotezi test et;
  nedensellik kurulamıyorsa açıkça söyle."
- **Durum:** `append_housing_price_index@1.0.0`, `lagged_association@1.0.0`, `change_point@1.0.0`
  hepsi registry'de `stable`. 14 Eylül'de "kapıda kapalı" notu (`MVP_NARROW_ACCEPTANCE.md` §5)
  artık geçersiz.
- **Yerel prova (2026-09-18, Claude ile, `.env`'de gerçek `MIA_API_KEY`/`EVDS_API_KEY`, T13 URL'si
  olmadan):** Yukarıdaki tek soru MIA'ya **tek turda** sorulduğunda sistem yalnızca
  `append_housing_price_index@1.0.0`'ı çalıştırdı ve açıkça "Bu adım yalnız KFE serisini ekler;
  ilişki veya nedensellik sonucu üretmez" dedi — ilişki testini üretmedi. Bu,
  `STATUS_AND_WORK_SPLIT.md` T04'te bilinen "orkestratör yalnız `plan.steps[0]`'ı çalıştırır"
  sınırıyla uyumlu. **Bu yüzden Tur 4 sahnede iki ayrı soru olarak sorulmalı:**
  1. **4a (sütun ekleme):** yukarıdaki soru metninin ilk cümlesi tek başına — "Aynı tabloya aylık
     Konut Fiyat Endeksini yeni bir sütun olarak ekle." → `append_housing_price_index@1.0.0`,
     6/6 doğrulama, tablo v3'e geçti (`artifact_3a8379ff981445988e85e195b04e80cf`, yerel koşu
     kimliği), "Endeks 16.49 düzeyinden 204.36 düzeyine geldi; önceki hücreler korundu."
  2. **4b (ilişki testi, devam sorusu):** "Şimdi bu ilişkiyi test et: faiz düştüğü halde konut
     kredisinin artmamasında konut fiyat artışının rolü olabilir mi? Nedensellik kurulamıyorsa
     açıkça söyle." → `lagged_association@1.0.0`.
- **⚠️ 2026-09-18'den 2026-09-19'a gerçek bir sapma (üçüncü, dondurulmuş-commit provasında
  bulundu):** aynı soru zinciri artık **farklı sayılar ve farklı bir kanıt derecesi** veriyor.
  18 Eylül: `inconclusive`, çapraz korelasyon 0.244, Granger p=0.3208, "tarama tutarlı bir yön
  göstermedi; ilişki kurulamadı." 19 Eylül (bugün, `2ccbbaa`): `status: ok`,
  **`grade: weak_association`** (`verdict_rule: association_without_robust_significance`), 57 ortak
  ay, en güçlü ilişki 2 ay gecikmede (çapraz korelasyon 0.275, Granger p=0.0979), sağlamlık
  yeniden-çalıştırmalarında korunmadı. **Kök neden:** `evidence.json`'daki `transform_origin`
  her iki kolon için de artık `"derived"` değil **`"registry"`** — dün ile bugün arasına giren
  Kadir'in paylaşılan derived-column-semantics mergesi (`f8159f1`, main'e `6debdeb` ile girdi) bu
  iki kolonu artık kayıt tabanlı olarak çözüyor, bu da otomatik dönüşüm seçimini (`pct_change+diff`
  / `none+diff`) ve dolayısıyla sayıları değiştiriyor. Bu benim dünkü T12-D006 düzeltmemden
  **bağımsız** — execution.py/app.py'ye dokunmuyor, sadece bu recipe'nin kendi transform çözümleme
  zincirini etkiliyor.
  Gerçek cevap cümlesi (bugün, canlı): *"housing_price_index serisindeki değişimler ile
  housing_credit_delta_try_million serisindeki sonraki değişimler arasındaki ilişki 57 ortak ay
  üzerinde tarandı. En güçlü ilişki 2 ay gecikmede (çapraz korelasyon 0.275, Granger p 0.0979);
  sağlamlık yeniden çalıştırmalarında korunmadı. Zayıf bir birliktelik var; anlamlılık veya
  sağlamlık koşulları tam sağlanmadı. Daha güçlü bir hüküm için kontrol değişkenleri (politika
  faizi, gelir, konut arzı) ve daha uzun bir ortak dönem gerekir. Bu sonuç gözlemsel bir ilişki
  taramasıdır; nedensellik kanıtı değildir."*
  **Sahne için önemli:** D2-D059'un kilidi hâlâ tutuyor — bu da robust olmayan, nedensellik iddia
  etmeyen, doğrulanmış daha zayıf bir sonuç (aynı ağacın farklı bir dalı, `inconclusive` değil ama
  yine `causal` değil). Anlatım noktası aynı kalıyor: "ilişki kuruldu" denmiyor, "zayıf birliktelik
  var ama sağlamlık/anlamlılık şartları tam sağlanmadı, nedensellik kanıtı değil" deniyor.
- **Beklenen cevap cümlesi:** yukarıdaki, 2026-09-19 tarihli gerçek sonuç — 18 Eylül'ün sayıları
  artık geçerli değil, bu belgeden çıkarıldı.
- **Kritik anlatım noktası (acceptance_focus'tan, uydurulmadı):** cevap ilişkiyi nedensellik kanıtı
  olarak sunmamalı; nominal/reel ve seviye/değişim serilerini ayrı incelemeli.
- **Ekranda işaret edilecek:** kanıt kartındaki "ilişki kurulamadı" ifadesi, sağlamlık
  yeniden-çalıştırma notu, kanıt derecesi rozeti (`inconclusive`)
- **Yedek:** bu turun canlı doğrulaması provada başarısız olursa, Tur 4'ü çıkar ve Tur 8'i (Q20,
  zaten doğrulanmış guardrail) sahneye al — 4 araç ailesi hedefi bozulur ama sahne akışı bozulmaz.

### Tur 5 — Q09: Takipteki alacaklar oranı (bağımsız tur)

- **Soru metni:** "2021 Ocak-2026 Haziran arasında takipteki alacakların toplam kredilere oranını
  aylık hesapla. En belirgin trend veya seviye kırılmalarını bul ve oran değişimini pay ile paydanın
  hareketlerine ayır."
- **Durum:** `analyze_nonperforming_loan_ratio@1.0.0` + `analyze_credit_deposit_ratio@1.0.0`
  registry'de `stable`. `docs/analysis/W3_Q09_ACTIVATION.md`'deki örnek cümle **bu recipe'den değil**,
  ondan önceki bir proof-of-concept `change_point` koşusundan (ham NPL seviyesi üzerinde) — bu yüzden
  burada doğrudan kullanılmadı.
- **Yerel prova (2026-09-18, Claude ile, T13 URL'si olmadan):** Oran + pay/payda ayrıştırma kısmı
  **canlı çalıştı**: `analyze_nonperforming_loan_ratio@1.0.0`, 7/7 doğrulama, tablo
  `artifact_ed72a7d8fa9341b1a851c362afb2463b v1`. "2021-01–2026-06 döneminde 66 ayda takipteki
  alacak oranı %4.2663 değerinden %2.8958 değerine geldi. En hızlı artış 2024-07'de 0.16 yüzde puan,
  en hızlı düşüş 2021-11'de -0.3 yüzde puandır; en büyük mutlak hareket 2021-11, pay katkısı 0.17,
  payda katkısı -0.47 yüzde puan." Cevap ayrıca **"seviye kırılması ayrı devam turunda oran kolonu
  üzerinde incelenir"** diyerek kırılma-noktası adımını kendiliğinden ayrı bir devam sorusuna
  erteledi (Q03'teki gibi tek-adım sınırı).
- **✅ Kırıklık düzeltildi (2026-09-18, Can, Kadir'den yanıt gelmeden — kod düzeyinde iki gerçek
  kök neden bulundu ve düzeltildi, detaylar `KADIR.md` item 2'de):**
  1. `change_point`'in `transform="auto"` varsayılanı bu oran kolonları için kasıtlı olarak
     reddediliyordu (`analytics/column_semantics.py`'nin derived-column güvenlik prensibi — doğru
     davranış). Devam sorusu bunu bilmiyordu. Düzeltme: MIA'ya veya paylaşılan sistem promptuna
     **dokunmadan**, seçim sonrası/çalıştırma öncesi `orchestration/execution.py`'de bu iki bilinen
     kolon + `change_point` + hâlâ `"auto"` ise `transform="none"`'ı otomatik dolduran deterministik
     bir adım eklendi (`RATIO_COLUMN_TRANSFORM_HINTS`, `banking_ratios.py`).
  2. Bu düzeltilince ikinci bir gerçek eksik ortaya çıktı: oran kolonlarının `column_semantics.py`
     içinde `lineage()`'ı boştu, bu yüzden `common.evidence_binding` doğrulaması `inconclusive`
     (`evidence_binding_incomplete`) veriyordu. `DERIVED_COLUMN_LINEAGE`'a iki kolonun kaynak
     serilerini (mevcut Q02/Q01 kalıbıyla aynı desende) ekleyerek düzeltildi.
  Her iki düzeltme de TDD ile (önce başarısız test, sonra düzeltme) yapıldı; tam test paketi
  1302 geçti/2 bilinen önceden-var-olan hata (Q19 narrow-eval, bununla ilgisiz, `git stash` ile
  doğrulandı) — regresyon yok.
- **Beklenen cevap cümlesi (gerçek, canlı CLI koşusundan — `python -m peanottsmor.cli ask`):**
  *"bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end serisinde 66 gözlem
  incelendi; hassasiyet kontrolünü geçen kararlı bir kırılma bulunamadı. Ceza değiştirildiğinde
  kaybolan kırılma adayları: 2022-02, 2022-12, 2025-06. Dönem ortalamaları: 2022-02 öncesi 3.7606;
  2022-02–2022-12 arası 2.6016; 2022-12–2025-06 arası 1.7806; 2025-06 sonrası 2.5534."* (`status:
  inconclusive` — dürüst bir sonuç, hata değil; kararlı bir kırılma sağlamlık kontrolünü geçemedi.)
- **Ekranda işaret edilecek:** pay/payda ayrıştırma tablosu; dönem ortalamaları ve "kararsız"
  işaretlenen aday kırılma tarihleri, `inconclusive` kanıt derecesi rozeti.
- **Yedek:** gerekmiyor artık — hem oran hem kırılma-noktası kısmı canlı doğrulandı.

### Tur 6 — Q18: Borsa İstanbul Altın İşlemleri PDF

- **Soru metni:** "https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri
  adresindeki en güncel Altın İşlemleri PDF'inden rapor dönemini, toplam işlem miktarını ve toplam
  işlem hacmini çıkar. Birimleriyle tabloya koy ve aynı dönemdeki EVDS altın fiyatıyla yön tutarlılığı
  açısından karşılaştır."
- **Beklenen cevap (gerçek, canlı koşudan):** miktar 26.166 kg → 18.696 kg (düşüş), EVDS fiyatı
  6.160 TL/gr → 7.150 TL/gr (artış), Ağustos hacmi 42.923.527.122 TL, örtüşen aylar 2026-07/2026-08.
- **Artifact / sürüm:** `analyze_bist_gold_web@1.0.0`, run `run_q18_live_2026-09-17`
- **Kanıt:** `docs/analysis/W4_Q18_ACTIVATION.md` §1 (`document_sha256` PDF-baytı pin'i, resmi sütun
  extractor, EVDS örtüşme doğrulayıcıları geçti)
- **Ekranda işaret edilecek:** kanıt kartındaki PDF URL'si ve `document_sha256`, miktar-düşerken-
  fiyat-artıyor yön-tutarlılığı satırı
- **Yedek:** PDF kaynağı o an erişilemezse, Tur 6'yı Tur 7 ile birleştir tek "web_url_agent" turu
  olarak sun.
- **Yeniden teyit (2026-09-18, `peanottsmor.cli ask` ile canlı):** sayılar birebir aynı çıktı
  (26.166 kg → 18.696 kg, 6.160 → 7.150 TL/gr) — kaynak veri değişmemiş, kayıtlı sonuç hâlâ geçerli.

### Tur 7 — Q19: URL'deki görseli OCR ile doğrulama

- **Soru metni:** "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png
  adresindeki görselden 2025 Aralık ve 2026 Haziran toplam kredi değerlerini oku, yüzde değişimi
  hesapla ve aynı değerleri lakehouse'taki BDDK aylık seriyle karşılaştır. Görsel okunamıyorsa veya
  değerler uyuşmuyorsa bunu açıkça raporla."
- **Beklenen cevap (gerçek, canlı koşudan):** 2025-12 = 23.122.195 milyon TL, 2026-06 =
  26.783.572 milyon TL (web = lakehouse, eşleşme doğrulandı), yüzde değişim ≈ 15.83.
- **Artifact / sürüm:** `reconcile_ocr_credit_web@1.0.0`, run `run_q19_live_ocr_2026-09-17`
- **Kanıt:** `docs/analysis/W4_Q19_ACTIVATION.md` §1 (canlı Unlimited-OCR eşleşmesi, `image_sha256`
  pin'i, public HTTPS host'tan aynı PNG'nin doğrulanması)
- **Ekranda işaret edilecek:** kanıt kartındaki OCR yöntemi ve `image_sha256`, lakehouse ile web
  değerinin eşleştiği satır
- **Yedek:** OCR servis gecikirse, kanıt kartındaki önceden kaydedilmiş `run_q19_live_ocr_2026-09-17`
  sonucunu ekranda göster ve "bu sabah doğrulandı" diyerek geç.
- **Yeniden teyit (2026-09-18, `peanottsmor.cli ask` ile canlı):** sayılar birebir aynı çıktı
  (23.122.195 → 26.783.572 milyon TL, %15,83 değişim, lakehouse ile eşleşme korunuyor).

### Tur 8 (yedek/bonus) — Q20: Soru ile URL arasındaki endeks çelişkisi (guardrail)

- **Soru metni:** "BIST 100 endeksinin 2025 yılındaki aylık değişimini şu sayfadaki veriden hesapla:
  https://www.borsaistanbul.com/endeks/xtumy"
- **Beklenen davranış (gerçek, canlı koşudan doğrulandı):** önce soru metnindeki "BIST 100" ile
  URL'deki "XTUMY" uyuşmazlığını fark eder ve kullanıcıya sorar; netleştirmeden sonra
  `data_limitation` döner — sayı üretmez.
- **Kanıt:** `docs/analysis/MVP_NARROW_ACCEPTANCE.md` §2 ("Q20 | önce sorar, seçimden sonra
  `data_limitation` | PASS") — 74ms'de biter çünkü URL hiç indirilmez, çelişki soru metninden anlaşılır.
- **Kullanım:** yalnızca Tur 3, 4 veya 5'ten biri provada başarısız olursa sahneye alınır; aksi halde
  atlanır (7 tur zaten dolu).

## Prova planı

1. **Birinci geçiş, tamamlandı (2026-09-18, yerel/karışık):** Tüm 7 tur canlı doğrulandı — Tur 1,
   2, 3 (Q21), 4 (Q03, iki soruya bölünerek), 5 (Q09, oran + kırılma-noktası ikisi de bulunup
   düzeltildikten sonra), ve Tur 6/7 (Q18, Q19) daha önceki kayıtlı sonuçlarla birebir eşleştiği
   teyit edildi.
2. **İkinci geçiş, tamamlandı (2026-09-18, aynı gün, T15'in "iki kez koşulur" koşulunu takvim
   gününden bağımsız karşılamak için):** tüm 7 tur (4a/4b ve Tur 5'in kırılma-noktası devam
   sorusu dahil) `peanottsmor.cli ask` ile **temiz, tek bir zincir olarak** yeniden koşuldu —
   Q01→Q02→Q21, Q01→Q02→Q03(a+b), Q09(oran+kırılma), Q18, Q19. **Her sayı, her cevap cümlesi
   birinci geçişle birebir aynı çıktı** — hiç sapma yok, sistem deterministik/tekrarlanabilir.
3. Her koşunun gerçek cevap cümlesi ve varsa fark bu belgeye geri yazılır — "prova ile doğrulanacak"
   notları o zaman kaldırılır. (Artık hiçbiri kalmadı.)
4. **Üçüncü geçiş, tamamlandı (2026-09-19, dondurulmuş commit `2ccbbaa`, T15'in takvimdeki asıl
   gereksinimi):** tüm 7 tur `peanottsmor.cli ask` ile aynı temiz zincir olarak tekrar koşuldu.
   Tur 1, 2, 3 (Q21), 4a (KFE ekleme), 5 (Q09, oran + kırılma-noktası), 6 (Q18) ve 7 (Q19) **birebir
   aynı** sayı ve cevap cümlesini verdi. **Tur 4b (ilişki testi) farklı sayılar ve farklı bir kanıt
   derecesi verdi** — dün ile bugün arasına giren paylaşılan derived-column-semantics mergesi
   yüzünden (kök neden ve yeni gerçek sonuç Tur 4b'nin altında). Bu beklenen bir sapma: sistem hâlâ
   deterministik (aynı kod + aynı veri = aynı sonuç), ama kod dünden bugüne gerçekten değişti ve
   üçüncü prova tam olarak bunu yakalamak için vardı.

## Açık bağımlılıklar

- ~~T13 olmadan hiçbir tur prova edilemez~~ **2026-09-18'de geçersiz kılındı:** ekip demoyu canlıya
  almama kararı aldı (bkz. üstteki "Depends on" notu), bu yüzden yerel `streamlit run`/CLI provası
  artık geçerli prova sayılıyor — Tur 1-5'in yukarıdaki sonuçları bu şekilde elde edildi.
- ~~Tur 5'in kırılma-noktası kırıklığı~~ **düzeltildi 2026-09-18** (kod değişikliği, bkz. Tur 5'in
  yukarıdaki notu ve `KADIR.md` item 2) — Kadir'den yanıt gelmeden, iki gerçek kök neden bulunup
  düzeltildi; Kadir'e/Emir'e ayrıca haber verilecek, dosyaları onların payload'larından.
- **T17 (Emre — mekan interneti):** sahne planı internet kesintisine karşı yedek gerektiriyor mu
  belirsiz; cevap gelene kadar bu belgeye bir "internet yoksa" bölümü eklenmedi.
