# Goal.md denetimi: en kritik beş bulgu ve uygulama talimatları

**Tarih:** 23 Eylül 2026  
**İlk denetim tabanı:** `1df46f2` HEAD üzerindeki mevcut çalışma ağacı; commit edilmemiş ve yeni dosyalar da incelemeye dahildir.  
**Yeniden doğrulama:** 23 Eylül 2026, `main` @ `26fcba3` (çalışma ağacı temiz; yalnız bu belge ve `docs/Kritik_Eksikler_Plani.md` Git'te izlenmiyor). Beş bulgunun beşi de bu commit'te gerçek araç sınırları üzerinden yeniden üretildi. Kod satır numaraları `26fcba3`'e göre güncellendi; çözümlerde yapılan düzeltme ve somutlaştırmalar aşağıdaki "Yeniden doğrulama özeti" tablosunda ve ilgili bölümlerde **(Yeniden doğrulama)** etiketiyle belirtildi.  
**Davranış sözleşmesi:** Yalnız `Goal.md`. İlk denetimde `Goal_Uygulama_Plani.md` okunmadı ve doğruluk ölçütü olarak kullanılmadı. Yeniden doğrulamada bu belge yalnız önerilen çözümlerin mevcut tasarım kararlarıyla çakıştığı yerleri göstermek için okundu; doğruluk ölçütü yine yalnız `Goal.md`'dir. Kod içindeki bu belgeye atıflar, mevcut davranışı Goal.md'ye uygun kabul etmek için gerekçe değildir.  
**Teslim kapsamı:** Denetim ve çözüm tasarımı. Uygulama koduna düzeltme yapılmadı.  
**İlgili belgeler:** Bu belgede yer almayan kritik eksikler `docs/Goal_Denetimi_Ek_Kritik_Bulgular_2026-09-23.md` (E1–E18) içindedir. İki belgedeki bütün bulguları tek uygulama sırasına bağlayan plan: `docs/Goal_Eksikler_Birlesik_Plan_2026-09-23.md`.  
**İlerleme raporu:** Bu bulguların uygulanmasındaki ilerleme, yapılan işler, test ve ölçüm sonuçları `docs/report.md`'ye raporlanır (kurallar ve şablon: birleşik plan §14).

Kod satır numaraları `26fcba3` çalışma ağacına aittir. Uygulama sırasında satırlar değişirse belirtilen fonksiyon adları esas alınmalıdır.

## Denetim yöntemi ve sınırları

İnceleme; kullanıcı sorusundan planlamaya, araç çağrısından veri dönüşümüne, bağımsız doğrulamadan yayımlanan cevaba ve oturum devamına kadar kritik yürütme yollarını kapsar. Öncelik, eksik bir özelliğin güvenli biçimde reddedilmesinden önce **yanlış veya tamamlanmamış bir sonucun başarılı/doğrulanmış olarak sunulmasına** verildi. Aşağıdaki beş bulgu yalnız yorum veya geliştirme önerisi değildir; her biri mevcut kod üzerinde çevrimdışı olarak yeniden üretildi.

| İncelenen alan | İnceleme odağı |
|---|---|
| `agent/`, `contracts/`, `tools/registry.py` | Plan zorunluluğu, adım/teslim eşlemesi, yeniden planlama, tamamlanma, bütçe ve ret yolları |
| `ingestion/`, `normalization/`, `curation/` | Bronze/Silver/Gold akışı, kümülatif akımlar, kalite kapıları ve dönüşüm kuralları |
| `catalog/`, `lakehouse/` | Seri çözümleme, embedding katmanı, katalog bağları, snapshot, frekans ve join yürütmesi |
| `analytics/`, `verification/`, `evidence/` | Deterministik hesaplama, bağımsız kontrol, artifact/claim bağı ve türetme zinciri |
| `web/`, `tools/document.py`, `tools/sql.py` | Güvenli erişim, izole ayrıştırma, model çıkarımının kaynakla eşleşmesi ve sonuçların SQL'e aktarımı |
| `ui/`, oturum ve dashboard kodu | Aktif tablo, geçmiş sorular, geçici veri alanı, onay akışı ve cevapların sunulması |
| `config/`, `scripts/`, `tests/` | Çalışma sınırları, veri kapsamı beyanları, çevrimdışı regresyonlar ve işletim girişleri |

Canlı Qwen/OCR/EVDS/SearXNG çağrısı, veri indirme veya katalog yayını yapılmadı. Model hataları `ScriptedPlanner` ve sahte extractor ile deterministik olarak enjekte edildi. Bu, modelin üretimde ne sıklıkta hata yaptığını ölçmez; harness'in hatalı bir model çıktısını kabul ettiğini kanıtlar. Kaynak kod incelemesi ve testler, tüm olası çalışma koşulları için biçimsel doğruluk kanıtı değildir. Tüm ham veri paketi kaynak sağlayıcılardan yeniden edinilerek doğrulanmadı.

**Test çalıştırması:** Depoda `python` komutu PATH üzerinde bulunmadığından mevcut `.venv/bin/python` (Python 3.14.6) kullanıldı. Tam test koşusunun sonucu bu belgenin sonundadır. Ek yeniden üretimler geçici dizinlerde çalıştı; kaynak kod, veri ve mevcut kullanıcı değişiklikleri değiştirilmedi.

## Yeniden doğrulama özeti (`26fcba3`)

| No | `26fcba3`'te yeniden üretim | Belgede yapılan düzeltme | Çözüm değerlendirmesi |
|---|---|---|---|
| B1 | Aynen üretildi: `status=ok`, `grain=monthly`, `2021-01-08/15/22/29` tarihli 4 haftalık ham satır, Şubat yok; haftalık+aylık istek `invalid mixed_grain_unsupported`. Ek belirtiler: (a) ayın son haftası hiç yayımlanmamışsa dönüşüm uyarısız "ay sonu" üretiyor; (b) farklı veri kümelerindeki iki **aylık** seri pencere içinde farklı kapsama sahipse `coverage_incomplete` ile reddediliyor; (c) üç veri kümesi veya 2+1 seri dağılımı tek çağrıda kurulamıyor. | Satır numaraları güncellendi; ek belirtiler ve yeniden üretimler eklendi. | Doğru. Madde 1–2 somut uygulama yoluyla, madde 3 haftalık akış atamasıyla, madde 5 uygulanabilir eksik yayın kuralıyla netleştirildi; kapsam farkı ve veri kümesi sınırı için yeni madde eklendi. |
| B2 | Aynen üretildi: "İki ile ikiyi topla", "Enflasyon arttı mı?" ve "Merhaba, krediyi göster" sorularının üçü de enjekte edilen `reply` ile `status=ok, conversational=True` bitti. `safe_narration` hem sayı/işaret yer değişimini hem "azaldı↔arttı" ve "göstermez↔kanıtlar" ters çevirmesini kabul etti. Yerel `.env`'de `MIA_ANSWER_NARRATION=1`. | Satır numaraları ve ek yeniden üretimler. | Doğru. Kimlik/yetenek ve `off_topic` niyetlerinin de yalnız şablonla cevaplanacağı netleştirildi; `Goal_Uygulama_Plani.md` §2.3 ile çakışma not edildi. |
| B3 | Aynen üretildi: `plan → lakehouse → answer` dizisi `status=ok`; `compute` hiç çalışmadı; yayımlanan tablo ham seri değerleri (3552853.0, 3597222.0, 3775285.0). | Satır numaraları; claim'in aktif tabloya/`"none"`'a geri düşmesi ve `advance_conversation_state` kanıtı eklendi. | Doğru. Uygulama üç aşamaya bölündü: önce model arayüzü değişmeden `all_of` teslim kuralı ve nihai üretici artifact'ı (bulguyu doğrudan kapatır), sonra rol/bağımlılık, en son tipli gereksinim. |
| B4 | Aynen üretildi: beş güvensiz sorgu `OK`, doğrudan join reddi korunuyor. Ek olarak `MAX(98765)`, `MAX(x*0+98765)` ve `COUNT(*)*98765` da `OK`; farklı birim/ölçekli sütunların oranı (TRY_million / bin TL) 1000 kat hatalı `OK`; SQL özet sorgusunun metni hiçbir kalıcı kayıtta yok. | Satır numaraları; ek sorgular, birim ve kanıt kalıcılığı eklendi. | Doğru. Köken ve join tekilliği için uygulanabilir teknikler (SQLGlot `qualify`/`lineage`, probe sorgusu) yazıldı; birim ve kanıt kalıcılığı Ek Bulgular E2/E5'e bağlandı; `Goal_Uygulama_Plani.md` P02 madde 8 ile çakışma not edildi. |
| B5 | Aynen üretildi: yanlış locator + yanlış alan + `20`/`200` alt dizi örneği `status=ok`, `{"kredi": "20.0"}`, sonraki SQL `20.0`. Her kusur tek başına da `OK` üretiyor. | Satır numaraları; tekil kusur yeniden üretimleri eklendi. | Doğru; değişiklik gerekmedi. Dönem/tarih hücrelerinin sayıya çevrilmesi ayrı bulgu olarak Ek Bulgular E6'ya taşındı. |

Tam offline suite `26fcba3`'te yeşil: **1874 passed, 3 skipped, 5 warnings, 217047 subtests passed; 163,02 sn**. İlk denetimdeki 1773 sayısından fark, aradaki commit'lerde eklenen testlerdir. Yeşil suite bu beş yanlış-başarı yolunun hiçbirini yakalamıyor.

## Öncelik sırası

| No | Bulgu | Sonuç | Öncelik | Durum (`26fcba3`) |
|---|---|---|---|---|
| B1 | Frekans dönüşümünden sonra ham join satırları yayımlanıyor | Haftalık veri aylık etiketleniyor; pencerenin son ayı kaybolabiliyor | P0 | Açık, yeniden üretildi |
| B2 | Serbest model metni doğruluk sınırını aşabiliyor | Plansız hesap cevabı veya anlamı değiştirilmiş “doğrulanmış” cevap | P0 | Açık, yeniden üretildi |
| B3 | Teslim kapısı çıktı varlığını işin tamamlanması sayıyor | Hesaplama çalışmadan başarılı cevap | P0 | Açık, yeniden üretildi |
| B4 | SQL güvenlik kontrolleri analitik doğruluk ve veri kökenini garanti etmiyor | Uydurma sayı ve satır çoğalmasından gelen yanlış toplam kabul ediliyor | P0 | Açık, yeniden üretildi |
| B5 | Belge çıkarımı değeri yanlış pasaj ve alanla eşleyebiliyor | Kaynakta bulunmayan bir değer sonraki analize güvenilir veri olarak giriyor | P0 | Açık, yeniden üretildi |

Burada **P0**, güvenilir analitik çıktı iddiasıyla kullanıma alınmadan önce kapatılması gereken doğruluk engelidir. Bu derecelendirme bir güvenlik açığı puanı veya gözlenmiş üretim olayı beyanı değildir. Bulgular farklı sınırlarda gerçekleşir: veri dönüşümü, son metin, işin tamamlanması, SQL yürütmesi ve belge kökeni. Birinin çözülmesi diğerlerini kendiliğinden kapatmaz.

## B1 — Frekans dönüşümünün sonucu ham join çıktısıyla eziliyor

### Goal.md ile çelişki ve etkisi

Goal.md §3, frekansların hizalanmasını ve yalnız stok/akım niteliğine uygun downsampling yapılmasını zorunlu kılar. Mevcut araç, aynı çağrıda iki farklı veri kümesinden seri getirirken dönüşümü hesapladıktan sonra dönüştürülmemiş join çıktısını onun yerine koyabiliyor. Hata yalnız açıklama metninde değildir: yanlış satırlar, doğru görünümlü frekans metadata'sıyla sonraki hesaplara girer.

**(Yeniden doğrulama)** Aynı kök neden, dönüşüm olmasa bile iki veri kümesine yayılan her isteği etkiler. Tablo iki farklı motorla kurulur: tek veri kümesinde `build_series_table()` dönem birleşimini (outer) kullanır ve eksik dönemi NULL bırakır; iki veri kümesinde ise `validate_join()` varsayılan `REQUIRE_FULL_COVERAGE` politikasıyla pencere içinde kapsamı farklı olan iki aylık seriyi `coverage_incomplete` ile reddeder. Üç veri kümesi (`multi_dataset_join_unsupported`) ve bir kümeden iki + diğerinden bir seri (`multi_series_cross_dataset_unsupported`) tek çağrıda hiç kurulamaz. Açılıştaki demo tablosu (konut kredisi + konut kredisi faizi + TÜFE) bu yüzden tek çağrıda reddedilir ve model `extend_active` ile tur harcamak zorunda kalır. Frekans dönüşümünde ise dönem içindeki eksik yayın görülmez: ayın son haftası hiç yayımlanmamışsa önceki haftanın değeri "ay sonu" olarak yayımlanır.

### Kod kanıtı ve kök neden

- `src/peanottsmor/tools/lakehouse.py:381-396`: iki veri kümesi için ham snapshot'lar üzerinden `JoinCandidate` (`join_output`) hazırlanıyor.
- Aynı dosya `:397` `validate_join()` ve `:407` `execute_validated_join()` dönüşüm öncesi veriyi birleştiriyor.
- Aynı dosya `:416-423`: `build_series_table(..., target_frequency=...)` doğru frekans dönüşümünü yapıyor.
- Aynı dosya `:424-425`: bu tablonun satırları `series_table_from_validated_join()` ile tekrar değiştiriliyor.
- `src/peanottsmor/lakehouse/join.py:496`: `series_table_from_validated_join()` ham join satırlarını alıyor; `base_table` sütunlarının hedef frekans metadata'sını koruyarak `model_copy()` ile satırları değiştiriyor.
- `join.py:267-272` (`validate_join()` pencere filtreleri): günlük/haftalık anahtar `2021-02-05`, aylık bitiş anahtarı `2021-02` ile doğrudan string olarak karşılaştırılıyor. Böylece bitiş ayının tarihli satırları dışarıda kalıyor. `lakehouse/tables.py::_in_window` aynı karşılaştırmayı önekle doğru yapıyor; iki yol farklı kurallar kullanıyor.
- `join.py:184-193`: aynı doğrulayıcı hedef frekansa dönüşümden önce farklı ham frekansları `mixed_grain_unsupported` ile reddediyor. Bu nedenle geçerli haftalık→aylık dönüşüm ve aylık seri birleşimi de yapılamıyor.
- **(Yeniden doğrulama)** `join.py:300-312`: `REQUIRE_FULL_COVERAGE` pencere içinde kapsamı farklı iki seriyi reddediyor; `tools/lakehouse.py:375-387` üçüncü veri kümesini ve 2+1 seri dağılımını reddediyor.
- **(Yeniden doğrulama)** `lakehouse/frequency_rule.py::frequency_rule_applied` (`:227-252`) ve Gold yolundaki `curation/frequency.py::curate_frequency` yalnız "dönemde en az bir gözlem var mı" ve "satırı olan ama değeri boş gözlem var mı" sorularını denetliyor; dönem içinde hiç satırı olmayan yayını görmüyor. Gold `quality.json` `observations_per_period` min/max değerini yazıyor ama beklenen sayıyla karşılaştırmıyor.
- **(Yeniden doğrulama)** `tools/lakehouse.py::_table_evidence`: dönüşüm bilgisi (`frequency_conversion`) yalnız modele dönen özete yazılıyor; kalıcı evidence'a yöntem ve politika sürümü yazılmıyor.

### Çevrimdışı yeniden üretim

Mevcut `tests/lakehouse/test_lakehouse_frequency_conversion.py::SyntheticWeeklyCatalog` kullanıldı:

```python
with SyntheticWeeklyCatalog() as f:
    call = run_lakehouse(
        LakehouseToolRequest(
            series_ids=("test.stock_series", "test.rate_series"),
            start_month="2021-01", end_month="2021-02",
            target_frequency=Frequency.MONTHLY,
        ),
        catalog=f.catalog, repo_root=f.root,
    )
```

**Beklenen:** iki aylık satır; Ocak stok `110`, faiz `10.75`; Şubat stok `120`, faiz `12.75`.  
**Gözlenen:** `status=ok`, `grain=monthly`, fakat `2021-01-08/15/22/29` tarihli dört haftalık satır; değerler ham stok `100/105/108/110` ve faiz `10/10.5/11/11.5`. Şubat tamamen yok. `test.rate_series` ile `test.monthly_only` aynı hedef frekansta istendiğinde ise `mixed_grain_unsupported` döndü.

**(Yeniden doğrulama) Ek yeniden üretimler, `26fcba3`:**

| Deney | Gözlenen |
|---|---|
| Aynı fixture'da `2021-01-29` stok satırı ile `2021-01-22/29` faiz satırları silinip `build_series_table(..., target_frequency=MONTHLY)` | Ocak stoku `108.0` (22 Ocak değeri "ay sonu" diye), Ocak faizi `10.25` (dört haftanın ikisinin ortalaması); uyarı yok |
| Farklı veri kümelerinde iki aylık seri, biri `2021-01..02`, diğeri yalnız `2021-01`; pencere `2021-01..02` | `invalid coverage_incomplete` (aynı iki seri tek veri kümesinde olsaydı Şubat hücresi NULL olarak tablo kurulurdu) |
| Gerçek katalog: `bddk.housing_loans.month_end`, `evds.housing_loan_rate`, `evds.cpi`, `2021-01..2025-12` | `invalid multi_dataset_join_unsupported` |
| Gerçek katalog: `bddk.housing_loans.month_end`, `bddk.total_credit.month_end`, `evds.housing_loan_rate` | `invalid multi_series_cross_dataset_unsupported` |

### Uygulanacak çözüm

1. **Tek bir yetkili veri hattı kur.** İşlem sırası `kaynağı doğrula → seri satırlarını seç → gerekli geçmişi tut → frekansı dönüştür → istenen pencereyi uygula → dönüştürülmüş anahtarları doğrula → join → sonucu doğrula → yayımla` olmalıdır. Son aşamada tekrar ham snapshot okumak veya ham join sonucunu tabloya yansıtmak kaldırılmalıdır.
   **(Yeniden doğrulama) Önerilen somut yol:** `run_lakehouse()` içinde `execute_validated_join()` ve `series_table_from_validated_join()` çağrılarını kaldır; tablo her durumda `build_series_table()` ile kurulsun. Bu fonksiyon N seriyi dönem birleşimi üzerinden kurar, pencereyi önek karşılaştırmasıyla doğru uygular ve dönüşümü seri başına `frequency_rule_applied()` ile yapar. `validate_join()` içindeki korunması gereken iki denetimi taşı: şema snapshot/capability doğrulaması (`build_schema_snapshot` + `issue_schema_capability` + `require_schema_capability`) okuma öncesine; seri başına dönem anahtarı tekilliği (`_read_once()` çıktısında `len(set(periods)) == len(periods)`, aksi hâlde `join_cardinality_violation`) dönüşüm sonrasına. `lakehouse/join.py` başka bir üretim çağıranı kalmazsa kaldırılsın; kalırsa pencere karşılaştırması `_in_window` ile aynı kurala çekilsin. İki ayrı tablo motoru bırakılmasın.
2. `run_lakehouse()` ve join API'sini dönüştürülmüş, tipli tablolar üzerinde çalışacak şekilde düzenle. Mevcut schema/capability kontrollerini atlama. Dönüştürülmüş girdi için kaynak snapshot/hash, seri filtresi, kaynak/hedef frekans, kümülatif dönüşüm, aggregation rule sürümü, pencere ve çıktı hash'ini taşıyan bir dönüşüm kaydı üret. Join yetkisini bu girdilere bağla. **(Yeniden doğrulama)** Bu kayıt yalnız modele dönen `summary` içinde değil, yayımlanan tablonun kalıcı evidence'ında (`_table_evidence`) seri başına bulunsun: `native_frequency`, `policy.resolve` sonucu yöntem, `config/policy/frequency.v1.json` `policy_version`, `_stored_cumulation` sonucu ve dönem başına kullanılan gözlem sayısı.
3. **Dönemleri tek bir sözleşmede karşılaştır.** Aylık istek için kapsayıcı ay başlangıcı/sonu veya yarı açık tarih aralığı üret. `YYYY-MM` ile `YYYY-MM-DD` karşılaştırmalarını kaldır. Önceki dönem gerektiren kümülatif serilerde baseline satırını dönüşümden önce kesme. Çeyrek/yıl anahtarlarını da açıkça tanımla. **(Yeniden doğrulama)** Haftalık bir akış serisi aya indirilirken ay sınırını aşan hafta, `_period_key()` gereği hafta bitiş tarihinin ayına bütünüyle yazılıyor. Katalogda bu durumdaki 100 hazır EVDS haftalık akış serisi (`aggregation_rule=sum`) var. Bu atama ya sürümlü bir politika kuralı olarak açıkça kaydedilip kullanıcıya bildirilmeli ya da ay sınırını aşan haftası olan akış dönüşümü reddedilmelidir. Haftayı günlere bölüp aylara dağıtmak upsampling olduğundan yapılmamalıdır.
4. Farklı ham frekanslar yalnız hedef frekansta hizalandıktan sonra karşılaştırılmalıdır. Dönüşüm yöntemini model seçmemeli; mevcut `FrequencyPolicy` ve seri metadata'sı belirlemelidir. Upsampling her durumda reddedilmelidir.
5. `frequency_rule_applied()` ve Gold dönüşüm yollarında **tamamen eksik gözlem** ile **satırı var ama değeri boş gözlem** ayrımını koru. Bir dönemde en az bir gözlem bulunması tam dönem kanıtı değildir. Kaynağın yayın takvimi veya kayıtlı beklenen dönem kümesi üzerinden kapsamı doğrula; kapsama bilgisi yoksa “tam dönem” iddiası üretme. Tatilleri ve haftalık yayın takvimini genel takvim günü sayısıyla tahmin etme. **(Yeniden doğrulama) Uygulanabilir kural:** (a) Haftalık seride serinin kendi yayın aralığı 7 gündür; iki ardışık gözlem arasındaki fark 7 günden büyükse aradaki gün(ler)in düştüğü hedef dönem "eksik yayın içeriyor" sayılır ve o dönem için dönüşüm reddedilir (`period_incomplete`) ya da tablo o hücreyi NULL + gerekçe ile yayımlar; hangi davranışın seçildiği config'te tek yerde tanımlanır. (b) Aylık→çeyreklik/yıllık dönüşümde beklenen ay sayısı kesindir (3/12). (c) Günlük seride kaynağın yayın takvimi kaydı yoksa sonuç "kapsam doğrulanmadı" işaretiyle yayımlanır ve cevap "tam dönem" demez. (d) Gold `curate_frequency()` aynı kuralı kullanır; `observations_per_period` beklenen sayıyla karşılaştırılır.
6. **(Yeniden doğrulama, yeni madde)** Kapsam farkı ret sebebi olmasın. Ortak dönem hiç yoksa `zero_overlap_refused`; aksi hâlde eksik dönemler NULL kalsın ve seri başına eksik dönem listesi özet ile evidence'a yazılsın. Bu, tek veri kümesindeki mevcut davranışla aynıdır. `multi_dataset_join_unsupported` ve `multi_series_cross_dataset_unsupported` sınırlarını kaldır; yerine config'ten okunan toplam seri üst sınırı kullan.
7. Yayımlama öncesinde ayrı bir doğrulayıcı hedef anahtarların tekilliğini, pencereyi, grain'i ve stok/akım kuralıyla yeniden hesaplanan değerleri kontrol etsin. Üretici dönüşüm fonksiyonunu tekrar çağırarak bağımsız doğrulama varmış gibi davranma. Kaynak değerler ve dönüşüm kaydı evidence içinde yer almalıdır.
8. UI, SQL ve analitik araçlara aktarılan `runtime_frequency`, sütun frekansı ve gerçek dönem anahtarları aynı denetimden geçsin. Yanlış dönüşüm artifact'i yayımlanmasın. Dönüşüm bilgisi ve kapsam daralması işlemden önce kullanıcıya açıklansın; gerekiyorsa mevcut onay mekanizması kullanılsın (bkz. Ek Bulgular E11).

### Regresyonlar ve kabul ölçütleri

`tests/lakehouse/test_lakehouse_frequency_conversion.py` ve join testlerine, yalnız alt fonksiyonu değil **gerçek `run_lakehouse()` sınırını** çağıran testler ekle:

- Yukarıdaki iki haftalık seri tam olarak iki aylık satır ve belirtilen dört değeri döndürür.
- Haftalık faiz + aylık stok, `target_frequency=monthly` ile başarılıdır; hedef verilmezse açık bir ret üretir.
- Bitiş ayının son yayınları dahil edilir; sonraki ayın ilk yayını dahil edilmez.
- Günlük→aylık, aylık→çeyreklik ve kümülatif akım dönüşümleri kaynak politikasıyla doğru çalışır; daha önce dönemsele çevrilmiş seri ikinci kez ayrıştırılmaz.
- Eksik yayın, mükerrer dönem, hatalı stok/akım kuralı, upsampling ve metadata/satır uyumsuzluğu yayımlamayı engeller.
- Aynı sorunun tek çağrılı birleşimi ile ayrı dönüşüm + birleşim yolu aynı doğrulanmış tabloyu üretir.
- **(Yeniden doğrulama)** Ayın son haftası hiç yayımlanmamış haftalık stok/faiz serisi o ay için "ay sonu"/ortalama olarak yayımlanmaz.
- **(Yeniden doğrulama)** Farklı veri kümelerindeki, pencere içi kapsamı farklı iki aylık seri reddedilmez; eksik dönem NULL + uyarı olur. Üç veri kümesinden gelen seriler tek çağrıda doğru tabloya dönüşür.
- **(Yeniden doğrulama)** Yayımlanan tablonun evidence'ı dönüşüm yöntemini ve politika sürümünü taşır.

**Bitti sayılma koşulu:** Her yayımlanan tablonun değerleri, frekansı ve penceresi birlikte doğrulanır; yalnız `grain` etiketini düzeltmek veya iki serili çağrıyı bütünüyle kapatmak kalıcı çözüm değildir.

## B2 — Modelin serbest metni planlama ve doğrulama sınırlarını aşabiliyor

### Goal.md ile çelişki ve etkisi

Goal.md §1 ve §4 gereği analitik soru planlanmalı, hesap araçta yapılmalı ve cevap doğrulanmış bulgulara dayanmalıdır. Mevcut iki serbest metin yolu bu garantiyi kırıyor: ilk turdaki `reply`, analitik soruyu sohbet gibi kapatabiliyor; son aşamadaki narrator, doğrulanmış sayıları başka anlamlara taşıyabiliyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/agent/loop.py:1066-1087`: `NEEDS_PLAN` durumunda modelin `ReplyAgentAction` seçimi, sorunun bağımsız olarak analitik olmadığının kanıtı olmadan kabul ediliyor. **(Yeniden doğrulama)** `:1035-1064` yalnız oturum geçmişi varken `off_topic` niyetini `plan_required` ile planlı yola çeviriyor; ilk soru ve `smalltalk`/`identity`/`capabilities` niyetleri için koruma yok.
- `src/peanottsmor/agent/conversation.py:135`: `safe_reply()` rakam, uzunluk ve JSON görünümünü kontrol ediyor. Yazıyla sayı, hesaplama ve nitel analitik iddia denetlenmiyor. `:150` `reply_or_fallback()` bu metni doğrudan cevap yapıyor.
- `src/peanottsmor/agent/narration.py:52`: `safe_narration()` yalnız `\d+(?:[.,]\d+)*` eşleşmelerinin sıralanmış listesini karşılaştırıyor. İşaret, birim, özne, dönemle eşleşme, yön ve nedensellik korunmuyor.
- `src/peanottsmor/agent/completion.py:204` ve `:261`: narrator hem başarılı hem kısmi cevap metnine uygulanıyor.
- `src/peanottsmor/config/settings.py:87` ve `:141`: `answer_narration_enabled=True` varsayılan; `.env.example:18` `MIA_ANSWER_NARRATION=1`. Sorun yalnız kullanılmayan bir yardımcı fonksiyonda değildir; yeniden doğrulama sırasında yerel `.env`'de de değer `1`'dir.

### Çevrimdışı yeniden üretim

İlk deney gerçek `run_agent()` üzerinden, `ScriptedPlanner` ile çalıştırıldı:

```text
Kullanıcı: İki ile ikiyi topla.
Model: ReplyAgentAction(intent="smalltalk",
                       reply_tr="İki ile ikinin toplamı dörttür.")
Gözlenen: status=ok, conversational=True, transcript=[reply]
```

Hiç plan veya hesap aracı çalışmadı. Doğru aritmetik sonucu tesadüfen yazması bu yolun sözleşmeyi ihlal etmesini değiştirmez; aynı yoldan yanlış sonuç da geçebilir.

İkinci deney:

```python
safe_narration(
    "Faiz -5 oldu; kredi 10 oldu.",
    "Faiz 10 oldu; kredi +5 oldu.",
)
# Gözlenen: ikinci metin aynen kabul edildi.
```

Sayıların değişkenlere atanması ve eksi işareti değiştiği halde muhafız geçildi. Aynı rakamları koruyup “arttı” yerine “azaldı” ya da “nedensellik göstermez” yerine “nedensellik gösterir” yazmak da mevcut mekanizmanın kontrol ettiği bir özellik değildir.

**(Yeniden doğrulama) Ek yeniden üretimler, `26fcba3`:**

```text
"Enflasyon arttı mı?"      + reply("Evet, enflasyon son dönemde belirgin biçimde arttı.")
"Merhaba, krediyi göster"  + reply("Krediler yükseliş eğiliminde; faiz düştükçe kredi arttı.")
Gözlenen (ikisi de): status=ok, conversational=True; nitel analitik iddia doğrudan cevap oldu.

safe_narration("Faiz 5 puan düştü; kredi 10 arttı. Korelasyon nedensellik göstermez.",
               "Faiz 5 puan arttı; kredi 10 düştü. Korelasyon nedenselliği kanıtlar.")
Gözlenen: ikinci metin aynen kabul edildi.
```

### Uygulanacak çözüm

1. **Hızlı koruma:** Serbest narrator çıktısını analitik cevap olarak yayımlamayı kapat; mevcut deterministik `compose_answer_tr()` çıktısını kullan. Bu davranışı yalnız env varsayılanına bırakma: güvenli olmayan serbest metin yolu ayar açılınca geri gelmemelidir.
2. Sohbet bypass'ını **kullanıcı mesajının tamamını** kapsayan tutucu niyet kurallarıyla sınırla. Mevcut selam/teşekkür ön filtresine açık kimlik/yetenek kalıpları eklenebilir. Modelin `intent="smalltalk"` demesi yetki belgesi olmasın. Karışık, sayısal, veri isteyen veya belirsiz mesaj `plan_required` ile planlı yola yönlendirilsin. **(Yeniden doğrulama)** Kimlik ve yetenek sorularında da modelin `reply_tr` metni kullanıcıya gösterilmesin; `intent` yalnız `config/assistant/persona.v1.json` içindeki şablonu seçsin. `off_topic` niyetinde de yalnız şablon ret metni kullanılsın ve mesajda sayı, dönem, soru kalıbı ya da katalog/eş anlam sözlüğünde geçen bir terim varsa `off_topic` kabul edilmesin. Bu kural `loop.py:1035-1064`'teki oturum içi korumayı ilk soruya ve bütün niyetlere genelleştirir.
3. Analitik soru için gelen `reply` aksiyonunu `INVALID` gözlem olarak kaydet; doğru sonraki aksiyonu planner'a bildir ve bütçe içinde devam et. Plansız bir fallback cümlesi döndürüp aynı analitik soruyu `conversational=True, OK` ile kapatma. Cevaplanamayacak veri sorusu planlı değerlendirme sonrasında gerekçeli ret almalıdır.
4. Sohbet cevabını denetlenmiş persona şablonları veya sınırlı şablon seçiminden üret. Salt rakam regex'ini Türkçe sayı sözcükleri listesiyle genişletmek yeterli değildir; “iki katına çıktı”, “en yüksek”, “kesinlikle neden olur” gibi iddialar da bu yolda üretilememelidir.
5. Akıcı anlatım korunacaksa modelden **metin değil düzenleme planı** al: sıralanacak `claim_id`'ler, izinli bağlaç/şablon kimlikleri ve bölüm seçimi. Claim metnini veya tipli değerlerini deterministik renderer yerleştirsin. Model yeni sayısal/nitel önerme veya serbest şablon parametresi yazamasın.
6. Bir claim'in kaynak/version, özne, ölçü, işaretli değer, birim, dönem, yöntem ve belirsizlik/ret niteliği ayrılmaz bir kayıt olsun. Uyarıları düşürmek, claim'leri birleştirirken özne değiştirmek ve bir korelasyonu nedensellik olarak adlandırmak sözleşmeyle engellensin.
7. Aynı güvenli renderer; son cevap, kısmi cevap, oturum geçmişi ve dashboard için kullanılsın. Planner'ın `thought_tr`/`goal_tr` metinleri gösterilecekse plan açıklaması olarak etiketlensin; doğrulanmış bulgu havuzuna alınmasın.

**(Yeniden doğrulama) Tasarım çakışması:** Madde 1, 4 ve 5, `docs/Vision/Goal_Uygulama_Plani.md` §2.3'teki "Model ... kaynaklı nitel yorum ve ihtiyatlı hipotez sunabilir" kararıyla çakışır. Davranış kaynağı Goal.md §1'dir ("yalnızca doğrulanmış sonuçlardan cevap üretir"); uygulama sırasında plan belgesindeki bu cümle Goal.md'ye uygun hâle getirilmelidir.

### Regresyonlar ve kabul ölçütleri

`tests/agent/test_agent_conversation.py`, `test_agent_answer_narration.py`, `test_agent_answer_composition.py` ve oturum testleri:

- `İki ile ikiyi topla`, `Enflasyon arttı mı?`, `Merhaba, krediyi göster` sorularında enjekte edilen `reply` analitik yolu kapatamaz.
- Yazıyla sayı, yön, karşılaştırma, tahmin ve nedensellik içeren model sohbet metni doğrulanmış cevap olamaz.
- Saf selam/teşekkür ve açık kimlik/yetenek soruları kısa ve sayısal iddiasız cevaplanabilir.
- Narrator sayıları yer değiştirdiğinde, eksi işaretini/birimi/dönemi değiştirdiğinde veya nedensellik uyarısını ters çevirdiğinde sonuç reddedilir; deterministik metin korunur.
- Geçerli claim sıralaması hiçbir claim değerini, kapsamını veya uyarısını değiştirmez.
- Narrator hatası/timeout'u doğrulanmış çıktıyı kaybettirmez ve soru bütçesini kontrolsüz uzatmaz.
- **(Yeniden doğrulama)** `reply_tr` içindeki model metni hiçbir niyette kullanıcıya ulaşmaz; yalnız persona şablonu görünür.

**Bitti sayılma koşulu:** Model yalnız plan/araç/claim düzeni seçer; kullanıcıya ulaşan analitik önermelerin içeriğini serbestçe yazamaz. İkinci bir LLM'ye “metin doğru mu?” diye sormak bağımsız deterministik doğrulamanın yerine geçmez.

## B3 — Tamamlanma kapısı gerekli hesaplama yapılmadan `OK` verebiliyor

### Goal.md ile çelişki ve etkisi

Plan-execute-observe-replan-answer yaşam döngüsünün amacı, kullanıcının istediği iş gerçekten tamamlanmadan cevap vermemektir. Mevcut kapı, aynı teslime bağlı adımlardan herhangi birinin artifact üretmesini yeterli sayıyor. Hazırlık tablosu, henüz hesaplanmamış nihai tablo yerine kabul edilebiliyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/agent/contracts.py:90`: `DeliverableSpec` yalnız kimlik, açıklama, zorunluluk ve tür taşıyor. İstenen işlem/kapsam ile doğrulanmış çıktı arasında makinece denetlenebilir bir sözleşme yok. `:105` `PlannedStep.outputs_for` hem hazırlık hem üretim ilişkisini tek alanda taşıyor.
- `src/peanottsmor/agent/plan_validation.py:40` `validate_analysis_plan()`: üretici aracın türünü ve teslim bağlarının varlığını denetliyor; hazırlık adımı ile nihai üretici ayrılmıyor.
- `src/peanottsmor/agent/deliverables.py:27`: tablo/grafik/rapor için yalnız boş olmayan `artifact_ids`, özet/analiz için `verified_answer_tr` yeterli.
- Aynı dosya `:47` (`:81`): bağlı gözlemler üzerinde `any(produced_real_output(...))` kullanılıyor; `claims` parametresi doğrulamaya katılmıyor.
- `src/peanottsmor/agent/completion.py:172`: `can_be_ok`, bu teslim durumlarına dayanıyor. Gerekli hesaplama adımlarının çalışmışlığı veya artifact'in talep edilen içeriği kontrol edilmiyor.
- `src/peanottsmor/agent/loop.py:1324-1363`, `AnswerAgentAction` dalı: aynı gevşek teslim durumları erken `answer` aksiyonunu kabul ettiriyor.
- **(Yeniden doğrulama)** `loop.py:1643-1667`: bir claim, adımın kendi çıktısı yoksa aktif tabloya, o da yoksa `artifact_id="none"` değerine bağlanıyor; claim'in gerçekten bağlı olduğu artifact sürümü garanti değil. `loop.py:354-367` `advance_conversation_state()` `OK` koşusunda bütün zorunlu teslimleri aktif tablo referansıyla "verified" işaretliyor.

### Çevrimdışı yeniden üretim

Gerçek lakehouse aracı ve geçici artifact store ile aşağıdaki geçerli plan çalıştırıldı:

```text
Soru: Seriyi 2021-01=100 baz endeksine dönüştür.
Teslim: indexed, kind=table, required=True
Adım fetch:  lakehouse, outputs_for=[indexed]
Adım rebase: compute,   outputs_for=[indexed]
Çalışan aksiyonlar: plan → lakehouse → answer
```

**Gözlenen:** `status=ok`; cevap yalnız “2021-01–2021-02 arası 2 aylık satır tek tabloda toplandı (1 seri).” oldu. `compute` hiç çalışmadı. Ham stok `110, 120` tablosu yayımlandı; talep edilen başlangıç değeri `100` olan endeks oluşturulmadı.

**(Yeniden doğrulama, `26fcba3`)** Aynı plan gerçek katalogdaki `bddk.total_credit.month_end` ile `2021-01..2021-03` penceresinde çalıştırıldı: `status=ok`, `error_code=None`; cevap "2021-01–2021-03 arası 3 aylık satır tek tabloda toplandı (1 seri)." ve seri seçim notu; aksiyonlar `plan → lakehouse → answer`; yayımlanan tablo ham değerler (`3552853.0, 3597222.0, 3775285.0`), endeks sütunu yok.

### Uygulanacak çözüm

**(Yeniden doğrulama) Uygulama aşamaları.** Aşağıdaki sekiz madde üç aşamada uygulanmalıdır; ilk aşama model arayüzünü değiştirmeden bulguyu doğrudan kapatır:

- **Aşama A (hemen):** `compute_deliverable_statuses()` bir teslimi, ona `outputs_for` ile bağlı adımların **tamamı** plan sırasına göre başarıyla çalışıp kendi türündeki çıktısını üretmeden `verified` saymasın (varsayılan `all_of`). Teslimin artifact'ı, plan sırasındaki son bağlı adımın yayımladığı sürümdür; claim yalnız o sürüme bağlanır ve `loop.py:1643-1656`'daki aktif tabloya/`"none"` değerine geri düşüş kaldırılır. Başarısız ya da hiç çalışmamış bağlı adım `revise_plan` ile plandan çıkarılabilir; tamamlanmış adımın sonradan başka teslime bağlanmasını yasaklayan mevcut kural (`_retroactive_deliverable_error`) korunur. `loop.py`'nin answer dalı, `CompletionGate` ve `advance_conversation_state()` aynı değerlendirmeyi kullanır.
- **Aşama B:** Madde 1–2'deki rol/bağımlılık alanları ve açık `any_of` sözleşmesi.
- **Aşama C:** Madde 3'teki tipli teslim gereksinimi. Alanlar isteğe bağlı başlar; çözümlenmiş seri/sütun ve dönem bilgisini sunucu gözlemlerden doldurur; modelden hash, beklenen değer veya sürüm istenmez. Qwen 27B için plan şemasını büyütmenin JSON geçerliliğine etkisi canlı ölçümle izlenir.

1. **Teslim için nihai üretici belirle.** Hazırlık/veri getirme adımları `inputs_for`/bağımlılık ilişkisi taşısın; `produces` ilişkisi teslimi gerçekten oluşturan adıma ayrı bağlansın. Mevcut `outputs_for` tek başına iki anlamı taşımasın. Aynı teslime birden fazla zorunlu üretici gerekiyorsa `all_of` açıkça tanımlansın; alternatif üreticiler ancak açık `any_of` sözleşmesiyle çalışsın.
2. Adımlara doğrulanabilir bağımlılık ve rol ekle. Gerekli teslimin üreticisi ile zorunlu bağımlılıkları bitmeden teslim `verified` olamasın. Her keşif adımını körlemesine zorunlu yapmak yerine gerekli yolun tamamlanmasını denetle. Döngü, eksik bağımlılığı planner'a belirgin biçimde bildirsin.
3. İlk planda **tipli teslim gereksinimi** dondur: işlem türü, çözümlenmiş seri/sütun referansları, dönem/hedef frekans, istenen tablo/grafik/özet türü ve ilgili kullanıcı parametreleri. Örneğin `rebase_index`, kaynak sütun ve referans dönem tutulur; beklenen sayısal sonucu veya çıktı hash'ini model yazmaz. Henüz keşfedilmemiş alanlar açık `unresolved` durumda kalsın ve çözülmeden tamamlanmış sayılmasın.
4. Doğal dilden niyet çıkarımının hata yapabileceğini kabul et; belirsiz kapsamı kullanıcıya görünür kıl. Bununla birlikte makinece bilinen bir gereksinimi yalnız `description_tr` metninde bırakma. Yeniden planlama sırasında zorunlu gereksinim silinmesin, tablo isteği kanıta indirgenmesin ve tamamlanmış hazırlık çıktısı sonradan nihai sonuç ilan edilmesin.
5. Tool outcome içine artifact'in gerçek türü, **tam sürümü ve hash'i**, üretici çağrı kimliği, girdi referansları, verification report ve karşılanan requirement ID'lerini koy. `verified_answer_tr` alanının doluluğu doğrulama kanıtı sayılmasın. Mevcut `VerificationReport`/`VerifiedClaimRef` sınırlarını genişletmek, paralel bir gevşek dict protokolü kurmaktan daha uygundur. (Kanıt kaydının ortak biçimi için bkz. Ek Bulgular E5.)
6. `CompletionGate` gerçek yayımlanmış nesneleri yükleyerek kimlik, tür, sürüm, hash, lineage ve kapsamı eşleştirsin. Bir claim yalnız bağlı olduğu artifact sürümüne ait olsun. Grafik/rapor başka türdeki artifact ID'siyle karşılanamasın. Saf tablo sorusu için gereksiz bir sayısal claim zorunlu tutma; tablo doğrulama kaydı yeterli olabilir.
7. Gereksinimi etkileyen çözülmemiş hata/timeout/başarısız doğrulama teslimi engellesin. Başarılı bir yeniden deneme, eski hatayı yalnız aynı işin doğrulanmış yeni sonucuysa kapatsın. Doğrulanmış “anlamlı ilişki bulunamadı” gibi geçerli null finding ile başarısız hesap birbirinden ayrılmaya devam etsin.
8. `loop.py` ve `completion.py` aynı değerlendirme sonucunu kullansın. Eksik teslimde yeniden planlama fırsatı verilsin; bütçe bittiğinde doğrulanmış kısmi sonuç ve eksik iş açıkça gösterilsin. UI/dashboard da aynı tamamlanma durumunu kullansın.

### Regresyonlar ve kabul ölçütleri

`tests/agent/test_completion_gate.py`, `test_plan_validation.py`, `test_agent_answer_gate.py`, `test_agent_repair.py`:

- Yukarıdaki fetch→answer dizisi `OK` olamaz; rebase eksikliği gözlemde belirtilir.
- fetch→rebase→answer dizisi gerçek baz endeks sütunuyla tamamlanır.
- İki zorunlu üreticiden yalnız biri çalıştıysa teslim tamamlanmaz; açık alternatif üretici sözleşmesi ayrı test edilir.
- Yanlış artifact türü, eski sürüm, ilgisiz claim, değişmiş hash veya yanlış kaynak/pencere doğrulanmış sayılmaz.
- Replan zorunlu talebi sessizce düşüremez; gerçek başarılı retry eski hatayı kapatabilir.
- Gerçek saf tablo cevabı ve doğrulanmış null finding çalışmaya devam eder.
- **(Yeniden doğrulama)** Hiçbir claim `artifact_id="none"` veya kendisini üretmemiş bir tabloya bağlanamaz; `advance_conversation_state()` yalnız gerçekten doğrulanmış teslimleri "verified" yazar.

**Bitti sayılma koşulu:** `OK`, “bir çıktı oluştu” yerine “istenen zorunlu işin doğru sürümdeki kanıtları tamamlandı” anlamına gelir.

## B4 — SQL yolu kaynakta olmayan sayıları ve güvensiz join toplamlarını kabul ediyor

### Goal.md ile çelişki ve etkisi

SQL'in deterministik çalışması, modelin doğru hesabı tarif ettiğini veya çıktı değerinin veriden geldiğini kanıtlamaz. Goal.md §4, modeli hesaplama ve veri manipülasyonunun dışında tutar; §2 ise izlenebilir/doğrulanabilir sonuç ister. Mevcut SQL sınırı dosya/ağ erişimi gibi yürütme risklerini daraltıyor, fakat bazı yanlış hesapları doğrulanmış bulguya dönüştürebiliyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/lakehouse/sql.py:303`: `_manufactured_number()` altında `Column`, `Star`, `AggFunc` veya `Window` bulunması, ifadenin tamamını köken kontrolünden çıkarıyor. Böylece `AVG(98765)` gibi sabit aggregate'ler geçiyor; string literal de sayısal çıktı olarak cast edilebiliyor. **(Yeniden doğrulama)** Aynı kural nedeniyle `MAX(98765)`, `MAX(x*0+98765)` ve `COUNT(*)*98765` de geçiyor.
- Aynı dosya `:212`: `_check_join_condition()` join koşulunda her `exp.EQ`'yu kabul ediyor. İki ayrı tabloya ait anahtar eşitliği şart değil; `ON 1=1` geçiyor.
- `src/peanottsmor/verification/sql.py:81` ve `:106`: join tekilliği yalnız `Column = Column` biçimindeki ve doğrudan girdi tablosuna çözülen nitelikli sütunlarda denetleniyor. CTE, ifade (`CAST(...)`) veya çözümlenemeyen operandda kontrol `continue` ile atlanıyor.
- `src/peanottsmor/agent/executor.py:890` (`_render_sql_summary_tr`) ve `:950`/`:1173-1177` (`_sql_outcome`): başarılı SQL sonucu deterministik olarak metne çevrilip `verified_answer_tr` kabul ediliyor; audit kaydı ve başarılı SQL yürütmesi bu sayısal iddiaya yeterli sayılıyor.
- **(Yeniden doğrulama)** `src/peanottsmor/tools/sql.py:56` `run_sql()` ve `lakehouse/sql.py` sütunların birim/ölçek bilgisini hiç kullanmıyor; farklı birimdeki sütunlar aynı aritmetik ifadede sessizce birleşiyor. `SqlAuditRecord` (`verification/sql.py:38`) yalnız bellekte kalıyor: `preserve_current_table=false` olan özet sorgularda sorgu metni ne gözlemde ne herhangi bir artifact'ta saklanıyor (ayrıntı: Ek Bulgular E5).

### Çevrimdışı yeniden üretim

Gerçek `run_sql()` çağrılarıyla, `t1={k:[a,a], x:[10.0,20.0]}` ve `t2={k:[a,a], y:[1.0,2.0]}` kullanıldı. Ondalıklı girdiler, agent'ın Arrow dönüşümündeki `float64` yolunu da temsil eder.

| Sorgu | Gözlenen |
|---|---|
| `SELECT SUM(a.x) FROM t1 a JOIN t2 b ON a.k=b.k` | Beklendiği gibi `sql_join_many_to_many_unsupported` |
| Aynı join, `a` ve `b` önce `SELECT *` CTE'leri yapılınca | `OK`, toplam `60.0` |
| `SELECT SUM(a.x) FROM t1 a JOIN t2 b ON 1=1` | `OK`, toplam `60.0` |
| Join operandları `CAST(a.k AS VARCHAR)=CAST(b.k AS VARCHAR)` olunca | `OK`, toplam `60.0` |
| `SELECT CAST('98765' AS DOUBLE) AS result FROM t1 LIMIT 1` | `OK`, sonuç `98765.0` |
| `SELECT AVG(98765) AS result FROM t1` | `OK`, sonuç `98765.0` |
| **(Yeniden doğrulama)** `SELECT MAX(98765) AS result FROM t1` | `OK`, sonuç `98765` |
| **(Yeniden doğrulama)** `SELECT MAX(x*0+98765) AS result FROM t1` | `OK`, sonuç `98765.0` |
| **(Yeniden doğrulama)** `SELECT COUNT(*)*98765 AS result FROM t1` | `OK`, sonuç `197530` |

Kaynak `x` toplamı `30` iken eşleşme çoğalması `60` üretiyor. Sabit sorgularda sonuç hiçbir kaynak hücresinden gelmiyor. Bunlar SQL injection örnekleri değil; izinli SQL'in analitik sözleşmeyi aşmasıdır.

**(Yeniden doğrulama) Birim yeniden üretimi, `26fcba3`:** Gerçek katalogdan `bddk.housing_loans.month_end` (`TRY_million`) ve `evds.TP.DYVD.D01` (`bin TL`) `2021-01..2021-03` için tek tabloya getirildi (`status=ok`, özet `units=['TRY_million', 'bin TL']`). `SELECT period, <konut_kredisi> / <evds_serisi> * 100 AS oran FROM t1` sorgusu `OK` döndü: `0.0532`, `0.0516`, `0.0474`. İki sütun aynı ölçeğe getirildiğinde oran yaklaşık `53.2`, `51.6`, `47.4`'tür; sonuç 1000 kat hatalıdır ve doğrulanmış SQL cevabı olarak yayımlanabilir.

### Uygulanacak çözüm

1. SQL AST allowlist'i ile **analitik doğrulama sözleşmesini ayır**. Dosya/ağ erişimi kapalı ve kaynak sınırları korunmuş olsun; ayrıca her projeksiyonun veri kökeni, işlemi, çıktı rolü ve join kardinalitesi doğrulansın. `VerifiedSqlResult` adını yalnız bu kapıdan geçen sonuçlar için kullan.
2. Scope-aware AST çözümlemesiyle her çıktı ifadesini CTE/subquery boyunca gerçek girdi sütunlarına ve izinli parametrelere bağla. `AggFunc`/`Window` bulunması bütün ifadeyi güvenilir yapmasın. Özellikle `AVG(sabit)`, `SUM(sabit)`, string→numeric cast, CASE/COALESCE fallback ve sabit alt sorgu yolları kontrol edilsin. **(Yeniden doğrulama) Uygulanabilir teknik:** sürümü sabit `sqlglot==26.33.0` içindeki `sqlglot.optimizer.qualify.qualify()` ile sütunları nitelendir; `sqlglot.lineage.lineage()` ile her çıktı sütununun girdi tablolarındaki kaynak sütunlarını çıkar. Kökeninde hiç girdi sütunu olmayan sayısal çıktı, argümanında sütun bulunmayan aggregate (`AVG/SUM/MIN/MAX(sabit)`) ve string literal'in sayısala CAST'i reddedilsin (`sql_constant_numeric_output_unsupported`).
3. Sabitleri kullanım rolüne göre kısıtla. `COUNT(*)`, parametreli filtre, doğrulanmış koşuldan gelen 0/1 gösterge ve kayıtlı yüzde/baz dönüşüm ölçeği meşru olabilir. Kaynak ölçü gibi yayımlanacak serbest sabit meşru değildir. `x * 0 + 98765` gibi anlamsız bağımlılık eklemek kontrolü geçirmesin. Güvenle analiz edilemeyen sayısal türetmeyi kayıtlı `compute` operatörüne yönlendir veya açık kodla reddet. **(Yeniden doğrulama)** Toplamsal konumdaki (`+`/`-`) serbest sayısal sabitler ve sıfırla çarpım reddedilsin; çarpımsal/bölümsel sabitler yalnız config'te kayıtlı ölçek listesindeyse (ör. `100`, `1000`, `1000000`) geçsin ve evidence'a "ölçek dönüşümü" olarak yazılsın.
4. Serbest SQL aritmetiğinin genel anlamsal doğruluğunu bir regex veya “sütuna dokundu” kuralıyla kanıtlamaya çalışma. Sayısal claim üretilebilen işlem kümesini tipli, sürümlü sözleşmelerle sınırla: projeksiyon/filtre, count/sum/mean gibi desteklenen aggregate'ler ve tanımlı join'ler. Yeni şekiller açık doğrulayıcı ile eklenmelidir. SQL'in yalnız keşif amaçlı çalıştırılması gerekiyorsa bu sonucu otomatik olarak doğrulanmış claim yapma. **(Yeniden doğrulama)** Geçmiş değerlerden ekstrapolasyon (`x + (x - LAG(x))` gibi) de bu kümenin dışında kalmalıdır; aksi hâlde Goal.md §1'in yasakladığı spekülatif tahmin doğrulanmış SQL sonucu olarak yayımlanabilir.
5. `ON` koşulu her iki taraftan anahtarları gerçekten karşılaştırmalıdır. `1=1`, yalnız tek tarafı kullanan eşitlik ve çözümlenemeyen koşullar reddedilsin. Bileşik anahtarlar sütun sütun değil **tuple olarak** değerlendirilmelidir; ayrı ayrı tekrar eden fakat birlikte tekil anahtar geçerli olabilir.
6. CTE/subquery/filtre/dönüşüm sonrasındaki gerçek join girdilerinde anahtar tekilliğini denetle. Çözümlenemeyen join'i sessizce atlama: ya sınırlı ara tablo materialization + cardinality kontrolü yap ya da `sql_join_not_verifiable` gibi belirgin ret ver. Bellek, süre, satır ve byte bütçeleri bu ara kontrollere de uygulansın. Ham tabloda mükerrer olup `GROUP BY` sonrasında tekilleşen geçerli örnek desteklenmelidir. **(Yeniden doğrulama) Uygulanabilir teknik:** her `JOIN` için iki tarafın kaynak ifadesini (tablo, CTE gövdesi veya alt sorgu) ve `ON` koşulunda o tarafa ait anahtar ifadelerini (ör. `CAST(a.k AS VARCHAR)`) AST'ten çıkar; her taraf için `SELECT <anahtar_ifadeleri> FROM (<taraf>) GROUP BY <anahtar_ifadeleri> HAVING COUNT(*) > 1 LIMIT 1` probe sorgusunu aynı kilitli DuckDB bağlantısında ve aynı süre/bellek sınırlarıyla çalıştır. Satır dönerse `sql_join_many_to_many_unsupported`.
7. Desteklenen aggregate sonuçları, sabitlenmiş girdi snapshot'ları üzerinden ayrı doğrulayıcıda hesaplanıp tolerans ve null politikasıyla karşılaştırılsın. Aynı SQL'i iki defa çalıştırmak bağımsız doğrulama değildir. Girdi hash/version, sorgu hash'i, normalize edilmiş işlem sözleşmesi, veri kökeni ve doğrulama raporu sayısal claim'e bağlansın. **(Yeniden doğrulama)** Bu kayıt her SQL çağrısında (özet sorgular dahil) kalıcı bir evidence artifact'ı olarak yayımlanmalıdır (Ek Bulgular E5).
8. SQL'den yeni çalışma tablosu üretildiğinde sütunların birim/frekans/kaynak/belirsizlik metadata'sı türetilsin; yalnız parent evidence'ını kopyalamak yeterli sayılmasın. Oturum tablosunu koruma kontrolü gerçek tekil veya bileşik anahtarı kullansın; tanınan anahtar yoksa yalnız sütun adlarını karşılaştırarak başarı verilmesin. **(Yeniden doğrulama)** Madde 2'deki köken bilgisiyle her çıktı sütununun hangi girdi sütunlarından türediği bilinir; farklı ölçü türü, para birimi veya ölçekteki sütunları aynı aritmetik ifadede birleştiren sorgu `sql_unit_mismatch` ile reddedilmeli ya da ölçek hizalaması açıkça kayda geçirilerek yapılmalıdır. Kanonik birim modeli Ek Bulgular E2'de tanımlanır. `check_table_preserved()` (`agent/sql_bridge.py:67`) sonuçta mükerrer anahtar varsa da reddetmelidir; şu an sözlük "son satır kazanır" biçiminde kurulduğundan mükerrer satırları görmez.
9. Ret kodlarını planner/refusal katmanına ekle. Model, örneğin CTE join'i reddedildiğinde güvenli aggregate/tekilleştirme yoluna yeniden planlayabilsin. Çözüm SQL'i bütünüyle kaldırmak veya birçok-to-bir ilişkiyi gizlice bire-bir saymak değildir; desteklenen kardinalite açık olmalıdır.

**(Yeniden doğrulama) Tasarım çakışması:** Madde 7, `Goal_Uygulama_Plani.md` P02 madde 8'deki "`verification/sql.py` ikinci bir SQL motoru değildir; her keyfi sorgunun eşdeğerini Python'da tekrar yazma" kararıyla yalnız görünüşte çakışır: bağımsız yeniden hesaplama keyfi sorgular için değil, sayısal claim üretmesine izin verilen tipli alt küme için yapılır. Bu ayrım uygulama sırasında plan belgesine yazılmalıdır.

### Regresyonlar ve kabul ölçütleri

`tests/lakehouse/test_sql_policy.py`, `test_sql_tool.py` ve SQL doğrulama testleri:

- Yukarıdaki güvensiz sorguların hiçbiri (ilk tablodaki beş ve yeniden doğrulamada eklenen üç) `OK`/verified claim üretemez; doğrudan join reddi korunur.
- CTE ile sarmalamak, alias değiştirmek veya anahtarı cast etmek tekillik kapısını aşamaz.
- Bileşik anahtar tekilse gereksiz ret olmaz; filtre/aggregate sonrasında tekilleşen girdiler doğrulanabilir.
- `COUNT(*)`, sütun toplamı/ortalaması, gerekli null davranışı ve kayıtlı ölçek kullanımı çalışır.
- COUNT ile SUM/AVG'nin null farkı, boş sonuç, sıfıra bölme, sonlu olmayan sonuç ve kaynak belirsizliği açık sonuç üretir.
- Testte yürütücünün sayısal sonucu kasıtlı bozulduğunda bağımsız doğrulayıcı bunu yakalar.
- Agent seviyesinde uydurma sabit veya çoğalmış join sonucu `verified_answer_tr`/`VerifiedClaimRef` alamaz; yeniden planlama ya da gerekçeli eksik sonuç oluşur.
- **(Yeniden doğrulama)** Farklı birim/ölçekteki sütunları birleştiren aritmetik doğrulanmış claim üretemez; her SQL claim'i sorgu metni ve girdi sürümlerini taşıyan kalıcı bir kanıta bağlıdır.

**Bitti sayılma koşulu:** SQL'in çalışmış olması ile sonucun yayımlanabilirliği ayrı gerçeklerdir; değişik AST biçimleri aynı veri kökeni, birim ve cardinality kurallarına tabidir.

## B5 — Belge çıkarımında kaynak pasajı, tam sayı ve alan anlamı birbirine bağlanmıyor

### Goal.md ile çelişki ve etkisi

Goal.md §2 harici belgelerin analize katılmasını ve sayısal sonuçların izlenebilirliğini ister. Bir sayının belgenin herhangi bir yerindeki metnin alt dizisi olması, o sayının istenen alana ait olduğunu kanıtlamaz. Mevcut denetim, yanlış model çıkarımını kaynak gösterilmiş veri gibi yayımlayabiliyor.

### Kod kanıtı ve kök neden

- `src/peanottsmor/tools/document.py:499` `_extract_model_fields()`; `:531-533`: tüm pasajlar tek metinde birleştiriliyor ve yalnız geçerli locator kümesi tutuluyor.
- Aynı dosya `:552`: `source_ref`'in herhangi bir geçerli locator olması ve alıntının birleşik kaynakta bulunması yeterli. Alıntı, belirtilen locator'ın kendi metninde aranmaz.
- Aynı dosya `:557-559`: alan değerleri alıntı içinde yalnız substring olarak aranıyor. `20`, `200` içinde bulunduğundan kabul edilebiliyor.
- Alan adını model veriyor; değerle alanın başlık/ölçü/birim/dönem ilişkisi ayrıca doğrulanmıyor. `:597` doğrulanmamış değer `model_extracted` durumuyla yayımlanıyor.
- `src/peanottsmor/agent/sql_bridge.py:120` `uncertain_source_columns()`: belirsizlik denetimi `ambiguous`/`missing` durumlarını ele alıyor; substring kontrolünden geçmiş `model_extracted` değerler belirsiz kabul edilmiyor.
- `run_document()` (`document.py:641`) bu çıkarımı `OK` yayımlayabiliyor; sonraki SQL yolu sayıyı hesaplayıp claim'e dönüştürebiliyor.

### Çevrimdışı yeniden üretim

Gerçek parser, artifact store ve `run_document()` ile sahte transport kullanıldı; dış ağa gidilmedi:

```html
<html><body>
  <p>Kredi 100 TL</p>
  <p>Mevduat 200 TL</p>
</body></html>
```

`target="kredi"` için extractor şu adayı döndürdü:

```json
{
  "fields": {"kredi": "20"},
  "source_ref": "html/p[1]",
  "source_text": "Mevduat 200 TL"
}
```

**Gözlenen:** `status=ok`, yayımlanan satır `{"kredi": "20.0"}`. Evidence yanlış `html/p[1]` locator'ını ve ikinci pasajın alıntısını birlikte sakladı. Sonraki gerçek `run_sql(SELECT SUM(kredi) AS toplam FROM t1)` çağrısı `OK`, `20.0` döndürdü. Oysa kredi kaynağı `100 TL`; belgede bağımsız bir `20` değeri yok.

**(Yeniden doğrulama) Tekil kusurlar, `26fcba3`:** Her kusur tek başına da doğrulanmış tabloya ve SQL toplamına dönüşüyor.

| Aday | Kusur | Gözlenen |
|---|---|---|
| `{"kredi": "200"}`, `html/p[2]`, "Mevduat 200 TL" | Locator ve sayı doğru, alan yanlış | `OK`, satır `200.0`, SQL `200.0` |
| `{"kredi": "10"}`, `html/p[1]`, "Kredi 100 TL" | Locator ve alan doğru, sayı alt dizi | `OK`, satır `10.0`, SQL `10.0` |
| `{"kredi": "00"}`, `html/p[1]`, "Kredi 100 TL" | Alt dizi başka bir sayıya dönüşüyor | `OK`, satır `0.0`, SQL `0.0` |

### Uygulanacak çözüm

1. **Pasaj bazında köken kontrolü yap.** `locator → pasaj` haritası kur; alıntı yalnız belirtilen pasajın tam metninde bulunabilsin. Belge hash/version, sayfa/locator ve karakter span'ini bağla. Birleşik kaynak üzerinde kontrol yapma. Kırpılmış pasajın sınırlarını kaydet; çıkarıcının hiç görmediği metne dayanak vermesine izin verme.
2. Modelden hücre değeri yazmasını istemek yerine aday **alan eşlemesi ve kaynak span'i** iste. Sayı, locale/işaret/yüzde/binlik ayırıcı kurallarıyla kaynak span'inden deterministik parser tarafından üretilsin. Sayısal token sınırları denetlensin: `20` ve `200` farklı token'lardır. Kanonik karşılaştırmada Decimal veya tanımlı hassasiyet kullanılmalı; unicode boşlukları normalize etmek değerlerin sınırlarını kaybettirmemelidir.
3. Her hücre için değer kökenine ek olarak alan etiketi/başlık, ölçü, birim ve dönem kökeni tutulmalı. Tablo hücresinde satır/sütun başlığı; metinde etiket-değer ilişkisi referanslanmalıdır. “Kredi” alanına “Mevduat” değeri atanması, sayının kaynakta gerçekten bulunmasıyla meşrulaşmaz.
4. Genellik hedefini koru: finans terimleriyle sınırlı regex listesi oluşturma. Tipli çıkarım şeması ve belgede doğrulanabilen etiket/span eşlemesi kullan. Anlam eşlemesi deterministik olarak desteklenemiyorsa `unverified`/`ambiguous` durumda tut; kullanıcıya ilgili pasajı gösterip gerekli eşlemeyi sor veya güvenli biçimde dur. OCR/model sonucunu yalnız aynı modelin ikinci onayıyla doğrulanmış yapma.
5. `parsed`, `model_extracted`, `verified`, `ambiguous`, `missing` kavramlarını karıştırma. Üretim yöntemi ile doğrulama durumu ayrı alanlar olsun. Model destekli çıkarılmış bir hücre bağımsız kaynak/alan kontrolünü geçerse kullanılabilir; sırf `model_extracted` etiketi taşıması yeterli veya otomatik ret nedeni olmamalıdır.
6. Doğrulama durumunu sütun/hücre lineage'ı üzerinden SQL, compute, correlation, visualize ve join boyunca taşıyan ortak bir uygunluk kontrolü kur. Bir aggregate boş hücreyi atladığında veya başka sütundan şüpheli değer geldiğinde güvenilirlik kendiliğinden yükselmesin. Güvenilir sütunla sınırlı analiz mümkünse açık kapsamla çalışsın.
7. Kısmi çıkarım artifact'i inceleme için saklanabilir, fakat gerekli hücreler doğrulanmadan sayısal teslim `verified` olmasın. Tablo/grafik üzerinde belirsiz hücre gösterilecekse bu durum görünür olsun. B3'teki tamamlanma kapısı bu kanıt durumunu denetlemelidir.
8. Aynı başlıkların tekrarlandığı PDF sayfaları, OCR eksi işareti kaybı, yinelenen değerler ve farklı birimler için provenance yeterli değilse `extraction_not_verifiable` gibi belirgin hata üret. Planner'a “kaynakta sayı var” yerine eksik locator/span/alan eşleşmesini bildir; seçili sayfa veya doğru tabloyla yeniden çıkarım yapabilsin.

**(Yeniden doğrulama)** Yapısal tablo yolunda (`_normalise_value`) dönem/tarih hücrelerinin sayıya çevrilmesi (`01.2024 → 1.2024`) ve parantezli negatiflerin metin kalması bu bulgunun değil, dış tablo ile lakehouse arasındaki dönem anahtarı sorununun parçasıdır; Ek Bulgular E6'da ele alınır.

### Regresyonlar ve kabul ölçütleri

`tests/web/test_document_tool.py`, OCR testleri ve `tests/lakehouse/test_sql_tool.py`:

- Yukarıdaki yanlış locator + yanlış alan + `20`/`200` örneği yayımlanabilir doğrulanmış hücre üretemez. Her kusur ayrıca tek başına test edilir (yeniden doğrulama tablosundaki üç aday dahil).
- Aynı sayı birden fazla pasajda geçiyorsa yanlış locator kabul edilmez.
- Doğru locator ve değer olsa bile kredi/mevduat, tarih/tutar veya yüzde/bakiye alanlarının yer değiştirmesi doğrulanamaz.
- `-20`, `%20`, `1.234,56`, `1,234.56`, unicode boşluk ve parantezle negatif gösterim, desteklenen locale sözleşmesiyle deterministik ayrıştırılır; belirsiz yorum reddedilir.
- Doğru eşleşmiş yapısal tablo ve kanıtı yeterli model destekli çıkarım çalışır.
- Belirsiz hücreyi okuyan SQL/correlation/compute çıktısı kesin claim olamaz; ilgili olmayan doğrulanmış sütun üzerinden sınırlı analiz çalışabilir.
- Belge artifact'i veya pasaj metni değiştirilirse eski hücre kanıtı geçersiz olur.
- Agent entegrasyonunda çıkarım ret verdiğinde replan veya gerekçeli duruş olur; yanlış sayı başarılı cevapta ve dashboard'da görünmez.

**Bitti sayılma koşulu:** Yayımlanan her analitik hücre için “hangi belge sürümü, hangi pasaj/hücre, hangi tam değer, hangi alan/birim/dönem” sorularının denetlenebilir cevabı vardır.

## Uygulayacak model için çalışma sırası ve ortak teslim koşulları

**(Yeniden doğrulama)** Bu belgedeki beş bulgu ile Ek Bulgular E1–E18'in birlikte uygulanacağı sıra, bağımlılıklar ve iş paketleri `docs/Goal_Eksikler_Birlesik_Plan_2026-09-23.md` içindedir. Aşağıdaki kurallar o planda da geçerlidir.

1. İlk olarak bu rapordaki yeniden üretimleri testlere çevir ve mevcut kodda beklenen hataları göster. Var olan testin geçmesi ilgili bulgunun kapandığı anlamına gelmez.
2. B2'nin serbest metin yollarını güvenli kapat; B1'in dönüşüm/join veri hattını düzelt. Bunlar mevcut yanlış başarı yollarını hızlıca daraltır.
3. B3'ün tipli teslim/kanıt sözleşmesini kur. B4 ve B5 çıktıları bu sözleşmeye bağlansın. B4 ile B5 birbirinin sonucunu güvenilir ilan edecek döngüsel doğrulayıcılar kurmamalıdır.
4. Her bulgu için üretici, doğrulayıcı, planner'ın ret/replan davranışı, evidence ve UI etkisini birlikte tamamla. Yeni public tool gerekirse yalnız `tools/registry.py` üzerinden kaydet; bütçeleri ve tipli sınırları koru.
5. Aktif tablo/oturum sürümlerini, bağımsız analitik doğrulayıcıları, no-upsampling kuralını ve izinli küçük sohbeti bozmadan ilerle. Kaynak artifact'ler değişmez kalsın; düzeltme sonrası eski artifact'ler yeni doğrulama sürümünü geçmiş kabul edilmesin. Uyumsuz eski oturum verisi açık sürüm kontrolüyle reddedilsin veya yeniden doğrulansın.
6. Runtime davranışını bu Markdown dosyasından okutma. Gereken politika/sözleşme, kodda veya `config/` altındaki makinece okunabilir dosyada yaşamalıdır. Kullanıcının mevcut çalışma ağacı değişikliklerini koru; veri paketi, credential, `.env` ve üretilmiş runtime dosyalarını commit'e katma.
7. Önce ilgili odak testlerini, sonra tam suite'i çalıştır. Canlı servisler bu bulguların kabulü için gerekli değildir; ayrı açık yetki olmadan etkinleştirme.
8. İlerlemeyi, yapılan işleri, değişen dosyaları, test sonuçlarını, kabul ölçütlerinin durumunu, plandan sapmaları ve açık kalanları `docs/report.md`'ye birleşik planın §14'teki kurallar ve şablonla yaz. Bir bulgu, rapor kaydı yazılmadan kapanmış sayılmaz. Bu dosya kullanıcının açık isteğiyle tutulur; başka rapor veya durum dosyası oluşturulmaz.

Önerilen odak komutları (repo kökünde):

```bash
.venv/bin/python -m pytest tests/lakehouse/test_lakehouse_frequency_conversion.py tests/lakehouse/test_frequency_cumulative_conversion.py tests/lakehouse/test_frequency_stored_cumulation.py tests/lakehouse/test_multi_series_join.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/agent/test_agent_conversation.py tests/agent/test_agent_answer_narration.py tests/agent/test_agent_answer_composition.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/agent/test_completion_gate.py tests/agent/test_plan_validation.py tests/agent/test_agent_answer_gate.py tests/agent/test_agent_repair.py -q -p no:cacheprovider
.venv/bin/python -m pytest tests/lakehouse/test_sql_policy.py tests/lakehouse/test_sql_tool.py tests/web/test_document_tool.py -q -p no:cacheprovider
.venv/bin/python -m pytest -q -p no:cacheprovider
```

Testlerde beklenen doğru değerleri üreticinin aynı fonksiyonunu çağırarak hesaplama. Küçük elle denetlenmiş fixture'lar, bağımsız hesaplar ve yanlış çıktıyı bilerek enjekte eden kontroller kullan. Başarılı senaryo yanında güvenli ret, bütçe sonu, verification failure ve replan sonrası gerçek iyileşme sınanmalıdır.

## Denetimde çalıştırılan doğrulamalar

**İlk denetim (`1df46f2` + çalışma ağacı):**

- Tam suite: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp=/private/tmp/peanottsmor-audit-pytest`.
- Sonuç: **1773 passed, 3 skipped, 5 warnings, 217040 subtests passed; 324.09 saniye**. Uyarılar PDF testindeki SWIG türlerine ilişkin deprecation uyarılarıdır.
- Ek çevrimdışı yeniden üretimler: B1 için iki haftalık seri ve karma frekans; B2 için plansız `reply` ve anlamı değiştirilmiş narrator çıktısı; B3 için çalışmayan rebase adımına rağmen tamamlanma; B4 için doğrudan/CTE/cast/sabit join ile sabit sayı üretimi; B5 için yanlış kaynak pasajından substring değer çıkarımı ve sonraki SQL hesabı.

**Yeniden doğrulama (`26fcba3`, temiz çalışma ağacı):**

- Tam suite: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp=<geçici dizin>`.
- Sonuç: **1874 passed, 3 skipped, 5 warnings, 217047 subtests passed; 163,02 saniye**. Uyarılar yine SWIG deprecation uyarılarıdır.
- Yeniden üretimler geçici dizinlerde, gerçek `run_lakehouse()`, `build_series_table()`, `run_agent()` + `ScriptedPlanner`, `safe_narration()`, `run_sql()` ve `run_document()` sınırları üzerinden çalıştırıldı: B1 (iki haftalık seri, karma frekans, kısmi dönem, kapsam farkı, gerçek katalogda üç veri kümesi), B2 (üç analitik soruda `reply`, iki narrator ters çevirmesi), B3 (gerçek katalogda fetch→answer), B4 (sekiz güvensiz sorgu ve gerçek katalogda birim uyuşmazlığı), B5 (bileşik ve üç tekil kusur).
- LLM veya dış ağ sağlayıcısı kullanılmadı. Kaynak kod ve veri değiştirilmedi.

**Ortak kabul:** Bu beş yanlış-başarı örneğinin tamamı kapanmalı; aynı gereksinimleri gerçekten karşılayan doğrulanmış analizler çalışmaya devam etmelidir. Yalnız prompt metni, uyarı cümlesi, fonksiyon adı veya `OK` etiketi değiştirmek bu rapordaki doğruluk sınırlarını düzeltmez.
