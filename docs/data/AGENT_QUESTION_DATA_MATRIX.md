# 21 soruluk genel test veri matrisi

> **Korunan veri-kapsam referansı.** Kanonik seri eşlemesi
> `config/data/agent_question_sources_v1.json`; güncel ürün aktivasyonu capability matrix ve
> `docs/OPEN_WORK.md` tarafından belirlenir.

Kadir'in istediği genel sistem testi için sayısal veri kapsamı 21/21'dir: 19 soru doğrudan veriyle çalışır; Q17 ve Q20 ise doğru biçimde veri uydurmamayı ölçen guardrail sorularıdır. Bu hazırlık, daha önce kilitlenen ürün-demo kapsamını otomatik olarak genişletmez; yalnızca sonraki testlerin veri engelini kaldırır.

| Sorular | Kaynak paketi | Hazır olma ölçütü |
|---|---|---|
| Q01–Q03, Q21 | BDDK aylık + EVDS aylık | Konut kredisi, faiz, TÜFE, KFE, satış ve ipotekli satış ortak 66 ay |
| Q04–Q10 | BDDK aylık + EVDS + TCMB politika faizi | Bankacılık kalemleri 66/66; politika faizi ay sonu kuralıyla 66/66 |
| Q11–Q12 | BDDK haftalık + EVDS haftalık USD/TL | 286 Cuma tarihi birebir eşleşir |
| Q13–Q16 | FinTürk + EVDS | 22 çeyrek; il, toplam ve yurt dışı satırları kaynak haliyle korunur |
| Q17 | Resmî BDDK Excel URL'si + aylık stok | Dosya indirme doğrulandı; beklenen sonuç `data_limitation` |
| Q18 | Resmî BIST Altın İşlemleri PDF'i + EVDS BIST altın | Son dolu dönem 2026 Ağustos; miktar ve üç para birimindeki hacim ayrıdır, Temmuz-Ağustos yön karşılaştırması hazırdır |
| Q19 | Yerel HTTP ile sunulan sabit OCR PNG fixture + BDDK aylık | Görsel değerleri Dec-2025 ve Jun-2026 lakehouse satırlarıyla eşittir; özel GitHub repo erişimine bağımlı değildir |
| Q20 | Soru/URL metni | BIST 100–XTUMY çelişkisi önce netleştirilir; veri çekilmez |

Kaynakların kanonik eşlemesi ve seri kimlikleri `config/data/agent_question_sources_v1.json`, ayrıntılı dönüşüm kararları ise veri paketinin `README.md` dosyasındadır.

## Ürün aktivasyonu

Veri hazırlığı ile ürün desteği ayrı kapılardır. Q01, Q02, Q20 ve Q21 kilitli temel kapsamı
geçmiştir. Q05 doğrudan BDDK toplamı uzlaştırmasıyla; Q13 ise FinTürk il paneli, birim dönüşümü,
tam hassasiyetli sıralama, `YURT DIŞI` ayrımı ve harita/iddia sınırlarıyla bağımsız hata-enjeksiyonlu
doğrulama kapılarını geçmiştir. Q14 de FinTürk kişi-başı paneli, tam uç dönem TÜFE eşlemesi,
ortak il evreni, ayrı kredi/mevduat sıralamaları ve typed TÜİK nüfus sınırlamasıyla geçmiştir.
Q15 ise eksiksiz 81-il × 22-çeyrek turizm/tarım paneli, yerli paydalar, uç-dönem sıralamaları,
CR10/HHI, stok/birim, geniş-maruziyet ve harita sınırlamalarıyla geçmiştir. Diğer veri-hazır
sorular kendi kapıları tamamlanana kadar ürün tarafından desteklenmiş sayılmaz.
Q05, Q13, Q14 ve Q21'in canlı MIA yönlendirmesi 16 Eylül'de ölçüldü ve dördü de 10/10 doğru geldi;
aynı koşuda 110 varyantta 109 doğru, 25 cevaplanamaz soruda sıfır yanlış kabul kaydedildi
(`docs/analysis/MIA_ROUTING_PROBE_V2.md`). Tek hata Q01'de, `housing_credit_share` tarifiyle
çakışan bir ifadede. Q15'in canlı MIA yönlendirme başarımı bu ölçüme dahil değildi ve ayrıca
ölçülmelidir.
