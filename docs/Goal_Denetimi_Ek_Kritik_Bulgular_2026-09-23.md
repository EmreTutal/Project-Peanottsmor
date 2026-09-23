# Goal.md denetimi: ek kritik bulgular ve düzeltme planı

**Tarih:** 23 Eylül 2026  
**Denetim tabanı:** `main` @ `26fcba3` (çalışma ağacı temiz; yalnız `docs/` altındaki iki denetim/plan belgesi Git'te izlenmiyor).  
**Davranış sözleşmesi:** Yalnız `Goal.md`. `docs/Vision/Goal_Uygulama_Plani.md` ve `docs/Vision/Acilis_Konusmasi.md` yalnız bağlam için okundu; bir davranışın doğru kabul edilmesi için gerekçe sayılmadı.  
**Kapsam:** `docs/Goal_Denetimi_Kritik_5_Bulgu_2026-09-23.md` belgesindeki B1–B5 dışında kalan, doğrulanmış eksikler. B1–B5 ile örtüşen yerler yalnız çapraz referansla anılır; aynı kusur iki kez sayılmaz.  
**Teslim kapsamı:** Denetim ve başka bir modelin eksiksiz uygulayabileceği düzeltme planı. Uygulama kodu, veri ve yapılandırma değiştirilmedi.  
**Birleşik plan:** B1–B5 ve bu belgedeki E1–E18'i tek uygulama sırasına bağlayan plan `docs/Goal_Eksikler_Birlesik_Plan_2026-09-23.md` içindedir.  
**İlerleme raporu:** Bu bulguların uygulanmasındaki ilerleme, yapılan işler, test ve ölçüm sonuçları `docs/report.md`'ye raporlanır (kurallar ve şablon: birleşik plan §14).

Satır numaraları `26fcba3`'e aittir; uygulama sırasında satırlar değişirse fonksiyon adları esas alınmalıdır.

## Yöntem ve kanıt düzeyleri

Kod; Goal.md'nin her maddesine karşılık gelen yürütme yolları boyunca (soru → sohbet ön filtresi/plan → katalog çözümü → lakehouse → SQL/analitik → doğrulama → cevap/sunum → oturum) okundu. Çalıştırılabilir iddialar gerçek araç sınırları üzerinden (`run_agent()` + `tests/support/agent.py::ScriptedPlanner`, `run_catalog()`, `run_lakehouse()`, `run_sql()`, `run_document()`, `_normalise_value()`) geçici dizinlerde yeniden üretildi. Canlı Qwen/OCR/embedding/EVDS/SearXNG çağrısı yapılmadı; `runtime/evaluations/` altındaki önceki canlı ölçüm dosyaları yalnız okundu.

Her bulgu için kanıt düzeyi belirtilir:

- **Yeniden üretildi:** kod `26fcba3`'te çalıştırıldı, gözlenen çıktı yazıldı.
- **Kodla doğrulandı:** çalıştırma gerektirmeyen yapısal eksik; ilgili dosya/satır ve arama sonucu yazıldı.
- **Kayıttan:** `runtime/evaluations/` altındaki mevcut canlı ölçüm dosyası; ölçümün hangi commit'te alındığı belirtildi.

Tam offline suite bu commit'te yeşildir (**1874 passed, 3 skipped, 217047 subtests**). Aşağıdaki bulguların hiçbiri suite tarafından yakalanmıyor.

**Öncelik tanımı.** **P0:** yanlış bir sonucun doğrulanmış/başarılı olarak sunulması (B1–B5 ile aynı ölçüt). **P1:** Goal.md'de açıkça istenen bir yeteneğin veya garantinin eksik ya da yanıltıcı olması. **P2:** hijyen, güvenlik sertleştirmesi, kapsam tamamlama; tek başına yanlış sonuç üretmez.

## Özet

| No | Bulgu | Goal.md dayanağı | Sonuç | Öncelik | Kanıt |
|---|---|---|---|---|---|
| E1 | Seri çözümleyici tam katalogda yanlış `exact` üretiyor | §1, §2 (doğru veriyi bağlama) | "Benzin fiyatı" sorusu boya-vernik ÜFE serisiyle `OK`; cevapta seri adı bile yok | P0 | Yeniden üretildi |
| E2 | Birim modeli standart değil; SQL farklı ölçekleri sessizce birleştiriyor | §3 (birim standardı), §2, §4 | TRY_million / bin TL oranı 1000 kat hatalı `OK`; eş birimler operatörde reddediliyor | P0 | Yeniden üretildi |
| E3 | Netleştirme akışı yok; ret açıklamaları yanlış veya eski mimariyi anlatıyor | §1 (sınırını ve gerekçesini açıklama) | Seri sorusu "önce tablo oluşturun" diye yanıtlanıyor; ret metni "kayıtlı tarif" diyor | P1 | Yeniden üretildi |
| E4 | Bütçe, zaman aşımı ve bağlam sınırları uygulanmıyor | §4 (adım/araç bütçesi, zaman aşımı) | Araç bütçesi hiç denetlenmiyor; model çağrıları kalan süreyi aşabiliyor; ilk tur bile 48 KiB bağlam sınırını aşıyor | P1 | Kodla doğrulandı + ölçüldü |
| E5 | Sayısal sonuçların kanıtı kalıcı değil; korelasyon bağımsız doğrulanmıyor | §2 (izlenebilirlik ve doğrulama) | SQL özet sonucunun sorgusu hiçbir yerde saklanmıyor; claim hesaplamayan tabloya bağlanıyor | P1 | Yeniden üretildi |
| E6 | Dış tablo ile lakehouse ortak dönem anahtarında birleştirilemiyor | §2 (harici veri + join) | `01.2024` → `1.2024` sayısı; `31.01.2024` siliniyor; SQL'de dönem normalleştirme yolu yok | P1 | Yeniden üretildi |
| E7 | Kullanıcı belgesi/dosyası yüklenemiyor | §2 (belgedeki veri), §3 (dosya) | Yalnız URL okunabiliyor; kapalı ağda belge analizi yok | P1 | Kodla doğrulandı |
| E8 | FinTürk il paneli ajan yolundan erişilemiyor | §3 (FinTürk çekirdek veri) | 544 FinTürk serisinin tamamı tek il seçmeden okunamıyor; il sıralaması yapılamıyor | P1 | Yeniden üretildi |
| E9 | Sunum standardı eksik | §2 (kaynak, birim, dönem, frekans; dönem sonu ve kırılma etiketleri) | Cevaplarda ham sütun kimlikleri; grafikte etiket/kaynak/frekans yok; haftalık tabloya "aylık satır" deniyor | P1 | Kodla doğrulandı + kayıttan |
| E10 | Bağlamsal zenginleştirme yeteneği yok | §2 (tamamlayıcı gösterge önerme) | Planner istemi ve plan doğrulaması zenginleştirmeyi yasaklıyor | P1 | Kodla doğrulandı |
| E11 | Onay/bilgilendirme politikası yalnız `ingest_series` için uygulanıyor | §2 (kullanıcı onayı ve şeffaflık) | Tanımlı DROPPED_PERIODS/LOW_COVERAGE/INFERRED_SERIES politikaları hiç çağrılmıyor | P1 | Kodla doğrulandı |
| E12 | Kabul ölçümü ve kurulum tutarlılığı zayıf | §1, §4; açılış (demo, freeze) | Canlı ölçüm ürün ayarından farklı; doğruluk oracle'ı yok; son ölçüm %83 < %90; veri paketi sürümü sabit değil | P1 | Kayıttan + kodla |
| E13 | Oturum verisi temizliği eksik parçalar içeriyor | §3 (oturum sonunda temizleme) | Arama adayları oturumdan bağımsız kalıcı; süre dolumu süpürmesi süreç başına bir kez | P2 | Kodla doğrulandı |
| E14 | Kullanılmayan, soruya özel kod/config ve eski "tarif" metinleri | Açılış (genel amaçlılık, kod incelemesi) | Q02/BIST tarifleri config'te; kaynak-özel extractor'lar yalnız testte | P2 | Kodla doğrulandı |
| E15 | Alan bağımsızlığı ajan katmanında eksik | §3 (alan bağımsızlığı) | Planner sistem istemi finansa özgü kurallar taşıyor; ajan düzeyinde sağlık testi yok | P2 | Kodla doğrulandı |
| E16 | Güvenilmeyen içerik: prompt injection, URL ile veri sızdırma, UI'da markdown | §4 (kurum içi kullanım), açılış (güvenlik puanı) | Web metni planner bağlamına ve "doğrulanmış ifadeler"e giriyor; model herhangi bir public HTTPS URL'yi çağırabiliyor | P2 | Kodla doğrulandı |
| E17 | EVDS kapsamında kullanılamayan seriler | §3 (TCMB EVDS kapsamı) | 4.187 seri `needs_definition_check`; `analysis_ready=live_partial` | P2 | Yeniden üretildi (katalog sayımı) |
| E18 | Aktif tablo yalnız aylıkken genişletilebiliyor | §2 (oturumda tabloyu koruyarak sütun ekleme) | Haftalık/çeyreklik çalışma tablosuna seri eklenemiyor | P2 | Kodla doğrulandı |

## E1 — Seri çözümleyici tam katalogda yanlış `exact` üretiyor

### Goal.md ile çelişki ve etkisi

Goal.md §1 sonucun "tahmin veya varsayımla değil, veriyi sorgulayarak" üretilmesini; §2 ilişkili verilerin doğru bağlanmasını ister. Katalog aramasının `exact` hükmü planner'a "bu ifade tam olarak bu seridir" der. Temiz `exact` için `agent/series_provenance.py:115-122` cevaba hiçbir seçim notu eklemez. Bu yüzden yanlış bir `exact`, kullanıcıya hiçbir işaret vermeden yanlış serinin doğru hesaplanmış değerlerini `OK` olarak sunar: hesap doğrudur, cevap yanlıştır. 54.255 serilik katalogda bu risk ölçekle büyür.

### Kod kanıtı ve kök neden

- `src/peanottsmor/catalog/matching.py:192-205` `_token_uncached()`: her kök için `min_common_prefix` (4) ile `len(stem) - max_suffix_difference` (2) arasındaki kesmeleri üretir; `:252-261` `matches()` bir tarafın kökü diğerinin kesmesiyse iki kelimeyi eş sayar. Türkçe Snowball `benzin→benz`, `benzeri→benzer`, `motorin→motor`, `motorlu→motorlu`, `elektrik→elektrik`, `elektrikli→elektrikli` verir; `benz`/`benzer`, `motor`/`motorlu`, `elektrik`/`elektrikli` farkı 2 harf olduğundan eşleşir. Bu farklar çekim eki değil yapım ekidir (`-er`, `-lu`, `-li`) ya da aşırı köklemedir.
- `config/catalog/series_matching.v1.json` `stem.literal_only` bu çakışmaları kelime kelime saymaya çalışır (`kurum`, `kâr`, `tüketim`); liste yeni kelimeleri yakalamaz.
- `src/peanottsmor/catalog/resolve.py:48` `_MIN_NAME_OVERLAP = 2` ve `:170`: ad örtüşmesi için iki ortak kelime yeterli; `fiyat`, `endeks`, `toplam` gibi ayırt edici olmayan kelimeler de sayılır. `:512-600` `_conclude()`, tek en yüksek skorlu kullanılabilir seriye ayırt edici kelimenin birebir eşleşip eşleşmediğine bakmadan `exact` verir.
- `tests/lakehouse/test_catalog_phrase_gate.py` yalnız `tests/fixtures/catalog_phrase_slice_v1.json` diliminde çalışır. Dilim yanlış `exact`'e yol açan rakip serileri içermediği için `known_false_exact=[]` beklentisi yeşil kalır. Tam katalog ölçümü yalnız `scripts/evaluate_catalog_phrases.py` içindedir ve bir kapıya bağlı değildir.

### Çevrimdışı yeniden üretim

1. **Tam katalog ölçümü** (ağsız; yalnız yerel veri paketi okunur):

   ```bash
   .venv/bin/python scripts/evaluate_catalog_phrases.py --output <geçici>/catalog_phrases.json
   # katalog 54255 seri, bundle ea97920cf038
   # top-1 27/42  top-5 32/42  top-10 34/42
   # doğru exact 28  yanlış exact 4  beklenmeyen none 0  none doğruluğu 2/4
   ```

   | Vaka | İfade | Beklenen | `exact` hükmü |
   |---|---|---|---|
   | S01 | tüketici kredisinin toplamı | `bddk.consumer_loans.total` | `bddk.monthly.63e49226af6267f8.toplam` (ham BDDK kalemi) |
   | V01 | kamu bankalarının konut kredileri | `bddk.monthly.9559309c022483e6.kamu.toplam` | `bddk.finturk.2fe494a8419eb744.kamu` (FinTürk çeyreklik panel, bin TL) |
   | V02 | yerli özel bankaların TL konut kredileri | `bddk.monthly.9559309c022483e6.yerli_ozel.tp` | `bddk.finturk.2fe494a8419eb744.yerli_ozel` |
   | N01 | benzin fiyatı | `none` | `evds.TP.TUFE1YI.T55` "Yurt İçi Üretici Fiyat Endeksi - 3.11.3. Boya vernik ve benzeri kaplayıcı maddeler…" |

   `Goal_Uygulama_Plani.md` T04.4 bölümü aynı ifade seti için önceki `dd8ac567` bundle'ında "yanlış exact 0, none doğruluğu 4/4" sonucunu kaydetmişti. Etkin `ea97920c` bundle'ında (katalog büyüdükten ve sonraki çözümleyici değişikliklerinden sonra) sonuç 4 yanlış `exact` ve 2/4 none doğruluğudur; ölçülen sonuç gerilemiştir ve bunu yakalayacak bir kapı yoktur.

2. **Ajanın kullandığı `catalog` aracı** (`run_catalog(search)`, anlamsal arama kapalı):

   | İfade | Hüküm | İlk aday |
   |---|---|---|
   | benzin fiyatı | `exact` | ÜFE 3.11.3 Boya vernik ve benzeri… |
   | doğalgaz fiyatı | `exact` | ÜFE 2.2.2 Doğalgaz sıvılaştırılmış… |
   | motorin fiyatı | `ambiguous` | ÜFE 3.20.1 Motorlu kara taşıtları |
   | elektrik fiyatı | `ambiguous` | ÜFE 3.18 Elektrikli teçhizat |
   | mevduat faizi | `ambiguous` | Bilanço Dışı İşlemler - Faiz Swapları - Mevduat - Toplam |

3. **Uçtan uca** (`run_agent()` + `ScriptedPlanner`): "2024 ilk yarısında benzin fiyatlarını aylık tablo olarak göster" → `catalog search("benzin fiyatı")` `exact` → `lakehouse(["evds.TP.TUFE1YI.T55"], 2024-01..2024-06)` → `answer`. **Gözlenen:** `status=ok`, `error_code=None`, cevap "2024-01–2024-06 arası 6 aylık satır tek tabloda toplandı (1 seri)." Serinin adı ve seçim notu yok.

4. **Kayıttan:** `runtime/evaluations/live/catalog_binding/catalog_binding_summary.json` (ölçüm commit'i `21b82d0+dirty`): 51 ifadeden 31'i doğru; `series` kategorisinde bağlanan 33 ifadenin 10'u yanlış seriye bağlandı ("toplam krediler", "takipteki alacak oranı", "kredi mevduat oranı", "sermaye yeterlilik oranı" dahil). Ölçüm güncel HEAD'de tekrarlanmadı.

### Uygulanacak çözüm

1. **Kapıyı gerçek riske getir.** `scripts/build_catalog_phrase_slice.py`'yi, her etiketli ifade için tam katalogdaki ilk 25 sıralı seriyi (`catalog/resolve.py::rank_series`) dilime ekleyecek biçimde genişlet ve dilimi aktif bundle'a yeniden sabitle. Böylece S01/V01/V02/N01'e yol açan rakipler çevrimdışı kapıda görünür. `tests/fixtures/catalog_phrases_v1.json`'a fiyat ve ürün adı riskini temsil eden ifadeler ekle ("benzin fiyatı", "motorin fiyatı", "elektrik fiyatı", "doğalgaz fiyatı"); katalogda incelenmiş hedef yoksa `none`, varsa `series`. Etiketleri katalogdaki gerçek seri adlarıyla elle doğrula.
2. **Kök eşleşmesini çekim ekleriyle sınırla.** `config/catalog/series_matching.v1.json`'a `stem.inflectional_endings` adında kapalı bir liste ekle (iyelik, hâl, çoğul ve kaynaştırma harfli biçimler; örnek başlangıç: `i ı u ü si sı su sü in ın un ün nin nın nun nün e a ye ya de da te ta den dan ten tan ler lar leri ları lerin ların`). `SeriesMatching.matches()` kesme yoluyla eşleşmede, uzun biçimin kısa biçimi aşan kısmı (yüzey biçimde veya kökte) bu listede değilse eşleşmeyi reddetsin. `-li/-lı/-lu/-lü`, `-siz/-sız`, `-ci/-cı`, `-lik/-lık`, `-er/-ar` gibi yapım ekleri hiçbir zaman eşleşme gerekçesi olmasın. `literal_only` yalnız istisnalar için kalsın. T04.1'in doğru eşleşmeleri (`kredisi/kredisinin/kredileri`, `alacak/alacaklar`, `mevduat/mevduatın`, `oranı`) korunmalıdır.
3. **`exact` için güven koşulu.** `resolve.py`'de alias ile değil ad örtüşmesiyle kazanılan bir `exact` şu üç koşulu birlikte sağlamalıdır; aksi hâlde hüküm `ambiguous` olsun ve adaylar gösterilsin:
   - ifadenin durak kelime, türetilmiş niteleyici (`derived_qualifiers`) ve boyut (`dimensions`) kelimeleri dışındaki bütün içerik kelimeleri karşılanmış olmalı;
   - karşılanan kelimelerden en az biri config'te tanımlı `generic_terms` listesinde olmayan ayırt edici bir kelime olmalı (başlangıç listesi: `fiyat endeks oran toplam aylik yillik deger tutar veri seri gosterge pay sayi adet`);
   - ayırt edici kelimelerden en az biri birebir (literal) ya da alias üzerinden eşleşmiş olmalı, yalnız kök kesmesiyle değil.

   Alias'ın bütün kelimelerini karşılayan eşleşmenin mevcut kuralı aynen kalır. `rank_series()` sıralaması değişebilir ama skor ile hüküm tek fonksiyonda kalmalıdır.
4. **Tam katalog kapısı.** `scripts/evaluate_catalog_phrases.py`'ye `--check <taban.json>` seçeneği ekle: yanlış `exact` > 0 veya top-5 tabanın altına düşerse sıfırdan farklı çıkış kodu. Taban `tests/fixtures/catalog_phrase_full_baseline_v1.json` olarak bundle revizyonuyla birlikte tutulsun. `tests/lakehouse/test_catalog_phrase_full_catalog.py`, aktif acquired bundle (`data/catalog/acquired/current.json`) yoksa açık gerekçeyle skip edilsin; varsa aynı kontrolü çalıştırsın.
5. **Seçilen seri cevapta her zaman görünsün.** Temiz `exact` için de cevabın tablo cümlesi seçilen serinin Türkçe adını, kaynağını ve frekansını söylesin (ör. "Tüketici Fiyat Endeksi genel (TCMB EVDS, aylık) kullanıldı."). Bu cümle deterministik renderer'dan gelir, model yazmaz; E9 ile birlikte yapılır.
6. **Canlı ölçüm.** Düzeltmeden sonra `catalog_binding` grubu güncel HEAD'de, kullanıcının açık izniyle `PEANOTTSMOR_LIVE_MODEL=1` altında yeniden koşulur (E12).

### Regresyonlar ve kabul ölçütleri

- `tests/lakehouse/test_series_morphology.py`: `benzin`–`benzeri`, `motorin`–`motorlu`, `elektrik`–`elektrikli` eşleşmez; `kredisi`–`kredisinin`, `alacak`–`alacaklar`, `mevduat`–`mevduatın` eşleşmeye devam eder.
- `tests/lakehouse/test_series_resolution.py`: yalnız genel kelime + kök kesmesiyle kazanılan aday `exact` olmaz; alias tam eşleşmesi `exact` kalır.
- Genişletilmiş dilimde `known_false_exact=[]` ve `known_unexpected_none=[]`.
- Tam katalogda yanlış `exact` 0; top-5 en az 32/42; none doğruluğu 4/4 hedeflenir.
- Uçtan uca: "benzin fiyatı" sorusu yanlış seriyle `OK` olmaz; `ambiguous` → netleştirme (E3) ya da gerekçeli `no_matching_data`.

**Bitti sayılma koşulu:** Tam katalogda etiketli set üzerinde yanlış `exact` sıfırdır ve bu çevrimdışı bir kapıyla korunur; temiz eşleşmede bile kullanılan seri cevapta adıyla görünür.

## E2 — Birim modeli standart değil; SQL farklı ölçekteki sütunları sessizce birleştiriyor

### Goal.md ile çelişki ve etkisi

Goal.md §3 Silver katmanını "frekans/birim açısından standartlaştırılmış" tanımlar; §2 birimlerin eksiksiz sunulmasını, §4 hesabın deterministik kodda yapılmasını ister. Birim metni standart olmadığı için aynı birim farklı yazımlarda ayrı birim sayılıyor, farklı ölçekteki birimler ise SQL'de sessizce birleşiyor. Sonuç, doğrulanmış görünen ama 1000 kat hatalı bir sayı olabilir.

### Kod kanıtı ve kök neden

- Katalogdaki hazır serilerde BDDK 9 birim kodu kullanıyor (`TRY_million` 21.776, `TRY_thousand` 4.788, `percent` 485, …); EVDS ise 31 farklı ham birim metni taşıyor (`bin TL` 10.028, `Yüzde` 4.472, `milyon ABD doları` 3.361, `2021=100` 948, `milyon TL` 784, `bin ABD doları` 702, `Bin TL` 352, `milyon ABD Doları`, `Milyon ABD Doları`, `percent`, …). Aynı birim farklı yazımlarla (`bin TL`/`Bin TL`/`TRY_thousand`, `milyon TL`/`TRY_million`, `Yüzde`/`percent`) geçiyor ve ölçek metnin içinde saklı. `SeriesMeta.unit` serbest bir `str`; kanonik birim, para birimi veya ölçek alanı yok.
- `src/peanottsmor/analytics/operators/measures.py` `ratio_output()` (`numerator.unit != denominator.unit`) ve `compare_columns()` birimi ham metinle karşılaştırıyor: eşdeğer `TRY_million` ile `milyon TL` `unit_mismatch` ile reddediliyor; ölçek hizalaması yok.
- `src/peanottsmor/tools/sql.py` ve `lakehouse/sql.py` birim bilgisini hiç kullanmıyor; farklı ölçekteki sütunların oranı/toplamı hesaplanıp `_render_sql_summary_tr()` ile doğrulanmış cümleye dönüşüyor.
- `src/peanottsmor/tools/visualize.py::_series` eksenleri ham birim metnine göre ayırıyor; aynı birimin iki yazımı iki ayrı birim sayılıyor ve üçüncü bir birimle `chart_too_many_units` üretebiliyor.

### Çevrimdışı yeniden üretim

```python
call = run_lakehouse(LakehouseToolRequest(
    series_ids=("bddk.housing_loans.month_end",   # TRY_million
                "evds.TP.DYVD.D01"),              # bin TL
    start_month="2021-01", end_month="2021-03"), catalog=cat, repo_root=ROOT)
# status=ok, summary.units=['TRY_million', 'bin TL']
run_sql(SqlToolRequest(inputs=("t1",),
        query="SELECT period, <konut_kredisi> / <evds_serisi> * 100 AS oran FROM t1"), ...)
# status=ok: 0.0532, 0.0516, 0.0474
```

İki sütun aynı ölçeğe getirildiğinde oran yaklaşık 53.2, 51.6, 47.4'tür. SQL sonucu 1000 kat hatalıdır ve agent yolunda `Sorgu … satır döndürdü` cümlesiyle doğrulanmış bulgu olarak yayımlanabilir. Aynı iki sütunla `compute ratio` ise birimler eşit metin olmadığı için reddedilir; model bu durumda SQL'e yönelir.

### Uygulanacak çözüm

1. **Kanonik birim kaydı.** `config/units/units.v1.json` oluştur (`schema_version`, `entries`). Her ham birim metni (Türkçe katlanmış, büyük/küçük harf duyarsız) şu yapıya eşlenir: `quantity` (`currency | percent | percentage_point | index | count | ratio | price | duration | people | other`), `currency` (`TRY | USD | EUR | … | null`), `scale` (`1 | 1000 | 1000000 | 1000000000`), `index_base` (`"2021=100"` gibi veya `null`), `label_tr`. Tanınmayan birim tahmin edilmez: `unit_status="unknown"`.
2. **Alan bağımsız birim modülü.** `src/peanottsmor/policy/units.py` (yeni): `load_unit_registry(repo_root)`, `canonical_unit(raw) -> CanonicalUnit | None`, `same_quantity(a, b)`, `scale_factor(a, b)`. `contracts` içindeki `SeriesMeta`'ya isteğe bağlı `unit_canonical` alanı eklenir; `catalog/loader.py` hem çekirdek hem oturum kataloğunu yüklerken doldurur. Ham `unit` provenance için aynen kalır.
3. **Tablolar kanonik birimi taşır.** `TableColumn` ve `runtime_column_semantics` kanonik birimi içerir. Türetilmiş sütun birimleri `measures.py`'de kanonik birimden hesaplanır (oran → `percent`; fark → aynı birim, oranlarda `percentage_point`; deflate → aynı birim + fiyat bazı; rebase → `index` + `index_base`).
4. **Operatörler.** `ratio_output()` ve `compare_columns()` kanonik `quantity` + `currency` + `index_base` karşılaştırsın. Yalnız `scale` farkı varsa tek bir davranış seçilip testle sabitlensin: ya `unit_scale_mismatch` ile ret ("önce aynı ölçeğe getir"), ya da ölçek katsayısıyla hesap ve lineage'a `unit_alignment` kaydı (`from`, `to`, `factor`). Sessiz davranış kalmasın.
5. **SQL sınırı.** B4 madde 2'deki köken çıkarımıyla her aritmetik ifadenin girdi sütunları bilinir. `agent/sql_bridge.py::loaded_artifact_to_arrow()` sütunların kanonik birimini girdi evidence'ından okur. Aynı ifadede farklı `quantity` veya `currency` birleşiyorsa `sql_unit_mismatch` ile ret; yalnız ölçek farkı varsa ya ret ya da girdilerin kayıtlı tek ölçeğe (para birimleri için "milyon") normalleştirilip bunun evidence'a yazılması. Çıktı sütununun birimi türetilir ve yayımlanan SQL tablosunun `runtime_column_semantics`'ine yazılır (B4 madde 8).
6. **Görselleştirme.** Eksenler kanonik birime göre gruplanır; eksen ve lejant etiketleri `label_tr`'den gelir.
7. **Kapsam raporu.** `scripts/measure_coverage.py`, tanınmayan birimli hazır seri sayısını `config/data/coverage.v1.json`'a yazsın. Hedef 0; sıfır değilse E17 kapsamındaki inceleme kuyruğuna girer.

### Regresyonlar ve kabul ölçütleri

- Birim kaydı: `bin TL`, `Bin TL`, `TRY_thousand` aynı kanonik birim; `milyon ABD doları` varyantları aynı; tanınmayan metin `unknown` döner, tahmin edilmez.
- Operatör: `TRY_million` / `milyon TL` oranı kabul edilir; `TRY_million` / `bin TL` seçilen davranışa göre ret veya kayıtlı hizalama.
- SQL: yukarıdaki 1000 kat hatalı sorgu doğrulanmış claim üretmez; ölçek hizalanmışsa sonuç bağımsız oracle ile (53.2…) eşleşir.
- Visualize: aynı kanonik birimin iki yazımı tek eksende çizilir.
- Katalog yükleme süresi ölçülür ve ciddi gerileme olmaz.

**Bitti sayılma koşulu:** Hiçbir yol (compute, sql, visualize, cevap metni) farklı birim, para birimi veya ölçeği sessizce birleştirmez; her hazır serinin kanonik birimi ya bilinir ya da açıkça `unknown`'dır.

## E3 — Netleştirme akışı yok; ret açıklamaları yanlış veya eski mimariyi anlatıyor

### Goal.md ile çelişki ve etkisi

Goal.md §1, sistemin cevaplayamadığı durumda "sınırını ve gerekçesini açıklayarak" durmasını ister. Belirsiz seri seçiminde planner'a kullanıcıya sorması söyleniyor, fakat bunun tek yolu `stop(missing_context)` ve bu kodun kullanıcıya gösterilen metni tamamen farklı bir durumu (aktif tablo yokluğu) anlatıyor. Kapsam dışı/spekülatif sorularda gösterilen metin ise artık var olmayan "kayıtlı tarif" mimarisini tarif ediyor. Kullanıcı ne sorulduğunu ve neden durulduğunu öğrenemiyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/agent/planner.py:204-207`: "Adaylar arasındaki ayrım kullanıcıya ait … ya da `tanim_farki` true ise … seçme: stop `reason_code=missing_context` ile kullanıcıya sor."
- `src/peanottsmor/agent/refusal.py:55-59` `missing_context`: "Bu işlem mevcut bir tablonun üzerine ekleme yapıyor, elimde ise henüz bir tablo yok…"
- `refusal.py:48-54` `unsupported_question`: "…kayıtlı bir tarifim yok. Yalnızca önceden yazılmış ve doğrulanmış tarifleri çalıştırıyorum…"; `:66-70` `selection_invalid`, `:147-155` `script_not_registered`/`arguments_invalid` da eski tarif seçici mimarisini anlatıyor.
- `src/peanottsmor/agent/contracts.py:225-233`: `AgentAction` birleşiminde netleştirme aksiyonu yok; `StopAgentAction.reason_code` yalnız `no_matching_data | missing_context | unsupported_question`. `ExecutionStatus.WAITING` ve `tools/boundary.py:265`'teki `clarification_required → WAITING` eşlemesi var ama ajan döngüsü bunu kullanmıyor. UI yalnız `ingest_series` onayı için bekleme durumu tutuyor (`ui/app.py` `PENDING_INGESTION_KEY`).

### Çevrimdışı yeniden üretim

`run_agent()` + `ScriptedPlanner`: `plan → catalog search("tüketici kredileri") → stop(reason_code="missing_context")`, soru "Tüketici kredilerinin 2024 toplamını göster".

```text
status=inconclusive, error_code=missing_context
"Bu işlem mevcut bir tablonun üzerine ekleme yapıyor, elimde ise henüz bir tablo
yok. Önce tabloyu oluşturan soruyu sorun, ardından bu isteği tekrarlayın; …"
```

Kullanıcıya hangi seçimin gerektiği sorulmuyor; gösterilen gerekçe yanlış.

### Uygulanacak çözüm

1. **Netleştirme aksiyonu.** `agent/contracts.py`'ye `ClarifyAgentAction` (`action="clarify"`) ekle: `reason_code` (`ambiguous_series | definition_difference | period_missing | entity_missing | scope_unclear`), `options` (1–5 adet; bu çalıştırmanın catalog/describe gözlemlerinde gösterilmiş seri id'leri veya varlık adları), isteğe bağlı `missing` (`period | entity | series`). Model serbest soru metni yazmaz (B2): soru, `reason_code` ve seçeneklerin katalog bilgisinden (ad, kaynak, frekans, birim, kapsam) deterministik şablonla üretilir. Aksiyon `AgentActionEnvelope` birleşimine ve planner şemasına eklenir.
2. **Döngü ve durum.** `loop.py` `clarify`'ı plan öncesinde (`period_missing`, `scope_unclear`) ve plan sırasında kabul etsin. Seçenekler bu çalıştırmada gösterilmiş kimlikler değilse gözlem `INVALID` olur. Geçerli `clarify` koşuyu `WAITING` + `error_code="clarification_required"` ile bitirir; `AgentRunResult`'a `pending_clarification` eklenir ve mevcut `AgentResumeState` bekleyen netleştirmeyi taşıyacak biçimde genişletilir (bütçe ve gözlemler korunur).
3. **Devam.** `run_agent(resume=..., clarification_choice=...)`: seçim transkripte `user_choice` gözlemi olarak yazılır; seri seçimi `series_provenance`'ta `user_selected` sınıfıyla işaretlenir ve cevap bunu deterministik cümleyle söyler.
4. **UI.** `ui/app.py` bekleyen netleştirmeyi onay akışı gibi gösterir: seçenekler düğme, "Başka bir şey" serbest metin yeni soru olarak oturum bağlamıyla gönderilir.
5. **Planner istemi.** `planner.py:204-207`'deki `stop(missing_context)` talimatı `clarify` kurallarıyla değiştirilir; katalog özetindeki `tanim_farki=true` → `clarify(definition_difference)`.
6. **Ret metinleri.** `refusal.py`'de `unsupported_question`, `selection_invalid`, `selector_unavailable`, `script_not_registered`, `arguments_invalid` metinleri mevcut genel planlayıcıyı anlatacak biçimde yeniden yazılır; `missing_context` yalnız aktif tablo eksikliği anlamında kalır. `StopAgentAction.reason_code`'a `speculative_question` (gelecek değer tahmini, "ne olurdu" soruları) eklenir ve metni "tahmin üretmiyorum; geçmiş veriyle şunları gösterebilirim" çizgisinde olur.
7. **Kod-metin eşlemesi.** Sistemin üretebildiği bütün hata kodları tek bir kayıtta toplanır (ör. `agent/refusal.py` içinde `KNOWN_ERROR_CODES` veya `contracts` altında bir enum) ve bir test her kodun açıklaması olduğunu, hiçbir açıklamanın "tarif" demediğini doğrular.

### Regresyonlar ve kabul ölçütleri

- Belirsiz arama → `clarify(ambiguous_series)` → `WAITING`, `pending_clarification` seçenekleri gösterilen adaylarla aynı; soru metni şablondan.
- Gösterilmemiş bir seri id'siyle `clarify` → `INVALID`.
- Seçim sonrası devam: seçilen seriyle tablo kurulur, cevap seçimin kullanıcıdan geldiğini söyler.
- `missing_context` metni yalnız aktif tablo yokluğunda görünür; ret metinlerinde "tarif" geçmez; her üretilebilen kodun açıklaması vardır.
- `speculative_question` ile durma, tahmin üretmeden gerekçeli metin verir.

**Bitti sayılma koşulu:** Kullanıcıdan karar gerektiğinde sistem tam olarak neyi sorduğunu seçenekleriyle gösterir; her durma gerekçesi gerçekte olanı anlatır.

## E4 — Bütçe, zaman aşımı ve bağlam sınırları uygulanmıyor

### Goal.md ile çelişki ve etkisi

Goal.md §4: ajan "soru başına tanımlı bir adım/araç bütçesi ve zaman aşımı çerçevesinde çalışır; bütçe tükendiğinde mevcut doğrulanmış durumu veya durma nedenini bildirir." Adım ve toplam süre bütçesi var; fakat araç çağrısı bütçesi hiç denetlenmiyor, model ve dış çağrıların zaman aşımları kalan süreye bağlı değil, yapılandırmadaki sınırların bir kısmı kod tarafından okunmuyor ve planner bağlamı kendi tanımlı sınırını ilk turda aşıyor. Açılış konuşması da mimarinin "LLM'in bağlam penceresi … gözetilerek" kurulmasını ister.

### Kod kanıtı ve kök neden

- `src/peanottsmor/agent/contracts.py:819` `max_tool_calls=18` ve `config/agent/runtime.v1.json:7`: değer yalnız artırılıyor (`agent/executor.py:1693`); hiçbir yerde denetlenmiyor.
- `src/peanottsmor/agent/planner.py:275-280`: OpenAI istemcisi sabit zaman aşımıyla kuruluyor (`providers.v1.json` `planner_timeout_seconds=300`). `agent/loop.py:948-954` süreyi yalnız turun başında denetliyor; planner döndükten sonra araç süre denetimi olmadan çalışıyor. Narrator (60 sn) döngü bittikten sonra, bütçe dışında çalışıyor (`completion.py` → `narration.py:76`).
- Kalan süreyle sınırlanan tek yol analitik alt süreç: `executor.py:1436` `min(max_tool_runtime_seconds, remaining)`. SQL (30 sn, `lakehouse/sql.py:47`), fetch (15 sn, `web/fetch.py:53`), OCR (15 sn/sayfa, `web/ocr.py:108`), model destekli belge çıkarımı (30 sn, `web/ocr.py:236`), embedding (10 sn) sabit değerler kullanıyor.
- `src/peanottsmor/tools/registry.py`: `default_timeout_seconds`, `requires_active_table`, `intent_tags`, `negative_intent_tags`, `mutates_table` alanları bu dosya dışında hiçbir yerde okunmuyor.
- `config/agent/runtime.v1.json`: `agent_planner_timeout_seconds` (180), `agent_planner_max_tokens` (3072), `max_planner_context_bytes` (49152) ve `sql` bloğu kod tarafından okunmuyor (`agent/runtime.py:38-47` yalnız sekiz alanı alıyor); planner ayarları `providers.v1.json`'dan (300 sn, 2048 token) geliyor. Dosya kendi içinde "bu blok belgeler, değiştirmek aracı yeniden yapılandırmaz" diyor. `max_planner_context_bytes` kodda yalnız bir yorumda (`contracts.py:760`) geçiyor.

### Ölçüm

`MiaAgentPlanner._messages()` doğrudan çağrılarak (ağsız):

| Durum | Bayt |
|---|---|
| İlk tur (sistem istemi 13.234 + kullanıcı içeriği 37.504; bunun 27.866 baytı araç menüsü `ACTIONS_TR`, 8.383 baytı tam JSON şeması) | 50.738 |
| Plan, üç gözlem, dört turluk oturum geçmişiyle sentetik orta tur | 75.602 |
| Tanımlı sınır (`max_planner_context_bytes`) | 49.152 |

Kayıttan (`runtime/evaluations/live/demo_chain/live/turn_2.json`, `21b82d0+dirty`): demo zincirinin ikinci turu 323 sn sürdü ve iki `parse_error` içerdi.

### Uygulanacak çözüm

1. **Tek sınır kaynağı.** Soru başı sınırlar (`max_*`, planner/narrator zaman aşımı ve token üst sınırı, bağlam baytı, SQL sınırları) `config/agent/runtime.v1.json`'dan; model yetenekleri (`selection_mode`, format onarımı, embedding boyutu) `config/agent/providers.v1.json`'dan okunsun. Yinelenen alanlardan biri silinsin. `load_agent_budget()` ve `Settings.from_env()` buna göre güncellensin; `lakehouse/sql.py` sabitleri config'ten gelsin. Bir test, `runtime.v1.json`'daki her anahtarın kod tarafından tüketildiğini ve kullanılan değerin dosyadakiyle aynı olduğunu doğrulasın.
2. **Araç bütçesi.** `loop.py`, `execute_action()` çağrısından önce `budget.tool_calls >= budget.max_tool_calls` denetimini yapsın; `compute` `operations` listesindeki her işlem ayrı sayılsın. Aşımda gözlem `budget_exhausted` olur ve koşu doğrulanmış kısmi sonuçla biter.
3. **Kalan süreyi her çağrıya taşı.** `AgentPlanner.plan()` protokolüne isteğe bağlı `deadline_monotonic` ekle (mevcut `conversation_context` gibi yalnız destekleyen planner'a iletilir). `MiaAgentPlanner`, istek başına `timeout=min(yapılandırılmış, kalan - güvenlik_payı)` kullansın; kalan süre config'teki `min_planner_seconds` altındaysa çağrı yapılmasın ve koşu `timeout` ile bitsin. Planner döndükten sonra araç çalıştırılmadan önce süre yeniden denetlensin. `execute_action()`'a kalan süre geçirilsin: SQL `max_runtime_seconds`, `SafeFetcher` istek zaman aşımı, `MiaOcrEngine.extract()` ve `MiaDocumentExtractor.extract_fields()` istek başına zaman aşımı ile embedding sorgusu bu değerle sınırlansın. Narrator (B2 sonrasında kalırsa) yalnız kalan süre kendi zaman aşımından büyükse çağrılsın.
4. **Ölü araç metadatası.** `ToolSpec.default_timeout_seconds` araç başına üst sınır olarak kullanılsın (kalan süreyle min); kullanılmayan `requires_active_table`, `intent_tags`, `negative_intent_tags`, `mutates_table` ya bir tüketiciye bağlansın ya da silinsin.
5. **Bağlam bütçesi.** `max_planner_context_bytes` uygulanmalı:
   - İlk turda araç menüsünün kısa biçimi (ad, tek cümle açıklama, üretebildiği teslim türleri, parametre adları) gönderilsin; ayrıntılı parametre açıklaması yalnız planda açık adımı olan araçlar için sonraki turlarda eklensin.
   - Tam JSON şeması menüyle aynı bilgiyi taşıyorsa kısaltılsın; bu değişiklik canlı ölçümde JSON geçerliliğini düşürmüyorsa kalıcı olsun (E12).
   - Sınır aşıldığında kırpma sırası sabit ve test edilmiş olsun: en eski oturum turları → en eski gözlem ayrıntıları → tablo önizlemeleri.
   - Her turun gerçek bayt sayısı gözleme/loga yazılsın.
6. **Canlı ölçüm.** Bağlam küçültmesinin JSON geçerliliği ve tur süresi üzerindeki etkisi E12'deki ürün ayarlı canlı değerlendirmeyle ölçülür.

### Regresyonlar ve kabul ölçütleri

- `max_tool_calls=2` ile üçüncü araç çağrısı çalışmaz; koşu `budget_exhausted` ve doğrulanmış kısmi sonuçla biter.
- Sahte planner'a iletilen zaman aşımı kalan süreyi aşmaz; kalan süre bittikten sonra hiçbir araç çalışmaz; toplam duvar saati `max_runtime_seconds + küçük pay` içinde kalır (sahte saat ile).
- SQL/fetch/OCR/çıkarım çağrılarına geçen zaman aşımı kalan süreyle sınırlı.
- İlk tur ve en kötü durum sentetik orta tur istemleri `max_planner_context_bytes` altında.
- Config tüketim testi: tanımlı her sınır kod tarafından okunur.

**Bitti sayılma koşulu:** Tanımlı her adım, araç, süre ve bağlam sınırı kodda uygulanır; hiçbir model veya dış çağrı soru bütçesinin dışına taşamaz.

## E5 — Sayısal sonuçların kanıtı kalıcı değil; korelasyon bağımsız doğrulanmıyor

### Goal.md ile çelişki ve etkisi

Goal.md §2 "İzlenebilirlik ve Doğrulama": analizin veri kaynakları, işlem adımları ve dayanakları kullanıcıya şeffaf sunulmalıdır. README ve `verification/` tasarımı her yayımlanan sonucun bağımsız yeniden hesaplandığını ve değişmez artifact olarak yazıldığını söyler. SQL özetleri, korelasyon ve `describe` sonuçları ise cevaba giren sayılar olduğu hâlde kalıcı bir kanıt kaydı üretmiyor; hesaplayan işlemin parametreleri (SQL metni dahil) transkriptte bile yok.

### Kod kanıtı ve kök neden

- `src/peanottsmor/agent/contracts.py:667-714` `AgentObservation`: araç argümanlarını taşımıyor. `executor.py::_sql_outcome` (`:950`) `preserve_current_table=false` olduğunda artifact yayımlamıyor; `SqlAuditRecord` yalnız bellekte.
- `executor.py::_correlation_outcome` (`:746`) ve `_describe_outcome` (`:1211`) artifact yayımlamıyor; `verified_answer_tr` doğrudan cevaba giriyor.
- `agent/loop.py:1643-1656`: claim, adım kendi artifact'ını üretmediğinde aktif tabloya, o da yoksa `artifact_id="none"` değerine bağlanıyor; claim hesaplamayı yapmamış bir tabloyu kanıt gibi gösteriyor.
- `src/peanottsmor/tools/correlation.py:46-131`: katsayı tek bir SciPy çağrısıyla hesaplanıyor; bağımsız yeniden hesaplama yok. (`tools/describe.py` iki bağımsız yolla hesaplıyor; eksik olan yalnız kalıcılık.)
- `ui/app.py:170-188` `_render_transcript`: adım başına yalnız `summary` gösteriliyor; sorgu/parametre yok.

### Çevrimdışı yeniden üretim

`run_agent()` + `ScriptedPlanner`: `plan → lakehouse(bddk.total_credit.month_end, 2021-01..2021-12) → sql("SELECT AVG(bddk_total_credit_month_end) AS ortalama FROM t1") → answer`.

```text
status=ok
cevap: "2021-01–2021-12 arası 12 aylık satır tek tabloda toplandı (1 seri).
        Sorgu sonucu: ortalama=4015234.25. …"
sql gözleminin alanları: action, artifact_ids, document_ref, error_code, …,
        summary, verified_answer_tr (argüman/sorgu alanı yok)
"AVG(" metnini içeren artifact dosyası: yok
yayımlanan artifact'lar: yalnız lakehouse tablosu
```

Cevaptaki sayının hangi sorguyla, hangi girdi sürümünden hesaplandığı kalıcı hiçbir kayıtta bulunmuyor; sayı birimsiz de sunuluyor (E9).

### Uygulanacak çözüm

1. **Ortak kanıt kaydı.** `contracts/evidence.py`'yi `ToolCallEvidence` ile genişlet: `tool`, `tool_version`, `arguments` (temizlenmiş; SQL metni dahil), `arguments_sha256`, `inputs` (`ref`, `artifact_id`, `version`, `sha256`), `outputs` (aynı biçim), `result` (sınırlı satır/değer), `verification` (`verifier`, `version`, `status`, `details`), `policy_versions` (SQL politikası, frekans politikası, birim kaydı), `run_id`, `step_index`, `duration_ms`.
2. **Yayın fonksiyonu.** `evidence/artifacts.py`'ye `publish_tool_evidence(store, ...)` ekle: değişmez, hash'li, oturum deposunda; `ArtifactStore.load()` bu türü de hash doğrulamasıyla yükler.
3. **Her doğrulanmış sayı kanıta bağlı.** `verified_answer_tr` döndüren her araç (sql, correlation, describe, document excerpt, analitik araçlar) bir `ToolCallEvidence` yayımlasın. `AgentObservation`'a `evidence_ref` (artifact id@version) ve `arguments_digest` eklensin. `VerifiedClaimRef.artifact_id/artifact_version` bu kanıta işaret etsin; aktif tabloya veya `"none"` değerine geri düşüş kaldırılsın (B3 Aşama A ile aynı değişiklik).
4. **Korelasyonun bağımsız doğrulaması.** `verification/` altına korelasyon doğrulayıcısı ekle: Pearson için `Decimal`/saf Python hesabı, Spearman için bağlı sıralarda ortalama sıra kullanan bağımsız hesap; SciPy sonucuyla göreli tolerans (ör. `1e-9`) karşılaştırması. Uyuşmazlık `verification_failed`. Düzey serilerinde ortak trendin sahte korelasyon üretebileceğini söyleyen deterministik uyarı eklensin.
5. **Transkript ve UI.** `_render_transcript` her adım için aracı, temizlenmiş argümanları (SQL metni kod bloğunda), girdi sürümlerini, kanıt referansını ve doğrulama durumunu göstersin; dashboard aynı kanıt referanslarını taşısın. Planner bağlamına yalnız özet/digest girer (E4 bağlam bütçesi).

### Regresyonlar ve kabul ölçütleri

- SQL özet sorgusu, sorgu metnini, normalize sorgu hash'ini ve girdi tablo sürümü/hash'ini taşıyan kalıcı bir kanıt yayımlar; claim bu kanıta bağlıdır.
- Kanıt dosyası değiştirilirse yükleme hash hatası verir.
- Korelasyon sonucu kasıtlı bozulduğunda bağımsız doğrulayıcı yakalar; normal durumda iki yol tolerans içinde eşleşir.
- Hiçbir claim `artifact_id="none"` taşımaz; UI transkriptinde SQL metni görünür.

**Bitti sayılma koşulu:** Cevaba giren her sayı için "hangi araç, hangi parametre, hangi girdi sürümü, hangi doğrulama" soruları kalıcı bir kayıttan cevaplanabilir ve kullanıcıya gösterilebilir.

## E6 — Dış tablo ile lakehouse ortak dönem anahtarında güvenilir biçimde birleştirilemiyor

### Goal.md ile çelişki ve etkisi

Goal.md §2: "Harici kaynaklardan çıkarılan yapısal verilerin, çekirdek Lakehouse verileriyle ortak tarih/dönem anahtarı üzerinden birleştirilerek (join) analize sokulabilmesi." Belge tablosundaki dönem/tarih hücreleri sayı gibi ayrıştırılıyor veya siliniyor; SQL tarafında dönem biçimini normalleştirecek izinli bir fonksiyon yok; ajan düzeyinde belge tablosu ile lakehouse tablosunu dönem üzerinden birleştiren tek bir test bulunmuyor. Ayrıca `ingest_series` yolunda sayı biçimi yerel ayar bilinmeden tahmin ediliyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/tools/document.py:277-291` `_normalise_value()` ve `:304-341` `_locale_number()`: sütun türü belirlenmeden her hücre önce sayı olarak denenir; `[+-]?[0-9][0-9.,]*` desenine uyan dönem/tarih biçimleri (`01.2024`, `12.2023`, `2024.01`, `31.01.2024`) sayı adayı sayılır.
- `web/monthly_series.py:129-186` doğru dönem ayrıştırıcıları (`_month`, `_date`, `_month_from_parts`, Türkçe ay adları) içerir ama `tools/document.py` bunları kullanmaz.
- `src/peanottsmor/lakehouse/sql.py:136-167`: SQL izin listesinde metin/tarih biçimlendirme fonksiyonu (`strftime`, `strptime`, `substr`, `concat`, `||`, `lpad`) yok; DuckDB'de `CAST('2024-01' AS DATE)` dönüşüm hatası verir. Lakehouse tabloları dönemi `YYYY-MM` metni olarak taşıdığından, farklı biçimli belge dönemi SQL içinde bu biçime getirilemez.
- `tests/agent/test_goal_scenarios.py:327` (G12) yalnız belge tablosunun çıkarımını sınar; `tests/` altında belge tablosunu lakehouse tablosuyla `JOIN` eden ajan düzeyi test yok (`grep` ile yalnız `test_sql_tool.py`/`test_sql_policy.py` politika testleri bulundu).
- `web/monthly_series.py:199-238` `_number()`: stok/akım serilerinde tek virgül + üç hane (`12,345`) binlik ayırıcı sayılır (`12345`); Türkçe biçimde bu `12,345` ondalık olabilir. `MonthlySeriesExtractionRequest`'te yerel ayar alanı yok.
- `lakehouse/promotion.py:117-123` `_AGGREGATION_BY_MEASURE`: dış serinin toplama kuralı modelin beyan ettiği ölçü tipinden türetilir; `index` → `mean`. Borsa endeksinin günlükten aylığa indirilmesi bu yüzden ay ortalaması olur; "aylık değişim" için olağan olan ay sonu değeri değildir ve kullanıcıya söylenmez.

### Çevrimdışı yeniden üretim

`_normalise_value(raw, locale)`:

| Ham hücre | `locale=None` | `tr_TR` | `en_US` |
|---|---|---|---|
| `01.2024` | `1.2024` (parsed) | `None` (ambiguous) | `1.2024` (parsed) |
| `12.2023` | `12.2023` (parsed) | `None` (ambiguous) | `12.2023` (parsed) |
| `2024.01` | `2024.01` (parsed) | `None` (ambiguous) | `2024.01` (parsed) |
| `31.01.2024` | `None` (ambiguous) | `None` (ambiguous) | `None` (ambiguous) |
| `(1.234)` | `'(1.234)'` metin | metin | metin |
| `%12,5` | `12.5` (yüzde bilgisi kayboldu) | `12.5` | `None` |

DuckDB: `SELECT CAST('2024-01' AS DATE)` → `ConversionException: invalid date field format`.

Sonuç: "01.2024" biçimli bir ay sütunu sayıya dönüşür ya da boşalır; bir hücre metin kalırsa sütunun tamamı Arrow'da metin olur (`agent/sql_bridge.py:30-60`); lakehouse `period` sütunuyla eşleşme ya hiç olmaz (`sql_join_no_matches`) ya da model dönemi `CASE` sabitleriyle elle eşlemeye zorlanır.

### Uygulanacak çözüm

1. **Ortak dönem ayrıştırıcısı.** `src/peanottsmor/normalization/periods.py` (yeni) oluştur; `web/monthly_series.py`'deki `_month`, `_date`, `_month_from_parts` ve Türkçe ay adları buraya taşınsın, ikisi de buradan kullansın. Çeyrek biçimleri (`2024-Q1`, `2024 1. Çeyrek`, `I/2024`) ve hafta bitiş tarihi eklensin. Fonksiyon kanonik anahtar (`YYYY-MM`, `YYYY-MM-DD`, `YYYY-Qn`), grain ve belirsizlik bilgisini döndürsün; `05/01/2024` gibi gün/ay sırası belirsiz biçimler tahmin edilmesin.
2. **Belge çıkarımında sütun türü önce belirlensin.** `tools/document.py::_extract()` önce sütun türünü belirlesin: başlık config'teki dönem başlık listesinde ise (`config/web/document_extraction.v1.json` → `period_headers`: Ay, Dönem, Tarih, Yıl, Hafta, Çeyrek, Month, Date, Period, Year) ya da boş olmayan değerlerin en az %80'i dönem olarak ayrışıyorsa sütun dönem sütunudur. Dönem sütunundaki değerler asla sayıya çevrilmez; ham metin korunur ve kanonik anahtar yeni bir sütunda (`period` yoksa `period`, varsa `period_<sütun>`) hücre provenance'ıyla yayımlanır. Belirsiz hücre `ambiguous` olur.
3. **Sayı ayrıştırıcısı.** Parantezli negatif (`(1.234)` → `-1234`, yerel ayara göre), unicode eksi, yüzde işareti (değer + sütun biriminde `percent` işareti) desteklensin; belirsiz binlik/ondalık kuralları korunsun.
4. **`ingest_series` yerel ayarı.** `MonthlySeriesExtractionRequest`'e `locale: Literal["tr_TR", "en_US"] | None` eklensin. Yerel ayar yoksa tek ayırıcı + üç hane biçimi her ölçü tipinde `ambiguous_number_format` ile reddedilsin; seçilen yerel ayar Silver manifestine yazılsın.
5. **Dış serinin toplama kuralı kullanıcıya görünür olsun.** `IngestSeriesRequest`'e politika ile doğrulanan `period_aggregation` alanı eklensin (stok → `end`; akış → `sum`; fiyat/endeks/oran → `end` veya `mean`). Fiyat ve endeks için varsayılan dönem sonudur. Seçim onay metninde ve cevapta yazılsın (E11).
6. **Ajan düzeyi uçtan uca test.** Belge tablosu ("Ocak 2024" ve "01.2024" biçimli aylar) + lakehouse aylık tablosu → `sql` ile kanonik dönem üzerinden `JOIN` → bağımsız oracle ile eşleşen sonuç; aynı akış `ingest_series` + `lakehouse(extend_active)` ile de sınanır.

### Regresyonlar ve kabul ölçütleri

- `01.2024`, `12.2023`, `2024.01` hiçbir yerel ayarda sayıya dönüşmez; dönem sütununda kanonik `YYYY-MM` üretilir.
- `31.01.2024` ve `2024-01-31` günlük anahtara, `Ocak 2024` aylık anahtara dönüşür; `05/01/2024` belirsiz kalır.
- `(1.234)` → `-1234` (`tr_TR`), `%12,5` → `12.5` + yüzde birimi.
- `ingest_series`'te yerel ayarsız `12,345` reddedilir; `tr_TR` ile `12.345` olarak okunur.
- Belge ↔ lakehouse join testi doğru değerleri üretir; dönem uyuşmazlığında `sql_join_no_matches` yerine anlaşılır dönem biçimi hatası verilir.
- Günlük endeks dış serisi aylığa varsayılan olarak ay sonu değeriyle iner ve bu cevapta söylenir.

**Bitti sayılma koşulu:** URL, belge veya dış seriden gelen yapısal veri, lakehouse verisiyle kanonik dönem anahtarı üzerinden, biçim tahmini yapılmadan ve kaybı görünür biçimde birleştirilebilir.

## E7 — Kullanıcı belgesi/dosyası yüklenemiyor

### Goal.md ile çelişki ve etkisi

Goal.md §2 "verilen bir URL **veya belgedeki** (PDF, Excel, tablo, görsel, metin) verileri okuyup mevcut analize dinamik olarak dahil edebilme" ister; §3 dinamik veriyi "web, URL, **dosya** vb." olarak sayar; §4 kurum içi kapalı ağda çalışmayı gerektirir. Uygulama yalnız herkese açık HTTPS URL'lerini okuyabiliyor; kullanıcının elindeki bir dosyayı analize katmanın yolu yok. Kapalı ağda (internetsiz) belge analizi bu yüzden tamamen devre dışı kalır; `SafeFetcher` özel IP'leri (SSRF koruması) haklı olarak reddettiğinden intranet belgeleri de okunamaz.

### Kod kanıtı

- `src/peanottsmor/ui/app.py`: `st.file_uploader` veya benzeri bir yükleme bileşeni yok (depoda `file_uploader|upload` araması yalnız bir docstring buluyor).
- `src/peanottsmor/contracts/web.py:59-74` `WebUrlArgs`: yalnız `url` veya `candidate_id`.
- Belge yayın hattı yeniden kullanılabilir: `web/artifacts.py:49` `publish_web_document()`, `web/fetch.py:233` `_sniff_media_type()`, `web/isolation.py` `parse_isolated()`.

### Uygulanacak çözüm

1. **UI.** Soru formuna `st.file_uploader` ekle (kabul: `pdf, xlsx, xls, csv, txt, html, png, jpg, jpeg`; tek dosya üst sınırı `FetchLimits.max_transfer_bytes` = 10 MiB; soru başına en çok 3 dosya).
2. **Yayın.** `web/artifacts.py`'ye `publish_uploaded_document(store, content, filename, declared_media_type, run_id)` ekle: medya türü baytlardan `_sniff_media_type()` ile belirlenir; bildirilen tür uyuşmazsa ret; ayrıştırma `parse_isolated()` ile, OCR politikası ve sayfa bütçesi `web_url` ile aynı; kaynak `upload://<sha256>/<temizlenmiş dosya adı>`; artifact oturum deposunda. Ağ çağrısı yok.
3. **Ajan bağlamı.** Yüklenen belgeler koşuya `doc` referanslarıyla girer (`_register_prior_turns` ile aynı mekanizma; planner bağlamında `yuklenen_belgeler` listesi). Soruyla birlikte yüklenen belge, URL'lerde olduğu gibi "adı verilen kaynak" sayılır (`requested_source_urls` karşılığı); cevap bu belgeye dayanmadan `OK` olamaz.
4. **Temizlik.** Yüklenen dosyalar oturum alanında kalır ve "Yeni analiz" ile silinir (E13).
5. **Güvenlik.** Dosya adı yol bileşenlerinden arındırılır; arşiv/XML sınırları `web_url` ile aynı; boyut aşımı `content_too_large`.

### Regresyonlar ve kabul ölçütleri

- CSV/XLSX/PDF/PNG fixture'ları yüklenir → `document inspect/extract` → `sql` ile doğru sonuç; ağ çağrısı yapılmaz (fetcher kapalıyken de çalışır).
- Boyut ve tür uyuşmazlığı reddedilir; ayrıştırma alt süreçte çalışır.
- "Yeni analiz" sonrasında yüklenen belge ve türevleri silinir.

**Bitti sayılma koşulu:** Kullanıcı internet erişimi olmadan bir belgeyi yükleyip aynı oturumda lakehouse verisiyle birlikte analiz edebilir.

## E8 — FinTürk il paneli ajan yolundan erişilemiyor

### Goal.md ile çelişki ve etkisi

Goal.md §3 çekirdek veriyi "BDDK (Haftalık Bülten, Aylık Bülten, FinTürk)" olarak sayar; FinTürk'ün değeri il bazındaki dağılımdır. Ajanın `lakehouse` aracı panel serisini yalnız tek bir varlık (il) seçilerek okuyabiliyor. "İllere göre nakdi kredi dağılımı", "en yüksek beş il" gibi sorular ajan yolundan cevaplanamaz. `G17` testleri bu yeteneği yalnız kütüphane fonksiyonlarını doğrudan çağırarak sınar.

### Kod kanıtı

- `src/peanottsmor/tools/lakehouse.py:426-434`: panel yolu yalnız `request.entity` verildiğinde çalışıyor ve sonucu `reduce_panel_to_series()` ile tek ile indiriyor; `entity` yoksa `build_series_table()` → `tables.py::_require_kind` → `panel_requires_entity`.
- `src/peanottsmor/lakehouse/tables.py:428` `panel_to_arrow_table()` yalnız `tests/lakehouse/test_lakehouse_panel_ranking.py` içinden çağrılıyor.
- Katalogda FinTürk'e ait 544 serinin tamamı `panel` türündeki veri kümelerine bağlı.

### Çevrimdışı yeniden üretim

```python
run_lakehouse(LakehouseToolRequest(series_ids=("finturk.credits.total_cash",),
              start_month="2021-03", end_month="2021-12"), catalog=cat, repo_root=ROOT)
# status=invalid, error_code=panel_requires_entity
```

### Uygulanacak çözüm

1. **Panel tablosu isteği.** `LakehouseToolRequest`'e `layout: Literal["series", "panel"] = "series"` ve `entities: tuple[str, ...] | None` ekle. `layout="panel"` → `build_panel_table()` (isteğe bağlı varlık filtresi) → varlık × dönem uzun tablo; toplam satırları (`aggregate_entities`, ör. `YURT DIŞI`) varsayılan olarak hariç, `include_aggregate_entities` ile `is_aggregate_entity` sütunuyla dahil.
2. **Yayın.** `evidence/artifacts.py`'ye panel tablosu yayını ekle (veya `TableArtifactMetadata`'ya `entity_column` ve `aggregate_entities` alanları); `runtime_column_semantics` ve birim bilgisi aynen taşınır.
3. **SQL sınırı.** Panel artifact'ı Arrow'a `panel_to_arrow_table()` anlamıyla dönüşür; `GROUP BY`/`ORDER BY`/`LIMIT` ile sıralama mümkün olur. `check_table_preserved()` panel anahtarını (`entity`, `period`) kullanır.
4. **Analitik araçlar.** Dönem başına tek satır bekleyen araçlar (compute, anomaly, change_detection, causality, correlation) panel tabloyu açık bir hatayla reddeder ve varlık seçmeyi önerir.
5. **Varlık keşfi.** `catalog describe` panel seriler için mevcut varlık sayısını ve adlarını (sınırlı) döndürsün; varlık adı eşleşmesi Türkçe büyük/küçük harf duyarsız olsun.
6. **Görselleştirme.** Tek dönem için varlık bazında çubuk grafik (`x=entity`) desteklensin.

### Regresyonlar ve kabul ölçütleri

- Ajan düzeyi test (`ScriptedPlanner`): `lakehouse(layout=panel)` → `sql` "en yüksek 5 il" → `OK`; değerler fixture'dan bağımsız hesaplanan oracle ile eşleşir; toplam satırı sıralamaya girmez.
- Varlık filtresi ve bilinmeyen varlık hatası; panel tablo üzerinde `anomaly` açık ret.

**Bitti sayılma koşulu:** FinTürk verisi il bazında dağılım ve sıralama sorularında ajan yolundan, çift sayım olmadan kullanılabilir.

## E9 — Sunum standardı eksik: kaynak/birim/dönem/frekans etiketleri, dönem sonu ve kırılma işaretleri

### Goal.md ile çelişki ve etkisi

Goal.md §2: "Kullanıcı etkileşimi Türkçe yürütülür; alan terminolojisine uygunluk esastır. Üretilen tüm görsel ve tablolarda kaynak, birim, dönem ve frekans bilgileri eksiksiz sunulur." Ayrıca "dönem sonu nihai değerleri ve kırılma noktaları grafik üzerinde etiketlenebilmelidir." Cevaplar ham sütun kimlikleri taşıyor; tablo ve grafiklerde kaynak/frekans/dönem yok; grafiklerde dönem sonu ve kırılma etiketi hiç üretilmiyor.

### Kod kanıtı

- `src/peanottsmor/agent/executor.py:890-916` `_render_sql_summary_tr()`: satırları `sütun=değer` biçiminde, ham sütun adı ve birimsiz yazıyor.
- `src/peanottsmor/agent/answer_composition.py:65`: tablo cümlesi her durumda "`{rows} aylık satır`" diyor; haftalık, çeyreklik, günlük tablolar için de.
- `src/peanottsmor/tools/visualize.py:181-186` `_title()`: başlık ham sütun adları + grafik türü (`bddk_housing_loans_month_end, evds_housing_loan_rate · line`); SVG ve Vega-Lite çıktılarında kaynak, frekans, dönem aralığı, son değer etiketi veya kırılma işareti yok (`_svg()` `:225-394`, `_vega_lite()` `:397-461`). HTML raporu yalnız "Kaynak tablo: artifact_id sürüm N" yazıyor (`:483`).
- `src/peanottsmor/ui/app.py:130-167` `_render_table()`: ham CSV'yi olduğu gibi gösteriyor; yalnız otomatik çizgi grafikte "Birim: …" başlığı var; kaynak, frekans ve dönem bilgisi yok.
- Kayıttan (`runtime/evaluations/live/demo_chain/live/turn_2.json`, `21b82d0+dirty`): canlı demo cevabı "`- period=2021-02, bddk_housing_loans_total=276370.38, evds_housing_loan_rate=17.99, evds_housing_loan_rate_delta=-0.4, bddk_housing_loans_total_pct_change=-0.1`" biçiminde.

### Uygulanacak çözüm

1. **Sütun gösterim metadatası.** Yayımlanan her tablo sütunu şunları taşısın: `display_label_tr` (seri `name_tr` veya türetme etiketi, ör. "Konut kredileri (2021-01=100)"), `unit_label_tr` (E2 kanonik birimden), `frequency`, `source` (kurum + seri kodu + kaynak URL), `coverage` (ilk/son boş olmayan dönem). `evidence/artifacts.py` tablo metadatasına ve `runtime_column_semantics`'e yazılır; compute/sql/extend türetmeleri bu alanları üretir.
2. **Cevap metni.** `_table_scope_tr()` gerçek frekans sözcüğünü (günlük/haftalık/aylık/çeyreklik/yıllık) ve serilerin görünen adlarını kullansın. SQL özet renderer'ı görünen ad + birim + Türkçe sayı biçimi (binlik `.`, ondalık `,`) kullansın. Kullanıcıya giden metinde `[a-z0-9]+(_[a-z0-9]+)+` biçimli teknik kimlik kalmasın (test ile).
3. **UI tablosu.** Görünen sütun adları kullanılsın (CSV indirmesi özgün adlarla kalır); tablonun altında "Kaynak · Birim · Frekans · Dönem" satırı; CSV yanında `metadata.json` indirme seçeneği.
4. **Grafik.** Başlık görünen adlardan; alt başlıkta kaynaklar, frekans ve dönem aralığı; eksen başlıklarında birimler. Her serinin son boş olmayan noktasına değer + dönem etiketi (SVG `<text>`, Vega-Lite `text` katmanı). `annotate_breaks` (varsayılan: grafiği çizilen seri için aynı tablo soyunda change_detection bayrak/rejim sütunu varsa açık): kırılma dönemlerinde dikey çizgi + etiket. Değerler yalnız tablodan okunur; model değer veya etiket metni göndermez.
5. **Dashboard.** Aynı metadata ve etiketler dashboard'da da gösterilir. Şu an pano yalnız UI'da oturum geçmişinden indirilebiliyor; soru içinde istenen çok panelli çıktı ("bir pano hazırla") için `report` teslimi, aynı çalıştırmanın bütün doğrulanmış grafik ve tablolarını tek HTML'de toplayacak biçimde genişletilebilir (değer üretmez, yalnız yayımlanmış artifact'ları birleştirir).

### Regresyonlar ve kabul ölçütleri

- Cevap metninde teknik sütun kimliği yok; haftalık tablo "haftalık satır" der.
- SVG son değer etiketi tablonun son değeriyle aynı; `change_detection` sonrası çizilen grafikte kırılma dönemi işaretli.
- UI tablo altı satırı kaynak, birim, frekans ve dönemi içerir (AppTest).
- Grafik başlığı ve alt başlığı kaynak/frekans/dönem içerir.

**Bitti sayılma koşulu:** Kullanıcıya giden her tablo, grafik ve cevap cümlesi Türkçe görünen adlarla, kaynak/birim/dönem/frekans bilgisiyle sunulur; grafiklerde dönem sonu değerleri ve varsa kırılma noktaları etiketlidir.

## E10 — Bağlamsal zenginleştirme yeteneği yok

### Goal.md ile çelişki ve etkisi

Goal.md §2 "Bağlamsal Zenginleştirme": "soruda doğrudan adı geçmese bile nedenselliği açıklamaya yardımcı tamamlayıcı göstergeleri (örn. ipotekli satış payı) önerme veya analize bağlama kabiliyeti." Böyle bir mekanizma yok; tersine planner istemi ve plan doğrulaması zenginleştirmeyi yasaklıyor.

### Kod kanıtı

- Depoda ilişkili gösterge önerisi yapan kod veya config yok (`tamamlay|zenginle|related|complementary` araması yalnız aşağıdaki yasakları buluyor).
- `src/peanottsmor/agent/planner.py:138-141`: "soru yalnız tablo/özet istiyorsa bu araçları ek zenginleştirme olarak ekleme."
- `src/peanottsmor/agent/plan_validation.py:80-89`: `analysis` teslimi olmayan planda analitik araç "ek zenginleştirme olarak eklenemez" diye reddediliyor.

### Uygulanacak çözüm

1. **İncelenmiş ilişki kaydı.** `config/domains/<alan>/related_indicators.v1.json`: kavram grupları (`concept_id`, tetikleyici seri id'leri veya katalog ifadeleri, ilişkili göstergeler: `series_id` veya katalog sorgusu, `role_tr` ("fiyat baskısı", "talep göstergesi"), `rationale_tr`). Finans için başlangıç: konut kredisi ↔ konut fiyat endeksi, ipotekli konut satışlarının payı, konut kredisi faizi, TÜFE. Sağlık alanı dosyası boş olabilir. Kod finans terimi bilmez.
2. **Araç işlemi.** `catalog` aracına `operation="related"` (`series_ids` alır) eklenir; kayıttan deterministik öneri döndürür (id, ad, rol, gerekçe, katalogdaki hazır olma durumu).
3. **Cevapta öneri.** Tablo teslimi üreten bir koşuda veya soru "neden/etkisi/nedeni" gibi açıklayıcı bir kalıp içerdiğinde (config'teki kalıp listesi), sistem `related` işlemini model olmadan çalıştırır; cevaba sayı içermeyen, deterministik bir "Tamamlayıcı göstergeler" notu eklenir ve öneriler planner bağlamına verilir.
4. **Analize bağlama.** Planner önerilen seriyi isteğe bağlı teslim (`required=false`) olarak ekleyebilir. `plan_validation.py`'deki kural, isteğe bağlı ve `enrichment=true` işaretli teslimler için analitik araca izin verecek biçimde güncellenir; zorunlu teslimler bu yüzden gecikmez veya başarısız sayılmaz. Çalışma tablosuna yeni seri eklemek E11 politikasına göre kullanıcıya bildirilir.

### Regresyonlar ve kabul ölçütleri

- Konut kredisi tablosu sonrasında öneri notu konut fiyat endeksi ve ipotekli satış payını içerir; not sayı içermez ve model metni değildir.
- Sağlık alanında öneri üretilmez.
- İsteğe bağlı zenginleştirme adımı başarısız olsa da zorunlu teslimler tamamlandıysa koşu `OK` olur ve eksik zenginleştirme uyarı olarak görünür.

**Bitti sayılma koşulu:** Sistem, incelenmiş ve alan bağımsız bir kayda dayanarak tamamlayıcı göstergeleri önerebilir ve kullanıcı bilgisiyle analize bağlayabilir.

## E11 — Onay/bilgilendirme politikası yalnız `ingest_series` için uygulanıyor

### Goal.md ile çelişki ve etkisi

Goal.md §2: "Dış ağ aramaları, harici veri edinimi veya analiz kapsamını daraltan kritik veri dönüşümleri öncesinde kullanıcı bilgilendirilir veya gerektiğinde onayı alınır." Onay motoru var, fakat yalnız dış seri edinimi için çağrılıyor; tanımlı diğer karar türleri hiçbir yerde değerlendirilmiyor.

### Kod kanıtı

- `src/peanottsmor/lakehouse/approval.py:18-25`: `EXTERNAL_FETCH`, `INFERRED_SERIES`, `DROPPED_PERIODS`, `LOW_COVERAGE`, `COSTLY_FETCH` için `REQUIRE_CONFIRMATION` tanımlı.
- `evaluate_approval()` yalnız `tools/ingest_series.py:58`'den çağrılıyor. `web_search` ve `web_url` hiçbir bildirim/onay olmadan çalışıyor; frekans dönüşümü, dönem düşmesi (E6/B1), belirsiz hücrelerin analizden çıkarılması ve modelin belirsiz adaylar arasından seri seçmesi önceden bildirilmiyor (seçim yalnız sonradan cevapta not olarak görünüyor).

### Uygulanacak çözüm

1. **Politika dosyası.** `config/policy/approval.v1.json`: karar türü → `auto | notify | confirm | deny`. Başlangıç: `EXTERNAL_SEARCH` notify, `EXTERNAL_FETCH` (web_url) notify, `EXTERNAL_INGEST` (ingest_series) confirm, `FREQUENCY_CONVERSION` notify, `DROPPED_PERIODS` notify, `UNCERTAIN_CELLS_EXCLUDED` notify, `INFERRED_SERIES` notify, `DEFINITION_DIFFERENCE` confirm (→ E3 netleştirme), `LOW_COVERAGE` notify. `lakehouse/approval.py` varsayılanları bu dosyadan okur.
2. **Değerlendirme noktaları.** `executor.py`: `web_search`/`web_url`/`ingest_series` öncesinde; lakehouse/sql sonrasında dönüşüm ve dönem düşmesi tespit edildiğinde; loop'ta modelin aday seçtiği `lakehouse` çağrısından önce.
3. **Bildirim.** `notify` → Türkçe şablonlu bildirim, çağrıdan önce `AgentProgressEvent(stage="notice")` olarak yayılır ve cevabın "Bilgilendirmeler" bölümünde listelenir. `confirm` → mevcut `WAITING` + `AgentResumeState` mekanizması.
4. **UI.** İlerleme bloğunda ve cevapta bildirimler görünür.

### Regresyonlar ve kabul ölçütleri

- `web_url` çağrısından önce bildirim olayı yayılır ve cevapta listelenir.
- Frekans dönüşümü ve dönem düşmesi bildirim üretir; `confirm` politikası koşuyu bekletir, reddedildiğinde yan etki olmaz.
- Politika dosyası değiştirilince davranış değişir (config tüketim testi).

**Bitti sayılma koşulu:** Goal.md §2'de sayılan her işlem türü için bilgilendirme ya da onay, config'teki politikaya göre işlemden önce gerçekleşir.

## E12 — Kabul ölçümü ve kurulum tutarlılığı zayıf

### Goal.md ile çelişki ve etkisi

Goal.md, doğrulanmış sonuç üreten ve kurum ortamında kurulabilen bir sistem ister; açılış konuşması demonun son commit üzerinden, o anda verilen sorularla çalışmasını şart koşar. Mevcut canlı ölçümler ürünün varsayılan yapılandırmasıyla alınmıyor, doğru cevap ile yalnız "OK bitti" ayrılmıyor ve veri paketi koda sabitlenmiyor.

### Kod ve kayıt kanıtı

- `scripts/evaluate_agent_live.py:893`: canlı değerlendirme `enable_format_repair=True` ile zorla çalışıyor; ürün varsayılanı kapalı (`config/agent/providers.v1.json` `format_repair=false`, `.env.example:14` `MIA_ENABLE_FORMAT_REPAIR=0`; yerel `.env`'de de `0`). `t03_summary.json` 10 onarım denemesinin 10'unun başarılı olduğunu kaydediyor; bu turlar ürün ayarında parse hatası olurdu.
- `runtime/evaluations/live/t03_summary.json`: 36 koşudan 30'u `OK` (%83,3); hedef %90 karşılanmadı (`target_ok_rate_met=false`). Ölçüm `commit=None` ile ve üç farklı `21b82d0+dirty` çalışma ağacından (`commits` listesi) birleştirilmiş; güncel HEAD `26fcba3` değil. Doğru-cevap oracle'ı yok; script belge/OCR senaryoları için bunu bilinçli olarak dışarıda bırakıyor ve `Kritik_Eksikler_Plani.md` elle kontrolde G14 v1'in yanlış pozitif olduğunu kaydediyor.
- `runtime/evaluations/live/catalog_binding/` ve `demo_chain/` ölçümleri de `21b82d0+dirty`'de alınmış (E1'deki 31/51; demo zincirinde 5/6, tur 3 `content_too_large`).
- `scripts/data_bundle.py:57-66` `_latest_tag()` ve `:109`: `fetch` varsayılan olarak en yeni `data-*` release'i indiriyor. Kod, test fixture'ları ve embedding indeksi belirli katalog revizyonuna bağlı; freeze sonrasında yayımlanan yeni bir veri paketi donmuş kodun davranışını değiştirebilir.
- `.env.example:34` `WEB_SEARCH_BACKEND=unavailable` (yerel `.env`'de de); web arama gerektiren demo sorusu kurulumdan sonra SearXNG açılmadan çalışmaz. `deploy/searxng/settings.yml` `use_default_settings: true` ile SearXNG'nin varsayılan (ticari) arama motorlarını kullanır; bu durum belgelenmemiş.

### Uygulanacak çözüm

1. **Ürün ayarıyla ölçüm.** `evaluate_agent_live.py` ürün ayarlarını sessizce değiştirmesin: `--settings-profile product|repair` (varsayılan `product`). Her kayda etkin ayar anlık görüntüsü (seçim modu, format onarımı, anlatım, anlamsal arama, arama motoru, model kimlikleri, bütçe) ve boş olmayan `git rev-parse HEAD` + çalışma ağacı durumu yazılsın. Farklı commit'lerden gelen kayıtlar tek özetçe birleştirilmesin.
2. **Format onarımı kararı.** İki profil ölçülüp üründe hangisinin varsayılan olacağı `providers.v1.json`'da tek yerde belirlensin.
3. **Doğruluk oracle'ı.** Sayısal senaryolar (G01–G04, G07, G08, G15, G19) için beklenen değerler sabit veri paketi üzerinden bağımsız hesaplanıp `tests/fixtures/agentic/` altında tutulsun. Değerlendirme her koşuyu `correct_ok | wrong_ok | honest_incomplete | crashed` olarak sınıflasın. Hedef: `wrong_ok = 0`, `correct_ok` ≥ %90. Belge/OCR senaryoları için kaynakla elle karşılaştırma sonucu da aynı sınıflarla kaydedilsin.
4. **Veri paketini sabitle.** `config/data/bundle.v1.json` (`tag`, manifest SHA-256, katalog revizyonu, embedding indeks dosyası) eklensin; `data_bundle.py fetch` varsayılan olarak bu etiketi indirsin; `--latest` açık seçenek olsun. Uygulama açılışında veya aşağıdaki kontrol betiğinde etkin katalog revizyonu sabitlenen revizyonla karşılaştırılsın; uyuşmazlık açık hatadır.
5. **Demo hazırlık kontrolü.** `scripts/check_demo_ready.py`: MIA anahtarı tanımlı mı (değer yazdırılmaz), veri paketi sabit revizyonda mı, embedding indeksi katalogla eşleşiyor mu, SearXNG etkinse erişilebilir mi, OCR modeli tanımlı mı; isteğe bağlı `--live` ile tek model çağrısı. Çıktı bir kontrol listesidir; betik veri indirmez veya yayımlamaz.
6. **Belgeleme.** README ve `.env.example`, web aramanın SearXNG gerektirdiğini ve SearXNG'nin hangi motorları sorguladığını açıkça yazsın; kurum politikası gerektirirse `settings.yml`'de açık kaynak/uygun motorlarla sınırlandırma seçeneği verilsin.
7. **Güncel ölçüm.** Yukarıdakilerden sonra T03, `catalog_binding` ve `demo_chain` grupları güncel HEAD'de, kullanıcının açık izniyle yeniden koşulsun.

### Regresyonlar ve kabul ölçütleri

- Çevrimdışı birim testleri: değerlendirme kaydı ayar anlık görüntüsünü ve commit'i içerir; puanlama fonksiyonu `wrong_ok`'u doğru sınıflar; sabit paket kontrolü uyuşmazlığı yakalar; `fetch` varsayılanı sabit etikettir.
- Canlı kabul (ayrı yetkiyle): ürün profilinde `wrong_ok = 0`, `correct_ok` ≥ %90, `catalog_binding` yanlış bağlama oranı raporlanır.

**Bitti sayılma koşulu:** Canlı ölçüm, kurulacak ürünün kendisini ve güncel commit'i ölçer; "OK" ile "doğru" ayrı raporlanır; kurulum aynı veri revizyonunu garanti eder.

## E13 — Oturum verisi temizliği eksik parçalar içeriyor (P2)

**Kanıt (kodla doğrulandı):** `agent/runtime.py:136` arama adaylarını (`url`, `title`, `run_id`) oturumdan bağımsız `runtime/state/search_candidates.sqlite`'a yazıyor; `web/candidates.py` yalnız aynı `run_id` için satır siliyor, hiçbir süre dolumu veya oturum temizliği yok. `ui/app.py:284-291` `_sweep_expired_sessions_once()` modül düzeyindeki `_SWEPT_ROOTS` kümesi yüzünden süreç başına yalnız bir kez çalışıyor; uzun süre açık kalan bir sunucu süresi dolan oturumları yeniden başlatılana kadar silmiyor. Goal.md §3: dış kaynaklı veri oturum sonunda temizlenir.

**Çözüm:** (1) Arama aday deposu oturum alanına taşınsın (`SessionScope.root / "state" / "search_candidates.sqlite"`) ya da `clear_session()`/`sweep_expired_sessions()` aynı oturumun `run_id`'lerine ait satırları ve süresi dolan satırları silsin. (2) Süpürme, son süpürmeden bu yana geçen süreye bakan zaman damgalı bir kontrolle her `_render_agent` çağrısında değerlendirilsin (ör. en çok 10 dakikada bir). (3) `scripts/clean_session_data.py --legacy-artifacts` kurulum talimatında yer alsın.

**Kabul:** `clear_session` sonrasında o oturuma ait aday satırı kalmaz; sahte saatle TTL aşımı ikinci süpürmede de temizlenir.

## E14 — Kullanılmayan, soruya özel kod/config ve eski "tarif" metinleri (P2)

**Kanıt (kodla doğrulandı):** `config/scripts/registry.v1.json` ve şeması `src/`, `tests/`, `scripts/` altında hiçbir yerden okunmuyor; içerik soruya özel tarifler taşıyor ("Borsa İstanbul Altın İşlemleri PDF'inden…", "Yalnızca aktif Q02 tablosuna ipotekli satışların…"). `src/peanottsmor/web/extractors/` paketinin tamamı (`_generic.py`, `base.py`, `bist_gold.py`, `bddk_monthly.py`, `ocr_credit.py`, `registry.py`) yalnız `tests/web/test_web_extractors.py` tarafından içe aktarılıyor; `src/` altında hiçbir modül bu paketi kullanmıyor (belge tabloları `web/parsers.py` üzerinden okunuyor). `agent/refusal.py` birden fazla metinde "tarif" mimarisinden söz ediyor (E3). Açılış konuşması kodun genel amaçlılığının teknik ekipçe tek tek inceleneceğini söylüyor.

**Çözüm:** `rg` ile tüketici olmadığı yeniden doğrulandıktan sonra `config/scripts/` kaldırılsın; `web/extractors/` ve testleri kaldırılsın ya da genel parser testlerine gerekli fixture'lar taşınsın; `refusal.py` metinleri E3 ile güncellensin. `Goal_Uygulama_Plani.md` §8'deki temizlik kararıyla uyumludur.

**Kabul:** Tam suite yeşil; depoda soru numarasına veya tek bir kaynağa özel tarif içeren runtime/config kalmaz.

## E15 — Alan bağımsızlığı ajan katmanında eksik (P2)

**Kanıt (kodla doğrulandı):** `agent/planner.py::_SYSTEM_PROMPT` finansa özgü kurallar taşıyor ("Ekonomi, finans, piyasa, faiz, kur, enflasyon … kapsam dışı DEĞİLDİR", "'enflasyon' için 'tüketici fiyat endeksi'", "BDDK satırlarında gruplar ve kolonlar…", "rate (faiz gibi)", "'Faiz düştü' gibi bir koşul…"). `tests/agent/test_domain_independence.py` alan bağımsızlığını yalnız katalog/lakehouse/SQL/anomali fonksiyonlarında sınıyor; sağlık fixture'ıyla `run_agent()` çalıştıran test yok. Goal.md §3: altyapı veri seti değiştiğinde başka alana uyarlanabilir olmalı.

**Çözüm:** İstemdeki alan-özel örnek ve kurallar `config/domains/<alan>/planner_hints.v1.json`'a taşınsın; hangi alanın etkin olduğu `data/catalog/registries.json` veya ayrı bir alan ayarından okunsun; `persona.v1.json` alan başına seçilebilsin. Sağlık fixture kökünde `ScriptedPlanner` ile uçtan uca `run_agent()` testi ve istemde finans terimi bulunmadığını doğrulayan test eklensin.

**Kabul:** Sağlık alanında istemde finans terimi yok; uçtan uca ajan testi geçer.

## E16 — Güvenilmeyen içerik: prompt injection, URL ile veri sızdırma, UI'da markdown (P2)

**Kanıt (kodla doğrulandı):** Web/belge metni `document inspect` özetleriyle (parça başına 800 karaktere kadar) planner bağlamına giriyor; `excerpt` alıntıları `verified_answer_tr` olarak sonraki turların `oturum_gecmisi.dogrulanmis_ifadeler` alanına "doğrulanmış" etiketiyle taşınıyor (`agent/loop.py:289-316`, `:684-743`). `WebUrlArgs.url` (`contracts/web.py:64`) modelin yazdığı herhangi bir public HTTPS adresini kabul ediyor; `SafeFetcher` SSRF'i engelliyor ama sorgu dizgisiyle dışarı veri taşınmasını engellemiyor. `ui/app.py:240` cevabı `st.success(answer.answer_tr)` ile markdown olarak işliyor; web'den alıntılanan metindeki bağlantılar güvenilir sistem cevabı gibi görünüyor. Kurum içi (§4) kullanımda bu, modelin kötü niyetli bir sayfanın talimatıyla oturum verisini bir URL'nin sorgu dizgisine koyup çağırmasına yol açabilir.

**Çözüm:** (1) Planner bağlamında güvenilmeyen metin ayrı ve açıkça adlandırılmış bir alanda taşınsın (`guvenilmeyen_kaynak_metni`), "doğrulanmış ifadeler"den ayrılsın; alıntılar oturum geçmişine "kaynaktan alıntı" türüyle girsin. (2) `web_url` yalnız şu kaynaklardan gelen URL'leri kabul etsin: kullanıcının sorusu, bu koşudaki arama adayı, daha önce okunmuş bir belgeden çıkarılmış bağlantı ya da `reviewed_official` alan adı; başka URL `url_not_from_trusted_origin` ile reddedilsin. (3) UI'da dış kaynaklı metin kaçışlı (markdown/HTML etkisiz) gösterilsin.

**Kabul:** Belge içindeki "şu URL'yi çağır" talimatı modele iletilse bile model tarafından uydurulan URL çağrılamaz; alıntılar UI'da bağlantıya dönüşmez.

## E17 — EVDS kapsamında kullanılamayan seriler (P2)

**Kanıt (yeniden üretildi, katalog sayımı):** 54.255 serilik etkin katalogda EVDS için 22.863 `ready`, 4.187 `needs_definition_check` (çoğu birim metadatası eksik), 2 `insufficient_coverage`, 1 `definition_mismatch`, 2 `comparison_only`; BDDK'da 1 `pending_direct_source`. `config/data/coverage.v1.json` EVDS `analysis_ready` durumunu `live_partial` olarak kaydediyor; `priority_demo_gaps` haftalık konut kredisi faizi ve günlük USD/TRY eksikliğini yazıyor. Goal.md §3 EVDS serilerinin 2021-01–2026-06 dönemini kapsamasını ister.

**Çözüm:** E2'nin birim kaydı eksik birimlerin büyük kısmını çözer; kalan seriler için `evds_semantic_review` kuyruğu tamamlanıp `gold_catalog_publish` ile yayımlansın; `priority_demo_gaps` katalogda gerçekten eksik mi yoksa farklı id ile mevcut mu diye yeniden ölçülsün ve config güncellensin. Her adım `scripts/measure_coverage.py` ile ölçülür.

**Kabul:** `needs_definition_check` sayısı ölçülerek azalır; kalanlar gerekçeli listelenir; demo öncelikli serilerin tamamı `ready`.

## E18 — Aktif tablo yalnız aylıkken genişletilebiliyor (P2)

**Kanıt (kodla doğrulandı):** `lakehouse/extend.py:117-123` `extend_table()` bütün sütunların `MONTHLY` olmasını şart koşuyor ve anahtarı `YYYY-MM`'ye kesiyor; `tools/lakehouse.py:245` `_parent_from_recipe()` compute ile yayımlanmış bir tablonun sütun frekansını her zaman `Frequency.MONTHLY` yazıyor. Haftalık (ör. BDDK haftalık bülten + haftalık kur) veya çeyreklik (FinTürk) bir çalışma tablosu korunarak genişletilemiyor. Goal.md §2 oturumda tablonun korunarak yeni sütun eklenmesini frekansla sınırlamaz.

**Çözüm:** Genişletme anahtarı tablonun kendi frekansındaki kanonik dönem anahtarı olsun (E6'daki `normalization/periods.py`); frekans evidence'taki `runtime_frequency`'den okunsun, sabit yazılmasın; eklenen seri gerekirse politika ile tablonun frekansına indirilsin (upsampling reddi korunur).

**Kabul:** Haftalık tabloya haftalık seri, çeyreklik tabloya aylıktan çeyreğe indirilmiş seri eklenebilir; frekansı uyuşmayan ve indirilemeyen seri açık hatayla reddedilir.

## Uygulama sırası ve ortak koşullar

B1–B5 ile birlikte uygulanacak ayrıntılı sıra, bağımlılıklar ve iş paketleri `docs/Goal_Eksikler_Birlesik_Plan_2026-09-23.md` içindedir. Özet:

1. **P0 doğruluk engelleri önce:** B2 hızlı koruma, B1 tek veri hattı, B3 Aşama A, E1 çözümleyici güven koşulu ve kapı, B4 köken/join kuralları, E2 birim kaydı + SQL birim kontrolü, B5 pasaj kökeni.
2. **Ortak sözleşmeler:** E5 kanıt kaydı (B3/B4/B5 buna bağlanır), E2 kanonik birimler, E6 dönem anahtarı, E4 bütçe/süre/bağlam.
3. **Eksik yetenekler:** E3 netleştirme, E11 bildirim/onay, E7 dosya yükleme, E8 panel, E9 sunum, E10 zenginleştirme, E18 genişletme, B3 Aşama B/C.
4. **Kabul:** E12.
5. **P2 hijyen:** E13–E17.

Ortak koşullar B1–B5 belgesindekiyle aynıdır: yeniden üretimler önce test olarak yazılır; runtime davranışı Markdown'dan okunmaz, politika `config/` altında makinece okunabilir dosyada yaşar; yeni public araç yalnız `tools/registry.py` üzerinden kaydedilir; testler çevrimdışı ve deterministiktir; `PEANOTTSMOR_LIVE_SEARCH`/`PEANOTTSMOR_LIVE_MODEL` yalnız açık kullanıcı izniyle açılır; `.env`, anahtar, veri paketi ve üretilmiş runtime dosyaları commit'e girmez; önce odak testleri sonra tam suite çalıştırılır.

**İlerleme raporu:** Her iş paketinin ilerlemesi, yapılanlar, değişen dosyalar, test sonuçları, kabul ölçütlerinin durumu, plandan sapmalar ve açık kalanlar `docs/report.md`'ye birleşik planın §14'teki kurallar ve şablonla yazılır. Bir bulgu, rapor kaydı yazılmadan kapanmış sayılmaz. Bu dosya kullanıcının açık isteğiyle tutulur; başka rapor veya durum dosyası oluşturulmaz.
