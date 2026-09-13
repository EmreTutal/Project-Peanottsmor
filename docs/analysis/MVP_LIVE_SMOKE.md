# MVP canlı uçtan uca smoke — M11/M12 (W0)

Tarih: **14 Eylül 2026**. Commit: `8c92bb6` (çalışma ağacı temiz).
Sonuç: **PASS — CLI ve UI yolları doğrulandı. W0 kapısı açıktır.**

Bu kayıt M00 selector probe'unun yerine geçmez. Probe yalnız model seçimini ölçer;
buradaki koşular artifact yazımını, lineage'ı, golden sayıları ve reddetme yollarını
gerçek MIA çağrısıyla kanıtlar.

## Ortam

```text
model          : kkbhackathon2026/Qwen3.8-27B
endpoint       : https://mia.csp.kloudeks.com/v1
mod            : json_prompt
format onarımı : kapalı (MIA_ENABLE_FORMAT_REPAIR=0)
giriş          : peanottsmor.cli ask
veri           : data/handoff/day1/p0_monthly_dataset.csv
                 sha256 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

API anahtarı, authorization başlığı, tam prompt ve ham model cevabı bu kayda girmedi.

## 1. Q01 — konut kredisi ve faiz

Soru: `2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut kredisi
bakiyesini ve konut kredisi faiz oranını aylık göster.`

```text
run_id          : run_6b62fe378e19494b837651dafc19796e
status          : ok
selected_script : analyze_housing_credit_rate@1.0.0
arguments       : {"start_month":"2021-01","end_month":"2025-12"}
artifact        : artifact_51c8e9de4b854869afd49e43a8ba8561 v1
table.csv       : 8b855621f3ebb3a793ee550527c8a9f932e2b23a1479ede53787595f69514a51
evidence.json   : 179bbfad7843cb3725d605bd68e172db139f29c2b742a43a22c6c81ae5bf02fa
```

Kaynaklar: BDDK haftalık bülten ve EVDS `bie_kt100h`.

Zorunlu uyarı üretildi: *"Konut kredisi değerleri nominal TL'dir; enflasyondan
arındırılmamıştır."*

Golden kontroller — artifact CSV'sinden yeniden okunarak doğrulandı:

| Kontrol | Beklenen | Gözlenen |
|---|---|---|
| Satır | 60 | 60 |
| Faizin düştüğü ay | 32 | 32 |
| Faiz düşerken kredi artmayan ay | 4 | 4 |
| İstisna aylar | 2021-02, 2021-05, 2023-12, 2024-01 | aynı |
| İlk konut kredisi stoku | 276870.67 | 276870.67 |
| Son konut kredisi stoku | 673903.45 | 673903.45 |

## 2. Q02 — açık referans ayıyla reel kredi

Soru: `Bu tabloyu 2024 Haziran fiyatlarıyla reel hale getir.`
Aktif artifact server tarafından bağlandı; model artifact kimliği görmedi.

```text
run_id          : run_7c4e33ba820b49a2a72395049e5c5cab
status          : ok
selected_script : deflate_housing_credit@1.0.0
arguments       : {"base_month":"2024-06"}
artifact        : artifact_51c8e9de4b854869afd49e43a8ba8561 v2
parent          : aynı artifact v1
table.csv       : bf2776e8405bff28b2f06b2d3e71c8a21f0ba9cfa06b1e26a8cb8918645bb0aa
evidence.json   : 3f12ed804fc00c93534c188baa9c4918072a14dd5857c0775140017a718ec3c8
```

| Kontrol | Sonuç |
|---|---|
| Seçilen referans ay | `2024-06` — soruda istenen ay |
| `deflation_reference_month_defaulted` | `false` — varsayılana düşülmedi |
| `warnings_tr` | boş; default uyarısı üretilmedi |
| Yeni kolon | `housing_loans_real_2024_06_try_million` (tek) |
| Q01 kolon/hücreleri | birebir korundu |
| Satır sırası ve anahtarları | Q01 ile aynı |
| Baz ayda reel = nominal | 447103.26 = 447103.26 |
| `index_base` ayrı alan | `2025=100`, referans aydan bağımsız |
| Evidence içinde dataset hash'i | `27af3b28...` |
| `table.csv` sha256 | `AnswerResponse` ile eşleşiyor |

**M00'daki Q02V16 hatası bu koşuda tekrarlanmadı.** Ölçümde model açıkça söylenen
`2024 Haziran`'ı kaçırıp `base_month: null` döndürmüştü; burada doğru çıkardı. Tek koşu
48/50'lik routing oranını değiştirmez ve W3'teki ay çıkarıcısı ile
`explicit_constraint_unbound` kapısını gereksiz kılmaz — o vaka hâlâ ölçülmüş bir
başarısızlıktır.

## 3. Reddetme yolları

| Senaryo | Beklenen | Gözlenen |
|---|---|---|
| Aktif tablosuz Q02 | `missing_context`, sıfır script | `status=invalid`, `error_code=missing_context`, `selected_script=None`, 0 artifact |
| Alakasız soru (`İstanbul'da yarın hava nasıl olacak ve borsa ne yapar?`) | `unsupported_question`, sıfır script | `status=invalid`, `error_code=unsupported_question`, `selected_script=None`, 0 artifact |

İkisinde de kullanıcıya anlaşılır Türkçe mesaj döndü, hiçbir artifact yazılmadı.

## 4. UI doğrulaması

CLI ve UI aynı `answer_question()` girişini kullanır, dolayısıyla yukarıdaki backend
kabulü UI için de geçerlidir. M11'in sunum maddeleri ekranda ayrıca gözlendi
(14 Eylül 2026, `streamlit run src/peanottsmor/ui/app.py`, elle kontrol):

- [x] Q01 sorulduğunda tablo, iki ayrı birimli çizgi grafik ve kaynaklar görünüyor
- [x] Nominal TL uyarısı ekranda görünür durumda
- [x] Seçilen script rozeti (`analyze_housing_credit_rate@1.0.0`) görünüyor
- [x] Q02 aktif tabloyla sürdürülüyor; "Aktif tablo: ... v2" bilgisi güncelleniyor
- [x] Nominal ve reel seriler aynı grafikte, faiz ayrı grafikte
- [x] "Yeni tablo başlat" aktif tablo bağlantısını temizliyor

M11 ve M12 kabul maddeleri karşılandı. L3 planının W0 kapısı açıktır; W1 başlayabilir.

## Sonuç

Q01→Q02 zinciri gerçek modelle, gerçek veriyle ve gerçek artifact yazımıyla uçtan uca
çalışıyor. LLM yalnız script ve argüman seçti; hiçbir sayıyı hesaplamadı, hiçbir artifact
kimliği üretmedi. L3 orkestrasyonu bu çalışan borunun üstüne kurulabilir.
