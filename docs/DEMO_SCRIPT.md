# Demo Script (T15)

**Owner:** Can Yüzbey · **Status:** draft — composition proposed, 3/7 turns still need a
verified-numbers rehearsal pass · **Depends on:** T13 (deployed URL) for rehearsal; KADIR'in Q03/Q09
recipe'lerinin teslimi (tamamlandı, bkz. "Kanıt" kolonu); EMRE'nin mekan-internet cevabı (T17, hâlâ açık —
sahne planı B seçeneği (yerel + hotspot) bu yüzden hâlâ tutuluyor).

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
- **Beklenen cevap cümlesi:** **prova ile doğrulanacak** — bu recipe için kayıtlı bir canlı
  çalıştırma bulunamadı; gerçek sayılar T13 URL'sinde ilk provada okunup buraya yazılacak.
- **Ekranda işaret edilecek:** yeni sütunun yüzde formatı, Q02'den gelen mevcut sütunların
  bozulmadığı
- **Yedek:** eğer canlı koşu beklenmedik davranırsa, Tur 3'ü atla ve Tur 4'e (Q03) geç — Q21, Q03'ten
  bağımsız çalışır (`acceptance_focus`: "Q03 çalışmadan da yürür").

### Tur 4 — Q03: KFE ekleme ve kontrollü nedensellik taraması (bayrak turu)

- **Soru metni:** "Aynı tabloya aylık Konut Fiyat Endeksini yeni bir sütun olarak ekle. Faiz düştüğü
  halde kredinin artmamasında konut fiyat artışının rolü olabilir mi? Hipotezi test et; nedensellik
  kurulamıyorsa açıkça söyle."
- **Durum:** `append_housing_price_index@1.0.0`, `lagged_association@1.0.0`, `change_point@1.0.0`
  hepsi registry'de `stable`. 14 Eylül'de "kapıda kapalı" notu (`MVP_NARROW_ACCEPTANCE.md` §5)
  artık geçersiz.
- **Beklenen cevap cümlesi:** **prova ile doğrulanacak.** Bu, "causality" araç ailesini gösteren tek
  tur olduğu için önceliği en yüksek prova kalemi — önce bunu canlı ortamda koş.
- **Kritik anlatım noktası (acceptance_focus'tan, uydurulmadı):** cevap ilişkiyi nedensellik kanıtı
  olarak sunmamalı; nominal/reel ve seviye/değişim serilerini ayrı incelemeli.
- **Ekranda işaret edilecek:** kanıt kartındaki "nedensellik kurulamadı" veya benzeri açık ifade,
  değişim-noktası işaretleyicileri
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
- **Beklenen cevap cümlesi:** **prova ile doğrulanacak** — gerçek recipe ile kayıtlı bir çalıştırma
  yok.
- **Ekranda işaret edilecek:** kırılma noktası işaretleyicisi, pay/payda ayrıştırma tablosu
- **Yedek:** Tur 5 başarısız olursa atla; kalan 6 tur 3 araç ailesini (lakehouse, causality,
  web_url_agent) hâlâ gösterir.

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

1. **İlk öncelik:** Tur 4 (Q03) ve Tur 5 (Q09) — tek kayıtlı çalıştırması olmayan, "causality"
   ailesini temsil eden ve en yüksek risk taşıyan turlar. T13 URL'si erişilir olur olmaz ilk koşulacak.
2. **İkinci öncelik:** Tur 3 (Q21) — recipe var ama örnek koşu yok.
3. Tur 1, 2, 6, 7 zaten canlı doğrulanmış; prova bunları **tekrar çalıştırıp** sayıların hâlâ aynı
   çıktığını (veri değişmediyse) teyit etmek için yapılır, keşif için değil.
4. Her koşunun gerçek cevap cümlesi, run ID'si ve varsa fark bu belgeye geri yazılır — "prova ile
   doğrulanacak" notları o zaman kaldırılır.

## Açık bağımlılıklar

- **T13** olmadan hiçbir tur canlı URL üzerinde prova edilemez (yerel `preview_start` ile smoke
  yapılabilir ama CAN.md bunu "T13'e bağımlı" saymış; yerel koşu bir provaya sayılmaz).
- **T17 (Emre — mekan interneti):** sahne planı internet kesintisine karşı yedek gerektiriyor mu
  belirsiz; cevap gelene kadar bu belgeye bir "internet yoksa" bölümü eklenmedi.
