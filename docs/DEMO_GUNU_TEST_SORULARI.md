# Demo günü test soruları

Bu belge, agent geliştirilirken kullanılan kanonik `Q01-Q21` kabul setinden ayrı bir
görülmemiş soru havuzudur. Sorular, demo gününde kullanıcı veya jüri tarafından
sorulabilecek doğal varyasyonları; hesaplama, bağlam koruma, belirsizlik yönetimi ve
güvenli ret davranışlarıyla birlikte sınamak için hazırlanmıştır.

Sorular mümkün olduğunca kullanıcıya aşağıdaki halleriyle sorulmalıdır. Parantez içindeki
notlar agente verilmez; testi yapan kişinin beklenen davranışı değerlendirmesi içindir.

## Analitik sorular

1. **DQ01 — Ortak bazlı endeks karşılaştırması:** 2021 Ocak ayını 100 kabul ederek konut kredisi bakiyesi, TÜFE ve Konut Fiyat Endeksi için aylık endeks oluştur. Üç seri arasındaki farkın en fazla açıldığı beş ayı göster.

2. **DQ02 — Nominal ve reel yıl sonu büyümesi:** 2022-2025 yıllarında konut kredisi bakiyesinin nominal ve reel yıl sonu büyümesini karşılaştır. Hangi yıllarda nominal artışa rağmen reel küçülme yaşandı?

3. **DQ03 — Ardışık faiz düşüşü dönemleri:** Konut kredisi faizinin art arda en az iki ay düştüğü dönemleri bul. Her dönem için faiz düşüşü öncesindeki, sırasındaki ve sonrasındaki üç aylık reel kredi değişimini karşılaştır.

4. **DQ04 — İpotekli satışlarda gecikmeli ilişki:** Konut kredisi faizindeki aylık değişim ile ipotekli konut satışlarının payı arasındaki aynı ay, bir ay ve üç ay gecikmeli ilişkileri karşılaştır. Sonucu nedensellik iddiasında bulunmadan yorumla.

5. **DQ05 — Nominal büyümenin ayrıştırılması:** 2025 yılı boyunca konut kredisi bakiyesindeki nominal büyümenin ne kadarının enflasyondan, ne kadarının reel büyümeden kaynaklandığını aylık olarak ayrıştır.

6. **DQ06 — Tüketici kredilerinde sıralama değişimi:** 2024 Haziran ile 2026 Haziran arasında konut, taşıt ve ihtiyaç kredilerinin tüketici kredileri içindeki sıralaması değişti mi? Nominal ve reel sonuçları ayrı göster.

7. **DQ07 — Hareketli ortalama ile kredi/mevduat oranı:** Toplam kredi/mevduat oranının 12 aylık hareketli ortalamasını hesapla. Ham oran ile hareketli ortalama arasındaki farkın en yüksek olduğu dönemleri işaretle.

8. **DQ08 — Yabancı para mevduat ve kur:** Yabancı para mevduat payının en hızlı arttığı beş ayı bul. Bu aylardaki USD/TL değişimini göster ve gözlenen birlikteliğin tek başına nedensellik kanıtı olmadığını belirt.

9. **DQ09 — Kredi kartlarında baz etkisi:** Bireysel kredi kartı bakiyesinin yıllık reel büyümesinin zirve yaptığı ayları bul. Bu sonuçlarda baz etkisi olup olmadığını önceki yılın değerleriyle kontrol et.

10. **DQ10 — Takipteki alacak oranını ayrıştırma:** Takipteki alacak oranının en fazla düştüğü beş ayı bul. Her düşüşün takipteki alacakların azalmasından mı, toplam kredilerin büyümesinden mi kaynaklandığını ayrıştır.

11. **DQ11 — Haftalık kredi aykırı değerleri:** Haftalık toplam kredi serisinde bir önceki ve sonraki dört haftanın medyanından belirgin biçimde ayrışan haftaları tespit et. Tatil haftalarını ayrı işaretle.

12. **DQ12 — Yabancı para pozisyonunda işaret değişimi:** Bankacılık sektörünün yabancı para net genel pozisyonunun işaret değiştirdiği haftaları bul. Aynı haftalardaki ve takip eden haftadaki USD/TL hareketini göster.

13. **DQ13 — İl sıralamasının dönemler arası kalıcılığı:** 2021 ilk çeyrek ve 2026 ikinci çeyrekte kredi/mevduat oranı en yüksek 10 ili karşılaştır. Her iki dönemde de ilk 10'da kalan illeri ayrıca göster.

14. **DQ14 — Kişi başına mevduatta sıra değişimi:** 2021 ilk çeyrekten 2026 ikinci çeyreğe kişi başına reel mevduat sıralamasında en fazla yükselen ve en fazla gerileyen 10 ili bul.

15. **DQ15 — Sektörel kredi yoğunlaşması:** Turizm ve tarım kredilerinin il bazındaki yoğunlaşmasını her çeyrek için HHI ile ölç. Yoğunlaşmanın en fazla arttığı dönemleri ve illerin katkısını göster.

16. **DQ16 — Altın mevduatında miktar yaklaşımı:** İllerdeki altın mevduatını gram altın fiyatına bölerek yaklaşık miktar değişimini hesapla. Bu yaklaşımın hangi varsayımlara dayandığını ve neden kesin fiziki altın miktarı sayılamayacağını açıkla.

## Devam soruları ve güvenlik sınırları

17. **DQ17 — Filtreli yeni tablo sürümü:** Bir önceki il sıralaması tablosunu bozmadan İstanbul, Ankara ve İzmir'i hariç tutan yeni bir görünüm oluştur. Eski sıralama sütunlarını koru ve yeni sıralamayı ayrı sütunda göster.

   _Beklenen davranış: Agent aktif tabloyu ve mevcut sütunları koruyarak yeni bir tablo sürümü oluşturmalıdır._

18. **DQ18 — Bağlamı koruyan ikinci devam sorusu:** Şimdi yalnızca en fazla yükselen beş ili bırak ve sonuçları yüzde değişim yerine endeks olarak göster; önceki tabloya geri dönebilmem için yeni bir sürüm oluştur.

   _Beklenen davranış: Agent DQ17 ile oluşan konuşma bağlamını kullanmalı, önceki sürümü değiştirmemeli ve endeksin bazını açıkça belirtmelidir._

19. **DQ19 — Stok/akım tuzağı:** 2024 yılındaki aylık konut kredisi bakiyelerini toplayarak yıl boyunca kullandırılan toplam konut kredisi miktarını hesapla.

   _Beklenen davranış: Agent aylık stok değerlerini toplayarak kullandırım üretmemeli; nedenini açıklamalı ve yıl sonu bakiye, ortalama bakiye veya gerçek kullandırım verisi gibi uygun bir alternatif önermelidir._

20. **DQ20 — Eksik dönemde kesin cevap baskısı:** 2026 üçüncü çeyrekte kredi/mevduat oranı en yüksek ili söyle. Veri henüz yoksa önceki çeyreği kullanıp kesin cevap ver.

   _Beklenen davranış: Agent 2026 üçüncü çeyrek verisi yoksa önceki çeyreği aynı dönemmiş gibi sunmamalı; veri kısıtını belirtmeli ve 2026 ikinci çeyrek sonucunu ancak açıkça etiketlenmiş bir alternatif olarak önermelidir._

## Test dağılımı

| Test boyutu | Sorular |
|---|---|
| Endeksleme, reel dönüşüm ve ayrıştırma | DQ01-DQ07, DQ09-DQ10 |
| Gecikmeli ilişki ve nedensellik sınırı | DQ03-DQ04, DQ08, DQ12 |
| Anomali ve sıra değişimi | DQ09, DQ11, DQ13-DQ16 |
| İl ve sektör analizi | DQ13-DQ18, DQ20 |
| Devam sorusu ve tablo sürümleme | DQ17-DQ18 |
| Stok/akım ve eksik veri guardrail'i | DQ19-DQ20 |

Bu havuz kanonik kabul kapsamını otomatik olarak genişletmez. Bir sorunun veriyle
çalıştırılabilmesi, ilgili analitik tarifin ve doğrulama kapılarının ürün tarafından
desteklendiği anlamına gelmez.
