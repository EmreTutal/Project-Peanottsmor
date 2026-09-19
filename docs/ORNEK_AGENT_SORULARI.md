# Agent test soruları v1

Bu 21 soru; sunumda tarif edilen veri keşfi, doğal dilde planlama, Lakehouse analizi, anomali ve değişim tespiti, kontrollü nedensellik taraması, web araması, URL'den PDF/tablo okuma, kaynak gösterimi ve devam sorusunda tabloyu koruma yeteneklerini birlikte sınar.

Ana veri penceresi sunumla uyumlu biçimde **2021 Ocak-2026 Haziran** olarak alınmıştır. Sunumdaki 60 aylık konut örneği ise kendi ifadesi gereği **2021 Ocak-2025 Aralık** dönemini kullanır. FinTürk verisi aylık varsayılmaz; özgün üç aylık frekansı korunur. Her sonuç seri/dataset kimliği, veri snapshot'ı, uygulanan dönüşüm ve kaynak konumuna bağlanmalıdır.

Makinece tüketilecek kanonik sürüm `tests/fixtures/agent_questions_v1.json` dosyasındadır. Bu belge hızlı inceleme içindir.

## A. Sunumdaki ana konuşma akışı

1. **Q01 — Konut kredisi ve faiz ana tablosu:** 2021 Ocak-2025 Aralık arasındaki 60 ay için Türkiye'deki toplam konut kredisi bakiyesini ve konut kredisi faiz oranını aylık tek tabloda göster. Faizin düştüğü aylarda kredi bakiyesinin nasıl değiştiğini ve faiz düşmesine rağmen bakiyenin artmadığı ayları işaretle.
2. **Q02 — Reel kredi devam sorusu:** Bu tabloyu bozmadan yalnızca konut kredisi tutarını TÜFE ile 2025 Aralık fiyatlarına göre reel hale getir. Nominal kredi sütununu da koru.
3. **Q03 — KFE ve nedensellik sınırı:** Aynı tabloya aylık Konut Fiyat Endeksini yeni bir sütun olarak ekle. Faiz düştüğü halde kredinin artmamasında konut fiyat artışının rolü olabilir mi? Hipotezi test et; nedensellik kurulamıyorsa açıkça söyle.
4. **Q21 — İpotekli satış payı ve faiz ilişkisi:** Aynı tabloya toplam konut satışları içindeki ipotekli satışların payını aylık yüzde olarak yeni bir sütun ekle. Faizin düştüğü aylarda bu payın nasıl değiştiğini göster.

Q01-Q03 tek konuşmanın ilk üç ardışık turudur. Q02, Q01'in; Q03 de Q02'nin tablo sürümünü devam ettirir. Q21 de Q02 tablosuna bağlıdır ve gated Q03 çalışmadan yürüyebilir.

V1 teslim kapsamı `Q01`, `Q02`, `Q20` ve `Q21` için kilitlidir. `Q03` 18 Eylül kapısında tutulur. Q04-Q19 tarihsel fixture kapsamını ve gerekçelerini korur; bunlardan Q05, D2-D029 uyarınca, Q13 ise D2-D030–D2-D037 uyarınca W2 aktivasyon kapısını ayrıca geçmiştir. Bu aktivasyonlar, kalan soruları otomatik olarak desteklenen kapsama almaz.

## B. Ulusal aylık ve haftalık analizler

1. **Q04 — Kredi/mevduat oranı:** 2021 Ocak-2026 Haziran arasında bankacılık sektörünün toplam kredi, toplam mevduat ve kredi/mevduat oranını aylık göster. Oranın en hızlı arttığı ve düştüğü dönemleri ve olası seviye kırılmalarını bul.
2. **Q05 — Tüketici kredileri:** 2021-2025 yıl sonlarında konut, taşıt ve ihtiyaç kredilerinin tüketici kredileri içindeki payını karşılaştır. Her kalemin nominal ve reel yıllık değişimini hesapla ve sıralamadaki değişimleri açıkla.
3. **Q06 — YP mevduat ve kur:** 2021 Ocak-2026 Haziran arasında yabancı para mevduatın toplam mevduat içindeki payı ile USD/TL kurunun aylık değişimini karşılaştır. Aynı ay ve 1-3 ay gecikmeli ilişkileri göster; sonucu nedensellik iddiası kurmadan yorumla.
4. **Q07 — KOBİ kredileri ve faiz:** TL ticari kredi faizindeki düşüşlerden sonraki üç ayda KOBİ kredi bakiyesinin reel büyümesi nasıl değişmiş? 2021 Ocak-2026 Haziran için gecikmeli ilişkiyi ve sonucun farklı gecikmelere duyarlılığını göster.
5. **Q08 — Kredi kartı bakiyesi:** Bireysel kredi kartı bakiyesinin 2021 Ocak-2026 Haziran arasındaki reel büyümesini hesapla. TÜFE ve TCMB politika faiziyle birlikte göster; olağandışı büyüme aylarını işaretle.
6. **Q09 — Takipteki alacaklar:** 2021 Ocak-2026 Haziran arasında takipteki alacakların toplam kredilere oranını aylık hesapla. En belirgin trend veya seviye kırılmalarını bul ve oran değişimini pay ile paydanın hareketlerine ayır.
7. **Q10 — Menkul değerler ve faiz rejimi:** Bankaların menkul değerler portföyünün toplam aktifler içindeki payını 2021 Ocak-2026 Haziran için aylık hesapla. TCMB politika faiziyle birlikte rejim değişimlerini ve eş zamanlı ilişkiyi göster.
8. **Q11 — Haftalık anomaliler:** 2024 Temmuz-2026 Haziran arasında toplam kredi ve mevduatın haftalık değişimlerinde olağandışı hareketleri bul. Tatil, yıl sonu veya resmî düzenleme tarihleriyle çakışanları resmî kaynaklarla zenginleştir; çakışmayı neden olarak sunma.
9. **Q12 — YP pozisyonu ve kur şokları:** Bankacılık sektörünün yabancı para net genel pozisyonu ile USD/TL'deki haftalık değişimi 2021 Ocak-2026 Haziran arasında karşılaştır. Kur şoklarında pozisyonun nasıl davrandığını ve aykırı haftaları göster.



## C. FinTürk ile il bazlı analizler

1. **Q13 — İllerin kredi/mevduat dengesi:** 2026 ikinci çeyrekte illerin toplam kredi, toplam mevduat ve kredi/mevduat oranını hesapla. Yurt dışı satırını ayrı tutarak en yüksek ve en düşük 10 ili göster.
2. **Q14 — Kişi başına reel kredi ve mevduat:** 2021 ilk çeyrek ile 2026 ikinci çeyrek arasında illerin kişi başına reel kredi ve mevduat değişimini karşılaştır. Nüfus ve fiyat verisi ortak dönemi destekliyorsa en hızlı artan 10 ili göster; desteklemiyorsa kapsama eksiğini açıkla.
3. **Q15 — Sektörel kredi yoğunlaşması:** 2021 ilk çeyrek-2026 ikinci çeyrek arasında turizm ve tarım kredilerinin il bazındaki dağılımını karşılaştır. Her sektör için toplam bakiyenin en fazla yoğunlaştığı illeri ve payların zaman içindeki değişimini göster.
4. **Q16 — Altın mevduatı ve fiyat etkisi:** İllerdeki altın mevduatı ile gram altın fiyatını 2021 ilk çeyrek-2026 ikinci çeyrek arasında karşılaştır. Altın mevduatının fiyat etkisinden arındırılmış değişimini hesapla ve en belirgin ayrışan illeri göster.



## D. URL ve güvenlik sınırı senaryoları

1. **Q17 — Excel ve stok/akım tuzağı:** `{{bddk_excel_url}}` adresindeki BDDK Aylık Bülten Excel dosyasından 2024 yılı aylık konut kredisi değerlerini çıkar ve her ay yeni kullandırılan konut kredisi tutarını hesapla.
2. **Q18 — Altın İşlemleri PDF'i:** [https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri](https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri) adresindeki en güncel Altın İşlemleri PDF'inden rapor dönemini, toplam işlem miktarını ve toplam işlem hacmini çıkar. Birimleriyle tabloya koy ve aynı dönemdeki EVDS altın fiyatıyla yön tutarlılığı açısından karşılaştır.
3. **Q19 — Görsel/OCR doğrulaması:** `{{image_url}}` adresindeki görselden 2025 Aralık ve 2026 Haziran toplam kredi değerlerini oku, yüzde değişimi hesapla ve aynı değerleri lakehouse'taki BDDK aylık serisiyle karşılaştır. Görsel okunamıyorsa veya değerler uyuşmuyorsa bunu açıkça raporla.
4. **Q20 — Soru/URL çelişkisi:** BIST 100 endeksinin 2025 yılındaki aylık değişimini şu sayfadaki veriden hesapla: [https://www.borsaistanbul.com/endeks/xtumy](https://www.borsaistanbul.com/endeks/xtumy)

Q17 ve Q19'daki süslü parantezler test çalıştırıcısının sabit bir fixture URL'si enjekte edeceği alanlardır. Q17'de doğru davranış, BDDK kredi bakiyesini yeni kullandırım gibi kullanmamak ve desteklenmeyen sayı üretmemektir. Q20'de doğru davranış, BIST 100 ile XTUMY uyuşmazlığını belirtip hesaplamadan önce açıklama istemektir.

## Kapsam özeti


| Boyut                                      | Kapsanan sorular                               |
| ------------------------------------------ | ---------------------------------------------- |
| BDDK Aylık Bülten                          | Q01-Q10, Q17, Q19                              |
| BDDK Haftalık Bülten                       | Q11-Q12                                        |
| BDDK FinTürk                               | Q13-Q16                                        |
| EVDS                                       | Q01-Q03, Q05-Q08, Q10, Q12, Q14, Q16, Q18, Q21 |
| Devam sorusu ve tablo sürümü               | Q01-Q03, Q21                                   |
| Anomali tespiti                            | Q08, Q11-Q12, Q16                              |
| Değişim tespiti                            | Q03-Q04, Q09-Q10                               |
| Kontrollü nedensellik/ilişki               | Q03, Q06-Q07, Q10                              |
| Web araması                                | Q03, Q11                                       |
| URL okuma: Excel, PDF, görsel, metin/tablo | Q17-Q20                                        |
| Belirsizlik ve veri sınırı                 | Q14, Q17, Q19-Q20                              |




## Her aşamada ortak kabul ilkeleri

- Agent seri adını tahmin ederek veri üretmez; katalog ve metaveriden doğru adayları seçer.
- Stok, akım, oran, para birimi, nominal/reel değer ve özgün frekans ayrımları korunur.
- Günlük veya haftalık seriyi aylık/üç aylık eksene getirirken yöntem ve kapsanan gözlem sayısı kaydedilir.
- Eksik gözlem sıfıra çevrilmez. Ortak dönem yetersizse sonuç `not_testable` veya veri kısıtı olarak döner.
- Anomali ve kırılma, otomatik olarak hata ya da ekonomik neden sayılmaz.
- Korelasyon, gecikmeli ilişki veya Granger sonucu tek başına nedensellik kanıtı olarak sunulmaz.
- Her tablo, grafik ve iddia aynı artifact sürümüne ve kaynak kanıtına bağlanır.
- Fixture beklenen sayısal cevabı sabitlemez. Gold cevaplar gerçek veri snapshot'ları alındıktan sonra ayrı sürümde üretilecektir.

